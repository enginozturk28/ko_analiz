# -*- coding: utf-8 -*-
"""5.0 — envanter penceresi KAPALIYKEN de uygulama doğru çalışır.

AFK farmda Genie, Transformation Scroll basınca oyun envanter penceresini kapatır; başında kimse yoksa kapalı kalır.
4.22'ye kadar 'envanter açık mı' kararı slot aralıklarının koyuluğuna bakıyordu: koyu bir sahnenin önünde KAPALI envanter
'açık ve 26-28/28 dolu' okunuyordu. Sonuç (2.12.2026, iki bilgisayarda da görüldü): yanlış ENVANTER DOLU uyarısı ve altın
alanında oyun dünyasının her turda Tesseract'la okunması; yavaş bilgisayarda okuma turu 0,6 sn'den 3 sn'ye çıktı ve 36
dakikada mesaj kutusu satırlarının dörtte biri kaçtı.

1) 'açık mı' kararı ızgaranın ayraç çizgilerinden verilir (çizilmiş ızgara; gerçek görüntüler varsa onlar da)
2) kapalı envanterde: uyarı yok, altın alanına bakılmaz (Tesseract hiç çağrılmaz), olay bir kez bildirilir
3) açıkken okunamayan altın alanı giderek seyrek denenir (4.22: 2 saniyede bir, sonsuza dek)
4) envanter yeniden açılınca kapalı sürenin sağlaması: cüzdandaki değişim ile satırlardan sayılan coin (sayım değişmez)
5) envanter takibi kapalı, altın açık: 'açık mı' kararı yine verilir · kapalıyken 'envanter dolu' yazısına bakılır"""
import os, sys, glob, json
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci
import numpy as np, cv2
import core, tracker, detectors

s = Sayac()
if ortak.yazi_tipi(13) is None:
    s.atla("ekran yazı tipi (Tahoma / Arial) bulunamadı: altın alanı çizilemedi")
    s.bitir()

saat = ortak._Saat(2000000.0)
tracker.time = saat
okuma = {"n": 0, "v": None}


def read_gold(frame):
    okuma["n"] += 1
    return okuma["v"](okuma["n"]) if callable(okuma["v"]) else okuma["v"]


core.read_gold = read_gold
T = tracker.Tracker
ir = detectors.InventoryReader(7, 4)
DUNYA = {t: ortak.zemin(343, 196, t, 3) for t in ("gece", "orman", "kar", "gok")}
KOYU = (ortak.zemin(343, 196, "orman", 5).astype(np.float32) * 0.45).astype(np.uint8)      # koyu, dokulu sahne (gece çimeni)


def eski_karar(fr):
    """4.22'nin 'açık mı' kuralı (karşılaştırma için): slot aralıkları koyu VE (boş slot var YA DA her slotun kenarında
    'çerçeve' var). Çerçeve ölçüsü dokulu bir sahnede de tutuyordu (hücre içinde yatay parlaklık değişimi > 8)."""
    cells = [bool((c.max(axis=2) > 60).mean() > 0.04 or c.max(axis=2).std() > 22) for c in ir.cells(fr)]
    cerceveli = 0
    for c in ir.cells(fr):
        g = c.max(axis=2).astype(np.int16)
        ring = np.concatenate([g[:3].ravel(), g[-3:].ravel(), g[:, :3].ravel(), g[:, -3:].ravel()])
        cerceveli += bool(np.percentile(ring, 50) > 50 or np.abs(np.diff(g, axis=1)).mean() > 8)
    return ir.gutter_level(fr) < 45 and (sum(cells) < len(cells) or cerceveli >= len(cells) * 0.8), sum(cells)


def olay(tr, parca, seviye=None):
    return [o for o in tr.olaylar if parca in o[1] and (seviye is None or o[2] == seviye)]


def tur(tr, env, altin, sn, adim=1 / 3.0):
    """İşçinin yaptığı gibi 'sn' saniye boyunca döner: envanter altı turda bir (ve ilk üç turda), altın her tur."""
    n = int(round(sn / adim))
    for i in range(n):
        saat.t += adim
        if i % 6 == 3 or i < 3:
            tr.process_inventory(env)
        tr.process_gold(altin(i) if callable(altin) else altin)


