# -*- coding: utf-8 -*-
"""5.0 — adlar (sol üstteki karakter adı, parti panelindeki üye adları) yazıları DEĞİŞMEDİKÇE yeniden okunmaz.

4.22'ye kadar oturmuş adlar da 15 saniyede bir Tesseract'la yeniden okunuyordu (karakter adı her seferinde iki çağrı,
parti adları bir çağrı): başka karakterle girildiğini ya da slottaki üyenin değiştiğini yakalamak için. Oyun bu yazıları
tek, KESİN bir renkle ve koyu bir gölgeyle çizer: o rengin pikselleri yazı aynı kaldıkça birebir aynıdır (arkadan geçen
oyun dünyası değiştirmez; bkz. core.text_sig). Artık imza aynıysa okunmaz, değişince hemen okunur.

1) yazı imzası: zemin değişse de aynı; yazı değişince farklı; kayıplı görüntüde yok
2) karakter adı: oturunca okunmaz; ad değişince hemen okunur; iki hazırlık ayrı turlarda (turda tek Tesseract çağrısı)
3) parti adları (çizilmiş panel yerine gerçek, kayıpsız kareler varsa): oturunca okunmaz; slottaki üye değişince okunur"""
import os, sys, glob, json, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci
import numpy as np, cv2
import core, tracker, detectors

s = Sayac()
if ortak.yazi_tipi(13) is None:
    s.atla("ekran yazı tipi (Tahoma / Arial) bulunamadı: yazı çizilemedi")
    s.bitir()
T = tracker.Tracker
BEYAZ, SARI, HUD_RENK = (255, 255, 255), (0, 255, 255), (169, 240, 248)


def ad_kesiti(text, tur="orman", tohum=1, renk=BEYAZ, w=110, h=18, kat=1.0):
    img = (ortak.zemin(w, h, tur, tohum).astype(np.float32) * kat).astype(np.uint8)
    ortak.oyun_yazisi_kesin(img, text, 4, 1, 13, renk)
    return img


print("1) yazı imzası")
a = core.text_sig(ad_kesiti("SilentBoss", "orman", 1))
s("yazının imzası çıkar: renk beyaz, en az 20 çekirdek piksel", a is not None and a[0] == 0xFFFFFF
  and int(np.unpackbits(np.frombuffer(a[2], np.uint8)).sum()) >= 20, a and a[:2])
ayni = [core.text_sig(ad_kesiti("SilentBoss", tur, tohum, kat=kat)) for tur, tohum, kat in
        (("orman", 2, 1.0), ("orman", 9, 0.5), ("gece", 3, 1.0), ("gok", 4, 1.0), ("gok", 7, 0.6))]
s("zemin değişse de (orman, gece, gök; farklı kareler) imza birebir aynı", all(x == a for x in ayni), [x == a for x in ayni])
b = core.text_sig(ad_kesiti("SilentBos5", "orman", 1))
s("tek harfi farklı yazının imzası farklı", b is not None and b != a)
s("başka adın imzası farklı", core.text_sig(ad_kesiti("NaughtyThief")) != a)
c = core.text_sig(ad_kesiti("SilentBoss", renk=SARI))
s("kendi adın sarı çizilir: renk imzanın parçasıdır", c is not None and c[0] == 0x00FFFF and c != a and c[2] == a[2], c and hex(c[0]))
s("eski imzanın rengiyle sorulunca aynı yazı aynı imzayı verir", core.text_sig(ad_kesiti("SilentBoss", "gece", 5), a[0]) == a)
s("... o renkte yazı kalmadıysa imza yok", core.text_sig(ad_kesiti("SilentBoss", renk=SARI), a[0]) is None)
s("yazı yoksa imza yok (koyu / parlak / dokulu zemin)", all(core.text_sig(ortak.zemin(110, 18, t, 1)) is None for t in ("gece", "orman", "kar", "gok")))
kar = core.text_sig(ad_kesiti("SilentBoss", "kar", 1))
s("bembeyaz zeminde (kar) yazı yine bulunur; imza öbür zeminlerdekinden farklı OLABİLİR (o zaman yalnızca yeniden okunur)", kar is not None, kar and kar[:2])
bulanik = cv2.GaussianBlur(ad_kesiti("SilentBoss"), (0, 0), 0.6)
s("kayıplı (bulanık / yeniden örneklenmiş) görüntüde imza çıkmaz ya da tutmaz: ad eskisi gibi okunur", core.text_sig(bulanik) != a)
s("bozuk girdi hata vermez", core.text_sig(None) is None and core.text_sig(np.zeros((0, 0, 3), np.uint8)) is None
  and core.text_sig(np.zeros((5, 5), np.uint8)) is None)

print("2) karakter adı")
saat = ortak._Saat(5000000.0)
tracker.time = saat
say = {"n": 0, "ad": "SilentArcher"}
asil_hud = core.read_hud_all


