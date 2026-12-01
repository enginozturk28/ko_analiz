# -*- coding: utf-8 -*-
"""Mesaj kutusu bölgesinin alt kenarı en yeni satırı KESMEMELİ (4.19.2).

Gerçek olay: oyunun arayüz ölçeği 1.0 iken bölge 11 piksel yukarıda bulundu; alt kenar en alttaki (en yeni) satırı
ortasından kesti ve coin / drop satırlarının yarısı sayılmadı. Üç katmanlı çözüm sınanır:
1) autodetect.find_docked: mesaj kutusunun alt kenarı KENDİ (sağdaki) sekme yazılarından bulunur
2) autodetect.fit_log_bottom + Follower: alt kenarı bir satırı kesen bölge kendiliğinden aşağı alınır
3) tracker: sorun sürerse kullanıcıya bir kez haber verilir (okuyucunun kendisi: test_okuyucu.py)
Yapay görüntülerle çalışır; dosyalara ve çalışan uygulamaya dokunmaz."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import Sayac, takipci, zemin, oyun_yazisi, yazi_tipi, MAVI, BEYAZ
import numpy as np
import core, autodetect as ad

s_ = Sayac()
if yazi_tipi(13) is None:
    s_.atla("ekran yazı tipi bulunamadı (Tahoma / Arial): yapay mesaj kutusu çizilemiyor")
    s_.bitir()

W, H, X0, P = 700, 420, 240, 16
SATIRLAR = ["Using Light Feet", "40 SP Used", "Picked up 708 Coins.", "Using Thrust", "Deruvish received 6395 damage",
            "140 SP Recovered", "Picked up 672 Coins.", "NaughtyThief got Potion of Soul", "Using Spike", "100 SP Used",
            "Picked up 760 Coins.", "90 SP Recovered", "SilentBoss got Salamander Staff", "Picked up 822 Coins."]


def kutu(satirlar=SATIRLAR, sekme_y=None, sekme_x=None, ilk_y=30):
    """Koyu zeminde sola yaslı mesaj satırları (aralık 16 piksel). sekme_y verilirse o yükseklikte, mesaj satırlarından
    BAŞKA bir x'te başlayan sekme yazıları çizilir. Dönüş: (kare, satırların (üst, alt) piksel aralıkları)."""
    img = (zemin(W, H, "gece", 3).astype(np.float32) * 0.6).astype(np.uint8)
    for i, t in enumerate(satirlar):
        oyun_yazisi(img, t, X0 + 8, ilk_y + i * P, 13, MAVI if "Coins" in t or " got " in t else BEYAZ)
    if sekme_y is not None:
        oyun_yazisi(img, "All   Status   Item   System", sekme_x if sekme_x is not None else X0 + 190, sekme_y, 13, BEYAZ)
    on = core.text_mask(img[:, X0:W - 38]).sum(axis=1) >= 2
    d = np.diff(np.concatenate(([0], on.astype(np.int8), [0])))
    rows = []
    for a_, e_ in zip(np.where(d == 1)[0].tolist(), np.where(d == -1)[0].tolist()):
        if rows and a_ - rows[-1][1] <= 2:           # alt uzantı ucu (bir piksellik boşlukla ayrılmış): aynı satır
            rows[-1] = (rows[-1][0], e_)
        else:
            rows.append((a_, e_))
    return img, rows


print("1) alt kenar onarımı (fit_log_bottom)")
img, rows = kutu()
a, e = rows[-1]                                      # en alttaki mesaj satırı
s_("yapay kutu: 14 ayrı satır, aralık 16 piksel", len(rows) == len(SATIRLAR) and abs(rows[-1][0] - rows[0][0] - 13 * P) <= 2, rows[:3])
kesik = [X0, 20, W, a + 6]                           # alt kenar son satırı ortasından kesiyor
r = ad.fit_log_bottom(img, kesik, 1.0)
s_("son satırı kesen alt kenar satırın altına alınır", r is not None and r[:3] == kesik[:3] and e < r[3] <= a + P + 2, (r, (a, e)))
s_("satırın altında biten bölgeye dokunulmaz", ad.fit_log_bottom(img, [X0, 20, W, e + 3], 1.0) is None)
s_("iki satır arasındaki boşlukta biten bölgeye dokunulmaz", ad.fit_log_bottom(img, [X0, 20, W, rows[-2][1] + 2], 1.0) is None)
s_("satırın yalnızca alt uzantı ucuna değen kenar da düzeltilir ya da olduğu gibi kalır (yanlış yere taşınmaz)",
   (ad.fit_log_bottom(img, [X0, 20, W, e - 1], 1.0) or [0, 0, 0, e + 1])[3] <= a + P + 2)
