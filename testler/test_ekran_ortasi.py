# -*- coding: utf-8 -*-
"""5.0 — ekran ortası (bağlantı koptu / öldün) yalnızca oyunun onay penceresi GÖRÜNÜRKEN okunur.

4.22'ye kadar ekran ortası, pencere olsa da olmasa da, iki saniyede bir Tesseract'la okunuyordu (dakikada 30-40 süreç
başlatma; yavaş bilgisayarda her biri ~0,5 sn ve o sırada mesaj kutusuna bakılamıyor). Yazılar oyunun onay penceresinde
çıkar; pencerenin çerçevesi opaktır ve dört kenarında aynı kalıbı taşır (bkz. detectors.dialog_frame).

1) çerçeve kapısı (çizilmiş pencere): her arayüz ölçeğinde, her zeminde bulunur; pencere yokken bulunmaz
2) gerçek ekran görüntüleri (varsa): Tesseract'ın pencereyi okuduğu HER görüntüde kapı açık
3) takipçi: pencere yokken okumaz (seyrek güvence okuması dışında), pencere çıkınca okur ve uyarır, kapanınca bitirir
4) güvence: çerçeve tanınmasa da yazı okunursa uyarı yine gelir ve kapıya o çalışmada güvenilmez
5) Tesseract payı pencere açıkken de geçerlidir; ölçüm hatasında eskisi gibi okunur"""
import os, sys, glob, json
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci
import numpy as np, cv2
import core, tracker, detectors

s = Sayac()
W, H = 614, 328                                             # ekran ortası bölgesi (1920 x 1080: [653, 378, 1267, 706])
T = tracker.Tracker


def sahne(tur, tohum=3, kat=1.0, w=W, h=H):
    return (ortak.zemin(w, h, tur, tohum).astype(np.float32) * kat).astype(np.uint8)


def pencereli(tur="orman", k=1.0, merkez=None, yazi="Disconnected from server (3) (0)", w=W, h=H, kat=1.0):
    return ortak.pencere_ciz(sahne(tur, 3, kat, w, h), k, yazi, merkez)


print("1) çerçeve kapısı (çizilmiş pencere)")
ok, hs, vs = detectors.dialog_frame(pencereli("orman"), 1.0)
s("pencere bulunur: iki yatay + iki dikey kenar", ok and len(hs) == 2 and len(vs) == 2, (ok, hs, vs))
s("kenarlar yerinde: sırtlar arası ~272 x ~332 piksel (gerçek pencere: 270 x 332)",
  ok and abs((hs[1][0] - hs[0][0]) - 272) <= 3 and abs((vs[1][0] - vs[0][0]) - 332) <= 3, (hs, vs))
s("kenar boydan boya sırt taşır (yatay >= 280, dikey >= 200 piksel)", ok and min(c for _p, c in hs) >= 280 and min(c for _p, c in vs) >= 200, (hs, vs))
for tur, kat in (("gece", 1.0), ("kar", 1.0), ("gok", 1.0), ("orman", 0.45), ("kar", 0.5)):
    s("zemin '%s' (karartma %.2f): pencere bulunur" % (tur, kat), detectors.dialog_frame(pencereli(tur, kat=kat), 1.0)[0])
for tur, kat in (("gece", 1.0), ("orman", 1.0), ("kar", 1.0), ("gok", 1.0), ("orman", 0.45), ("gece", 0.4)):
    r = detectors.dialog_frame(sahne(tur, 3, kat), 1.0)
    s("pencere yokken ('%s', karartma %.2f) hiçbir kenar bulunmaz" % (tur, kat), not r[0] and not r[1] and not r[2], r)
duz = np.zeros((H, W, 3), np.uint8)
s("simsiyah / bembeyaz / gri kesitte pencere yok", not detectors.dialog_frame(duz, 1.0)[0] and not detectors.dialog_frame(duz + 255, 1.0)[0]
  and not detectors.dialog_frame(duz + 70, 1.0)[0])