def sahte_hud(fr, which=None):
    say["n"] += 1 if which is not None else 2
    return [say["ad"]] if which is not None else [say["ad"], say["ad"]]


core.read_hud_all = sahte_hud


def hud_kesit(ad, tur="gece", tohum=1):
    img = (ortak.zemin(191, 22, tur, tohum).astype(np.float32) * 0.6).astype(np.uint8)
    ortak.oyun_yazisi_kesin(img, "Lv70 " + ad, 5, 3, 13, HUD_RENK)
    return img


def hud_bak(tr, kare, sn, adim=0.25):
    """İşçi gibi: 'sn' saniye boyunca her turda 'zamanı geldiyse' ad satırına bakar. Dönüş: Tesseract çağrısı sayısı."""
    n0, t1 = say["n"], saat.t + sn
    while saat.t < t1:
        saat.t += adim
        if tr.hud_due():
            tr.read_main_name(kare)
    return say["n"] - n0


tr = takipci()
A1, A2 = hud_kesit("SilentArcher", "gece", 1), hud_kesit("SilentArcher", "orman", 8)
saat.t += 10
r1 = tr.read_main_name(A1)
s("ilk bakış: iki hazırlığın ilki okunur (tek çağrı), okuma bitmedi", r1 is False and say["n"] == 1 and tr._hud["half"] is not None, (r1, say["n"]))
r2 = tr.read_main_name(A1)
s("ikinci bakış: ikinci hazırlık okunur ve ikisi birlikte oylanır", r2 is None and say["n"] == 2 and tr._hud["half"] is None and tr._hud["reads"] == 1, (r2, say["n"], tr._hud["reads"]))
n = hud_bak(tr, A1, 3.0)
s("ad iki okumada doğrulanır (dört çağrı, dört ayrı turda)", tr.main_src == "ekran" and tr.main_display() == "SilentArcher" and say["n"] == 4, (tr.main_src, tr.main_display(), say["n"]))
s("ad oturunca yazının imzası saklanır", tr._hud["sig"] is not None and not tr._hud["fast"] and tr._hud["sig"][0] == (169 << 16 | 240 << 8 | 248), tr._hud["sig"] and hex(tr._hud["sig"][0]))
n = hud_bak(tr, A2, 240.0)
s("ad aynı kaldıkça (arkadaki görüntü değişse de) 4 dakikada Tesseract hiç çağrılmaz (4.22: 16 okuma, 32 çağrı)", n == 0 and tr._hud["same"] >= 14, (n, tr._hud["same"]))
n = hud_bak(tr, A1, 90.0)
s("yazı değişmese de %d saniyede bir yeniden okunur (iki çağrı)" % T.HUD_FORCE, n == 2, n)
say["ad"] = "PressNova"
B1 = hud_kesit("PressNova")
n = hud_bak(tr, B1, 16.0)
s("başka karakterle girildi: yazının imzası değişir, en geç 15 saniyede okunmaya başlanır (sık okuma)", n >= 2 and tr._hud["fast"], (n, tr._hud["fast"]))
n += hud_bak(tr, B1, 8.0)
s("... üç okumada (4.22'deki oylama: eski adın oylarını geçince) karakter değişir", n == 6 and tr.main_display() == "PressNova", (n, tr.main_display()))
n = hud_bak(tr, B1, 120.0)
s("yeni ad oturunca yine okunmaz", n == 0, n)
n = hud_bak(tr, cv2.GaussianBlur(B1, (0, 0), 0.8), 31.0)             # görüntü kayıplı: imza çıkmıyor
s("imza çıkmıyorsa eskisi gibi 15 saniyede bir okunur (iki okuma, dört çağrı)", n == 4 and tr._hud["sig"] is None, (n, tr._hud["sig"] is None))
say["ad"] = None
tr2 = takipci()
n = hud_bak(tr2, cv2.GaussianBlur(A1, (0, 0), 0.8), 20.0)
s("ad hiç okunamıyorsa imza saklanmaz, okuma sıklığı 4.22 ile aynı kalır (saniyede bir, çağrılar ayrı turlarda)", 30 <= n <= 42 and tr2._hud["sig"] is None, n)
core.read_hud_all = asil_hud
sd = tr.status_dict(True)["tesseract"]["adlar"]
s("durum.json: ad okuma sayaçları", sd["karakter"]["okuma"] == tr._hud["reads"] and sd["karakter"]["ayni"] == tr._hud["same"] and "parti" in sd, sd)

print("3) parti adları (gerçek, kayıpsız kareler)")
tracker.time = time
D = os.path.join(ortak.VERI, "panel100_1")
files = sorted(glob.glob(os.path.join(D, "panel_*.png")))
if len(files) < 100 or not ortak.tesseract_var():
    s.atla("testler/veri/panel100_1 ya da Tesseract yok")
    s.bitir()
