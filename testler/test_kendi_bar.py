# -*- coding: utf-8 -*-
"""Kendi can / mana barının bulunması ve ölçülmesi (detectors.SelfBars, autodetect.find_self) — çizilmiş görüntülerle.

4.17'ye kadar barlar: mana düşükken (20 pikselden kısa bar), arka plan mavimsi / mor gökyüzüyken ve can barı mor
çizildiğinde bulunamıyor ya da yanlış ölçülüyordu; 'Otomatik bul' o zaman arayüz ölçeğini 1.0 sayıp mesaj kutusunu
yanlış yere koyuyordu. Gerçek görüntü gerektirmez (gerçek görüntülerle ölçüm: test_gercek_goruntu.py)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import Sayac, hud_ciz, zemin, tesseract_var
import numpy as np, cv2
import core, detectors, autodetect

s_ = Sayac()


def bul(k=1.0, tur="orman", W=640, H=260, **kw):
    img = hud_ciz(zemin(W, H, tur), k=k, **kw)
    sb = detectors.SelfBars()
    r = sb.analyze(img, 1, home=True)
    return sb, (r[0] if r else None), img


print("1) farklı arayüz ölçeklerinde barlar yerinde bulunur, ölçek doğru ölçülür")
for k in (0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.8):
    sb, r, _img = bul(k=k, hp=0.83, mp=0.61)
    ok = r is not None and abs(sb.scale() - k) <= 0.02 and abs(r["pct"] - 83) <= 2.5 and abs(r["mp"] - 61) <= 2.5
    s_("ölçek x%.2f: bulundu, ölçek ve doluluk doğru" % k, ok, r and (round(sb.scale(), 3), round(r["pct"], 1), round(r["mp"], 1)))

print("2) doluluk: düşük mana, düşük can, boş barlar")
for hp, mp, ad in ((0.9, 0.03, "mana %3 (6 piksellik bar)"), (0.9, 0.0, "mana 0 (can barından bulunur)"), (0.0, 0.5, "can 0 (ölü)"),
                   (0.02, 0.02, "ikisi de %2"), (1.0, 1.0, "ikisi de dolu")):
    sb, r, _img = bul(k=1.1, hp=hp, mp=mp)
    ok = r is not None and abs(r["pct"] - hp * 100) <= 2.5 and abs(r["mp"] - mp * 100) <= 2.5 and abs(sb.scale() - 1.1) <= 0.02
    s_(ad, ok, r and (round(r["pct"], 1), round(r["mp"], 1), round(sb.scale(), 3)))
sb = detectors.SelfBars()
crop = lambda img: np.ascontiguousarray(img[32:80, 14:280])            # takipteki dar 'self' bölgesi gibi
a = sb.analyze(crop(hud_ciz(zemin(640, 260), hp=0.5, mp=0.4)), 1)
b = sb.analyze(crop(hud_ciz(zemin(640, 260), hp=0.0, mp=0.0)), 1)
s_("iki bar da boşalınca (can 0, mana 0) yuvalar son görüldükleri yerde tanınır: can %0", bool(a) and bool(b) and b[0]["pct"] == 0.0 and not b[0]["bar"], (a, b))
c = sb.analyze(crop(zemin(640, 260, "gece")), 1)
s_("pencere yoksa (koyu sahne) 'boş bar' sanılmaz", c == [], c)

print("3) arka plan: mavimsi gök, gece, kar")
for tur in ("gok", "gece", "kar", "orman"):
    for mp in (0.9, 0.05):
        sb, r, _img = bul(k=1.0, tur=tur, hp=0.7, mp=mp)
        s_("zemin '%s', mana %%%d" % (tur, mp * 100), r is not None and abs(sb.scale() - 1.0) <= 0.02 and abs(r["pct"] - 70) <= 2.5, r and (round(sb.scale(), 3), round(r["pct"], 1)))
sb = detectors.SelfBars()
s_("yalnızca gökyüzü (pencere yok): bar BULUNMAZ", sb.analyze(zemin(640, 260, "gok"), 1, home=True) == [])
s_("ölçek de ölçülmez (yanlış ölçek, bölgeleri kaydırırdı)", autodetect.ui_scale(zemin(1920, 1080, "gok")) is None)

print("4) can barının rengi: kırmızı, turuncu, mor (etki altında)")
for renk in ("kirmizi", "turuncu", "mor"):
    sb, r, _img = bul(k=1.0, hp=0.95, mp=0.8, hp_renk=renk)
    s_("%s bar %%95 ölçülür (yazının arkasında da sürer)" % renk, r is not None and abs(r["pct"] - 95) <= 2.5, r and round(r["pct"], 1))

print("5) barlar yerinde değilse (başka pencere / kaymış görüntü) 'home' denetimi reddeder")
img = zemin(900, 500)
img[150:150 + 260, 200:200 + 640] = hud_ciz(zemin(640, 260), k=1.0)
sb = detectors.SelfBars()
s_("yerinde olmayan bar düzeni: home=True ile bulunmaz", sb.analyze(img, 1, home=True) == [])
r = sb.analyze(img, 1, home=False)
s_("home=False (dar bölge okuması) ile bulunur", bool(r) and not sb.at_home, r)

print("6) otomatik bulma: kutular oyundaki sabit yerinden hesaplanır")
for k, W, H in ((1.0, 1920, 1080), (1.1, 1920, 1080), (1.0, 2560, 1440), (1.25, 3840, 2160), (1.0, 1366, 768), (1.0, 1024, 768)):
    fr = hud_ciz(zemin(W, H, "gok"), k=k, hp=0.6, mp=0.05, ad="PressNaughtyHunter")
    r = autodetect.find_self(fr)
    exp = [int(round(v * k)) for v in (13, 29, 254, 73)] + [int(round(v * k)) for v in (27, 7, 218, 29)]
    ok = r is not None and abs(r[2]["scale"] - k) <= 0.02 and all(abs(a - b) <= 2 for a, b in zip(r[0] + r[1], exp))
    s_("%dx%d ölçek x%.2f: self / ad kutuları" % (W, H, k), ok, r and (r[0], r[1], round(r[2]["scale"], 3)))
    if r and tesseract_var():
        s_("   ad okunur (18 harfli ad kesilmeden)", r[2]["name"] == "PressNaughtyHunter", r[2]["name"])
if not tesseract_var():
    s_.atla("Tesseract yok: ad okuma denetimleri")

print("7) eski (dar) ad kutusu genişletilir")
s_("141 piksellik eski kutu bara kadar uzar", core.widen_hud([13, 7, 154, 29], 1.0) == [13, 7, 218, 29], core.widen_hud([13, 7, 154, 29], 1.0))
s_("ölçek 1,1'de", core.widen_hud([15, 8, 170, 32], 1.098) == [15, 8, 240, 32], core.widen_hud([15, 8, 170, 32], 1.098))
s_("yeni (geniş) kutuya dokunulmaz", core.widen_hud([27, 7, 218, 29], 1.0) == [27, 7, 218, 29])
s_("geçersiz kutu olduğu gibi döner", core.widen_hud(None, 1.0) is None and core.widen_hud([1, 2, 3], "x") == [1, 2, 3])
s_.bitir()
