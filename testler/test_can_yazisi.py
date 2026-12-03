# -*- coding: utf-8 -*-
"""5.0 — kendi can barının üstündeki 'şimdi/en çok' yazısı ('1770/2067') Tesseract'sız okunur.

4.22'ye kadar yazı, değişsin değişmesin, 4 saniyede bir Tesseract'la okunuyordu (dakikada 15 süreç başlatma); bar 'düşük'
dediğinde uyarı verilene kadar HER turda. Artık sırayla:
  1) yazının pikselleri son okunan yazıyla aynıysa değer de aynıdır: hiçbir şey okunmaz
  2) rakam okuyucu (altın alanındaki yöntem: şekilleri Tesseract'tan öğrenir) okur
  3) okuyucu hazır değilse / emin değilse eskisi gibi Tesseract okur ve okuyucu ondan öğrenir

1) okuyucu (çizilmiş yazı): öğrenir, okur, emin olmadığını bilir; dosyada saklanır
2) takipçi: değişmeyen yazı okunmaz · öğrenme aşaması · hazır olunca Tesseract yok · düşük can doğrulaması
3) gerçek ekran görüntüleri (varsa): hazır olduktan sonra Tesseract'la hiç çelişmez"""
import os, sys, json, glob, time, random
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci
import numpy as np, cv2
import core, tracker, detectors, digits

s = Sayac()
if ortak.yazi_tipi(11) is None:
    s.atla("ekran yazı tipi (Tahoma / Arial) bulunamadı: can yazısı çizilemedi")
    s.bitir()


def kare(cur, top, k=1.0, renk="kirmizi", bar=None, tur="orman"):
    """Takipteki 'self' bölgesi: kendi barların, can barının üstünde '<cur>/<top>' yazısı. bar: barın doluluğu (0..1;
    verilmezse cur / top: etki altında bar yazıdan farklı gösterebilir)."""
    img = ortak.zemin(300, 100, tur, 2)
    ortak.hud_ciz(img, k=k, hp=(cur / float(top)) if bar is None else bar, mp=0.6, yazi=False, hp_renk=renk)
    txt = "%d/%d" % (cur, top)
    px = int(round(11 * k))
    x = int(round((27 + 193 / 2.0) * k)) - ortak.yazi_genisligi(txt, px) // 2
    ortak.oyun_yazisi(img, txt, x, int(round(36 * k)) - 1, px, (255, 255, 255))
    return np.ascontiguousarray(img[int(29 * k):int(73 * k) + 1, int(13 * k):int(254 * k) + 1])


def gri(fr):
    sb = detectors.SelfBars()
    return sb.number_image(fr) if sb.analyze(fr, 1) else None


rng = random.Random(7)
TOP = 2067
DEGERLER = [(rng.randint(0, TOP), TOP) for _ in range(60)] + [(rng.randint(0, 3534), 3534) for _ in range(40)]

print("1) okuyucu (çizilmiş yazı)")
sh = digits.Shadow(None, "deneme", None, primary=True)
g0 = gri(kare(1770, 2067))
s("can yazısının kesiti bulunur", g0 is not None and g0.ndim == 2 and g0.shape[1] >= 150, g0 is not None and g0.shape)
s("hiçbir şey öğrenmeden okumaz (hazır değil)", sh.read_hp(g0) is None and not sh.hp_ready())
ogr = 0
for cur, top in DEGERLER:
    if sh.hp_ready():
        break
    sh.hp(gri(kare(cur, top)), (cur, top))
    ogr += 1
s("on rakamı ve bölü işaretini %d okumada öğrenir" % ogr, sh.hp_ready() and ogr <= 40 and sh.summary()["ready"]["hp"] == 11, (ogr, sh.summary()["ready"]))
dogru, yanlis, emin_degil = 0, [], []
for cur, top in DEGERLER + [(0, 2034), (2067, 2067), (7, 9), (521, 521), (86, 521), (99999, 123456)]:
    v = sh.read_hp(gri(kare(cur, top)))
    dogru += v == (cur, top)
    if v is None:
        emin_degil.append((cur, top))
    elif v != (cur, top):
        yanlis.append(((cur, top), v))
s("öğrendikten sonra 106 yazının hiçbirini YANLIŞ okumaz; en az 100'ünü okur (kalanından emin değil: Tesseract'a kalır)",
  dogru >= 100 and not yanlis, (dogru, yanlis, emin_degil))
for renk in ("turuncu", "mor"):
    s("bar %s çizilse de (etki altında) yazı okunur" % renk, sh.read_hp(gri(kare(1513, 2067, renk=renk))) == (1513, 2067))