kareler = [ortak.oku(f) for f in files]
saat = ortak._Saat(6000000.0)
tracker.time = saat
hp = detectors.PartyHP()
sl = hp.analyze(kareler[0], 8)
kes = dict(hp._name_crops(kareler[0], sl))
sigs = [hp.name_sigs(fr, hp.analyze(fr, 8)) for fr in kareler[::10]]
s("üç üyenin yazı imzası kareden kareye birebir aynı (20 kare)", len(sl) == 3 and all(x is not None and x == sigs[0] for x in sigs), len(sl))
s("kendi adın sarı, öbür üyeler beyaz", sigs[0][0][0] == 0x00FFFF and sigs[0][1][0] == 0xFFFFFF and sigs[0][2][0] == 0xFFFFFF, [hex(v[0]) for v in sigs[0].values()])


def oynat(tr, frames, adim=0.35):
    l0 = core.OCR_STATS["launch"]
    for fr in frames:
        saat.t += adim
        tr.process_party_hp(fr)
    return core.OCR_STATS["launch"] - l0


adlar = lambda tr: [m["name"] for m in tr.party_hp]
tr = takipci(party_source="panel")
n1 = oynat(tr, kareler)                                     # 70 saniye
s("adlar okunur ve oturur", adlar(tr) == ["SilentArcher", "NaughtyThief", "SilentBoss"], adlar(tr))
s("imzalar saklandı", tr._pn["sig"] is not None and len(tr._pn["sig"]) == 3, tr._pn["sig"] and len(tr._pn["sig"]))
t_son = tr._pn["read_t"]
n2 = oynat(tr, kareler[:140])                               # +49 saniye: adlar oturmuş
s("oturmuş adlar yeniden okunmaz: imzaları aynı (4.22: 15 saniyede bir)", n2 == 0 and tr._pn["same"] >= 2 and tr._pn["read_t"] == t_son, (n2, tr._pn["same"]))
n3 = oynat(tr, kareler * 2)                                 # +140 saniye
s("yazı değişmese de %d saniyede bir yeniden okunur (140 saniyede bir ya da iki kez)" % T.NAMES_FORCE, 1 <= n3 <= 2, n3)
eski = takipci(party_source="panel")
eski.NAMES_FORCE = 0.0                                      # imza kapısı yok: 4.22 davranışı
e1 = oynat(eski, kareler)
e2 = oynat(eski, kareler[:140] + kareler * 2)
s("4.22 davranışıyla aynı 189 saniyede %d okuma (5.0: %d); adlar aynı" % (e2, n2 + n3), e2 >= 10 and n1 <= e1 and adlar(eski) == adlar(tr), (e1, e2, n1, adlar(eski)))

# Slottaki üye değişir, kişi sayısı aynı kalır: 3. üye çıkmış, yerine başkası girmiş (ad satırına yeni bir ad çizilir;
# zemin, karenin panelin altındaki boş bölümünden alınır)
sl = tr.hp.analyze(kareler[0], 8)
H, W = kareler[0].shape[:2]
k = tr.hp.scale()
x0 = min(W - 10, (tr.hp.tx0 or 0) + int(round(tr.hp.NAME_X * k)))
x1 = min(W, (tr.hp.tx0 or 0) + int(round(tr.hp.NAME_X1 * k)))
q = [z for z in sl if z["slot"] == 2][0]
y0, y1 = q["y"] + int(round(tr.hp.NAME_Y[0] * k)), q["y"] + int(round(tr.hp.NAME_Y[1] * k))
degisik = []
for fr in kareler:
    g = fr.copy()
    g[y0:y1, x0:x1] = fr[H - 60:H - 60 + (y1 - y0), x0:x1]
    ortak.oyun_yazisi_kesin(g, "PressNova", x0 + 4, y0 + 2, 13, BEYAZ)
    degisik.append(g)
n4 = oynat(tr, degisik[:60])                                # 21 saniye
s("üçüncü üye değişti: imza değişir, adlar en geç 15 saniyede yeniden okunmaya başlanır", n4 >= 2, n4)
n5 = oynat(tr, degisik[60:])
s("... ve panel yeni üyeyi gösterir", adlar(tr) == ["SilentArcher", "NaughtyThief", "PressNova"], adlar(tr))
n6 = oynat(tr, degisik[:120])
s("yeni adlar oturunca yine okunmaz", n6 <= 1, n6)
sd = tr.status_dict(True)["tesseract"]["adlar"]["parti"]
s("durum.json: parti adı sayaçları", sd["okuma"] == tr._pn["reads"] and sd["ayni"] == tr._pn["same"] and sd["ayni"] >= 2, sd)
tracker.time = time
s.bitir()