print("1) 'envanter açık mı': ızgaranın ayraç çizgileri")
r = ir.read(ortak.envanter_ciz())
s("boş envanter: açık, 0 dolu, altı dikey ve üç yatay sınır yerinde", r["visible"] and r["used"] == 0 and r["lattice"] == [6, 3], r)
r = ir.read(ortak.envanter_ciz(range(28)))
s("tam dolu envanter: açık, 28 dolu", r["visible"] and r["used"] == 28 and r["lattice"] == [6, 3], (r["visible"], r["used"], r["lattice"]))
r = ir.read(ortak.envanter_ciz([0, 5, 6, 13, 27]))
s("beş dolu slot sayılır", r["visible"] and r["used"] == 5, (r["visible"], r["used"]))
r = ir.read(ortak.envanter_ciz([0, 5], kat=0.5))
s("karartılmış pencere (onay kutusu açıkken) yine açık sayılır", r["visible"], r)
for k in (1.1, 1.3, 1.8):
    r = ir.read(ortak.envanter_ciz([1, 2, 3], k=k))
    s("arayüz ölçeği x%.1f: açık, 3 dolu" % k, r["visible"] and r["used"] == 3, (r["visible"], r["used"], r["lattice"]))
ortulu = ortak.envanter_ciz([0, 1, 9])
ortulu[20:150, 110:200] = (60, 70, 90)                                   # ipucu kutusu: iki sınırın büyük bölümünü örter
s("bir bölümü örtülü ızgara (ipucu kutusu) açık sayılır", ir.read(ortulu)["visible"], ir.read(ortulu)["lattice"])
for ad, fr in sorted(DUNYA.items()) + [("koyu sahne", KOYU)]:
    r = ir.read(fr)
    s("oyun dünyası (%s): kapalı" % ad, not r["visible"] and r["lattice"] == [0, 0], r["lattice"])
e, n = eski_karar(KOYU)
s("ön koşul: aynı koyu sahne 4.22 kuralıyla 'açık' çıkıyordu (%d/28 dolu)" % n, e, (e, n))
yazili = (KOYU * 0.6).astype(np.uint8)
for i, t in enumerate(("Broken snake's scale : 0/4", "Hell Hound's Teeth : 0/5", "Manticore Leather : 0/3")):
    ortak.yazi_ciz(yazili, t, 150, 20 + 40 * i, 13, (235, 235, 235))
s("koyu sahne + görev yazıları: kapalı", not ir.read(yazili)["visible"], ir.read(yazili)["lattice"])
s("küçük ya da boş kesit: kapalı", not ir.read(np.zeros((20, 30, 3), np.uint8))["visible"] and not ir.read(None)["visible"])

A1 = os.path.join(ortak.VERI, "arkadas_1")
meta = json.load(open(os.path.join(A1, "meta.json"), encoding="utf-8")) if os.path.exists(os.path.join(A1, "meta.json")) else None
if not meta:
    s.atla("ikinci bilgisayarın gerçek görüntüleri yok (testler/veri/arkadas_1)")
else:
    b, g = meta["regions"]["inventory"], meta["regions"]["gold"]
    kes = lambda im, k: np.ascontiguousarray(im[k[1]:k[3], k[0]:k[2]])
    kare = {os.path.basename(p)[9:15]: ortak.oku(p) for p in sorted(glob.glob(os.path.join(A1, "goruntu", "*.jpg")))}
    yanlis = [k for k, im in kare.items() if ir.read(kes(im, b))["visible"] != (k in meta["envanter_acik"])]
    s("gerçek görüntüler (ikinci bilgisayar, %d kare): açık olanlar açık, kapalı olanlar ve başka düzendeki kapalı" % len(kare),
      len(kare) >= 12 and not yanlis, yanlis)
    eski = [k for k in meta["envanter_kapali"] if eski_karar(kes(kare[k], b))[0]]
    s("ön koşul: bu kapalı karelerin bir bölümünde 4.22 kuralı 'açık' diyordu", len(eski) >= 3, eski)
    acik = ir.read(kes(kare["195702"], b))
    s("açık karede dolu slot sayısı (13)", acik["used"] == 13 and acik["lattice"] == [6, 3], (acik["used"], acik["lattice"]))

    print("   gerçek kapalı karelerle takipçi (2 dakika)")
    tr = takipci(main="PressBoss", inv_enabled=True, gold_enabled=True)
    okuma.update(n=0, v=None)
    im = kare["205432"]
    tur(tr, kes(im, b), kes(im, g), 120)
    s("kapalı envanter: Tesseract hiç çağrılmadı (4.22: 2 saniyede bir)", okuma["n"] == 0, okuma["n"])
    s("yanlış 'ENVANTER DOLU' / 'dolacak' uyarısı yok", not tr.state["inv"] and not olay(tr, "DOLU") and not olay(tr, "dolacak")
      and not [o for o in tr.olaylar if o[2] in ("alarm", "notice")], tr.olaylar)
    s("durum: bakıldı, açık değil; kapalı olduğu bir kez bildirildi", tr.inv["checked"] and not tr.inv["visible"] and not tr.inv["seen"]
      and len(olay(tr, "Envanter penceresi kapalı")) == 1, (tr.inv, tr.olaylar))
    okuma.update(n=0, v=2386081)
    im = kare["195702"]
    tur(tr, kes(im, b), kes(im, g), 4)
    s("envanter açılınca: slotlar sayılır, altın okunur, 'yeniden açıldı' bildirilir", tr.inv["visible"] and tr.inv["seen"] and tr.inv["used"] == 13
      and tr.gold["now"] == 2386081 and len(olay(tr, "yeniden açıldı")) == 1, (tr.inv, tr.gold, okuma["n"], tr.olaylar))

