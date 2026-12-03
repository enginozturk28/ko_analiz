# -*- coding: utf-8 -*-
"""5.0 — altın alanının rakam şekilleri HAZIR gelir (hazir_rakam.py), ama körü körüne kullanılmaz.

Rakam okuyucu şekilleri her bilgisayarda Tesseract'tan öğrenir: bir rakam üç kez aynı etiketle görülünce 'biliniyor'
sayılır; o zamana kadar altın her değiştiğinde Tesseract çağrılır (yeni kurulumda, çözünürlük değişince). Altın alanının
yazısını oyun kendi çizer: aynı arayüz ölçeğinde rakamlar her bilgisayarda aynı piksellerdir. Hazır şekil, o bilgisayarda
öğretmenin aynı rakamı BİR kez doğrulamasıyla kullanılmaya başlar; yazı tipi farklı çıkarsa hiç kullanılmaz.

1) hazır şekiller: on rakam, birbirinden ayrık; yalnızca ölçeği uyan düzene eklenir; öğrenilmiş şeklin üstüne yazılmaz
2) yazı tipi farklıysa (çizilmiş altın alanı): hazır şekil kullanılmaz, okuyucu eskisi gibi öğrenir ve doğru okur
3) gerçek altın kareleri (varsa): bir doğrulama yeter; hazır şekilsiz okuyucudan önce hazır olur; hiç yanlış okumaz"""
import os, sys, glob, json, time, base64
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import numpy as np, cv2
import core, digits, hazir_rakam

s = Sayac()
print("1) hazır şekiller")
G = hazir_rakam.GOLD
s("ölçek 1.00 için on rakamın şekli var", "1.00" in G and sorted(G["1.00"]) == list("0123456789"), sorted(G))
yama = {k: np.frombuffer(base64.b64decode(raw), np.float32).reshape(sh) for k, (sh, raw) in G["1.00"].items()}
s("şekiller geçerli yamalar (0..1, boş değil)", all(0.0 <= float(v.min()) and float(v.max()) <= 1.0 and float(v.sum()) > 3 for v in yama.values()))
en_yakin = min((digits.distance(yama[a], yama[b]), a, b) for a in yama for b in yama if a < b)
s("rakamlar birbirinden ayrık (en yakın ikisi %s-%s: %.2f; 'aynı' eşiği %.2f)" % (en_yakin[1], en_yakin[2], en_yakin[0], digits.SAME_T),
  en_yakin[0] >= digits.SAME_T + digits.MARGIN, en_yakin)
sh = digits.Shadow(None, "1920x1080@1.00", None, primary=True)
s("ölçek 1.00 düzenine on rakam eklenir (çözünürlük fark etmez)", sh.seeded == 10 and digits.Shadow(None, "2560x1440@1.00", None).seeded == 10, sh.seeded)
s("hazır şekil 'biliniyor' sayılmaz: doğrulanana kadar altın şablondan okunmaz", sh.reader.ready("gold") == 0 and not sh.trusted("gold")
  and all(v[0][1] == digits.TRUST_N - 1 for v in sh.reader.sets["gold"].cls.values()))
s("başka ölçekte / bilinmeyen düzende hazır şekil eklenmez", digits.Shadow(None, "1920x1080@1.25", None).seeded == 0
  and digits.Shadow(None, "deneme", None).seeded == 0 and digits.Shadow(None, "", None).seeded == 0)
s("mesaj kutusunun ve can yazısının şekilleri hazır gelmez (bilgisayardan bilgisayara değişir)", sh.reader.sets["log"].count() == 0 and sh.reader.sets["hp"].count() == 0)
TMP = ortak.gecici_klasor("kt_hazir_")
yol = os.path.join(TMP, "rakam_sablon.dat")
r = digits.DigitReader()
r.sets["gold"].cls["7"] = [[np.ones((7, 5), np.float32), 9]]         # bu bilgisayarda öğrenilmiş bir '7'
digits.save(r, yol, "1920x1080@1.00")
sh2 = digits.Shadow(yol, "1920x1080@1.00", None)
s("öğrenilmiş şeklin üstüne yazılmaz: yalnızca eksik rakamlar eklenir", sh2.seeded == 9 and sh2.reader.sets["gold"].cls["7"][0][1] == 9
  and float(sh2.reader.sets["gold"].cls["7"][0][0].min()) == 1.0, sh2.seeded)