s("bar yazıdan farklı gösterse de (etki altında) yazı okunur", sh.read_hp(gri(kare(1513, 2067, bar=0.15))) == (1513, 2067))
bozuk = gri(kare(1513, 2067)).copy()
bozuk[:, 88:96] = 255                                       # yazının üstünden geçen parlak bir şey (imleç)
s("üstü örtülü yazıdan emin olmaz (None: Tesseract'a kalır)", sh.read_hp(bozuk) is None)
s("yazı yoksa okumaz", sh.read_hp(np.zeros((11, 193), np.uint8)) is None and sh.read_hp(np.full((11, 193), 40, np.uint8)) is None)
st = sh.summary()
s("sayaçlar: öğrenme okumaları ve şablon okumaları", st["hp"].get("learn", 0) == ogr and st["hp"].get("tpl", 0) >= 108 and st["conflicts"]["hp"] == 0, st["hp"])
r = digits.DigitReader()
s("yazım denetimi: 'sayı/sayı' değilse ya da şimdi > en çok ise okunmuş sayılmaz", r.RATIO_RE.match("0/2034") and r.RATIO_RE.match("1770/2067")
  and not r.RATIO_RE.match("01/2034") and not r.RATIO_RE.match("1770") and not r.RATIO_RE.match("/2067") and not r.RATIO_RE.match("17/0"))
TMP = ortak.gecici_klasor("kt_can_")
yol = os.path.join(TMP, "rakam_sablon.dat")
s("şekiller dosyaya yazılır ve geri okunur", digits.save(sh.reader, yol, "p1") and digits.load(yol, "p1").read_ratio(g0) == (1770, 2067))
s("başka bir görüntü düzeninin (çözünürlük / ölçek) dosyası kullanılmaz", digits.load(yol, "p2").read_ratio(g0) is None)
eski = digits.DigitReader()
eski.sets.pop("hp")                                         # 4.22'nin yazdığı dosya: 'hp' kümesi yok
import pickle, safeio
safeio.write(yol, pickle.dumps(dict(eski.dump(), profile="p1", saved=time.time()), protocol=4))
yeni = digits.load(yol, "p1")
s("4.22'nin dosyası (can şekilleri yok) sorunsuz okunur: can yazısı baştan öğrenilir", "hp" in yeni.sets and yeni.ready("hp") == 0)

print("2) takipçi")
saat = ortak._Saat(7000000.0)
tracker.time = saat
cagri = {"n": 0, "v": None}


def kur(primary=True, **cfg):
    tr = takipci(self_hp_threshold=20, hp_seconds=3, **cfg)
    tr.digits = digits.Shadow(None, "deneme", None, primary=primary)
    asil = tr.selfbars.numbers

    def sahte(fr, grey=None):                               # Tesseract yerine: doğru değeri döndürür, çağrıları sayar
        cagri["n"] += 1
        return cagri["v"]
    tr.selfbars.numbers = sahte
    return tr


def gez(tr, degerler, sn_basina=1.0, adim=0.25, **kw):
    """Her değer 'sn_basina' saniye ekranda kalır; işçi 'adim' saniyede bir bakar. Dönüş: Tesseract çağrısı sayısı."""
    n0 = cagri["n"]
    for cur, top in degerler:
        fr = kare(cur, top, **kw)
        cagri["v"] = (cur, top)
        for _ in range(int(round(sn_basina / adim))):
            saat.t += adim
            tr.process_self(fr)
    return cagri["n"] - n0


tr = kur()
n = gez(tr, [(1770, 2067)], sn_basina=60.0)
s("değişmeyen yazı bir kez okunur; 60 saniyede başka okuma yok (4.22: 15 okuma)", n == 1 and tr.me["cur"] == 1770 and tr.me["max"] == 2067, (n, tr.me))
s("... 'yazı aynı' bakışları sayılır", tr.me_num["ayni"] >= 200 and tr.me_num["tesseract"] == 1, dict(tr.me_num))
n = gez(tr, DEGERLER[:60], sn_basina=4.0)                   # 4 dakika: can sürekli değişiyor
s("öğrenme aşaması: Tesseract en çok 4 saniyede bir (4.22 ile aynı sıklık), okuyucu hazır olunca kesilir",
  tr.digits.hp_ready() and 5 <= n <= 45, (n, tr.digits.summary()["ready"]))
n = gez(tr, DEGERLER[60:] + DEGERLER[:20], sn_basina=1.0)   # 60 saniye, her saniye yeni değer
s("hazır olunca can her saniye değişse de Tesseract neredeyse hiç çağrılmaz (%d çağrı; 4.22: 15)" % n, n <= 3 and tr.me_num["sablon"] >= 55, (n, dict(tr.me_num)))
s("gösterilen değer ekrandaki son değerdir", (tr.me["cur"], tr.me["max"]) == DEGERLER[19], (tr.me["cur"], tr.me["max"], DEGERLER[19]))
olay = lambda parca: [o for o in tr.olaylar if parca in o[1]]
gez(tr, [(1900, 2067)], sn_basina=3.0)
d0, k0 = len(olay("CANIN DÜŞÜK")), len(olay("Canın düzeldi"))
n = gez(tr, [(310, 2067)], sn_basina=5.0)                   # can %15: bar da yazı da düşük
s("can düşük (bar ve yazı): CANIN DÜŞÜK uyarısı gelir, Tesseract'a gerek kalmaz", len(olay("CANIN DÜŞÜK")) == d0 + 1 and n == 0, (n, tr.olaylar[-2:]))
gez(tr, [(1900, 2067)], sn_basina=3.0)
s("can düzelince uyarı kalkar", len(olay("Canın düzeldi")) == k0 + 1 and not tr.state["selfhp"], tr.olaylar[-2:])
n = gez(tr, [(1850, 2067)], sn_basina=6.0, bar=0.10)        # etki altında: bar %10 gösteriyor, yazı %89
s("bar düşük gösterse de yazı öyle demiyorsa uyarı verilmez (yazı şablondan, Tesseract'sız)", len(olay("CANIN DÜŞÜK")) == d0 + 1 and n == 0, (n, tr.olaylar[-2:]))