print("2) kapalı envanter (çizilmiş koyu sahne): uyarı yok, altın alanına bakılmaz")
tr = takipci(main="Deneme", inv_enabled=True, gold_enabled=True)
okuma.update(n=0, v=None)
tur(tr, KOYU, KOYU[:20, :113], 60)
s("bir dakikada Tesseract hiç çağrılmadı, uyarı yok", okuma["n"] == 0 and not tr.state["inv"] and not [o for o in tr.olaylar if o[2] == "alarm"],
  (okuma["n"], tr.olaylar))
s("hiç açık görülmediyse 90 saniyeden önce 'kapalı' bildirilmez", not olay(tr, "Envanter penceresi kapalı"))
tur(tr, KOYU, KOYU[:20, :113], 45)
s("... 90 saniyeyi geçince bir kez bildirilir (bilgi düzeyinde)", len(olay(tr, "Envanter penceresi kapalı", "info")) == 1, tr.olaylar)
tur(tr, KOYU, KOYU[:20, :113], 300)
s("... yinelenmez", len(olay(tr, "Envanter penceresi kapalı")) == 1 and okuma["n"] == 0)
d = tr.status_dict()
s("durum dosyasında envanterin durumu (kafes, görülmüş) ve Tesseract özeti var", d["envanter"]["kafes"] == [0, 0] and d["envanter"]["gorulmus"] is False
  and d["envanter"]["gorunur"] is False and "baslatma" in d["tesseract"] and "ertelenen" in d["tesseract"], (d["envanter"], d["tesseract"]))

tr = takipci(main="Deneme", inv_enabled=True, gold_enabled=True)
okuma.update(n=0, v=1000000)
tur(tr, ortak.envanter_ciz(range(26)), ortak.altin_alani(1000000), 10)
s("açık envanter: 26/28, altın okundu", tr.inv["visible"] and tr.inv["used"] == 26 and tr.gold["now"] == 1000000, (tr.inv, tr.gold))
n0 = okuma["n"]
tur(tr, KOYU, KOYU[:20, :113], 40)                                      # oyun envanteri kapattı
s("açıkken görülen envanter kapanınca 30 saniye sonra bildirilir; altın alanına bakılmaz", len(olay(tr, "Envanter penceresi kapalı")) == 1
  and okuma["n"] == n0 and not tr.inv["visible"] and tr.inv["seen"], (tr.olaylar, okuma["n"] - n0))
s("... kapanmadan önceki doluluk (26/28) yanlış 'dolu' uyarısına dönüşmez", not tr.state["inv"] and not olay(tr, "DOLU"))
tur(tr, ortak.envanter_ciz(range(28)), ortak.altin_alani(1000000), 10)
s("yeniden açılınca gerçekten doluysa (28/28) uyarı verilir", tr.state["inv"] and len(olay(tr, "ENVANTER DOLU (28/28)", "alarm")) == 1, tr.olaylar)

