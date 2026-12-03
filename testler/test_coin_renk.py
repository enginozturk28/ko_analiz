# -*- coding: utf-8 -*-
"""5.0 — coin satırının tutarı yazının RENGİNDEN okunur (digits.ink_color).

Karartılmamış (saydam zeminli) mesaj kutusunda parlaklığa dayalı harita (digits.ink_map) harflerin çevresinde pus bırakır:
'up' ile tutar arasındaki boşluk kapanır, coin satırı tanınmaz ve Tesseract'a kalır (gerçek oturum, 03.12.2026: coin
satırlarının %23'ü, parlak bir sahnede %84'ü). Renk haritası yalnızca yazının renginin ışınındaki pikselleri alır.

1) renk haritası: ışın, pay, zemin ve öbür yazı renkleri
2) çizilmiş coin satırları: koyu kutuda öğrenilen şekillerle parlak / desenli zeminde okuma; yanlış okuma olmaz
3) okuyucu + takipçi: renk kipinde renk verilir, eski maskede verilmez; saydam kutuda coin satırı şablondan okunur
4) gerçek etiketli satırlar (yerel veri varsa): iki bilgisayar, iki yazı boyutu, koyu ve saydam kutu"""
import os, sys, json, time, random
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import numpy as np
import cv2
import core, digits, detectors

s = Sayac()
MOR = ortak.OYUN_MOR

print("1) renk haritası")
tek = lambda bgr: float(digits.ink_color(np.array([[bgr]], np.uint8), MOR)[0, 0])
s("tam renk 1, rengin yarı tonu 0,5, siyah 0", abs(tek(MOR) - 1.0) < 1e-6 and abs(tek((128, 78, 78)) - 0.5) < 0.02 and tek((0, 0, 0)) == 0.0,
  (tek(MOR), tek((128, 78, 78))))
s("nötr zemin (gri, kar beyazı) haritaya girmez", tek((60, 60, 60)) == 0.0 and tek((100, 100, 100)) == 0.0 and tek((235, 235, 240)) == 0.0,
  (tek((60, 60, 60)), tek((100, 100, 100))))
s("çok koyu nötr zemin girse de yazı eşiğinin altında kalır", tek((40, 40, 40)) < digits.GAP_LOW and tek((20, 20, 20)) < digits.FLOOR)
s("yeşil / kahverengi sahne haritaya girmez", tek((40, 90, 60)) == 0.0 and tek((88, 198, 132)) == 0.0 and tek((60, 110, 150)) == 0.0)
s("öbür yazı renkleri (sarı, kırmızı, beyaz, mavi) mor sayılmaz", all(tek(c) == 0.0 for c in (ortak.OYUN_SARI, ortak.OYUN_KIRMIZI,
                                                                                          ortak.OYUN_BEYAZ, ortak.OYUN_MAVI)))
s("ekran kartı rengi bir birim kaydırsa da (254,156,154) yazı yazıdır", tek((254, 156, 154)) > 0.98)
s("yazının kendi renginden parlak piksel (açık pembe zemin) yazı sayılmaz", tek((255, 200, 205)) == 0.0, tek((255, 200, 205)))
s("boş / geçersiz görüntü sorun çıkarmaz", digits.ink_color(None, MOR).size == 0 and digits.ink_color(np.zeros((0, 0, 3), np.uint8), MOR).size == 0
  and digits.ink_color(np.zeros((4, 4), np.uint8), MOR).size == 0 and float(digits.ink_color(np.zeros((3, 3, 3), np.uint8), (0, 0, 0)).max()) == 0.0)

if ortak.yazi_tipi(13) is None:
    s.atla("ekran yazı tipi (Tahoma / Arial) bulunamadı: satır çizilemedi")
    s.bitir()

print("2) çizilmiş coin satırları")
TABAN = {"gece": (22, 18, 16), "orman": (40, 90, 60), "parlak orman": (88, 198, 132), "kum": (120, 170, 200), "kar": (235, 235, 240),
         "gok": (225, 150, 160)}


