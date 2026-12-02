# -*- coding: utf-8 -*-
"""Mesaj kutusu KÖŞEDE DEĞİLKEN de doğru bulunmalı ve takipte izlenmeli (4.22).

Gerçek olay (2.12.2026): oyundaki mesaj kutusu sağ kenardan 20 piksel içeride, köşedeki yerinden 24 piksel yukarıdaydı
(kutunun yeri karaktere göre saklanır; aynı gece başka bir karakterde 26 piksel içerideydi). Bölgenin sağ kenarı
'ekranın kenarı' sayıldığı için kaydırma çubuğunun düğmeleri okuyucunun karesine girdi: rakam okuyucu 3.207 coin
satırının yalnızca 52'sini tanıdı, hizalama bozuldu (bkz. test_olcek100_gercek.py, 4. bölüm). 'Otomatik bul' da
düzeltmiyordu. Artık kutunun sağ alt köşesi kaydırma çubuğundan, yalnızca piksel ölçerek bulunur:
1) autodetect.find_log_bar: çizilmiş çubukta ölçekler, parlak zemin, örtülü düğme, benzer çizgiler
2) find_docked / fit_log_corner / Follower: bölge kutunun gerçek köşesine taşınır; köşedeki kutunun bölgesi DEĞİŞMEZ
3) gerçek kareler (testler/veri, yerel; yoksa atlanır): köşedeki kutu eskisi gibi bulunur; aynı karenin kutusu başka
   yere taşınınca yeni yeri bulunur
Dosyalara ve çalışan uygulamaya dokunmaz; OCR kullanmaz (sekme yazıları okunamamış sayılır)."""
import os, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, zemin, oyun_yazisi, yazi_tipi, MAVI, BEYAZ
import numpy as np, cv2
import core, autodetect as ad

s = Sayac()
ad._words = lambda img, scale=3: []                  # sekme yazıları okunamadı: kutunun yeri yalnızca piksellerden


def R(v, k):
    return int(round(v * k))


cubuk, sahne = ortak.kaydirma_cubugu, ortak.kutu_zemini        # çizilmiş kaydırma çubuğu · kutunun arkası


W, H = 1000, 700
print("1) kaydırma çubuğundan kutunun sağ alt köşesi (find_log_bar)")
for k in (1.0, 1.1, 1.25, 1.5, 1.8):
    home = (W - 2, R(H - 73 * k, 1))
    got = ad.find_log_bar(cubuk(sahne(), home[0], home[1], k), k)
    s("ölçek %.2f: köşedeki kutunun köşesi bulunur (%s)" % (k, home), got is not None and abs(got[0] - home[0]) <= 1 and abs(got[1] - home[1]) <= 1, got)
for dx, dy in ((20, 24), (26, 24), (140, 90), (3, 0)):
    want = (W - 2 - dx, H - 73 - dy)
    got = ad.find_log_bar(cubuk(sahne(), want[0], want[1]), 1.0)
    s("sağdan %d, alttan %d piksel içerideki kutu: köşesi tam yerinde bulunur" % (dx, dy), got == want, (got, want))
for tur, kat, ad_ in (("orman", 0.55, "çimenlik (zemin ~50)"), ("orman", 1.0, "aydınlık orman (zemin ~90)"), ("kar", 0.5, "kar (zemin ~120)")):
    want = (W - 22, H - 97)
    got = ad.find_log_bar(cubuk(sahne(tur=tur, kat=kat), want[0], want[1]), 1.0)
    s("yarı saydam kutunun arkası parlakken de bulunur: %s" % ad_, got == want, got)
s("mavi düğme görünmüyorsa (kutunun altı örtülü) köşe UYDURULMAZ", ad.find_log_bar(cubuk(sahne(), W - 22, H - 97, dugme=False), 1.0) is None)
s("çubuk yoksa None", ad.find_log_bar(sahne(), 1.0) is None and ad.find_log_bar(sahne(tur="orman"), 1.0) is None)
kisa = cubuk(sahne(), W - 22, H - 97, boy=28)
s("iz çok kısaysa (28 satır: pencere çerçevesindeki benzer çizgiler) sayılmaz", ad.find_log_bar(kisa, 1.0) is None)
iki = cubuk(cubuk(sahne(), W - 22, H - 97), W - 300, H - 400, boy=120, dugme=False)
s("mavi düğmesi olmayan benzer bir iz (başka pencere) seçilmez: asıl kutu bulunur", ad.find_log_bar(iki, 1.0) == (W - 22, H - 97))
img = cubuk(sahne(), W - 62, H - 157)
s("takipte yakın arama: kayıtlı köşenin çevresindeki çubuk bulunur", ad.find_log_bar(img, 1.0, near=(W - 2, H - 73)) == (W - 62, H - 157))
uzak = cubuk(sahne(1600, 900), 700, 500)
s("takipte yakın arama: çok uzağa taşınan kutu aranmaz (Kurulum > Otomatik bul bulur)",
  ad.find_log_bar(uzak, 1.0, near=(1598, 827)) is None and ad.find_log_bar(uzak, 1.0, near=(760, 520)) == (700, 500))