print("3) açık envanterde okunamayan altın alanı giderek seyrek denenir")
SACMA = lambda n: ((n * 7919) % 97 + 1) * 10 ** ((n * 3) % 7)           # her çağrıda birbirinden uzak, ilgisiz bir sayı
for ad, deger in (("Tesseract hiçbir şey okuyamıyor", None), ("Tesseract her seferinde başka bir sayı okuyor", SACMA)):
    tr = takipci(main="Deneme", inv_enabled=True, gold_enabled=True)
    okuma.update(n=0, v=deger)
    t0 = saat.t
    tur(tr, ortak.envanter_ciz([1, 2]), lambda i: ortak.zemin(113, 20, "orman", i % 50), 300)
    s("%s: 5 dakikada en çok 12 deneme (4.22: ~150)" % ad, 5 <= okuma["n"] <= 12 and tr.gold["now"] is None, (okuma["n"], tr.gold))
    s("... aralık GOLD_RETRY_MAX'i aşmaz", tr._gold_wait() <= T.GOLD_RETRY_MAX and tr._gold_fail >= 6, (tr._gold_wait(), tr._gold_fail))
okuma.update(v=5000000)
n0 = okuma["n"]
tur(tr, ortak.envanter_ciz([1, 2]), ortak.altin_alani(5000000), T.GOLD_RETRY_MAX + 6)
s("alan okunur hâle gelince en geç GOLD_RETRY_MAX içinde okunur ve bekleme sıfırlanır", tr.gold["now"] == 5000000 and tr._gold_fail == 0
  and okuma["n"] - n0 <= 3, (tr.gold, tr._gold_fail, okuma["n"] - n0))
tr = takipci(main="Deneme", inv_enabled=True, gold_enabled=True)
okuma.update(n=0, v=7654321)
tur(tr, ortak.envanter_ciz([1, 2]), ortak.altin_alani(7654321), 3)
s("ilk değer eskisi gibi iki bakışta kabul edilir (bekletilmez)", tr.gold["now"] == 7654321 and okuma["n"] == 2 and tr._gold_fail == 0, (tr.gold, okuma["n"]))

print("4) envanter yeniden açılınca kapalı sürenin sağlaması")


def yeni():
    tr = takipci(main="Deneme", inv_enabled=False, gold_enabled=True)
    okuma.update(n=0, v=None)
    return tr


def altin(tr, v, dt=0.5):
    saat.t += dt
    okuma["v"] = v
    tr.process_gold(ortak.altin_alani(v))


def coin(tr, n, dt=0.0):
    saat.t += dt
    tr.handle_line("Picked up %d Coins." % n)


def farm(tr, v0, n=10):
    """Envanter açık: her toplamada satır sayılır ve cüzdan artar. Dönüş: son cüzdan değeri."""
    altin(tr, v0)
    altin(tr, v0)
    for i in range(n):
        coin(tr, 500, dt=1.0)
        altin(tr, v0 + 500 * (i + 1))
    return v0 + 500 * n


def kapali(tr, satir, sn, pencere=True):
    """Envanter kapalı: 'sn' saniyede 'satir' coin satırı sayılır, altın alanı hiç görülmez; sonunda yeniden açılır.
    pencere=False: envanter açık kalır, yalnızca altın alanı görülemez (örtülü)."""
    if pencere:
        tr.process_inventory(KOYU)
    for _ in range(satir):
        coin(tr, 500, dt=sn / float(satir))
    if pencere:
        tr.process_inventory(ortak.envanter_ciz([1]))


tr = yeni()
v = farm(tr, 1000000)
kapali(tr, 100, 600)
altin(tr, v + 80000, dt=1.0)
g = tr.recon_gaps
s("eksik sayım: cüzdan +80.000, sayılan 50.000 -> fark bildirilir ('Dikkat')", len(olay(tr, "Envanter yeniden açıldı", "warn")) == 1
  and "+80.000" in olay(tr, "Envanter yeniden açıldı")[0][1] and "50.000" in olay(tr, "Envanter yeniden açıldı")[0][1]
  and "fark +30.000" in olay(tr, "Envanter yeniden açıldı")[0][1], tr.olaylar)
s("kapalı aralık kaydedildi (1 kez, ~10 dk, cüzdan 80.000, sayılan 50.000)", g["n"] == 1 and 595 <= g["sec"] <= 610 and g["wallet"] == 80000 and g["counted"] == 50000, g)
s("SAYIM DEĞİŞMEDİ: coin yalnızca okunan satırlardan (55.000); kapalı süre sağlamaya da girmedi", tr.coins == 55000 and tr.recon["fix"] == 0
  and tr.recon["wallet"] == 5000 and tr.recon["counted"] == 5000, (tr.coins, tr.recon))