img2, rows2 = kutu(sekme_y=rows[-1][0] + P + 6)      # kutunun altında sekme yazıları (başka bir x'ten başlar)
ta, te = rows2[-1]
s_("sekme çubuğu çizildi (son yazı öbeği sekmeler)", ta > e, (ta, te, e))
s_("kenar sekme yazılarının başına değiyorsa bölge sekmelere doğru UZATILMAZ", ad.fit_log_bottom(img2, [X0, 20, W, ta + 1], 1.0) is None)
s_("kenar sekme yazılarının içindeyse de uzatılmaz (mesaj satırlarıyla aynı x'ten başlamıyor)",
   ad.fit_log_bottom(img2, [X0, 20, W, ta + 6], 1.0) is None)
r = ad.fit_log_bottom(img2, [X0, 20, W, a + 6], 1.0)
s_("kesik satır düzeltilirken alt kenar sekme yazılarına girmez", r is not None and e < r[3] < ta, (r, e, ta))
img3, rows3 = kutu(SATIRLAR[:2])
s_("üstünde karşılaştıracak satır yokken karar verilmez (kutu neredeyse boş)", ad.fit_log_bottom(img3, [X0, 20, W, rows3[-1][0] + 6], 1.0) is None)

print("2) takip sırasında kendiliğinden onarım (Follower)")
cfg = {"regions": {"log": list(kesik)}, "ui_scale": 1.0, "regions_size": [W, H], "auto_follow": True, "inv_enabled": False}
f = ad.Follower()
c1 = f.step(img, cfg, None, None, now=1000.0)
c2 = f.step(img, cfg, None, None, now=1000.0 + ad.Follower.LOG_EVERY + 1)
s_("ilk denetimde yalnızca not edilir, ikincide (aynı sonuç) bölge düzeltilir", "log" not in c1 and c2.get("log") is not None
   and e < c2["log"][3] <= a + P + 2 and c2["log"][:3] == kesik[:3], (c1, c2))
cfg["regions"]["log"] = c2["log"]
c3 = f.step(img, cfg, None, None, now=1100.0)
c4 = f.step(img, cfg, None, None, now=1200.0)
s_("düzeltilmiş bölge bir daha değiştirilmez", "log" not in c3 and "log" not in c4, (c3, c4))
cfg2 = dict(cfg, regions={"log": list(kesik)}, auto_follow=False)
f2 = ad.Follower()
s_("otomatik izleme kapalıyken bölgeye dokunulmaz", not f2.step(img, cfg2, None, None, now=1000.0) and not f2.step(img, cfg2, None, None, now=1020.0))

print("3) kutunun yeri kendi sekme yazılarından bulunur (find_docked)")
FW, FH = 1920, 1080
bos = np.zeros((FH, FW, 3), np.uint8)
_words = ad._words


def sekmeler(sol_y, sag_y, k=1.0, sol=True, sag=True):
    """Sekme yazıları okunmuş gibi: (yazı, x, y, w, h); y, okunan şeridin üstüne göredir (find_docked böyle bekler)."""
    y_off = max(0, FH - int(round(80 * k)) - 6)
    out = []
    if sol:
        out += [(t.capitalize(), int(round(x * k)), sol_y - y_off, 40, 12) for t, x in ad.LEFT_TABS]
    if sag:
        out += [(t.capitalize(), FW - int(round(x * k)), sag_y - y_off, 40, 12) for t, x in ad.RIGHT_TABS]
    return lambda img, scale=3: list(out)