ufuk = sahne("orman")
ufuk[150:153] = 70
ufuk[146:150] = 10
ufuk[153:157] = 10
r = detectors.dialog_frame(ufuk, 1.0)
s("tek bir uzun yatay çizgi (ufuk, duvar kenarı) pencere sayılmaz", not r[0] and len(r[1]) == 1, r)
iki = ufuk.copy()
iki[300:303] = 70
iki[296:300] = 10
iki[303:307] = 10
r = detectors.dialog_frame(iki, 1.0)
s("iki paralel çizgi de yetmez: onlara dik bir kenar gerekir", not r[0] and len(r[1]) == 2 and not r[2], r)
for k in (1.0, 1.1, 1.25):
    w2, h2 = int(W * max(1.0, k)), int(H * max(1.0, k))
    for bilinen in (k, 1.0):                               # ayardaki ölçek doğru / yanlış (1.0 sanılıyor)
        r = detectors.dialog_frame(pencereli("orman", k, w=w2, h=h2), bilinen)
        s("arayüz ölçeği %.2f (ayardaki ölçek %.2f): pencere bulunur" % (k, bilinen), r[0] and len(r[1]) == 2 and len(r[2]) == 2, r)
r = detectors.dialog_frame(pencereli("orman", 1.3), 1.3)   # 1920 x 1080'de ölçek 1.3: üst ve alt kenar bölgenin dışında
s("pencere bölgeye sığmıyorsa (üst ve alt kenar dışarıda) iki dikey kenar yetmez: kapı kapalı kalır (güvence okuması devrede)",
  not r[0] and len(r[2]) == 2, r)
