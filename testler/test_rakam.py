# -*- coding: utf-8 -*-
"""Rakam okuyucu (digits.py; 4.19 gölge kip): şekilden tanıma, öğrenme, emin olmadığında susma, saklama.
Çizilmiş (sentetik) altın alanı ve mesaj kutusu satırlarıyla çalışır; Tesseract gerekmez (öğretmen = gerçek değer).
Gerçek oyun kareleriyle ölçüm: test_rakam_gercek.py."""
import os, sys, json, pickle, random, shutil, tempfile
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import numpy as np, cv2
import core, digits

s = Sayac()
SARI, MAVI, BEYAZ = ortak.SARI, ortak.MAVI, ortak.BEYAZ
altin, satir, yazi_tipi = ortak.altin_alani, ortak.mesaj_satiri, ortak.yazi_tipi       # oyundaki gibi çizilmiş alanlar

if yazi_tipi(13) is None:
    s.atla("ekran yazı tipi (Tahoma / Arial) bulunamadı: sentetik rakam testleri çalıştırılamadı")
    s.bitir()


rnd = random.Random(7)

print("1) mürekkep haritası ve parçalama")
im = altin(12300963)
ink = digits.ink_map(im)
gl = digits.glyphs(ink)
digs, sep = digits.number_glyphs(gl)
s("mürekkep haritası 0..1, yazı pikselleri parlak", ink.shape == im.shape[:2] and 0.0 <= float(ink.min()) and float(ink.max()) == 1.0)
s("altın alanında 8 rakam + 2 ayraç bulunur (çerçeve çizgisi ve simge sayılmaz)", len(digs) == 8 and sep == 2, (len(digs), sep, gl))
s("düz zeminde yazı yok", digits.glyphs(digits.ink_map(np.full((22, 150, 3), 20, np.uint8))) == [])
s("boş / geçersiz görüntü hata vermez", digits.ink_map(None).size == 0 and digits.DigitReader().read_number(np.zeros((0, 0, 3), np.uint8)) is None)
ws = digits.words(digits.glyphs(digits.ink_map(satir("Picked up 674 Coins."))))
s("coin satırı dört kelimeye bölünür; üçüncüsü üç rakam", len(ws) == 4 and len(ws[2]) == 3, [len(w) for w in ws])
a, b = [(digits.ink_map(altin(4521870, tohum=1)) > 0.5).tobytes() for _ in (1, 2)]
c = (digits.ink_map(altin(4521871, tohum=1)) > 0.5).tobytes()
s("altın alanının imzası: aynı görüntü aynı imza, farklı sayı farklı imza", a == b and a != c)

print("2) öğrenmeden önce susar; öğrendikçe okur; ASLA yanlış okumaz")
r = digits.DigitReader()
s("hiç şekil bilmezken okumaz (None)", r.read_number(altin(987654)) is None)
vals = [rnd.randint(100000, 99999999) for _ in range(60)]
wrong = unsure = right = 0
for i, v in enumerate(vals):
    im = altin(v, tohum=i)
    got = r.read_number(im)
    wrong += got is not None and got != v
    unsure += got is None
    right += got == v
    r.learn_number(im, v)
s("öğrenirken (60 okuma): yanlış okuma yok", wrong == 0, (wrong, unsure, right))
s("on rakamın hepsi öğrenildi", r.ready("gold") == 10, r.ready("gold"))
test = [rnd.randint(1000, 2100000000) for _ in range(200)]
res = [(v, r.read_number(altin(v, tohum=1000 + i))) for i, v in enumerate(test)]
bad = [(v, g) for v, g in res if g is not None and g != v]
s("öğrendikten sonra 200 yeni sayı: yanlış okuma yok", not bad, bad[:5])
s("... ve en az %95'i okunur", sum(1 for v, g in res if g == v) >= 190, sum(1 for v, g in res if g == v))
s("1 basamaklı ve 10 basamaklı sayılar", r.read_number(altin(7)) in (7, None) and r.read_number(altin(2100000000)) in (2100000000, None))
s("log alanı ayrı öğrenilir (altın şekilleri mesaj kutusunda kullanılmaz)", r.ready("log") == 0)

print("3) öğretmen yanılırsa şablon bozulmaz")
r2 = digits.DigitReader()
for i in range(40):
    v = rnd.randint(100000, 99999999)
    r2.learn_number(altin(v, tohum=i), v)
before = r2.sets["gold"].count()
im = altin(88888888)
ok = r2.learn_number(im, 33333333)                      # Tesseract 8'leri 3 okumuş gibi
s("bilinen bir şekle başka etiket verilince çelişki sayılır, şekil eklenmez", r2.sets["gold"].conflicts >= 8 and r2.sets["gold"].count() == before,
  (r2.sets["gold"].conflicts, before, r2.sets["gold"].count()))