ad._words = sekmeler(1003, 1012)                     # gerçek olaydaki konumlar: sohbet sekmeleri 13 piksel yukarıda
r = ad.find_docked(bos, 1.0)
s_("ölçek 1.0, sohbet sekmeleri yukarıda: mesaj kutusu kendi sekmelerine göre yerinde (alt kenar 1007)",
   r["log"][0] == [FW - 491, 1007 - 272, FW - 2, 1007] and r["log"][1] == ad.FOUND, r["log"])
s_("sohbet kutusu kendi (sol) sekmelerine göre", r["chat"][0][3] == 995 and r["chat"][1] == ad.FOUND, r["chat"])
ad._words = sekmeler(1015, 1011)                     # iki taraf da beklenen yerde (sol = sağ + 4)
r = ad.find_docked(bos, 1.0)
s_("iki taraf beklenen yerdeyken ikisi de bilinen konumda", r["log"][0][3] == 1007 and r["chat"][0][3] == 1007, (r["log"], r["chat"]))
ad._words = sekmeler(1008, 1004, k=1.1)              # ölçek 1.1 (dünkü oturum)
r = ad.find_docked(bos, 1.1)
s_("ölçek 1.1: alt kenar 1000 (değişmedi)", r["log"][0][3] == 1000 and r["chat"][0][3] == 1000, (r["log"], r["chat"]))
ad._words = sekmeler(985, 981)                       # kutular gerçekten 30 piksel yukarı taşınmış
r = ad.find_docked(bos, 1.0)
s_("kutular birlikte taşınmışsa ikisi de yeni yerinde", r["log"][0][3] == 977 and r["chat"][0][3] == 977, (r["log"], r["chat"]))
ad._words = sekmeler(1003, 1012, sag=False)          # sağ sekmeler okunamadı: eldeki tek bilgi sol sekmeler
r = ad.find_docked(bos, 1.0)
s_("sağ sekmeler okunamazsa sol sekmelere bakılır (yedek)", r["log"][0][3] == 995 and r["log"][1] == ad.DEFAULT, r["log"])
ad._words = sekmeler(1003, 1012, sol=False)
r = ad.find_docked(bos, 1.0)
s_("sol sekmeler okunamazsa sohbet kutusu mesaj kutusuyla aynı hizada", r["log"][0][3] == 1007 and r["chat"][0][3] == 1007
   and r["chat"][1] == ad.DEFAULT, (r["log"], r["chat"]))
ad._words = lambda img, scale=3: []
r = ad.find_docked(bos, 1.0)
s_("hiç sekme okunamazsa bilinen konum", r["log"][0][3] == 1007 and r["log"][1] == ad.DEFAULT, r["log"])
ad._words = _words

print("4) sorun sürerse bir kez haber verilir")
tr = takipci(main="Deneme")
olay = lambda: [t for _k, t, _l in tr.olaylar if "kesiliyor" in t]
tr._cut_health(100, 1000.0)
tr._cut_health(200, 1030.0)
s_("kısa süreli kesik satır (kendiliğinden düzelen bölge) haber vermez", not olay(), tr.olaylar)
tr._cut_health(200 + tr.CUT_WARN, 1090.0)
s_("bir dakikayı aşan kesik satırda haber verilir", len(olay()) == 1 and "alt kenarını" in olay()[0], tr.olaylar)
tr._cut_health(2000, 1200.0)
s_("aynı oturumda yinelenmez", len(olay()) == 1)
tr2 = takipci(main="Deneme")
tr2._cut_health(150, 1000.0)
tr2._cut_health(150, 1100.0)                         # bir dakikadan uzun süredir kesik satır yok: sayaç sıfırlanır
tr2._cut_health(300, 1110.0)
s_("arada sorun bittiyse eski kareler sayılmaz", not [t for _k, t, _l in tr2.olaylar if "kesiliyor" in t])
s_("durum dosyasında kesik kare sayacı var", "cut" in tr.status_dict(False)["log_okuma"])
s_.bitir()