r = detectors.dialog_frame(pencereli("orman", 1.0, merkez=(W // 2, H // 2 - 40)), 1.0)
s("üst kenarı bölgenin dışında kalan pencere üç kenarıyla bulunur", r[0] and len(r[1]) == 1 and len(r[2]) == 2, r)
r = detectors.dialog_frame(pencereli("orman", 1.0, merkez=(W // 2 - 160, H // 2)), 1.0)
s("sol kenarı bölgenin dışında kalan pencere üç kenarıyla bulunur", r[0] and len(r[1]) == 2 and len(r[2]) == 1, r)
s("bozuk girdi hata vermez", detectors.dialog_frame(None)[0] is False and detectors.dialog_frame(np.zeros((10, 10, 3), np.uint8))[0] is False
  and detectors.dialog_frame(pencereli(), None)[0] and detectors.dialog_frame(pencereli(), "x")[0] and detectors.dialog_frame(pencereli(), 99)[0])

print("2) gerçek ekran görüntüleri")
D = os.path.join(ortak.VERI, "pencere_1")
gercek = {}
if not os.path.isfile(os.path.join(D, "meta.json")):
    s.atla("testler/veri/pencere_1 yok (gerçek ekran görüntüsü kesitleri git'e girmez)")
else:
    meta = json.load(open(os.path.join(D, "meta.json"), encoding="utf-8"))
    acik = kapali = kacan = yanlis = 0
    for o in meta["ornekler"]:
        fr = ortak.oku(os.path.join(D, o["dosya"]))
        r = detectors.dialog_frame(fr, 1.0)
        gercek[o["dosya"]] = (fr, o)
        if o["dc"] or o["olum"]:
            acik += 1
            kacan += not r[0]
        elif not o["kapi"]:
            kapali += 1
            yanlis += bool(r[0])
    s("Tesseract'ın 'bağlantı koptu / öldün' okuduğu %d görüntünün hepsinde kapı açık" % acik, acik >= 15 and kacan == 0, (acik, kacan))
    s("penceresiz %d görüntünün hiçbirinde kapı açılmıyor" % kapali, kapali >= 20 and yanlis == 0, (kapali, yanlis))
    olcek = sorted(set(round((gercek[d][1]["dikey"][-1][0] - gercek[d][1]["dikey"][0][0]) / 332.0, 1) for d in gercek
                       if gercek[d][1]["dc"] or gercek[d][1]["olum"]))
    s("görüntüler iki arayüz ölçeğini de içeriyor (1.0 ve 1.1)", olcek == [1.0, 1.1], olcek)

print("3) takipçi: pencere yokken okumaz, çıkınca okur ve uyarır")
saat = ortak._Saat(4000000.0)
tracker.time = saat
okuma = {"n": 0, "metin": ""}
asil_text = core.ocr_text


def sahte_text(img, psm=6, whitelist=None):
    okuma["n"] += 1
    core.OCR_STATS["launch"] += 1
    return okuma["metin"](img) if callable(okuma["metin"]) else okuma["metin"]


core.ocr_text = sahte_text


def olay(tr, parca, seviye=None):
    return [o for o in tr.olaylar if parca in o[1] and (seviye is None or o[2] == seviye)]


def bak(tr, kare, n=1, adim=1.5):
    """Ekran ortasına n kez bakar (işçinin sıklığı: ~1,5 sn'de bir). Dönüş: bu bakışlarda Tesseract kaç kez çağrıldı."""
    n0 = okuma["n"]
    for _ in range(n):
        saat.t += adim
        tr.process_alert(kare)
    return okuma["n"] - n0


BOS, DC = sahne("orman"), pencereli("orman")
OLUM = pencereli("gece", yazi="Press OK to teleport back to the re-spawn\npoint.")
tr = takipci()
okuma["metin"] = ""
s("ilk bakışta okunur (henüz hiç okunmadı)", bak(tr, BOS) == 1)
n = bak(tr, BOS, 40)                                       # 60 saniye, pencere yok
s("pencere yokken 60 saniyede yalnızca güvence okumaları yapılır (%d sn'de bir: 2; 4.22'de 40)" % T.ALERT_IDLE, n == 2, n)
s("okunmayan bakışlar sayılır", tr._alert["skip"] == 38 and tr._alert["ocr"] == 3 and tr._alert["box"] == 0, tr._alert)
okuma["metin"] = "Disconnected from server (3) (0)\n\nConfirm"
n = bak(tr, DC)
s("pencere çıkınca hemen okunur; tek okuma uyarı vermez (iki okuma gerekir)", n == 1 and not tr.state["dc"] and tr._pos["dc"] == 1, (n, tr._pos))
n = bak(tr, DC)
s("ikinci okumada BAĞLANTI KOPTU uyarısı", n == 1 and tr.state["dc"] and len(olay(tr, "BAĞLANTI KOPTU", "alarm")) == 1, (n, tr.olaylar[-2:]))
n = bak(tr, DC, 10)
s("pencere durdukça her bakışta okunur; uyarı yinelenmez", n == 10 and len(olay(tr, "BAĞLANTI KOPTU", "alarm")) == 1, n)
okuma["metin"] = ""
n = bak(tr, BOS, 2)
s("pencere kapandı: durum sürerken her bakışta okunur ('bitti' kararını okuma verir)", n == 2 and tr.state["dc"], (n, tr.state["dc"]))
n = bak(tr, BOS)
s("üç okumada yazı yok: durum biter", n == 1 and not tr.state["dc"] and len(olay(tr, "durumu sona erdi")) == 1, (n, tr.olaylar[-1:]))
n = bak(tr, BOS, 10)
s("durum bitince yine yalnızca güvence okuması", n <= 1, n)

tr = takipci()
okuma["metin"] = "Press OK to teleport back to the re-spawn\npoint.\n\nConfirm"
n = bak(tr, OLUM, 2)
s("ölüm penceresi: iki okumada KARAKTER ÖLDÜ uyarısı", n == 2 and tr.state["dead"] and len(olay(tr, "KARAKTER ÖLDÜ", "alarm")) == 1, (n, tr.olaylar))
tr = takipci()
okuma["metin"] = "Disconnected from server (3) (0)"
bak(tr, DC)
okuma["metin"] = ""
n = bak(tr, BOS, 3)
s("tek okumada görülüp kaybolan yazı: sayaç sıfırlanana kadar okunur, uyarı verilmez", n >= 1 and not tr.state["dc"] and tr._pos["dc"] == 0, (n, tr._pos))
tr = takipci()
okuma["metin"] = "Would you like to join the party?"         # aynı çerçeveyi taşıyan başka bir pencere
n = bak(tr, pencereli("orman", yazi="Would you like to join the party?"), 6)
s("başka bir onay penceresi açıkken eskisi gibi okunur; uyarı yok", n == 6 and not tr.state["dc"] and not tr.state["dead"], n)

print("4) güvence: çerçeve tanınmasa da yazı okunursa")
tr = takipci()
okuma["metin"] = ""
bak(tr, BOS)
okuma["metin"] = "Disconnected from server (3) (0)"          # pencere var ama çerçevesi tanınmıyor (kesit: penceresiz sahne)
n = bak(tr, BOS, 13)                                         # 19,5 saniye: güvence okumasının zamanı gelmedi
s("güvence okumasının zamanı gelene kadar okunmaz", n == 0 and not tr.state["dc"], n)
n = bak(tr, BOS, 2)                                          # 21. ve 22,5. saniye
s("güvence okuması yazıyı bulur; hemen ardından yeniden okunur ve uyarı gelir (en çok %d + 3 sn gecikmeyle)" % T.ALERT_IDLE,
  tr.state["dc"] and len(olay(tr, "BAĞLANTI KOPTU", "alarm")) == 1 and n == 2, (n, tr._alert))
s("kapıya bu çalışmada artık güvenilmez", tr._alert["off"] and tr._alert["miss"] >= 1, tr._alert)
okuma["metin"] = ""
bak(tr, BOS, 4)
n = bak(tr, BOS, 10)
s("... durum bittikten sonra da her bakışta okunur (4.22 davranışı)", not tr.state["dc"] and n == 10, n)
sd = tr.status_dict(True)["tesseract"]["ekran_ortasi"]
s("durum.json: ekran ortası sayaçları", sd["okuma"] == tr._alert["ocr"] and sd["atlanan"] == tr._alert["skip"] and sd["kacan"] >= 1
  and sd["kapi"] == "kapalı", sd)
s("durum.json: kapı çalışırken 'açık'", takipci().status_dict(True)["tesseract"]["ekran_ortasi"]["kapi"] == "açık")

print("5) Tesseract payı ve ölçüm hatası")
tr = takipci()
okuma["metin"] = ""
saat.t += 100
tr.ocr_tick()
r1 = tr.process_alert(DC)
r2 = tr.process_alert(DC)
s("pencere açıkken de pay geçerli: turun ikinci okuması yapılmaz ve False döner", r1 is None and r2 is False, (r1, r2))
tr.ocr_tick()
r3 = tr.process_alert(BOS)
s("pencere yokken okunmayan bakış 'ertelendi' sayılmaz (None döner: işçi yeniden çağırmaz)", r3 is None and tr._ocr["skip"].get("alert", 0) == 1, (r3, dict(tr._ocr["skip"])))
asil_kapi = detectors.dialog_frame
detectors.dialog_frame = lambda fr, k=1.0: 1 / 0
tr = takipci()
n = bak(tr, BOS, 5)
s("çerçeve ölçülemezse (hata) eskisi gibi her bakışta okunur", n == 5, n)
detectors.dialog_frame = asil_kapi
core.ocr_text = asil_text
tracker.time = __import__("time")

if gercek and ortak.tesseract_var():
    print("6) gerçek görüntü + gerçek Tesseract")
    dcs = [d for d in sorted(gercek) if gercek[d][1]["dc"]]
    ols = [d for d in sorted(gercek) if gercek[d][1]["olum"]]
    yok = [d for d in sorted(gercek) if not gercek[d][1]["kapi"] and not gercek[d][1]["yatay"] and not gercek[d][1]["dikey"]]
    tr = takipci()
    l0 = core.OCR_STATS["launch"]
    for d in yok[:12]:
        tr.process_alert(gercek[d][0])
    s("penceresiz 12 gerçek görüntü: Tesseract yalnızca bir kez (ilk bakış) çağrılır, uyarı yok",
      core.OCR_STATS["launch"] - l0 == 1 and not tr.state["dc"] and not tr.state["dead"], core.OCR_STATS["launch"] - l0)
    tr.process_alert(gercek[dcs[0]][0])
    tr.process_alert(gercek[dcs[-1]][0])
    s("gerçek 'Disconnected from server' penceresi (ölçek 1.0 ve 1.1): iki bakışta BAĞLANTI KOPTU", tr.state["dc"] and len(olay(tr, "BAĞLANTI KOPTU", "alarm")) == 1, tr.olaylar)
    tr = takipci()
    tr.process_alert(gercek[ols[0]][0])
    tr.process_alert(gercek[ols[-1]][0])
    s("gerçek 'teleport back to the re-spawn point' penceresi: iki bakışta KARAKTER ÖLDÜ", tr.state["dead"] and len(olay(tr, "KARAKTER ÖLDÜ", "alarm")) == 1, tr.olaylar)
    s("gerçek pencerelerde çerçeve tanındı (kaçan yok)", tr._alert["miss"] == 0 and not tr._alert["off"], tr._alert)
s.bitir()