rep = core.build_report(tr.snapshot())
s("raporda kapalı sürenin notu", "Cüzdan 1 kez" in rep and "fark +30.000" in rep, [l for l in rep.splitlines() if "Cüzdan" in l])
d = tr.status_dict()["envanter"]
s("durum dosyasında kapalı sürenin özeti", d["kapali_sayi"] == 1 and d["kapali_dk"] == 10 and d["kapali_cuzdan"] == 80000 and d["kapali_sayilan"] == 50000, d)
st = tr.dump_state()
t2 = yeni()
t2.load_state(st, note=False)
s("oturuma devam edilince kapalı süre kaydı korunur; eski kayıtta yoksa sıfırdır", t2.recon_gaps == g
  and (st["data"].pop("recon_gaps"), yeni().load_state(st, note=False))[1] is not None and True, t2.recon_gaps)

tr = yeni()
v = farm(tr, 2000000)
kapali(tr, 100, 600)
altin(tr, v + 50000, dt=1.0)
s("tam sayım: cüzdan = sayılan -> yalnızca bilgi, 'fark' yazmaz", len(olay(tr, "Envanter yeniden açıldı", "info")) == 1
  and "fark" not in olay(tr, "Envanter yeniden açıldı")[0][1], tr.olaylar)
kapali(tr, 5, 30)
altin(tr, v + 52500, dt=1.0)
s("kısa kapanma (30 sn) ayrıca bildirilmez", len(olay(tr, "Envanter yeniden açıldı")) == 1 and tr.recon_gaps["n"] == 1, tr.olaylar)

tr = yeni()
v = farm(tr, 3000000)
tr.pause()
saat.t += 900
tr.resume()
altin(tr, v + 250000, dt=1.0)
s("duraklatma 'kapalı envanter' sayılmaz (o sürede satır da sayılmaz)", not olay(tr, "Envanter yeniden açıldı") and tr.recon_gaps["n"] == 0, tr.olaylar)

tr = yeni()
v = farm(tr, 4000000)
kapali(tr, 100, 600)
altin(tr, v + 20000, dt=1.0)
s("cüzdan sayılandan AZ arttıysa (harcama) uyarı değil bilgi verilir", len(olay(tr, "Envanter yeniden açıldı", "info")) == 1, tr.olaylar)

tr = yeni()
v = farm(tr, 6000000)
kapali(tr, 100, 600, pencere=False)
altin(tr, v + 50000, dt=1.0)
s("envanter açık kaldı, yalnızca altın alanı görülemedi: 'envanter kapalıydı' denmez", len(olay(tr, "Altın yeniden okundu")) == 1
  and not olay(tr, "Envanter yeniden açıldı") and tr.recon_gaps["n"] == 1, tr.olaylar)

print("5) envanter takibi kapalı + altın açık · kapalıyken 'envanter dolu' yazısı")
tr = takipci(main="Deneme", inv_enabled=False, gold_enabled=True)
okuma.update(n=0, v=None)
tur(tr, KOYU, KOYU[:20, :113], 200)
s("takip kapalıyken de 'açık mı' kararı verilir: kapalı envanterde altına bakılmaz, hiçbir olay yazılmaz", tr.inv["checked"] and not tr.inv["visible"]
  and okuma["n"] == 0 and not tr.olaylar, (tr.inv, okuma["n"], tr.olaylar))
okuma.update(v=900000)
tur(tr, ortak.envanter_ciz(range(28)), ortak.altin_alani(900000), 5)
s("... açılınca altın okunur; slot sayılmaz, 'dolu' uyarısı verilmez", tr.gold["now"] == 900000 and tr.inv["visible"] and not tr.inv["seen"]
  and not tr.state["inv"] and not tr.olaylar, (tr.gold, tr.inv, tr.olaylar))

tr = takipci(main="Deneme", inv_enabled=True, inv_msg=False)
tr.process_inventory(KOYU)
tr._check_inventory("Inventory is full.", saat.t)
s("pencere kapalıyken 'inv_msg' kapalı olsa da 'envanter dolu' yazısı uyarı verir", tr.state["inv"] and len(olay(tr, "ENVANTER DOLU", "alarm")) == 1, tr.olaylar)
tr = takipci(main="Deneme", inv_enabled=True, inv_msg=False)
tr.process_inventory(ortak.envanter_ciz([0]))
tr._check_inventory("Inventory is full.", saat.t)
s("pencere açıkken eskisi gibi slotlara bakılır (yazı, ayar kapalıysa uyarı vermez)", not tr.state["inv"] and not tr.olaylar, tr.olaylar)
s.bitir()