yanlis = ad.find_log_bar(cubuk(sahne(), W - 22, H - 97, k=1.5), 1.0)
s("ölçeği yanlış verilirse (çizgi aralığı tutmaz) köşe uydurulmaz", yanlis is None, yanlis)

print("2) bölge kutunun gerçek köşesine oturur (find_docked, fit_log_corner, Follower)")
SATIR, kutulu = ortak.MESAJ_SATIRLARI, ortak.mesaj_kutusu
home = (W - 2, H - 73)
r = ad.find_docked(kutulu(*home, yazi=False), 1.0)["log"]
s("köşedeki kutu: bölge 4.21'deki ile aynı (sağ kenar W-2, alt kenar H-73)", r[0] == [W - 491, H - 73 - 272, W - 2, H - 73] and r[1] == ad.FOUND, r)
r = ad.find_docked(kutulu(W - 3, H - 72, yazi=False), 1.0)["log"]
s("köşeye 2 pikselden yakın bulunan kutu köşeye oturtulur (yuvarlama bölgeyi oynatmasın)", r[0][2:] == [W - 2, H - 73], r)
r = ad.find_docked(kutulu(W - 22, H - 97, yazi=False), 1.0)["log"]
s("20 piksel içerideki, 24 piksel yukarıdaki kutu: bölge kutuyla birlikte taşınır (boyutu aynı)",
  r[0] == [W - 22 - 489, H - 97 - 272, W - 22, H - 97] and r[1] == ad.FOUND, r)
r0 = ad.find_docked(sahne(), 1.0)["log"]
s("çubuk görünmüyorsa eski davranış: köşeye göre varsayılan konum", r0[0] == [W - 491, H - 73 - 272, W - 2, H - 73] and r0[1] == ad.DEFAULT, r0)
if yazi_tipi(13) is None:
    s.atla("ekran yazı tipi bulunamadı: yazılı kutu bölümleri (sol kenar) çizilemedi")
else:
    img = kutulu(W - 22, H - 97, sol=W - 22 - 430)
    r = ad.find_docked(img, 1.0)["log"]
    s("taşınmış ve daraltılmış kutu: sağ / alt kenar çubuktan, sol kenar satırların başından", r[0][1:] == [H - 97 - 272, W - 22, H - 97]
      and abs(r[0][0] - (W - 22 - 430)) <= 2, r)
    eski = [W - 22 - 430, H - 97 - 272, W - 2, H - 97]            # 4.21'in bölgesi: sağ kenar ekran kenarında kalmış
    c = ad.fit_log_corner(img, eski, ad.find_log_bar(img, 1.0, near=(eski[2], eski[3])))
    s("fit_log_corner: sağ kenarı ekran kenarında kalmış bölge kutuya taşınır, sol kenar yazının başında kalır",
      c is not None and c[1:] == [H - 97 - 272, W - 22, H - 97] and abs(c[0] - eski[0]) <= 2, c)
    s("fit_log_corner: 3 pikselden az farkta dokunulmaz", ad.fit_log_corner(img, [eski[0], eski[1] + 2, W - 24, H - 95], (W - 22, H - 97)) is None)
    cfg = {"regions": {"log": list(eski)}, "ui_scale": 1.0, "regions_size": [W, H], "auto_follow": True, "inv_enabled": False}
    f = ad.Follower()
    c1 = f.step(img, cfg, None, None, now=1000.0)
    c2 = f.step(img, cfg, None, None, now=1000.0 + ad.Follower.LOG_EVERY + 1)
    s("takipte: ilk denetimde not edilir, ikincide (aynı sonuç) bölge kutuya taşınır", "log" not in c1 and c2.get("log") is not None
      and c2["log"][2:] == [W - 22, H - 97], (c1, c2))
    cfg["regions"]["log"] = c2["log"]
    c3 = [f.step(img, cfg, None, None, now=1100.0 + 20 * i) for i in range(4)]
    s("taşınan bölge bir daha değişmez", all("log" not in c for c in c3), c3)
    img2 = kutulu(W - 62, H - 137, sol=W - 62 - 430)               # kutu takip sürerken yeniden sürüklendi
    c4 = [f.step(img2, cfg, None, None, now=1300.0 + 13 * i) for i in range(2)]
    s("kutu takip sürerken sürüklenirse bölge arkasından gider", c4[1].get("log", [0, 0, 0, 0])[2:] == [W - 62, H - 137], c4)
    f2, cfg2 = ad.Follower(), dict(cfg, regions={"log": list(eski)}, auto_follow=False)
    c5 = [f2.step(img, cfg2, None, None, now=2000.0 + 13 * i) for i in range(3)]
    s("'Taşınan pencereyi izle' kapalıyken bölgeye dokunulmaz", all("log" not in c for c in c5), c5)
    # çubuk görünürken alt kenar ondan bellidir: en alttaki satır kenara değse de bölge sekme çubuğuna doğru UZATILMAZ
    img3 = kutulu(W - 22, H - 97, sol=W - 22 - 430)
    oyun_yazisi(img3, "Picked up 900 Coins.", W - 22 - 430 + 8, H - 97 - 9, 13, MAVI)          # alt kenarın kestiği satır
    f3, cfg3 = ad.Follower(), dict(cfg, regions={"log": [W - 22 - 430, H - 97 - 272, W - 22, H - 97]})
    c6 = [f3.step(img3, cfg3, None, None, now=3000.0 + 13 * i) for i in range(3)]
    s("çubuk görünürken alt kenar aşağı çekilmez (köşe denetimiyle sırayla yer değiştirmesin)", all("log" not in c for c in c6), c6)
    bos = sahne()
    for i, t in enumerate(SATIR):
        oyun_yazisi(bos, t, 400 + 8, 300 + i * 16, 13, BEYAZ)
    kesik = [400, 290, 900, 300 + 13 * 16 + 10]                  # alt kenar son satırın yazısını ortasından kesiyor
    f4, cfg4 = ad.Follower(), dict(cfg, regions={"log": list(kesik)})
    c7 = [f4.step(bos, cfg4, None, None, now=4000.0 + 13 * i) for i in range(2)]
    s("çubuk görünmüyorsa eski onarım sürer: son satırı kesen alt kenar aşağı alınır (4.19.2)", c7[1].get("log") is not None
      and c7[1]["log"][3] > kesik[3] and c7[1]["log"][:3] == kesik[:3], c7)

