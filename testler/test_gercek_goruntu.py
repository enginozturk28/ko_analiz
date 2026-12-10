# -*- coding: utf-8 -*-
"""Gerçek oyun görüntüleriyle ekran okuyucuların başarı oranı (uzun test: görüntü sayısına göre 2-4 dakika).

Uygulamanın olay anlarında kaydettiği tam ekran görüntülerini (Raporlar/Goruntuler) ya da testler/veri/tam_ekran
klasörünü tarar. Görüntüler depoda yoktur; klasör boşsa test atlanır. Ölçülenler ve alt sınırlar, 30.11.2026'daki 233
görüntülük ölçümden gelir (4.17 -> 4.18):
  kendi barın yerinde bulunması   180/193 -> 192/193 (bulunamayan tek kare: can da mana da 0)
  sol üstteki adın okunması       126/183 -> 194/194
  can yüzdesinin doğruluğu        mor barda %95 yerine %34 okunuyordu -> ortalama hata 0,7 puan
  parti paneli adlarının okunması ölçek 1,1'de %61-67 -> %81-83 (tek okuma; uygulama okumaları ayrıca oylar)"""
import os, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import Sayac, gercek_kareler, oku, tesseract_var
import numpy as np
import core, detectors, autodetect

s_ = Sayac()
files = gercek_kareler()
if len(files) < 20 or not tesseract_var():
    s_.atla("gerçek oyun görüntüsü yok (ya da Tesseract yok): Raporlar/Goruntuler / testler/veri/tam_ekran")
    s_.bitir()

n = bars = names_ok = names_all = 0
scales, mains = collections.Counter(), collections.Counter()
errs, party_n, panel_tot, panel_same = [], collections.Counter(), 0, 0
fake = 0
for p in files:
    fr = oku(p)
    if fr is None:
        continue
    r = autodetect.find_self(fr)
    # oyun karesi mi? (eski sürümler bazen başka pencereyi kaydetmişti): alt sekme çubuğu olan kareler oyun sayılır
    if r is None:
        if autodetect.find_party(fr, strips=False) or autodetect.find_inventory(fr):
            n += 1                                           # oyun karesi ama kendi barı bulunamadı
        else:
            fake += 1
        continue
    n += 1
    bars += 1
    k = r[2]["scale"]
    scales[round(k, 2)] += 1
    names_all += 1
    if r[2]["name"]:
        mains[r[2]["name"].lower()] += 1
    # can yüzdesi: bar ölçümü ile bar üstündeki 'şimdi/en çok' yazısı
    sb = detectors.SelfBars()
    b = r[0]
    crop = np.ascontiguousarray(fr[b[1]:b[3], b[0]:b[2]])
    s = sb.analyze(crop, 1)
    nums = sb.numbers(crop) if s else None
    if s and nums and nums[1]:
        errs.append(abs(s[0]["pct"] - nums[0] * 100.0 / nums[1]))
    # parti paneli: iki okuma hazırlığının birbirini tutması (aynı ad) ve üye sayısı
    pt = autodetect.find_party(fr, exclude=r[0], scale=k)
    if pt:
        x0, y0, x1, y1 = pt[0]
        pc = np.ascontiguousarray(fr[y0:y1, x0:x1])
        ph = detectors.PartyHP()
        slots = ph.analyze(pc)
        party_n[len(slots)] += 1
        a = ph.read_names(pc, slots, force=True)
        c = ph.read_names(pc, slots, force=True, variant=1)
        for sl in slots:
            panel_tot += 1
            x, y = a.get(sl["slot"]), c.get(sl["slot"])
            if x and y and core._nk(x) == core._nk(y):
                panel_same += 1

top = mains.most_common(4)
# Kayıtlarda birkaç karakter var (5.12.2026'dan beri üçüncüsü de); her biri birçok karede görünür. Yalnızca tek tük
# okunan ad yanlış okumadır.
named = sum(v for _k, v in mains.items() if v >= 5)
print("%d oyun karesi (+%d oyun dışı kare) · ölçekler %s · okunan adlar %s" % (n, fake, dict(scales), top))
s_("kendi can/mana barı karelerin en az %%97'sinde yerinde bulunur (%d / %d)" % (bars, n), n > 0 and bars >= 0.97 * n, (bars, n))
s_("arayüz ölçeği kareler arasında tutarlı ölçülür (en çok 3 farklı değer, hepsi 0,75-1,8)", 1 <= len(scales) <= 3 and all(0.75 <= v <= 1.8 for v in scales), dict(scales))
s_("sol üstteki ad, barın bulunduğu karelerin en az %%97'sinde okunur (%d / %d)" % (named, names_all), names_all > 0 and named >= 0.97 * names_all, (top, names_all))
if len(errs) >= 20:
    errs.sort()
    mean, p95 = sum(errs) / len(errs), errs[int(len(errs) * 0.95)]
    s_("can yüzdesi bar üstündeki sayıyı tutar: ortalama hata %.2f puan (sınır 2), %%95'i %.1f puanın altında (sınır 5) · %d ölçüm" % (mean, p95, len(errs)),
       mean <= 2.0 and p95 <= 5.0, (mean, p95))
else:
    s_.atla("can yüzdesi karşılaştırması için yeterli ölçüm yok")
if panel_tot >= 50:
    s_("parti paneli: iki okuma hazırlığı üyelerin en az %%60'ında aynı adı verir (%d / %d)" % (panel_same, panel_tot), panel_same >= 0.6 * panel_tot, (panel_same, panel_tot))
    s_("parti üye sayısı 2-8 arasında (tek üyelik / 9+ okuma yok)", all(2 <= c <= 8 for c in party_n), dict(party_n))
else:
    s_.atla("parti paneli görünen yeterli kare yok")
s_.bitir()