s("özet: eklenen hazır şekil sayısı", sh.summary()["seeded"] == 10 and sh2.summary()["seeded"] == 9)
bozuk = digits.DigitReader()
s("bozuk hazır veri hata vermez, atlanır", bozuk.seed("gold", {"1": ((7, 4), "!!!"), "2": ((99, 99), base64.b64encode(b"abcd").decode())}) == 0
  and bozuk.seed("gold", None) == 0)

print("2) yazı tipi farklıysa (çizilmiş altın alanı)")
if ortak.yazi_tipi(13) is None:
    s.atla("ekran yazı tipi bulunamadı: altın alanı çizilemedi")
else:
    sh = digits.Shadow(None, "1920x1080@1.00", None, primary=True)
    degerler = [1234567, 890123, 4567890, 1357924, 6802468, 9753102, 2468013, 5791357, 3141592, 6535897, 9323846, 2643383,
                2795028, 8419716, 9399375, 1058209, 7494459, 2307816, 4062862, 8998628]
    for v in degerler:
        sh.gold(ortak.altin_alani(v), v)
    s("okuyucu kendi şekillerini öğrenir (on rakam)", sh.trusted("gold"), sh.summary()["ready"])
    s("hazır şekiller kullanılmadan kalır (sayaçları artmaz)", all(any(cnt == digits.TRUST_N - 1 for _img, cnt in vs) for vs in sh.reader.sets["gold"].cls.values()))
    res = [(v, sh.reader.read_number(ortak.altin_alani(v))) for v in degerler + [7007007, 1111111, 9999999, 123, 45]]
    s("çizilmiş 25 değerin hiçbirini yanlış okumaz; en az 20'sini okur", all(g in (None, v) for v, g in res) and sum(g == v for v, g in res) >= 20,
      [(v, g) for v, g in res if g != v])

print("3) gerçek altın kareleri (ölçek 1.0)")
D = os.path.join(ortak.VERI, "olcek100_1")
files = sorted(glob.glob(os.path.join(D, "altin_*.png")))
if len(files) < 100 or not ortak.tesseract_var():
    s.atla("testler/veri/olcek100_1 ya da Tesseract yok")
    s.bitir()
ornek, gorulen = [], set()
for f in files[::6]:
    im = ortak.oku(f)
    v = core.read_gold(im)
    if v is not None and v not in gorulen:
        gorulen.add(v)
        ornek.append((im, v))
    if len(ornek) >= 45:
        break
print("   %d farklı değerli altın karesi (öğretmen: Tesseract)" % len(ornek))
hazirli = digits.Shadow(None, "1920x1080@1.00", None, primary=True)
hazirsiz = digits.Shadow(None, "deneme", None, primary=True)
ilk = {}
for i, (im, v) in enumerate(ornek):
    for ad, sh in (("hazırlı", hazirli), ("hazırsız", hazirsiz)):
        sh.gold(im, v)
        if ad not in ilk and sh.trusted("gold"):
            ilk[ad] = i + 1
print("   on rakamın hepsi 'biliniyor': hazır şekillerle %s okumada, hazır şekilsiz %s okumada" % (ilk.get("hazırlı"), ilk.get("hazırsız")))
s("hazır şekillerle okuyucu daha erken hazır olur", ilk.get("hazırlı") is not None and (ilk.get("hazırsız") is None or ilk["hazırlı"] < ilk["hazırsız"]), ilk)
s("... en çok 12 okumada (her rakamın bir kez doğrulanması yeter)", ilk.get("hazırlı", 99) <= 12, ilk)
tek = hazirli.reader.sets["gold"]
s("gerçek rakamlar hazır şekillerle aynı biçimdedir: yeni biçim açılmaz (rakam başına tek şekil)", all(len(vs) == 1 for vs in tek.cls.values())
  and tek.conflicts == 0, {k: len(v) for k, v in tek.cls.items()})
res = [(v, hazirli.reader.read_number(im)) for im, v in ornek]
s("hazır olduktan sonra %d gerçek değerin hepsini okur, hiçbiri yanlış değil" % len(ornek), all(g == v for v, g in res), [(v, g) for v, g in res if g != v][:4])
st = hazirli.summary()["gold"]
s("öğretmenle çelişki yok", st.get("diff", 0) == 0, st)
s.bitir()