print("3) gerçek kareler (yerel veri)")
tam100 = sorted(glob.glob(os.path.join(ortak.VERI, "olcek100_1", "tam_*.png")))
tam110 = sorted(glob.glob(os.path.join(ortak.VERI, "olcek110_1", "tam_*.png")))
if not tam100:
    s.atla("testler/veri/olcek100_1 yok (yerel kayıt): gerçek karelerle köşe bulma denetlenemedi")
else:
    for p in tam100[:3]:
        fr = ortak.oku(p)
        n = os.path.basename(p)
        s("%s (ölçek 1,0, kutu köşede): köşe (1918, 1007)" % n, ad.find_log_bar(fr, 1.0) == (1918, 1007), ad.find_log_bar(fr, 1.0))
        s("%s: bölge 4.21'deki ile aynı" % n, ad.find_docked(fr, 1.0)["log"] == ([1509, 735, 1918, 1007], ad.FOUND), ad.find_docked(fr, 1.0)["log"])
    # aynı karenin kutusu (kaydırma çubuğu ve sekmeleriyle) 20 piksel sola, 24 piksel yukarı taşınır; eski yeri oyun
    # zeminiyle kapatılır (2.12.2026'daki düzen)
    fr = ortak.oku(tam100[0])
    kutu = fr[600:1034, 1380:1920].copy()
    tas = fr.copy()
    tas[600:1034, 1380:1920] = cv2.resize(fr[150:400, 700:1100], (540, 434), interpolation=cv2.INTER_LINEAR)
    tas[576:1010, 1360:1900] = kutu
    s("taşınmış gerçek kutu: köşe (1898, 983)", ad.find_log_bar(tas, 1.0) == (1898, 983), ad.find_log_bar(tas, 1.0))
    r = ad.find_docked(tas, 1.0)["log"]
    s("taşınmış gerçek kutu: bölge kutuyla birlikte taşınır (sol kenar satırların başında)", r == ([1489, 711, 1898, 983], ad.FOUND), r)
    cfg = {"regions": {"log": [1489, 711, 1918, 983]}, "ui_scale": 1.0, "regions_size": [1920, 1080], "auto_follow": True, "inv_enabled": False}
    f = ad.Follower()
    c = [f.step(tas, cfg, None, None, now=5000.0 + 13 * i) for i in range(2)]
    s("takipte: sağ kenarı ekran kenarında kalmış bölge (4.21) kutuya oturur", c[1].get("log") == [1489, 711, 1898, 983], c)
    cfg["regions"]["log"] = [1509, 735, 1918, 1007]
    f = ad.Follower()
    c = [f.step(fr, cfg, None, None, now=6000.0 + 13 * i) for i in range(3)]
    s("takipte: köşedeki kutunun bölgesine dokunulmaz", all("log" not in x for x in c), c)
if not tam110:
    s.atla("testler/veri/olcek110_1 yok (yerel kayıt): ölçek 1,1 denetlenemedi")
else:
    for p in tam110[:2]:
        fr = ortak.oku(p)
        k = ad.ui_scale(fr) or 1.098
        b = ad.find_log_bar(fr, k)
        s("%s (ölçek %.3f): köşe (1918, 1000)'ün 1 piksel yakınında" % (os.path.basename(p), k), b is not None and b[0] == 1918 and abs(b[1] - 1000) <= 1, b)
        s("... bölge 4.21'deki ile aynı", ad.find_docked(fr, k)["log"] == ([1462, 701, 1918, 1000], ad.FOUND), ad.find_docked(fr, k)["log"])
s.bitir()
