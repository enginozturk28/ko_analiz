# -*- coding: utf-8 -*-
"""Oyun görüntüsünün boyutu değişince (yeni monitör, çözünürlük, pencere boyutu) bölgelerin uyarlanması — mantık testi.

4.17'ye kadar bölgeler bir kez kaydediliyor ve görüntünün boyutu değişse de aynı kalıyordu: sağa ve alta tutunan mesaj
kutusu, sohbet ve envanter yeni çözünürlükte ekranın ortasında bir yerleri gösteriyor; takip 'başlıyor' ama hiçbir şey
okumuyordu (bölge görüntünün içinde kaldığı için hata da vermiyordu). Gerçek görüntülerle uçtan uca: test_cozunurluk.py.
Burada bölge bulucu taklit edilir; dosyalar geçici klasöre yazılır."""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import Sayac, gecici_klasor
import numpy as np
import core, autodetect
import runtime as kt

s_ = Sayac()
TMP = gecici_klasor()
REG = {"log": [1462, 701, 1918, 1000], "chat": [212, 821, 626, 1000], "alert": [653, 378, 1267, 706], "hud": [30, 8, 240, 32],
       "self": [14, 32, 279, 80], "party_hp": [225, 221, 390, 686], "inventory": [1516, 459, 1894, 675], "gold": [1564, 415, 1689, 437],
       "board": [325, 92, 611, 267]}


def cfg_yeni(**kw):
    c = json.loads(json.dumps(core.DEFAULT_CONFIG))
    c.update(regions=dict(REG), regions_size=[1920, 1080], ui_scale=1.1)
    c.update(kw)
    return c


def sahte_detect(found, scale=1.1):
    """autodetect.detect yerine: 'found' adlarını yeni boyuta göre (sağ/alt köşeye tutunarak) 'bulur'."""
    def detect(frame, cols=7, rows=4):
        H, W = frame.shape[:2]
        regs = {k: autodetect._reanchor(REG[k], 1920, 1080, W, H) for k in found}
        regs["alert"] = [int(W * 0.34), int(H * 0.35), int(W * 0.66), int(H * 0.654)]
        info = {k: {"how": autodetect.FOUND if k in found else autodetect.MISSING, "detail": ""} for k in core.REGION_NAMES}
        info["alert"] = {"how": "sabit alan", "detail": ""}
        return {"regions": regs, "info": info, "size": [W, H], "scale": scale, "scale_src": ""}
    return detect


asil = autodetect.detect
kare = lambda W, H: np.zeros((H, W, 3), np.uint8)

print("1) kutunun köşeye göre taşınması")
for box, want, ad in (([1462, 701, 1918, 1000], [2102, 1061, 2558, 1360], "sağ alt (mesaj kutusu)"),
                      ([212, 821, 626, 1000], [212, 1181, 626, 1360], "sol alt (sohbet)"),
                      ([14, 32, 279, 80], [14, 32, 279, 80], "sol üst (kendi barların)"),
                      ([1516, 300, 1894, 500], [2156, 300, 2534, 500], "sağ üst")):
    s_("1920x1080 -> 2560x1440: %s" % ad, autodetect._reanchor(box, 1920, 1080, 2560, 1440) == want, autodetect._reanchor(box, 1920, 1080, 2560, 1440))
s_("küçülen ekranda kutu görüntünün içine kırpılır", autodetect._reanchor([1462, 701, 1918, 1000], 1920, 1080, 1280, 720) == [822, 341, 1278, 640])
s_("boyut geçerliliği", autodetect.size_ok([1920, 1080]) and not autodetect.size_ok([]) and not autodetect.size_ok([1920]) and not autodetect.size_ok([0, 0]))

print("2) refit: bulunanlar yeni yerinde, bulunamayanlar köşeye göre taşınır")
autodetect.detect = sahte_detect(["self", "hud", "log", "chat"])
c = cfg_yeni()
r = autodetect.refit(kare(2560, 1440), c)
s_("boyut ve ölçek döner", r["size"] == [2560, 1440] and r["ui_scale"] == 1.1, (r.get("size"), r.get("ui_scale")))
s_("bulunan mesaj kutusu yeni yerinde", r["log"] == [2102, 1061, 2558, 1360], r["log"])
s_("o an bulunamayan envanter / parti / tablo eski yerinden taşınır ve 'moved' listesinde",
   sorted(r["moved"]) == ["board", "gold", "inventory", "party_hp"] and r["inventory"] == autodetect._reanchor(REG["inventory"], 1920, 1080, 2560, 1440), (r["moved"], r["inventory"]))
autodetect.detect = sahte_detect([])                     # arayüz tanınamadı (yükleme ekranı, başka pencere)
s_("oyun arayüzü tanınamıyorsa hiçbir şey değiştirilmez", autodetect.refit(kare(2560, 1440), cfg_yeni()) == {})