tr = kur()                                                   # okuyucu henüz hiçbir şey bilmiyor
n = gez(tr, [(310, 2067)], sn_basina=5.0)
s("okuyucu hazır değilken düşük can: Tesseract'la doğrulanır (aynı yazı için tek çağrı; 4.22: her turda)", n == 1 and len(olay("CANIN DÜŞÜK")) == 1, (n, tr.olaylar))
tr = kur()
tr.ocr_tick()
core.OCR_STATS["launch"] += 1                                # bu turda Tesseract zaten çalıştı (mesaj kutusu)
n = gez(tr, [(1500, 2067)], sn_basina=0.25)
s("gösterim okuması Tesseract payına tabidir (bu turda yapılmaz)", n == 0 and tr.me["cur"] is None, (n, tr.me))
tr.ocr_tick()
n = gez(tr, [(310, 2067)], sn_basina=0.25)
core.OCR_STATS["launch"] += 1
n += gez(tr, [(311, 2067)], sn_basina=0.25)
s("düşük can doğrulaması payı beklemez", n == 2, n)

tr = kur(primary=False)                                      # 'digit_primary' kapalı: okuyucu yalnızca gölgede
n = gez(tr, DEGERLER[:40], sn_basina=4.0)
n2 = gez(tr, DEGERLER[40:60], sn_basina=4.0)
st = tr.digits.summary()["hp"]
s("gölgede (digit_primary kapalı) can 4.22'deki gibi Tesseract'la okunur; okuyucu öğrenir ve karşılaştırılır",
  n2 == 20 and st.get("same", 0) >= 15 and st.get("diff", 0) == 0 and st.get("tpl", 0) == 0, (n, n2, st))
tr = takipci(self_hp_threshold=20)                           # rakam okuyucu hiç bağlı değil (digit_shadow kapalı)
sayac = {"n": 0}
tr.selfbars.numbers = lambda fr, grey=None: (sayac.__setitem__("n", sayac["n"] + 1), (1500, 2067))[1]
for cur in (1500, 1500, 1500, 1501):
    for _ in range(20):
        saat.t += 0.25
        tr.process_self(kare(cur, 2067))
s("rakam okuyucu bağlı değilken de değişmeyen yazı yeniden okunmaz (15 saniyede 1 + değişince 1)", sayac["n"] == 2, sayac["n"])
sd = takipci().status_dict(True)["tesseract"]
s("durum.json: can yazısı sayaçları", "can_yazisi" in sd and isinstance(sd["can_yazisi"], dict), sd.get("can_yazisi"))
tracker.time = time

print("3) gerçek ekran görüntüleri")
D = os.path.join(ortak.VERI, "can_1")
if not os.path.isfile(os.path.join(D, "meta.json")):
    s.atla("testler/veri/can_1 yok (gerçek ekran görüntüsü kesitleri git'e girmez)")
    s.bitir()
meta = json.load(open(os.path.join(D, "meta.json"), encoding="utf-8"))
sh = digits.Shadow(None, "gercek", None, primary=True)
ayni = farkli = emin = ogrenme = 0
for o in meta["ornekler"]:
    fr = ortak.oku(os.path.join(D, o["dosya"]))
    g = gri(fr)
    if g is None:
        continue
    t = tuple(o["deger"])
    if sh.hp_ready():
        v = sh.read_hp(g)
        ayni += v == t
        emin += v is None
        farkli += v is not None and v != t
    else:
        ogrenme += 1
    sh.hp(g, t)
print("   öğrenme %d görüntü · sonra: %d aynı, %d farklı, %d emin değil" % (ogrenme, ayni, farkli, emin))
s("okuyucu ilk 30 görüntü içinde hazır olur", sh.hp_ready() and ogrenme <= 30, ogrenme)
s("hazır olduktan sonra Tesseract'la HİÇ çelişmez (iki arayüz ölçeği, JPEG kökenli görüntüler)", farkli == 0 and ayni >= 150, (ayni, farkli, emin))
s("emin olamadığı görüntüler azınlıktadır (%%10'un altında)", emin <= 0.1 * (ayni + emin), (emin, ayni))
s("çelişen etiket yok", sh.summary()["conflicts"]["hp"] == 0, sh.summary()["conflicts"])
s.bitir()