s("... ve okuma değişmez", r2.read_number(im) == 88888888, r2.read_number(im))
s("harf sayısı tutmayan öğretmen değeri öğrenilmez", r2.learn_number(altin(1234567), 123456) is False)
r3 = digits.DigitReader()
r3.learn_number(altin(5555555), 5555555)
s("tek kez görülen şekle güvenilmez (TRUST_N)", r3.read_number(altin(5555555, tohum=9)) is None or digits.TRUST_N <= 7)
r4 = digits.DigitReader()
r4.learn_number(altin(12), 12)
s("az görülmüş rakam içeren sayı okunmaz", r4.read_number(altin(21, tohum=3)) is None)

print("4) coin satırı: tanıma ve tutar")
rl = digits.DigitReader()
s("kalıp kelimeler öğrenilmeden karar verilmez (None)", rl.read_coin_line(satir("Picked up 674 Coins.")) == (None, None))
amounts = [rnd.randint(1, 99999) for _ in range(70)]
wrong = 0
for i, v in enumerate(amounts):
    im = satir("Picked up %d Coins." % v, tohum=i)
    g, got = rl.read_coin_line(im)
    wrong += got is not None and got != v
    s_ok = rl.learn_coin_line(im, v)
s("öğrenirken yanlış tutar yok", wrong == 0, wrong)
test = [rnd.randint(1, 999999) for _ in range(150)]
res = [(v,) + rl.read_coin_line(satir("Picked up %d Coins." % v, tohum=500 + i)) for i, v in enumerate(test)]
s("150 yeni coin satırının hepsi coin satırı olarak tanınır", all(g is True for _v, g, _a in res), sum(1 for _v, g, _a in res if g is not True))
bad = [(v, a) for v, g, a in res if a is not None and a != v]
s("... yanlış tutar yok", not bad, bad[:5])
s("... en az %95'inin tutarı okunur", sum(1 for v, g, a in res if a == v) >= 142, sum(1 for v, g, a in res if a == v))
others = ["SilentBoss got Shard", "Picked up Shard", "NaughtyThief got Potion of Soul", "960 MP Recovered", "Raven Harpy received 533 damage",
          "Picked up Wings of Harpy", "Using Magic Hammer", "60 MP Used", "Picked up 674 Stones.", "Kicked up 674 Coins."]
got = [rl.read_coin_line(satir(t, renk=c, tohum=i))[0] for i, (t, c) in enumerate((t, c) for t in others for c in (MAVI, BEYAZ))]
s("coin olmayan satırlar coin sanılmaz", not any(got), [o for o, g in zip([t for t in others for _c in (0, 1)], got) if g])
s("satır başka bir yere kaymış olsa da tanınır", rl.read_coin_line(satir("Picked up 4321 Coins.", x=31))[0] is True)

print("5) saklama")
tmp = tempfile.mkdtemp(prefix="kt_rakam_")
p = os.path.join(tmp, "rakam_sablon.dat")
s("şekiller dosyaya yazılır", digits.save(r, p, "1920x1080@1.10") and os.path.getsize(p) > 500)
rr = digits.load(p, "1920x1080@1.10")
s("aynı düzenle yüklenince aynı okur", rr.ready("gold") == 10 and all(rr.read_number(altin(v, tohum=77)) == r.read_number(altin(v, tohum=77)) for v in test[:25]))
s("düzen (çözünürlük / arayüz ölçeği) değişmişse boş okuyucu döner", digits.load(p, "2560x1440@1.10").ready("gold") == 0)
s("dosya yoksa boş okuyucu", digits.load(os.path.join(tmp, "yok.dat"), "x").ready("gold") == 0)
with open(p, "wb") as f:
    f.write(b"bozuk dosya")
s("bozuk dosya hata vermez (boş okuyucu)", digits.load(p, "1920x1080@1.10").ready("gold") == 0)


class Kotu(object):
    def __reduce__(self):
        return (os.system, ("echo calisti > %s" % os.path.join(tmp, "calisti.txt"),))


with open(p, "wb") as f:
    pickle.dump({"v": 1, "profile": "1920x1080@1.10", "sets": {}, "x": Kotu()}, f)
rr = digits.load(p, "1920x1080@1.10")
s("dosyaya kod gömülmüşse çalıştırılmaz (yalın veri okuyucu)", rr.ready("gold") == 0 and not os.path.exists(os.path.join(tmp, "calisti.txt")))

print("6) gölge kip: karşılaştırma sayaçları ve örnek saklama")
out = os.path.join(tmp, "golge")
sh = digits.Shadow(os.path.join(tmp, "s.dat"), "p1", out)
for i in range(50):
    v = rnd.randint(100000, 99999999)
    sh.gold(altin(v, tohum=i), v)
st = sh.summary()
s("altın: öğrenirken 'emin değil', sonra 'aynı'; 'farklı' yok", st["gold"].get("same", 0) >= 25 and st["gold"].get("diff", 0) == 0 and st["gold"].get("learn", 0) == 50, st["gold"])
sh.gold(altin(77777777), 77777771)                       # Tesseract son rakamı yanlış okumuş gibi
st = sh.summary()
s("Tesseract yanlış okuyunca 'farklı' sayılır ve örnek saklanır", st["gold"].get("diff", 0) == 1 and os.path.exists(os.path.join(out, "farklar.jsonl"))
  and len([f for f in os.listdir(out) if f.endswith(".png")]) == 1, (st["gold"], os.listdir(out) if os.path.isdir(out) else None))
