# -*- coding: utf-8 -*-
"""5.2 — + seviyesini envanterden okuma.

Oyun drop satırında eşyanın + seviyesini yazmaz; seviye envanterde, slotun sol üst köşesinde görünür ('+4'). Benim drop
satırım sayıldığında envanterde TEK bir slot yeni dolduysa o slotun etiketi okunur ve dropa işlenir ('Composite Bow' ->
'Composite Bow (+4)'). Emin olunmayan her durumda hiçbir şey yapılmaz (varsayılan seviye kalır).
Etiket, oyunun tam renkleriyle maskelenip rakam kalıplarıyla birebir karşılaştırılır (detectors.read_grade).
Gerçek kayıt (testler/veri/seviye_kayit_1; depoda yok) varsa onunla da sınanır.
Dosyalara ve çalışan uygulamaya dokunmaz."""
import os, sys, json, glob, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci, panel, ekran_adi
import numpy as np
import cv2
import core, tracker, detectors

s_ = Sayac()
saat = ortak._Saat(1000000.0)
tracker.time = saat                                   # takipçinin gördüğü saat
BEYAZ, SARI, MOR = detectors.GRADE_COLORS
ESYA = (("Composite Bow", 5000, {}), ("Mirage Dagger", 400000, {"valuable": True}), ("Wings of Harpy", 100, {}))


def etiket(img, slot, yazi, renk=BEYAZ, cols=7, p=49, dx=0, dy=0):
    """Slotun sol üst köşesine oyundaki gibi '+N' yazar: '+' işaretinin yatay çizgisi tam renkte (7 piksel), dikey
    çizgisi başka tonda; rakamlar tam renkte, 8 satır; yazının arkası koyu."""
    r, c = divmod(slot, cols)
    x0, y0 = c * p + dx, r * p + dy
    img[y0 + 3:y0 + 17, x0 + 1:x0 + 32] = 0
    if yazi is None:
        return img
    ton = tuple(int(v * 0.8) for v in renk)
    img[y0 + 7:y0 + 14, x0 + 6] = ton
    img[y0 + 10, x0 + 3:x0 + 10] = renk
    x = x0 + 12
    for ch in yazi:
        for yy, row in enumerate(detectors.GRADE_DIGITS[ch]):
            for xx, v in enumerate(row):
                if v == "#":
                    img[y0 + 6 + yy, x + xx] = renk
        x += len(detectors.GRADE_DIGITS[ch][0]) + 1
    return img


def hucre(yazi=None, renk=BEYAZ, **kw):
    return etiket(np.full((49, 49, 3), 60, np.uint8), 0, yazi, renk, cols=1, **kw)


print("1) etiket okuyucu (yapay hücreler)")
s_("on rakamın hepsi, üç renkte okunur", all(detectors.read_grade(hucre(str(d), c)) == (d, "ok") for d in range(10) for c in (BEYAZ, SARI, MOR)),
   [(d, detectors.read_grade(hucre(str(d)))) for d in range(10) if detectors.read_grade(hucre(str(d))) != (d, "ok")])
s_("iki basamak (+10 ... +15) okunur; 15'ten büyük kabul edilmez", all(detectors.read_grade(hucre(str(d))) == (d, "ok") for d in range(10, 16))
   and detectors.read_grade(hucre("16"))[0] is None, [(d, detectors.read_grade(hucre(str(d)))) for d in (10, 11, 15, 16)])
s_("etiket yoksa 'yok'; boş / küçük görüntüde de", detectors.read_grade(hucre(None)) == (None, "yok") and detectors.read_grade(None) == (None, "yok")
   and detectors.read_grade(np.zeros((10, 10, 3), np.uint8)) == (None, "yok"))
s_("hücre bir piksel kaymış olsa da okunur", all(detectors.read_grade(hucre("7", dx=a, dy=b)) == (7, "ok") for a in (-1, 0, 1, 2) for b in (-1, 0, 1)))
h = hucre("7")
h[13, 16:18] = BEYAZ                                   # gerçek kayıt: beyaz simgenin iki pikseli rakamın kutusuna karışmış
s_("rakam kutusuna karışan birkaç simge pikseli okumayı bozmaz", detectors.read_grade(h) == (7, "ok"), detectors.read_grade(h))
h = hucre("5")
h[6:14, 17:24] = BEYAZ                                 # rakamın sağına bitişik beyaz simge
s_("sağına simge bitişmişse rakam yine okunur", detectors.read_grade(h) == (5, "ok"), detectors.read_grade(h))
h = hucre("4")
h[6:14, 12:18] = BEYAZ                                 # rakamın üstü kapalı (tam dolu kutu)
s_("rakam kalıba uymuyorsa 'tanınmadı' (yanlış değer uydurulmaz)", detectors.read_grade(h) == (None, "taninmadi"), detectors.read_grade(h))
buyuk = cv2.resize(hucre("4"), (54, 54), interpolation=cv2.INTER_LINEAR)
s_("başka arayüz ölçeğinde (54 piksellik slot) değer uydurulmaz", detectors.read_grade(buyuk)[0] is None, detectors.read_grade(buyuk))
tp = detectors._grade_templates()
s_("hiçbir rakam kalıbı bir başkasının alt kümesi değil (karışan pikselle başka rakam okunamaz)",
   not [(a, b) for a, ta in tp for b, tb in tp if a != b and ta.shape[1] <= tb.shape[1] and not (ta & ~tb[:, :ta.shape[1]]).any()])


def etiket_k(yazi, renk=BEYAZ, dx=0, dy=0):
    """Küçük yazıyla '+N' taşıyan hücre (5.4): '+' işareti 5x5 ve tümü tam renkte; rakamlar 7 satır, aralarında 2 piksel."""
    img = np.full((49, 49, 3), 60, np.uint8)
    img[3 + dy:17 + dy, 1 + dx:32 + dx] = 0
    img[10 + dy, 5 + dx:10 + dx] = renk
    img[8 + dy:13 + dy, 7 + dx] = renk
    x = 13 + dx
    for ch in yazi:
        for yy, row in enumerate(detectors.GRADE_DIGITS_S[ch]):
            for xx, v in enumerate(row):
                if v == "#":
                    img[7 + dy + yy, x + xx] = renk
        x += len(detectors.GRADE_DIGITS_S[ch][0]) + 2
    return img