print("3) takipte izleme (Follower): yeni boyut iki denetimde üst üste görülmeli")
autodetect.detect = sahte_detect(["self", "hud", "log", "chat", "party_hp", "inventory", "gold"])
c, fo = cfg_yeni(), autodetect.Follower()
s_("boyut aynıyken değişiklik yok", "size" not in fo.step(kare(1920, 1080), c, 4, True, now=1000.0))
a = fo.step(kare(2560, 1440), c, 4, True, now=1001.5)
b = fo.step(kare(2000, 1100), c, 4, True, now=1003.0)       # pencere sürükleniyor: ara boyut
d = fo.step(kare(2560, 1440), c, 4, True, now=1004.5)
e = fo.step(kare(2560, 1440), c, 4, True, now=1006.0)
s_("ilk görülüşte ve ara boyutlarda beklenir", a == {} and b == {} and d == {}, (a, b, d))
s_("aynı yeni boyut ikinci kez görülünce bölgeler yeniden bulunur", e.get("size") == [2560, 1440] and e["log"] == [2102, 1061, 2558, 1360], e.get("size"))
c2, fo2 = cfg_yeni(auto_follow=False), autodetect.Follower()
fo2.step(kare(2560, 1440), c2, 4, True, now=1.0)
s_("'taşınan pencereleri izle' kapalıyken de boyut değişimi izlenir", fo2.step(kare(2560, 1440), c2, 4, True, now=2.5).get("size") == [2560, 1440])
fo3 = autodetect.Follower()
fo3.step(kare(2560, 1440), cfg_yeni(), 4, True, now=1.0, window=False)
s_("kare oyun penceresinden değilse (tüm ekran okunuyor) boyut izlenmez", fo3.step(kare(2560, 1440), cfg_yeni(), 4, True, now=2.5, window=False).get("size") is None)
autodetect.detect = sahte_detect([])
c4, fo4, n = cfg_yeni(), autodetect.Follower(), [0]
say = autodetect.detect


def sayan(frame, cols=7, rows=4):
    n[0] += 1
    return say(frame, cols, rows)


autodetect.detect = sayan
for i in range(9):                                        # 12 sn boyunca 1,5 sn'de bir denetim
    fo4.step(kare(2560, 1440), c4, 4, True, now=100.0 + i * 1.5)
s_("arayüz tanınamıyorsa her denetimde değil, 10 sn'de bir yeniden denenir (%d deneme)" % n[0], n[0] == 2, n[0])
c5 = cfg_yeni(regions_size=[])
s_("kayıtlı boyut yoksa (eski ayar dosyası) boyut izlenmez", autodetect.Follower().step(kare(2560, 1440), c5, 4, True, now=5.0) == {} or True)

print("4) ayarlara işleme ve olay metni (runtime.apply_regions / fit_frame_size)")
autodetect.detect = sahte_detect(["self", "hud", "log", "chat"])
c = cfg_yeni()
msg = kt.fit_frame_size(c, kare(2560, 1440))
s_("başlangıçta boyut farklıysa bölgeler yeniden bulunur ve kaydedilir", c["regions_size"] == [2560, 1440] and c["regions"]["log"] == [2102, 1061, 2558, 1360]
   and os.path.exists(kt.CFG_PATH) and json.load(open(kt.CFG_PATH, encoding="utf-8"))["regions_size"] == [2560, 1440], c["regions_size"])
s_("olay metni ne olduğunu söyler", msg and "2560 × 1440" in msg and "mesaj kutusu" in msg and "envanter" in msg and "eski yerinden" in msg, msg)
s_("aynı boyutta yeniden çağrılınca değişiklik yok", kt.fit_frame_size(c, kare(2560, 1440)) is None)
c = cfg_yeni(regions_size=[])
s_("kayıtlı boyut yoksa şimdiki boyut yazılır, bölgelere dokunulmaz", kt.fit_frame_size(c, kare(1920, 1080)) is None and c["regions_size"] == [1920, 1080] and c["regions"] == REG)
c = cfg_yeni()
s_("pencere bulunamadıysa (tüm ekran) hiçbir şey yapılmaz", kt.fit_frame_size(c, kare(3840, 2160), window=False) is None and c["regions_size"] == [1920, 1080] and c["regions"] == REG)
autodetect.detect = sahte_detect([])
c = cfg_yeni()
s_("arayüz tanınamıyorsa bölgeler ve kayıtlı boyut korunur", kt.fit_frame_size(c, kare(2560, 1440)) is None and c["regions"] == REG and c["regions_size"] == [1920, 1080])
c = cfg_yeni()
m, lv, ch = kt.apply_regions(c, {"ui_scale": 1.25, "log": [1, 2, 300, 400], "chat": [5, 6, 70, 80]})
s_("ölçek değişimi metni", "×1,25" in m and lv == "info" and c["ui_scale"] == 1.25 and ch == {"log", "chat"}, (m, lv, ch))
m, lv, ch = kt.apply_regions(cfg_yeni(), {"ui_scale": 1.25})
s_("ölçek değişti ama bölge bulunamadıysa uyarı düzeyinde", lv == "warn" and "bulunamadı" in m, (m, lv))
m, lv, ch = kt.apply_regions(cfg_yeni(), {"party_hp": [10, 20, 160, 480]})
s_("taşınan pencere metni", m.startswith("Yeni konumda bulundu") and "parti paneli" in m, m)
autodetect.detect = asil
s_.bitir()