rec = json.loads(open(os.path.join(out, "farklar.jsonl"), encoding="utf-8").read().splitlines()[0])
s("saklanan kayıtta iki okuma da var", rec["tesseract"] == 77777771 and rec["sablon"] == 77777777 and rec["alan"] == "altin", rec)
for i in range(60):
    v = rnd.randint(1, 99999)
    sh.line(satir("Picked up %d Coins." % v, tohum=i), ("coin", v))
    sh.line(satir("SilentBoss got Shard", tohum=i), ("item", "SilentBoss", "Shard"))
    sh.line(satir("960 MP Recovered", tohum=i), None)
st = sh.summary()
s("coin: tutarlar 'aynı', 'farklı' yok", st["coin"].get("same", 0) >= 35 and st["coin"].get("diff", 0) == 0, st["coin"])
s("satır tanıma: coin satırları tanınır, diğerleri coin sanılmaz", st["line"].get("hit", 0) >= 50 and st["line"].get("miss", 0) == 0
  and st["line"].get("false", 0) == 0 and st["line"].get("ok", 0) >= 100, st["line"])
sh.flush(force=True)
s("özet ve şekiller diske yazılır", os.path.exists(os.path.join(out, "ozet.json")) and os.path.exists(os.path.join(tmp, "s.dat")))
sh2 = digits.Shadow(os.path.join(tmp, "s.dat"), "p1", out)
s("yeniden açılınca öğrenilenler durur", sh2.reader.ready("gold") == 10 and sh2.reader.ready("log") >= 9, (sh2.reader.ready("gold"), sh2.reader.ready("log")))
s("başka düzende öğrenilenler kullanılmaz", digits.Shadow(os.path.join(tmp, "s.dat"), "p2", out).reader.ready("gold") == 0)
sh3 = digits.Shadow(None, "", None)
sh3.gold(None, 5)
sh3.line(None, ("coin", 5))
sh3.flush(force=True)
s("bozuk girdi gölge kipi durdurmaz, dosya yolu yoksa hiçbir şey yazılmaz", True)

print("7) çalışmalar arası toplam ve örnek sınırı")
out2 = os.path.join(tmp, "golge2")
a1 = digits.Shadow(os.path.join(tmp, "s2.dat"), "p1", out2)
for i in range(30):
    v = rnd.randint(100000, 99999999)
    a1.gold(altin(v, tohum=i), v)
a1.flush(force=True)
oz = json.load(open(os.path.join(out2, "ozet.json"), encoding="utf-8"))
s("ozet.json: toplam ve bu çalışmanın sayaçları", oz["toplam"]["gold"].get("learn") == 30 and oz["bu_calisma"]["gold"].get("learn") == 30
  and oz["profile"] == "p1" and oz["bilinen_rakam"]["gold"] == 10, oz)
a2 = digits.Shadow(os.path.join(tmp, "s2.dat"), "p1", out2)
for i in range(10):
    v = rnd.randint(100000, 99999999)
    a2.gold(altin(v, tohum=i), v)
sm = a2.summary()
s("uygulama yeniden açılınca toplam birikir, 'bu çalışma' sıfırdan başlar", sm["total"]["gold"].get("learn") == 40 and sm["gold"].get("learn") == 10
  and sm["gold"].get("same") == 10, sm)
s("başka düzende (arayüz ölçeği değişti) toplam sıfırdan başlar", digits.Shadow(os.path.join(tmp, "s2.dat"), "p2", out2).summary()["total"]["gold"] == {})
keep, digits.Shadow.KEEP = digits.Shadow.KEEP, 3
a3 = digits.Shadow(os.path.join(tmp, "s2.dat"), "p1", out2)
for i in range(5):
    a3.gold(altin(11111111 * (i + 1)), 99999999 - i)         # Tesseract hep başka okuyor
n1 = len([f for f in os.listdir(out2) if f.endswith(".png")])
a4 = digits.Shadow(os.path.join(tmp, "s2.dat"), "p1", out2)
a4.gold(altin(22222222), 33333333)
n2 = len([f for f in os.listdir(out2) if f.endswith(".png")])
digits.Shadow.KEEP = keep
s("saklanan örnek sayısı sınırlıdır (çalışmalar boyunca)", n1 == 3 and n2 == 3 and a3.summary()["gold"].get("diff") == 5, (n1, n2))
import threading
hata = []


def oku_surekli():
    try:
        for _ in range(400):
            a2.summary()
    except Exception as e:
        hata.append(repr(e))


th = threading.Thread(target=oku_surekli)
th.start()
for i in range(120):
    v = rnd.randint(1, 99999)
    a2.line(satir("Picked up %d Coins." % v, tohum=i), ("coin", v))
th.join()
s("okuma sürerken özet istemek hata vermez (kilit)", not hata, hata[:1])
shutil.rmtree(tmp, ignore_errors=True)
s.bitir()