print("1b) küçük yazı (5.4: oyunun yazı boyutu küçükken etiket 7 satır, '+' 5 piksel)")
rg = detectors.read_grade
s_("on rakamın hepsi, üç renkte okunur", all(rg(etiket_k(str(d), c)) == (d, "ok") for d in range(10) for c in (BEYAZ, SARI, MOR)),
   [(d, rg(etiket_k(str(d)))) for d in range(10) if rg(etiket_k(str(d))) != (d, "ok")])
s_("iki basamak (+10 ... +15) okunur; 15'ten büyük kabul edilmez", all(rg(etiket_k(str(d))) == (d, "ok") for d in range(10, 16))
   and rg(etiket_k("16"))[0] is None, [(d, rg(etiket_k(str(d)))) for d in (10, 11, 15, 16)])
s_("hücre bir piksel kaymış olsa da okunur", all(rg(etiket_k("7", dx=a, dy=b)) == (7, "ok") for a in (-1, 0, 1, 2) for b in (-1, 0, 1)))
h = etiket_k("6")
h[13, 17:19] = BEYAZ
s_("rakam kutusuna karışan birkaç simge pikseli okumayı bozmaz", rg(h) == (6, "ok"), rg(h))
h = etiket_k("4")
h[7:14, 13:19] = BEYAZ
s_("rakam kalıba uymuyorsa 'tanınmadı' (yanlış değer uydurulmaz)", rg(h) == (None, "taninmadi"), rg(h))
h = etiket_k("5")
h[10, 4] = BEYAZ                                       # yatay çizgi 6 piksel: bu yazının '+' işareti değil
s_("'+' işareti tam 5 piksel değilse etiket sayılmaz", rg(h) == (None, "yok"), rg(h))
def karisik(yazi, pikseller):
    h = etiket_k(yazi)
    for yy, xx in pikseller:                           # (rakam kutusunun sol üstü: satır 7, sütun 13)
        h[7 + yy, 13 + xx] = BEYAZ
    return rg(h)[0]


yanlis = [(y, p, karisik(y, p)) for y, p in (('0', ((0, 3), (2, 0), (2, 1), (2, 2))), ('3', ((1, 0), (2, 3), (3, 3), (5, 0))),
                                            ('3', ((2, 3), (4, 2), (5, 1), (6, 3))))]
s_("dört karışan piksel başka bir rakam okutmaz (incelemenin bulduğu üç durum: '0' -> 5, '3' -> 0, '3' -> 2)",
   all(v is None for _y, _p, v in yanlis), yanlis)
tps = detectors._grade_templates(True)
s_("küçük kalıpların hiçbiri bir başkasının alt kümesi değil",
   not [(a, b) for a, ta in tps for b, tb in tps if a != b and ta.shape[1] <= tb.shape[1] and not (ta & ~tb[:, :ta.shape[1]]).any()],
   [(a, b) for a, ta in tps for b, tb in tps if a != b and ta.shape[1] <= tb.shape[1] and not (ta & ~tb[:, :ta.shape[1]]).any()])
s_("büyük yazı eskisi gibi okunur (iki takım birbirine karışmaz)", all(rg(hucre(str(d))) == (d, "ok") for d in range(16)))
KUCUK = os.path.join(ortak.VERI, "seviye_kucuk_yazi")
if not os.path.exists(os.path.join(KUCUK, "arkadas_1440.png")):
    s_.atla("gerçek kayıt yok (testler/veri/seviye_kucuk_yazi)")