def sahne(W_, H_, ad, tohum):
    """Saydam kutunun arkasındaki sahne: tabanın rengi, AYDINLIĞI oynayan ince desenle (bir yüzeyin rengi değil aydınlığı
    değişir). Desenin ölçüsü harflerinkine yakındır: parlaklık haritasını bozan budur."""
    rng = np.random.RandomState(tohum)
    kaba = cv2.resize(rng.normal(0, 0.28, (max(2, H_ // 5), max(2, W_ // 5))).astype("float32"), (W_, H_), interpolation=cv2.INTER_CUBIC)
    lum = np.clip(1.0 + kaba + rng.normal(0, 0.06, (H_, W_)), 0.25, 1.7)
    return np.clip(np.array(TABAN[ad], "float32")[None, None, :] * lum[..., None], 0, 255).astype("uint8")


def satir(text, arka=None, tohum=1, x=8, renk=MOR):
    """Mesaj kutusundan bir satır, oyunun çizdiği gibi: harfin kenar yumuşatması SİYAHLA karışır (oyun yazının altına koyu
    bir kenar çizgisi çizer; ölçüm: gerçek saydam kutuda çekirdeğe komşu piksellerin ışından sapması ortanca 0,4),
    kenar çizgisinin dışı arkadaki sahnedir. arka: None = karartılmış kutu · TABAN'daki bir ad = saydam kutu."""
    W_, H_ = 420, 20
    yazi = np.zeros((H_, W_, 3), np.uint8)
    ortak.oyun_yazisi_kesin(yazi, text, x, 3, 13, renk)
    harf = yazi.max(axis=2) > 0
    img = np.full((H_, W_, 3), (10, 10, 10), np.uint8) if arka is None else sahne(W_, H_, arka, tohum)
    cizgi = cv2.dilate(harf.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & ~harf
    img[cizgi] = (img[cizgi].astype(np.float32) * 0.15).astype(np.uint8)
    img[harf] = yazi[harf]
    return img


rnd = random.Random(7)
rd = digits.DigitReader()
for i in range(80):
    v = rnd.randint(100, 99999)
    rd.learn_coin_line(satir("Picked up %d Coins." % v), v)          # koyu kutuda, ESKİ haritayla öğrenilmiş şekiller
s("on rakam ve kalıp kelimeler koyu kutuda öğrenildi", rd.ready("log") == 10 and all(rd.sets["log"].known("w:" + w) for w in ("Picked", "up", "Coins.")))
test = [rnd.randint(100, 99999) for _ in range(30)] + [1000 + rnd.randint(0, 999) for _ in range(30)]      # (dar '1' ile başlayanlar)
N = len(test)
sonuc = {}
for ad in (None, "gece", "orman", "parlak orman", "kum", "kar", "gok"):
    r = {"renk": 0, "parlaklik": 0, "ikisi": 0, "yanlis": 0, "harita": set()}
    for i, v in enumerate(test):
        img = satir("Picked up %d Coins." % v, ad, tohum=100 + i)
        a = rd._read_coin(*rd._line(img, MOR))[1]
        b = rd._read_coin(*rd._line(img))[1]
        c = rd.read_coin_line(img, MOR)[1]
        r["harita"].add(rd.last_ink)
        r["renk"] += a == v
        r["parlaklik"] += b == v
        r["ikisi"] += c == v
        r["yanlis"] += sum(1 for g in (a, b, c) if g is not None and g != v)
    sonuc[ad or "koyu"] = r
print("      renk / parlaklık (her zeminde %d satır): %s" % (N, {k: (r["renk"], r["parlaklik"]) for k, r in sonuc.items()}))
s("koyu kutuda iki harita da her satırı okur (öğrenilmiş şekiller geçerli kalır)", sonuc["koyu"]["renk"] == N and sonuc["koyu"]["parlaklik"] == N,
  sonuc["koyu"])
s("saydam kutu, desenli sahne: renk haritası her satırı okur", all(sonuc[k]["renk"] == N for k in ("gece", "orman", "parlak orman", "kum", "kar")),
  {k: sonuc[k]["renk"] for k in sonuc})
s("aynı satırlarda parlaklık haritası çoğunu okuyamaz (düzeltilen sorun)", all(sonuc[k]["parlaklik"] <= N // 4 for k in ("parlak orman", "kum", "kar")),
  {k: sonuc[k]["parlaklik"] for k in sonuc})
s("tutarı veren harita kaydedilir (renk)", sonuc["parlak orman"]["harita"] == {"renk"} and sonuc["parlak orman"]["ikisi"] == N, sonuc["parlak orman"])
s("hiçbir zeminde YANLIŞ tutar okunmaz", all(r["yanlis"] == 0 for r in sonuc.values()), {k: r["yanlis"] for k, r in sonuc.items()})
s("zemin yazının rengindeyse (mor gök) renk haritası okuyamaz; yanlış da okumaz", sonuc["gok"]["renk"] == 0 and sonuc["gok"]["yanlis"] == 0, sonuc["gok"])
s("... iki harita da okuyamazsa tutar verilmez (satır eskisi gibi Tesseract'a kalır)", sonuc["gok"]["ikisi"] == 0 and sonuc["gok"]["harita"] == {None},
  sonuc["gok"])
kayik = (252, 158, 153)                                      # ölçülen renk beklenenden birkaç birim kaymış (başka ekran kartı)
s("renk yanlış ölçülmüşse eski harita devreye girer: koyu kutuda tutar yine okunur", all(
    rd.read_coin_line(satir("Picked up %d Coins." % v), (40, 200, 90)) == (True, v) and rd.last_ink == "parlaklik" for v in test[:10])
  and all(rd.read_coin_line(satir("Picked up %d Coins." % v, "kum", tohum=i), kayik)[1] == v for i, v in enumerate(test[:20])))
diger = ["SilentBoss got Shard", "Picked up Potion of Soul", "NaughtyThief got Potion of Soul", "Picked up Coins of Fate"]
s("coin olmayan mor satırlar coin sanılmaz", not any(rd.read_coin_line(satir(t, "parlak orman", tohum=i), MOR)[0] for i, t in enumerate(diger)))
s("başka renkteki satır mor haritada boştur", float(digits.ink_color(satir("100 SP Used", "parlak orman", renk=ortak.OYUN_KIRMIZI), MOR).max()) < digits.INK_T)
rd2 = digits.DigitReader()
for i in range(80):
    v = rnd.randint(100, 99999)
    rd2.learn_coin_line(satir("Picked up %d Coins." % v, "parlak orman", tohum=i), v, MOR)         # saydam kutuda, renkten öğrenme
ok2 = sum(rd2.read_coin_line(satir("Picked up %d Coins." % v, "kar", tohum=300 + i), MOR)[1] == v for i, v in enumerate(test))
ok3 = sum(rd2.read_coin_line(satir("Picked up %d Coins." % v), None)[1] == v for i, v in enumerate(test))
s("saydam kutuda renkten öğrenilen şekiller de okur; koyu kutuda eski haritayla da geçerlidir", rd2.ready("log") == 10 and ok2 == N and ok3 == N,
  (rd2.ready("log"), ok2, ok3))
rd3 = digits.DigitReader()
ogr = sum(bool(rd3.learn_coin_line(satir("Picked up %d Coins." % (1000 + i), "parlak orman", tohum=i), 1000 + i)) for i in range(30))
rd4 = digits.DigitReader()
ogr2 = sum(bool(rd4.learn_coin_line(satir("Picked up %d Coins." % (1000 + i), "parlak orman", tohum=i), 1000 + i, MOR)) for i in range(30))
s("parlaklık haritası saydam kutuda satırı bölemez: öğrenemez; renk verilince öğrenir", ogr <= 8 and ogr2 == 30, (ogr, ogr2))

print("3) okuyucu + takipçi")
lr = detectors.LineReader(color=True)
s("okuyucu renk kipinde değilken coin rengi vermez", lr.coin_color() is None)
lr._mode, lr.palette = True, tuple(core.LOG_PALETTE[:2]) + ((254, 156, 155),) + tuple(core.LOG_PALETTE[3:])
s("renk kipinde ÖLÇÜLEN moru verir", lr.coin_color() == (254, 156, 155), lr.coin_color())


class Golge(object):
    """Takipçinin rakam okuyucuya ne verdiğini kaydeder."""
    primary = True

    def __init__(self):
        self.renkler = []

    def coin_text(self, raw, teacher=None, color=None):
        self.renkler.append(("pre", color))
        return None

    def line(self, raw, parsed, verify=False, color=None):
        self.renkler.append(("line", color))

    def flush(self, force=False):
        pass


W, H = 1000, 700
KOSE = (W - 2, H - 73)
BOLGE = [KOSE[0] - 489, KOSE[1] - 272, KOSE[0], KOSE[1]]
TUTAR = [1023, 4567, 8901, 2345, 6789, 1357, 2468, 9012, 3456, 7890, 1596, 2087, 3418, 5629, 7304, 8165, 9740, 1203, 4985, 6071]
DONGU = ["Using Light Feet", "40 SP Used", "Picked up %d Coins.", "Deruvish received 6395 damage", "Using Thrust", "Picked up %d Coins.",
         "NaughtyThief got Potion of Soul"]
AKIS = []
for i in range(60):
    for t in DONGU:
        AKIS.append(t % TUTAR[len([x for x in AKIS if "Coins" in x]) % len(TUTAR)] if "%d" in t else t)
okuma = {"metin": [], "n": 0, "satir": 0}


def sahte_ocr(imgs):
    imgs = list(imgs)
    okuma["n"] += 1
    okuma["satir"] += len(imgs)
    return [okuma["metin"].pop(0) if okuma["metin"] else "" for _ in imgs]


asil_ocr = core.ocr_lines
core.ocr_lines = sahte_ocr
BOS = ortak.mesaj_kutusu(KOSE[0], KOSE[1], W=W, H=H, yazi=False)
SAHNE = [sahne(W, H, "parlak orman", 50 + j) for j in range(5)]


def kare(i, saydam=True):
    """Mesaj kutusunun bölgesi. saydam: yazı (kenar çizgisi ve yumuşatmasıyla, koyu kutuda çizildiği gibi) kareden kareye
    değişen parlak bir sahnenin üstüne konur: karartılmamış kutu."""
    koyu = ortak.mesaj_kutusu(KOSE[0], KOSE[1], W=W, H=H, satirlar=AKIS[i:i + 17], palet=True)
    if saydam:
        img = ortak.kaydirma_cubugu(SAHNE[i % len(SAHNE)].copy(), KOSE[0], KOSE[1])
        m = (koyu != BOS).any(axis=2)
        img[m] = koyu[m]
    else:
        img = koyu
    return np.ascontiguousarray(img[BOLGE[1]:BOLGE[3], BOLGE[0]:BOLGE[2]])


tr = ortak.takipci(main="SilentArcher")
g = Golge()
tr.digits = g
for _ in range(6):
    tr.process_log(kare(0))
for i in range(1, 12):
    okuma["metin"] = [AKIS[i + 16]]
    tr.process_log(kare(i))
s("renk kipinde takipçi, rakam okuyucuya satırın rengini verir (okumada ve öğrenmede)", tr.log_reader.stats["color"] > 0
  and g.renkler and all(c == MOR for _k, c in g.renkler) and {k for k, _c in g.renkler} == {"pre", "line"}, g.renkler[:4])
tr = ortak.takipci(main="SilentArcher", log_color=False)
g = Golge()
tr.digits = g
for _ in range(6):
    tr.process_log(kare(0, saydam=False))
for i in range(1, 12):
    okuma["metin"] = [AKIS[i + 16]]
    tr.process_log(kare(i, saydam=False))
s("eski maskede (renk kipi kapalı) renk verilmez: 4.22'deki gibi parlaklıktan okunur", g.renkler and all(c is None for _k, c in g.renkler), g.renkler[:4])


def oynat(renkli):
    tr = ortak.takipci(main="SilentArcher")
    tr.digits = digits.Shadow(None, "deneme", None, primary=True)
    if not renkli:
        tr.log_reader.coin_color = lambda: None                # düzeltmeden önceki davranış
    okuma.update(metin=[], n=0, satir=0)
    for _ in range(6):
        tr.process_log(kare(0))
    for i in range(1, len(AKIS) - 17):
        okuma["metin"] = [AKIS[i + 16]]
        tr.process_log(kare(i))
    tr._flush_pending(time.time() + 99)
    sn = tr.snapshot()
    sm = tr.digits.summary()
    return {"coin satırı": sn["coin_lines"], "coin": sn["coins"], "şablon": sm["coin"].get("tpl", 0), "renk": sm["coin"].get("renk", 0),
            "tesseract": sm["coin"].get("ocr", 0), "hazır": sm["ready"]["log"], "renk kipi": tr.log_reader.stats["color"],
            "vazgeçme": tr.log_reader.stats["giveup"]}


beklenen = [int(t.split()[2]) for t in AKIS[17:] if "Coins" in t]
a, b = oynat(True), oynat(False)
print("      renkten:", a)
print("      parlaklıktan:", b)
s("saydam kutu: sayım iki yolda da doğru (okunamayanı Tesseract okur)", a["coin satırı"] == len(beklenen) == b["coin satırı"]
  and a["coin"] == sum(beklenen) == b["coin"] and a["vazgeçme"] == 0, (a, b, len(beklenen), sum(beklenen)))
s("renkten okuyunca rakamlar öğrenilir ve sonrasında coin satırları Tesseract'a gitmez", a["hazır"] == 10 and a["şablon"] >= len(beklenen) - 25
  and a["renk"] == a["şablon"] and a["tesseract"] <= 25, a)
s("parlaklıktan okuyunca (düzeltmeden önce) aynı akışta coin satırlarının çoğu Tesseract'a kalır", b["tesseract"] >= 3 * max(1, a["tesseract"])
  and b["şablon"] <= len(beklenen) // 3, (a, b))
core.ocr_lines = asil_ocr

print("4) gerçek etiketli coin satırları")
D = os.path.join(ortak.VERI, "coin_satir_1")
if not os.path.exists(os.path.join(D, "index.json")):
    s.atla("testler/veri/coin_satir_1 yok (yerel veri: iki bilgisayarın etiketli coin satırları)")
else:
    idx = json.load(open(os.path.join(D, "index.json"), encoding="utf-8"))
    okuyucu = {"benim": digits.load(os.path.join(D, "sablon_benim.dat"), idx["duzen"]),
               "arkadas": digits.load(os.path.join(D, "sablon_arkadas.dat"), idx["duzen"])}
    say = {}
    for r in idx["satirlar"]:
        img = ortak.oku(os.path.join(D, r["dosya"].replace("/", os.sep)))
        o = okuyucu["arkadas" if r["kume"].startswith("arkadas") else "benim"]
        c = say.setdefault(r["kume"], {"n": 0, "renk": 0, "parlaklik": 0, "yanlis": 0})
        a_ = o.read_coin_line(img, MOR)[1]
        b_ = o._read_coin(*o._line(img))[1]
        c["n"] += 1
        c["renk"] += a_ == r["tutar"]
        c["parlaklik"] += b_ == r["tutar"]
        c["yanlis"] += sum(1 for g_ in (a_, b_) if g_ is not None and g_ != r["tutar"])
    toplam = {k: sum(c[k] for c in say.values()) for k in ("n", "renk", "parlaklik", "yanlis")}
    print("     ", say)
    s("iki bilgisayarın şablonları yüklendi (on rakam hazır)", all(o.ready("log") == 10 for o in okuyucu.values()))
    s("renk haritası bütün etiketli satırları doğru okur (%d satır; parlaklık haritası %d)" % (toplam["n"], toplam["parlaklik"]),
      toplam["n"] >= 400 and toplam["renk"] == toplam["n"], toplam)
    s("hiçbir satırda yanlış tutar okunmaz", toplam["yanlis"] == 0, toplam)
    s("karartılmış kutuda (kaydırma çubuğu girmemiş) iki harita da okur: eski davranış bozulmadı",
      say.get("benim_koyu", {}).get("parlaklik") == say.get("benim_koyu", {}).get("n") == say.get("benim_koyu", {}).get("renk"), say.get("benim_koyu"))
    s("saydam kutuda ve kaydırma çubuğu giren satırlarda renk, parlaklıktan çok okur", all(
        say[k]["renk"] > say[k]["parlaklik"] for k in say if k != "benim_koyu"), {k: (c["renk"], c["parlaklik"]) for k, c in say.items()})
s.bitir()