else:
    def izg(ad):
        g = cv2.imdecode(np.fromfile(os.path.join(KUCUK, ad), np.uint8), cv2.IMREAD_COLOR)
        return [rg(g[(i // 7) * 49:(i // 7) * 49 + 49, (i % 7) * 49:(i % 7) * 49 + 49])[0] for i in range(28)]
    o = izg("arkadas_1440.png")
    s_("gerçek kayıt, 2560x1440 (13.12.2026): dört etiketin dördü okunur, etiketsiz slotlara değer yazılmaz",
       o == [6, None, None, None, 6, 1, None, None, 1] + [None] * 19, o)
    o = izg("kendi_1080.png")
    s_("gerçek kayıt, 1920x1080 küçük yazı: 16 etiketin 16'sı (beyaz, sarı, mor; beyaz simgenin üstündeki dahil)",
       o == [6, 5, 5, 1, 7, 5, 1, 5, 6, 6, 7, 5, 1, 1, 5, 6] + [None] * 12, o)
    o = izg("kendi_1080_son.png")
    s_("aynı kaydın son karesi: yeni gelen eşyanın '+6'sı da okunur", o == [6, 5, 5, 1, 7, 5, 1, 5, 6, 6, 7, 5, 1, 1, 5, 6, 6] + [None] * 11, o)


# ------------------------------------------------------------------ takipçi
def kur(parti=True, esya=None, **kw):
    saat.t += 100.0
    tr = takipci(main="SilentArcher", items=esya or ESYA, **dict(dict(inv_enabled=True, gold_enabled=False), **kw))
    if parti:
        panel(tr, ["SilentArcher", "SamGG"], tekrar=4, now=saat.t)
    return tr


def bak(tr, dolu, etiketler=None, dt=0.0):
    """dt sn sonra envantere bakılır: 'dolu' slotlar dolu, etiketler = {slot: ('4', renk)}. İlk bakış iki kez yapılır
    (bir slotun dolması, en az iki bakıştır boş görüldüyse 'yeni eşya'dır)."""
    if tr._inv_cells is None and dt == 0.0:
        saat.t += 1.5
        tr.process_inventory(ortak.envanter_ciz(dolu=dolu))
        saat.t += 1.5
    saat.t += dt
    img = ortak.envanter_ciz(dolu=dolu)
    for i, (yazi, renk) in (etiketler or {}).items():
        etiket(img, i, yazi, renk)
    tr.process_inventory(img)


def satir(tr, text, dt=0.0):
    saat.t += dt
    tr.handle_line(text)


def bitir(tr, sn=8.0):
    saat.t += sn
    tr.check_timers(saat.t)
    return [d[2] for d in tr.snapshot()["drops"]], dict(tr.grade_stats)


print("2) benim dropum + tek yeni slot: seviye işlenir")
tr = kur()
bak(tr, (0, 1, 2))
s_("ön koşul: yapay envanter açık görülüyor, 3 slot dolu", tr.inv["visible"] and tr.inv["used"] == 3, dict(tr.inv))
satir(tr, "SilentArcher got Composite Bow", dt=0.4)
bak(tr, (0, 1, 2, 3), {3: ("4", BEYAZ)}, dt=0.9)
s_("karar hemen verilmez (pencereye başka satır / slot düşebilir)", [d[2] for d in tr.snapshot()["drops"]] == ["Composite Bow"] and not tr.grade_stats)
drops, st = bitir(tr)
s_("drop 'Composite Bow (+4)' olur; sayım o etikete taşınır", drops == ["Composite Bow (+4)"] and st == {"okundu": 1}
   and tr.snapshot()["items"]["SilentArcher"] == {"Composite Bow (+4)": 1}, (drops, st, dict(tr.snapshot()["items"])))
s_("okunan seviye motor için sıraya girer (fiyatı sorulsun)", tr.grade_new == [("Composite Bow", 4)], tr.grade_new)
tr = kur()
bak(tr, (0,))
bak(tr, (0, 1), {1: ("7", SARI)}, dt=1.0)               # slot önce doldu ...
satir(tr, "SilentArcher got Mirage Dagger", dt=1.2)     # ... satır sonra okundu
bak(tr, (0, 1), {1: ("7", SARI)}, dt=0.8)               # (satırdan sonra envantere bir kez daha bakıldı: başka slot dolmadı)
drops, st = bitir(tr)
s_("slot satırdan önce görülse de eşleşir (sarı '+7')", drops == ["Mirage Dagger (+7)"] and st == {"okundu": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, (0, 1), {1: ("1", MOR)}, dt=1.0)
drops, st = bitir(tr)
s_("okunan seviye varsayılanla aynıysa (+1) etiket değişmez", drops == ["Composite Bow"] and st == {"ayni": 1} and not tr.grade_new, (drops, st))

print("3) emin olunmayan durumlarda dokunulmaz")
tr = kur()
bak(tr, (0,))
satir(tr, "SilentArcher got Wings of Harpy", dt=0.3)    # istiflenen eşya: yeni slot açılmaz
bak(tr, (0,), dt=1.0)
drops, st = bitir(tr)
s_("yeni slot yoksa (istiflenen eşya) hiçbir şey yapılmaz", drops == ["Wings of Harpy"] and st == {}, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, (0, 1, 2), {1: ("4", BEYAZ), 2: ("6", BEYAZ)}, dt=1.0)
drops, st = bitir(tr)
s_("tek bakışta iki slot dolduysa belirsiz: dokunulmaz", drops == ["Composite Bow"] and st == {"belirsiz": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
satir(tr, "SilentArcher got Mirage Dagger", dt=0.4)
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=0.6)
drops, st = bitir(tr)
s_("pencerede iki dropum varsa belirsiz: ikisi de varsayılanda kalır", sorted(drops) == ["Composite Bow", "Mirage Dagger"] and st == {"belirsiz": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=1.0)               # eşyayı taşıdım / satın aldım: drop satırı yok
drops, st = bitir(tr)
s_("drop satırı olmadan dolan slot sayılmaz", drops == [] and st == {"dropsuz": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "SamGG got Composite Bow", dt=0.3)             # başka üyenin dropu: onun envanteri görünmez
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=1.0)
drops, st = bitir(tr)
s_("başka üyenin dropuna benim envanterimden seviye yazılmaz", drops == ["Composite Bow"] and st == {"dropsuz": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, (0, 1), dt=1.0)                                  # yeni slotta '+N' yok
drops, st = bitir(tr)
s_("yeni slotta etiket yoksa dokunulmaz", drops == ["Composite Bow"] and st == {"etiketsiz": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
saat.t += 1.0
img = etiket(ortak.envanter_ciz(dolu=(0, 1)), 1, "4")
img[49 * 0 + 6:49 * 0 + 14, 49 + 12:49 + 18] = BEYAZ     # rakam okunamaz hâlde
tr.process_inventory(img)
drops, st = bitir(tr)
s_("etiket tanınmadıysa dokunulmaz", drops == ["Composite Bow"] and st == {"taninmadi": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
saat.t += 1.0
tr.process_inventory(ortak.zemin(343, 196, "orman", tohum=3))      # envanter kapandı (bölgede oyun dünyası)
saat.t += 3.0
bak(tr, (0, 1), {1: ("4", BEYAZ)})                       # yeniden açıldı: dolu slotlar 'yeni doldu' sayılmaz
drops, st = bitir(tr)
s_("envanter kapalıyken düşen dropa, yeniden açılınca seviye yazılmaz", drops == ["Composite Bow"] and st == {}, (drops, st, dict(tr.inv)))
tr = kur()
bak(tr, (0, 1), {1: ("5", BEYAZ)})
saat.t += 1.5
tr.process_inventory(etiket(ortak.envanter_ciz(dolu=(0,)), 1, None))          # slot 1 tek bakışlığına boş göründü (üstü örtüldü)
satir(tr, "SilentArcher got Wings of Harpy", dt=0.3)     # o sırada slot açmayan bir drop
bak(tr, (0, 1), {1: ("5", BEYAZ)}, dt=1.0)               # slot 1 yeniden göründü: yeni eşya DEĞİL
drops, st = bitir(tr)
s_("tek bakışlık boş görünme 'yeni eşya' sayılmaz (eski eşyanın seviyesi başka dropa yazılmaz)", drops == ["Wings of Harpy"] and st == {}, (drops, st))
tr = kur(inv_grade=False)
bak(tr, (0,))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=1.0)
drops, st = bitir(tr)
s_("ayar kapalıysa hiçbir şey yapılmaz", drops == ["Composite Bow"] and st == {}, (drops, st))

print("3b) istiflenen eşya öğrenilir; taşınan eşya drop sayılmaz; çizim gerçek düzeni gösterir")


def gez(tr, dolu, etiketler=None, sn=24.0):
    """sn saniye boyunca 1,5 sn'de bir envantere bakılır ve zamanlayıcılar çalışır (uygulamanın olağan gidişi)."""
    for _ in range(int(sn / 1.5)):
        bak(tr, dolu, etiketler, dt=1.5)
        tr.check_timers(saat.t)


tr = kur()
bak(tr, (0,))
gez(tr, (0,), sn=3.0)                                    # (envanter bir süredir açık: ilk bakışlardaki drop öğrenilmez)
for n in range(3):                                       # envanter görünürken üç kez slot açmadan düştü
    if n == 2:
        s_("slot açmadan iki kez düşmek yetmez (üç kez gerekir)", not tr._grade_stack("Wings of Harpy"), dict(tr._grade_none))
    satir(tr, "SilentArcher got Wings of Harpy", dt=0.5)
    gez(tr, (0,))
s_("slot açmadan üç kez düşen eşya 'istiflenen' sayılır; hiç düşmemiş eşya sayılmaz", tr._grade_stack("Wings of Harpy")
   and not tr._grade_stack("Composite Bow"), (dict(tr._grade_none), dict(tr._grade_lab)))
satir(tr, "SilentArcher got Wings of Harpy", dt=0.3)
satir(tr, "SilentArcher got Composite Bow", dt=0.4)
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=0.8)
gez(tr, (0, 1), {1: ("4", BEYAZ)}, sn=9.0)
drops, st = [d[2] for d in tr.snapshot()["drops"]], dict(tr.grade_stats)
s_("pencerede istiflenen bir drop daha olsa da ekipmanın seviyesi işlenir (canlı denemede bu durum 'belirsiz' kalmıştı)",
   sorted(drops) == ["Composite Bow (+4)"] + ["Wings of Harpy"] * 4 and st == {"okundu": 1}, (drops, st))
satir(tr, "SilentArcher got Wings of Harpy", dt=0.4)
bak(tr, (0, 1, 2), {1: ("4", BEYAZ), 2: ("7", SARI)}, dt=0.8)     # depodan +7'lik bir eşya alındı (drop değil)
gez(tr, (0, 1, 2), {1: ("4", BEYAZ), 2: ("7", SARI)}, sn=9.0)
drops, st = [d[2] for d in tr.snapshot()["drops"]], dict(tr.grade_stats)
s_("istiflenen dropun yanında dolan etiketli slot ona yazılmaz", not any("Wings of Harpy (+" in d for d in drops) and st == {"okundu": 1, "dropsuz": 1}, (drops, st))
tr = kur()
bak(tr, (0, 1), {1: ("5", BEYAZ)})
gez(tr, (0, 1), {1: ("5", BEYAZ)}, sn=4.5)
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, (0, 5), {5: ("5", BEYAZ)}, dt=0.9)               # slot 1'deki eşya slot 5'e taşındı
drops, st = bitir(tr)
s_("çanta içinde taşınan eşya (bir slot boşaldı, biri doldu) drop sayılmaz", drops == ["Composite Bow"] and st == {"tasindi": 1}, (drops, st))
tr = kur()
bak(tr, (0, 1, 2, 3, 4), {0: ("6", SARI), 3: ("1", MOR)})
gez(tr, (0, 1), {0: ("6", SARI)}, sn=9.0)                # üç eşya depoya (VIP çanta) atıldı: slotlar boşaldı
satir(tr, "SilentArcher got Composite Bow", dt=0.5)      # sonra yeni bir eşya düştü, boşalan slota girdi
bak(tr, (0, 1, 2), {0: ("6", SARI), 2: ("7", BEYAZ)}, dt=0.9)
drops, st = bitir(tr)
s_("çantada yer açıldıktan sonra da olağan çalışır: boşalma olay değildir, yeni drop boşalan slotta okunur",
   drops == ["Composite Bow (+7)"] and st == {"okundu": 1}, (drops, st))
tr = kur()                                               # canlı oturum 11.12.2026 22:44: eşyalar VIP çantaya atılırken ekipman düştü
bak(tr, (0, 1, 2, 3, 4, 5), {i: ("1", BEYAZ) for i in range(6)})
gez(tr, (0, 1, 2, 3, 4, 5), {i: ("1", BEYAZ) for i in range(6)}, sn=6.0)
for n in range(3):                                       # her seferinde: bir slot boşalır, düşen eşya az önce boşalan slota girer
    kalan = tuple(range(5 - n))
    bak(tr, kalan, {i: ("1", BEYAZ) for i in kalan}, dt=1.5)
    satir(tr, "SilentArcher got Composite Bow", dt=0.4)
    bak(tr, kalan + (5 - n,), {i: ("1", BEYAZ) for i in kalan + (5 - n,)}, dt=0.4)
    gez(tr, kalan + (5 - n,), {i: ("1", BEYAZ) for i in kalan + (5 - n,)}, sn=24.0)
    kalan = None
s_("çanta karıştırılırken düşen ekipman 'istiflenen' diye öğrenilmez (yoksa seviyesi bir daha hiç okunmazdı)",
   not tr._grade_stack("Composite Bow") and not tr._grade_none["Composite Bow"], (dict(tr._grade_none), dict(tr.grade_stats)))
dolu = (0, 1, 2, 3, 4, 5)
gez(tr, dolu, {i: ("1", BEYAZ) for i in dolu}, sn=45.0)
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, dolu + (9,), {**{i: ("1", BEYAZ) for i in dolu}, 9: ("8", SARI)}, dt=0.8)
drops, st = bitir(tr)
s_("sonraki olağan dropta seviyesi okunur", drops.count("Composite Bow (+8)") == 1 and st.get("okundu") == 1, (drops, st))
tr = kur()
bak(tr, (0, 3, 27), {0: ("6", SARI), 3: ("1", MOR)})
inv = tr.snapshot()["inv"]
s_("çizim için gerçek düzen: hangi slot dolu ve köşesindeki seviye", [i for i, c in enumerate(inv["cells"]) if c] == [0, 3, 27]
   and (inv["lv"][0], inv["lv"][3], inv["lv"][27], inv["lv"][1]) == (6, 1, None, None), (inv.get("cells"), inv.get("lv")))
try:
    yazi = json.dumps(inv)
except Exception as e:
    yazi = "HATA: %r" % (e,)
s_("düzen bilgisi arayüze gönderilebilir (JSON'a çevrilir; yalın bool / int)", not yazi.startswith("HATA")
   and all(type(c) is bool for c in inv["cells"]) and all(v is None or type(v) is int for v in inv["lv"]), yazi[:160])
tr = kur(inv_grade=False)
bak(tr, (0, 3, 27), {0: ("6", SARI), 3: ("1", MOR)})
inv = tr.snapshot()["inv"]
s_("seviye okuma kapalıyken de düzen çizilir (köşe yazısı olmadan)", [i for i, c in enumerate(inv["cells"]) if c] == [0, 3, 27]
   and not inv.get("lv"), (inv.get("cells"), inv.get("lv")))

print("3c) bağımsız gözden geçirmenin bulduğu durumlar (11.12.2026): yanlış dropa seviye yazılmaz")
ZIRH = ESYA + (("Plate Armor", 10, {"junk": True}),)
tr = kur(esya=ZIRH)
bak(tr, (0,))
satir(tr, "SilentArcher got Wings of Harpy", dt=0.3)     # istiflenen eşya (henüz öğrenilmedi): slot açmaz
satir(tr, "SilentArcher got Plate Armor", dt=0.1)        # 'Değersiz' işaretli zırh: akışta görünmez ama slot açar (+5)
bak(tr, (0, 1), {1: ("5", BEYAZ)}, dt=0.9)
drops, st = bitir(tr)
s_("değersiz eşyanın slotu aynı anda düşen başka dropa yazılmaz", drops == ["Wings of Harpy"] and st == {"belirsiz": 1}, (drops, st))
tr = kur(esya=ZIRH)
bak(tr, (0,))
satir(tr, "SilentArcher got Plate Armor", dt=0.3)
bak(tr, (0, 1), {1: ("5", BEYAZ)}, dt=0.9)
drops, st = bitir(tr)
s_("değersiz eşya tek başına: slot onun sayılır, hiçbir şey yazılmaz", drops == [] and st == {"sayilmayan": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "SilentArcher got Wings of Harpy", dt=0.3)
satir(tr, "SilentArcher got Iron Bardiche", dt=0.1)      # listede olmayan eşya
bak(tr, (0, 1), {1: ("5", BEYAZ)}, dt=0.9)
drops, st = bitir(tr)
s_("listede olmayan eşyanın slotu başka dropa yazılmaz", not any("(+" in d for d in drops) and "okundu" not in st and "ayni" not in st, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "Picked up Composite Bow", dt=0.3)             # 'KafamDuman got ...' satırı okunamadı / başkasına yazıldı
satir(tr, "SilentArcher got Wings of Harpy", dt=0.2)
bak(tr, (0, 1), {1: ("5", BEYAZ)}, dt=0.9)
drops, st = bitir(tr)
s_("'Picked up X' satırı tek başına da yer tutar: slotu, o sırada düşen başka dropa yazılmaz",
   not any("(+" in d for d in drops) and st == {"belirsiz": 1}, (drops, st))
for sira, ad in ((("Picked up Composite Bow", "SilentArcher got Composite Bow"), "önce 'Picked up', sonra 'got'"),
                 (("SilentArcher got Composite Bow", "Picked up Composite Bow"), "önce 'got', sonra 'Picked up'")):
    tr = kur()
    bak(tr, (0,))
    satir(tr, sira[0], dt=0.3)
    satir(tr, sira[1], dt=0.05)
    bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=0.9)
    drops, st = bitir(tr)
    s_("partide iki satır tek kayıt olur ve seviye işlenir (%s)" % ad, drops == ["Composite Bow (+4)"] and st == {"okundu": 1}, (drops, st))
tr = kur()
bak(tr, (0, 2), {2: ("7", BEYAZ)})
gez(tr, (0, 2), {2: ("7", BEYAZ)}, sn=4.5)
satir(tr, "SilentArcher got Composite Bow", dt=0.6)      # +7'lik eşya slot 2'den 20'ye taşındı; yeni (+1) eşya 2'ye girdi
bak(tr, (0, 2, 20), {2: ("1", BEYAZ), 20: ("7", BEYAZ)}, dt=0.7)
drops, st = bitir(tr)
s_("taşınan eşyanın boşalttığı yere iki bakış arasında drop girerse (hiç boş slot görülmez) yine 'taşındı' sayılır",
   drops == ["Composite Bow"] and st == {"tasindi": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
for _ in range(3):
    bak(tr, (0,), dt=3.6)                                # yavaş bilgisayar: bakışlar 3,6 sn aralıklı
satir(tr, "SilentArcher got Composite Bow", dt=0.2)      # slot 12'ye giren asıl eşya (bakıştan 3,4 sn önce)
satir(tr, "SilentArcher got Wings of Harpy", dt=2.2)
bak(tr, (0, 12), {12: ("4", BEYAZ)}, dt=1.2)
drops, st = bitir(tr, 9.0)
s_("bakışlar seyrekken slotun asıl satırı pencerenin dışında kalmaz (sonraki satıra yazılmaz)",
   not any("Wings of Harpy (+" in d for d in drops) and st == {"belirsiz": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
gez(tr, (0,), sn=3.0)
tr.pause()
saat.t += 3.0                                            # duraklamadayken slot 5 doldu (satırı sayılmadı)
tr.resume()
satir(tr, "SilentArcher got Wings of Harpy", dt=0.3)
bak(tr, (0, 5), {5: ("6", BEYAZ)}, dt=0.5)
drops, st = bitir(tr)
s_("duraklamada dolan slot, devam edince düşen dropa yazılmaz", not any("(+" in d for d in drops) and st == {}, (drops, st))
tr = kur()
bak(tr, (0,))
gez(tr, (0,), sn=3.0)
satir(tr, "SilentArcher got Composite Bow", dt=0.5)      # bir kez slot açmadan düştü (ör. yeni boşalan slota girdi)
gez(tr, (0,), sn=24.0)
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=0.8)
gez(tr, (0, 1), {1: ("4", BEYAZ)}, sn=24.0)
drops, st = [d[2] for d in tr.snapshot()["drops"]], dict(tr.grade_stats)
s_("daha önce slot açmadan düşmüş eşyaya ilk etiketli eşleşmede yazılmaz (şüpheli)", not any("(+" in d for d in drops)
   and st == {"supheli": 1}, (drops, st))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, (0, 1, 2), {1: ("4", BEYAZ), 2: ("6", SARI)}, dt=0.8)
drops, st = bitir(tr)
s_("ikinci etiketli eşleşmede ekipman olduğu anlaşılır ve yazılır", drops.count("Composite Bow (+6)") == 1
   and st == {"supheli": 1, "okundu": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
tr.mains.append(tr._owner("SamGG")[0])                   # oturumun önceki karakteri: şimdi başka bilgisayarda oynuyor
satir(tr, "SamGG got Composite Bow", dt=0.3)
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=0.9)
drops, st = bitir(tr)
s_("oturumun önceki karakterinin dropu aday olmaz (çantası bu ekranda değil)", not any("(+" in d for d in drops)
   and st == {"dropsuz": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=0.9)
tr.cfg["inv_grade"] = False                              # karar verilmeden ayar kapatıldı
drops, st = bitir(tr)
s_("ayar kapatılınca bekleyen eşleşme işlenmez", drops == ["Composite Bow"] and st == {}, (drops, st))
tr = kur(parti=False)
bak(tr, (0,))
satir(tr, "Picked up Wings of Harpy", dt=0.5)
bak(tr, (0, 9), {9: ("5", BEYAZ)}, dt=2.0)               # slot 9: az sonra satırı görülecek Mirage Dagger
satir(tr, "Picked up Mirage Dagger", dt=0.3)
saat.t += 1.8
tr._flush_pending(saat.t)                                # Harpy sayıldı; sonra görüntü kesildi: Dagger sayılamadı
drops, st = bitir(tr)
s_("tek başına oyunda sayılması geciken eşyanın slotu başka dropa yazılmaz", not any("(+" in d for d in drops)
   and "okundu" not in st, (drops, st))
tr = kur()
bak(tr, (0,))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=0.9)
bitir(tr)
yeni = kur()
yeni.load_state(tr.dump_state(), note=False)
s_("sayaçlar 'oturuma devam' ile korunur", dict(yeni.grade_stats) == {"okundu": 1} and tr.snapshot()["inv"].get("cols") == 7,
   (dict(yeni.grade_stats), tr.snapshot()["inv"].get("cols")))
on = hucre("10")
on[7:10, 18:20] = BEYAZ                                  # ikinci rakamın içine 6 fazladan piksel: okunamaz
s_("'+1x'in ikinci rakamı okunamazsa '+1' diye uydurulmaz", detectors.read_grade(on) == (None, "taninmadi"), detectors.read_grade(on))
on = hucre("10")
on[9, 16] = BEYAZ                                        # iki rakam arasındaki boşluk kapanmış
s_("iki rakam bitişikse de uydurulmaz", detectors.read_grade(on) == (None, "taninmadi"), detectors.read_grade(on))

print("3d) ikinci doğrulamanın bulduğu durumlar (12.12.2026)")
tr = kur()
tr.itemdb.items["Wings of Harpy"]["ng"] = 1              # pazarda + eki olmayan eşya (piyasa sorgusu işaretler)
bak(tr, (0,))
satir(tr, "SilentArcher got Wings of Harpy", dt=0.3)     # oturumdaki İLK satırı; o sırada depodan +7'lik eşya alındı
bak(tr, (0, 1), {1: ("7", SARI)}, dt=0.9)
drops, st = bitir(tr)
s_("+ seviyesi taşımadığı bilinen eşyaya ilk dropunda da yazılmaz", drops == ["Wings of Harpy"] and st == {"seviyesiz": 1}, (drops, st))
tr = kur()
tr._grade_lab["Wings of Harpy"], tr._grade_none["Wings of Harpy"] = 1, 5
s_("tek bir yanlış eşleşme öğrenmeyi kalıcı durdurmaz: eşik yükselir (5 yetmez, 6 yeter)", not tr._grade_stack("Wings of Harpy"),
   dict(tr._grade_none))
tr._grade_none["Wings of Harpy"] = 6
s_("... altıncı slotsuz dropta yine 'istiflenen' sayılır", tr._grade_stack("Wings of Harpy") and not tr._grade_stack("Composite Bow"))
tr = kur()
bak(tr, (0,))
gez(tr, (0,), sn=3.0)
satir(tr, "SilentArcher got Composite Bow", dt=0.5)      # +7 yay slot 1'e girdi
bak(tr, (0, 1), {1: ("7", BEYAZ)}, dt=0.5)
bak(tr, (0, 1), {1: ("7", BEYAZ)}, dt=2.0)
satir(tr, "SilentArcher got Mirage Dagger", dt=1.5)      # yay 20'ye taşındı; yeni (+1) hançer slot 1'e girdi
bak(tr, (0, 1, 20), {1: ("1", BEYAZ), 20: ("7", BEYAZ)}, dt=0.5)
drops, st = bitir(tr, 9.0)
s_("yeni düşen eşya hemen taşınıp yerine başka drop girerse taşınanın seviyesi ona yazılmaz",
   not any("Mirage Dagger (+" in d for d in drops), (drops, st))
tr = kur()
saat.t += 1.5
tr.process_inventory(ortak.envanter_ciz(dolu=(0,)))      # envanter yeni açıldı (ilk bakış)
satir(tr, "SilentArcher got Composite Bow", dt=2.0)
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=0.05)              # ikinci bakış: slot dolu ama yalnızca bir kez boş görülmüştü
gez(tr, (0, 1), {1: ("4", BEYAZ)}, sn=24.0)
s_("envanter yeni açılmışken düşen ekipman 'slot açmadan düştü' diye öğrenilmez", not tr._grade_none["Composite Bow"],
   (dict(tr._grade_none), dict(tr.grade_stats)))
tr = kur(esya=ESYA + (("Bezoar", 5, {"junk": True}),))
bak(tr, (0,))
gez(tr, (0,), sn=3.0)
satir(tr, "SilentArcher got Bezoar", dt=0.5)             # değersiz istiflenen eşya: slot açmadan düştü
gez(tr, (0,), sn=24.0)
satir(tr, "SilentArcher got Bezoar", dt=0.3)             # bu kez yanında (drop olmayan) etiketli bir slot doldu
bak(tr, (0, 1), {1: ("7", BEYAZ)}, dt=0.8)
drops, st = bitir(tr)
s_("değersiz istiflenen eşyada tek rastlantı öğrenmeyi durdurmaz", st == {"sayilmayan": 1} and not tr._grade_lab["Bezoar"]
   and tr._grade_sus["Bezoar"] == 1 and tr._grade_none["Bezoar"] == 1, (st, dict(tr._grade_none), dict(tr._grade_lab), dict(tr._grade_sus)))
tr = kur(fps=1)                                          # okuma hızı 1 kare/sn: envantere 6 sn'de bir bakılır
bak(tr, (0,))
for _ in range(2):
    bak(tr, (0,), dt=6.1)
satir(tr, "SilentArcher got Composite Bow", dt=4.0)
bak(tr, (0, 1), {1: ("4", BEYAZ)}, dt=2.1)
drops, st = bitir(tr, 9.0)
s_("okuma hızı 1 kare/sn iken de seviye okunur", drops == ["Composite Bow (+4)"] and st == {"okundu": 1}, (drops, st))
tr = kur()
tr._grade_none["Wings of Harpy"] = 3
yeni = kur()
yeni.load_state(tr.dump_state(), note=False)
s_("öğrenilen istiflenen eşyalar 'oturuma devam' ile korunur", yeni._grade_stack("Wings of Harpy"), dict(yeni._grade_none))

print("3e) üçüncü incelemenin bulduğu durumlar (12.12.2026)")
tr = kur()
bak(tr, (0,))
gez(tr, (0,), sn=3.0)
satir(tr, "SilentArcher got Mirage Dagger", dt=0.4)      # slot 1'e girdi
bak(tr, (0, 1), {1: ("3", BEYAZ)}, dt=1.6)
satir(tr, "SilentArcher got Wings of Harpy", dt=1.5)     # slot açmadı (henüz öğrenilmemiş istiflenen eşya)
bak(tr, (0, 1), {1: ("3", BEYAZ)}, dt=0.5)
satir(tr, "SilentArcher got Composite Bow", dt=0.5)      # slot 2'ye girdi: penceresi hançerinkiyle Harpy üzerinden çakışır
bak(tr, (0, 1, 2), {1: ("3", BEYAZ), 2: ("6", BEYAZ)}, dt=1.5)
gez(tr, (0, 1, 2), {1: ("3", BEYAZ), 2: ("6", BEYAZ)}, sn=36.0)
s_("belirsiz pencerede slotu iptal edilen ekipman 'slot açmadan düştü' diye öğrenilmez", not tr._grade_none["Composite Bow"]
   and dict(tr.grade_stats) == {"belirsiz": 1}, (dict(tr._grade_none), dict(tr.grade_stats)))
satir(tr, "SilentArcher got Composite Bow", dt=0.3)
bak(tr, (0, 1, 2, 3), {1: ("3", BEYAZ), 2: ("6", BEYAZ), 3: ("7", BEYAZ)}, dt=0.8)
gez(tr, (0, 1, 2, 3), {1: ("3", BEYAZ), 2: ("6", BEYAZ), 3: ("7", BEYAZ)}, sn=9.0)
drops, st = [d[2] for d in tr.snapshot()["drops"]], dict(tr.grade_stats)
s_("... sonraki yay olağan okunur (şüpheli sayılmaz)", drops.count("Composite Bow (+7)") == 1 and st == {"belirsiz": 1, "okundu": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
gez(tr, (0,), sn=6.0)
bak(tr, (0, 1), {1: ("8", BEYAZ)}, dt=1.5)               # VIP çantadan +8'lik eşya alındı (satırı yok)
satir(tr, "Picked up Composite Bow", dt=1.2)             # hemen ardından (+1) yay düştü; slot 2'ye girdi ...
satir(tr, "SilentArcher got Composite Bow")
saat.t += 0.8
tr.process_inventory(ortak.zemin(343, 196, "orman", tohum=3))      # ... ama slotu görülmeden envanter kapandı
for _ in range(8):
    saat.t += 1.5
    tr.process_inventory(ortak.zemin(343, 196, "orman", tohum=3))
    tr.check_timers(saat.t)
drops, st = [d[2] for d in tr.snapshot()["drops"]], dict(tr.grade_stats)
s_("dropun kendi slotu görülmeden envanter kapanırsa az önce dolan başka slotun seviyesi ona yazılmaz",
   drops == ["Composite Bow"] and st == {"belirsiz": 1}, (drops, st))
tr = kur()
bak(tr, (0,))
gez(tr, (0,), sn=6.0)
bak(tr, (0, 1), {1: ("8", BEYAZ)}, dt=1.5)
satir(tr, "SilentArcher got Composite Bow", dt=1.2)
saat.t += 0.5
tr.pause()                                               # slot 2 görülmeden takip duraklatıldı
saat.t += 30.0
tr.resume()
bak(tr, (0, 1, 2), {1: ("8", BEYAZ), 2: ("1", BEYAZ)}, dt=0.5)
drops, st = bitir(tr)
s_("... takip duraklatılırsa da yazılmaz", drops == ["Composite Bow"] and "okundu" not in st, (drops, st))
tr = kur(esya=ESYA + (("Kekuri Ring", 900000, {"valuable": True}),))
tr.itemdb.items["Kekuri Ring"]["ng"] = 1                 # pazarda yalnızca düz adlı (+0) ilanı var: 'seviyesiz' işaretlenmiş
bak(tr, (0,))
satir(tr, "SilentArcher got Kekuri Ring", dt=0.3)
satir(tr, "SilentArcher got Wings of Harpy", dt=0.2)
bak(tr, (0, 1), {1: ("0", BEYAZ)}, dt=0.8)               # yüzüğün slotunda '+0' yazıyor
drops, st = bitir(tr)
s_("'+0' etiketi, 'seviyesiz' sayılan eşyanın yanındaki dropa yazılmaz (belirsiz kalır)",
   sorted(drops) == ["Kekuri Ring", "Wings of Harpy"] and st == {"belirsiz": 1}, (drops, st))
tr = kur(esya=ESYA + (("Blessed Upgrade Scroll", 300000, {}),))
tr.itemdb.items["Blessed Upgrade Scroll"]["ng"] = 1
bak(tr, (0,))
satir(tr, "SilentArcher got Blessed Upgrade Scroll", dt=0.3)
satir(tr, "SilentArcher got Composite Bow", dt=0.2)
bak(tr, (0, 1), {1: ("5", BEYAZ)}, dt=0.8)
drops, st = bitir(tr)
s_("... seviyesiz eşyayla aynı anda düşen ekipman yine okunur", "Composite Bow (+5)" in drops and st == {"okundu": 1}, (drops, st))

print("4) solo oyun: 'Picked up X' satırı (drop birkaç saniye sonra sayılır)")
tr = kur(parti=False)
bak(tr, (0,))
satir(tr, "Picked up Composite Bow", dt=0.3)
bak(tr, (0, 1), {1: ("5", BEYAZ)}, dt=0.9)
saat.t += tracker.Tracker.PICKUP_WINDOW + 0.2
tr._flush_pending(saat.t)                                # (işçi her turda çağırır: 'got' satırı gelmedi, eşya bana yazılır)
drops, st = bitir(tr)
s_("soloda da eşleşir: satırın GÖRÜLDÜĞÜ an esas alınır", drops == ["Composite Bow (+5)"] and st == {"okundu": 1}, (drops, st))

print("5) durum dosyası ve ayar")
s_("durum.json'da sayaçlar", tr.status_dict(True)["seviye"] == {"okundu": 1}, tr.status_dict(True).get("seviye"))
s_("ayar varsayılan olarak açık", core.DEFAULT_CONFIG.get("inv_grade") is True)

print("6) gerçek kayıt (10.12.2026; bu bilgisayarda varsa)")
KAYIT = os.path.join(ortak.VERI, "seviye_kayit_1")
if not os.path.exists(os.path.join(KAYIT, "index.jsonl")):
    s_.atla("gerçek kayıt yok (testler/veri/seviye_kayit_1)")
else:
    B = json.load(open(os.path.join(KAYIT, "bolgeler.json"), encoding="utf-8"))
    E, inv = B["envanter_kesit"], B["inventory"]
    ox, oy, gw, gh = inv[0] - E[0], inv[1] - E[1], inv[2] - inv[0], inv[3] - inv[1]
    izgara = lambda f: cv2.imread(os.path.join(KAYIT, f))[oy:oy + gh, ox:ox + gw]
    kare = izgara("e000001.png")
    okunan = [detectors.read_grade(kare[(i // 7) * 49:(i // 7) * 49 + 49, (i % 7) * 49:(i % 7) * 49 + 49])[0] for i in range(28)]
    s_("ilk karedeki 12 etiketin hepsi doğru okunur (beyaz, sarı, mor; beyaz simgenin üstündeki '+7' dahil)",
       okunan == [1, 1, 1, 1, 5, 4, 5, 1, 1, 7, 7, 5] + [None] * 16, okunan)
    idx = [json.loads(l) for l in open(os.path.join(KAYIT, "index.jsonl"), encoding="utf-8") if l.strip()]
    env = [(r["t"], r["env"]) for r in idx if r.get("env")]
    rd = detectors.InventoryReader(7, 4)
    t_dolu, once = None, None
    for t, f in env:                                     # slot 12'nin dolduğu an (Composite Bow, 22:14:03)
        c = rd.read(izgara(f))
        if c.get("visible"):
            if once is not None and c["cells"][12] and not once[12]:
                t_dolu = t
                break
            once = c["cells"]
    tr = takipci(main="KafamDuman", items=(("Composite Bow", 5000, {}),), inv_enabled=True, gold_enabled=False)
    saat.t = env[0][0]
    panel(tr, ["KafamDuman", "PressBoss"], tekrar=4, now=saat.t)
    verildi = False
    for t, f in env:
        if t_dolu is None or not (t_dolu - 45 <= t <= t_dolu + 20):
            continue
        saat.t = t
        if not verildi and t >= t_dolu + 0.1:            # uygulama satırı slot dolduktan 0,1 sn sonra saymıştı
            verildi = True
            tr.handle_line("KafamDuman got Composite Bow")
        tr.process_inventory(izgara(f))
        tr.check_timers(saat.t)
    drops, st = bitir(tr, 10.0)
    s_("kayıt yeniden oynatılınca drop 'Composite Bow (+4)' olur; başka hiçbir şey işlenmez", t_dolu is not None and drops == ["Composite Bow (+4)"]
       and st == {"okundu": 1}, (t_dolu, drops, st))
    tr = takipci(main="KafamDuman", inv_enabled=True, gold_enabled=False)
    saat.t = env[0][0]
    tr.process_inventory(kare)
    inv = tr.snapshot()["inv"]
    gercek = rd.read(kare)
    s_("çizime giden düzen gerçek envanterle aynıdır (ilk kare: dolu slotlar ve köşe yazıları)", inv.get("cells") == [bool(c) for c in gercek["cells"]]
       and inv.get("lv") == okunan and inv["used"] == sum(inv["cells"]), (inv.get("cells"), inv.get("lv")))
    t0 = time.perf_counter()
    for _ in range(40):
        saat.t += 1.5
        tr.process_inventory(kare)
    ms = (time.perf_counter() - t0) * 1000 / 40
    s_("her bakışta bütün etiketleri okumak uygulamayı yavaşlatmaz (bakış başına %.1f ms)" % ms, ms < 25, ms)
s_.bitir()
