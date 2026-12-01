# -*- coding: utf-8 -*-
"""Rakam okuyucu ve coin sağlaması GERÇEK oyun kareleriyle (uzun test; Tesseract ve yerel veri gerekir).

Veri depoda yoktur (testler/veri/, başka oyuncuların adlarını içerir); yoksa ilgili bölüm atlanır:
  mesaj_kutusu_1/   kayıpsız mesaj kutusu kareleri, arayüz ölçeği 1,0   (0*.png)
  olcek110_1/       kayıpsız mesaj kutusu (log_*.png) + altın alanı (altin_*.png) kareleri, arayüz ölçeği 1,1

Denetlenen: okuyucu, Tesseract'ın okuduğu HİÇBİR değerle çelişmez; coin olmayan satırı coin sanmaz; öğrendikten sonra
coin satırlarının çoğunu okur. Son bölüm kareleri GERÇEK takipçiden geçirir: her coin satırının tutarı cüzdandaki
artışla birebir tutmalıdır (sağlamanın dayandığı varsayım)."""
import os, sys, glob, json, shutil, hashlib, collections
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import numpy as np, cv2
import core, digits

s = Sayac()
if not ortak.tesseract_var():
    s.atla("Tesseract yok: gerçek karelerle rakam okuyucu ölçümü yapılamadı")
    s.bitir()


def satirlar(files, kirp=38):
    """Karelerdeki tekil satırlar (zaman sırasıyla): [(satır görüntüsü, Tesseract'ın okuduğu metin)].
    Okuyucu kutunun sağındaki kaydırma çubuğunu görmez (LineReader crop_right=38)."""
    rows = collections.OrderedDict()
    for f in files:
        fr = cv2.imread(f)
        fr = fr[:, :fr.shape[1] - kirp]
        mask = core.text_mask(fr)
        runs, _prof = core.segment_runs(mask)
        for a, b in runs:
            if not 6 <= b - a <= 30:
                continue
            sig = hashlib.md5(np.ascontiguousarray(mask[a:b]).tobytes()).hexdigest()
            if sig not in rows:
                rows[sig] = fr[max(0, a - 2):min(fr.shape[0], b + 2)].copy()
    crops = list(rows.values())
    texts = []
    for i in range(0, len(crops), 8):
        texts += core.ocr_lines([core.prep_for_ocr(c, 4) for c in crops[i:i + 8]])
    return [(c, (t or "").strip()) for c, t in zip(crops, texts)]


def mesaj_kutusu(ad, files, en_az_okunan):
    rows = satirlar(files)
    sh = digits.Shadow()
    for crop, text in rows:
        sh.line(crop, core.parse_line(text))
    sm = sh.summary()
    coin = [(c, core.parse_line(t)[1]) for c, t in rows if (core.parse_line(t) or (None,))[0] == "coin"]
    print("   %s: %d tekil satır · %d coin satırı · %s · %s" % (ad, len(rows), len(coin), sm["coin"], sm["line"]))
    s("%s: okuyucu Tesseract'la hiçbir coin tutarında çelişmedi" % ad, sm["coin"].get("diff", 0) == 0 and len(coin) >= 10, sm["coin"])
    s("%s: coin olmayan satırı coin sanmadı, tanıdığı coin satırını kaçırmadı" % ad, sm["line"].get("false", 0) == 0
      and sm["line"].get("miss", 0) == 0 and sm["line"].get("ok", 0) >= 50, sm["line"])
    s("%s: şekil çelişkisi yok" % ad, sm["conflicts"]["log"] == 0, sm["conflicts"])
    res = [(v,) + sh.reader.read_coin_line(c) for c, v in coin]
    bad = [(v, a) for v, g, a in res if a is not None and a != v]
    n_ok = sum(1 for v, g, a in res if a == v)
    s("%s: öğrendikten sonra yanlış tutar yok" % ad, not bad, bad[:5])
    s("%s: öğrendikten sonra coin satırlarının en az %%%d'i okunur" % (ad, round(en_az_okunan * 100)), n_ok >= en_az_okunan * len(coin),
      "%d / %d" % (n_ok, len(coin)))
    others = [c for c, t in rows if (core.parse_line(t) or (None,))[0] != "coin"]
    s("%s: öğrendikten sonra da coin olmayan %d satırın hiçbiri coin sanılmaz" % (ad, len(others)),
      not any(sh.reader.read_coin_line(c)[0] for c in others))


print("1) mesaj kutusu, arayüz ölçeği 1,0 (kayıpsız kareler)")
f1 = sorted(glob.glob(os.path.join(ortak.VERI, "mesaj_kutusu_1", "0*.png")))
if f1:
    mesaj_kutusu("ölçek 1,0", f1, 0.9)
else:
    s.atla("testler/veri/mesaj_kutusu_1 yok")

print("2) mesaj kutusu ve altın alanı, arayüz ölçeği 1,1 (kayıpsız kareler)")
D2 = os.path.join(ortak.VERI, "olcek110_1")
f2 = sorted(glob.glob(os.path.join(D2, "log_*.png")))
if f2:
    mesaj_kutusu("ölçek 1,1", f2, 0.6)                # (kısa kayıt: bazı rakamlar üç kez görülmeden bitiyor)
    gold = []
    for f in sorted(glob.glob(os.path.join(D2, "altin_*.png"))):
        im = cv2.imread(f)
        digs, _sep = digits.number_glyphs(digits.glyphs(digits.ink_map(im)))
        if len(digs) >= 5:                             # (envanter kapalıyken alanda oyun görüntüsü var: okunmaz)
            v = core.read_gold(im)
            if v is not None:
                gold.append((im, v))
    sh = digits.Shadow()
    for im, v in gold:
        sh.gold(im, v)
    sm = sh.summary()
    print("   altın: %d okunabilen kesit · %s" % (len(gold), sm["gold"]))
    s("altın: okuyucu Tesseract'la hiçbir değerde çelişmedi", sm["gold"].get("diff", 0) == 0 and len(gold) >= 8, sm["gold"])
    res = [(v, sh.reader.read_number(im)) for im, v in gold]
    s("altın: öğrendikten sonra yanlış okuma yok, çoğu okunur", not [r for r in res if r[1] is not None and r[1] != r[0]]
      and sum(1 for v, g in res if g == v) >= 0.8 * len(gold), res[:4])
    sig = collections.defaultdict(set)
    for im, v in gold:
        sig[v].add((digits.ink_map(im) > 0.5).tobytes())
    s("altın: aynı değerin imzası hep aynı (değişmeyen alan yeniden okunmaz)", all(len(x) == 1 for x in sig.values()),
      {v: len(x) for v, x in sig.items() if len(x) > 1})
else:
    s.atla("testler/veri/olcek110_1 yok")

print("3) kareler GERÇEK takipçiden geçer: sayım, altın okuma sıklığı, sağlama, gölge kayıt")
if f2:
    TMP = ortak.gecici_klasor("kt_rakam_gercek_")
    import runtime as kt
    n_read = {"n": 0}
    asil = core.read_gold

    def read_gold(fr):
        n_read["n"] += 1
        return asil(fr)

    core.read_gold = read_gold
    tr = ortak.takipci(main="SilentArcher", inv_enabled=False, gold_enabled=True)
    kt.attach_observers(tr, dict(tr.cfg, regions_size=[1920, 1080], ui_scale=1.098))
    gmap = {int(os.path.basename(f)[6:11]): f for f in glob.glob(os.path.join(D2, "altin_*.png"))}
    gcur, looks = None, 0
    for f in f2:
        n = int(os.path.basename(f)[4:9])
        tr.process_log(cv2.imread(f))
        if n in gmap:
            gcur = cv2.imread(gmap[n])
        if gcur is not None:
            looks += 1
            tr.process_gold(gcur)
        tr.check_timers()
    tr.finish()
    core.read_gold = asil
    sn = tr.snapshot()
    r, dg = sn["recon"], sn["digits"]
    print("   coin %d (%d satır) · altın net %s · bakış %d, okuma %d · sağlama %s" % (
        sn["coins"], sn["coin_lines"], sn["gold_net"], looks, n_read["n"], r))
    s("coin satırları sayıldı, okunamayan yok", sn["coin_lines"] >= 20 and sn["coin_bad"] == 0, (sn["coin_lines"], sn["coin_bad"]))
    s("SAĞLAMA: cüzdandaki artış = aynı sürede sayılan coin (fark 0)", r["n"] >= 5 and r["wallet"] == r["counted"] and r["diff"] == 0
      and r["wallet"] == sn["gold_net"], r)
    s("altın alanına her bakışta değil, yalnızca değişince okunur", n_read["n"] <= looks // 5, (looks, n_read["n"]))
    s("gölge okuyucu: çelişki yok, coin satırları tanındı", dg["coin"].get("diff", 0) == 0 and dg["gold"].get("diff", 0) == 0
      and dg["line"].get("hit", 0) >= 15 and dg["line"].get("false", 0) == 0 and dg["line"].get("miss", 0) == 0, dg)
    rows = open(glob.glob(os.path.join(TMP, "Raporlar", "saglama", "*.csv"))[0], encoding="utf-8").read().split()[1:]
    pairs, last = [], None
    gold0 = sn["gold_start"]
    for row in rows:
        _t, k, v = row.split(",")
        if k == "c":
            last = int(v)
        elif k == "g" and last is not None:
            pairs.append((last, int(v) - gold0))
            gold0, last = int(v), None
    s("ham kayıt: her coin satırının tutarı, cüzdandaki bir sonraki artışla birebir aynı", len(pairs) >= 5 and all(a == b for a, b in pairs), pairs[:6])
    s("öğrenilen şekiller ve gölge özeti geçici klasöre yazıldı (gerçek klasöre değil)",
      os.path.exists(os.path.join(TMP, "rakam_sablon.dat")) and os.path.exists(os.path.join(TMP, "Raporlar", "rakam_golge", "ozet.json")))
    shutil.rmtree(TMP, ignore_errors=True)
else:
    s.atla("testler/veri/olcek110_1 yok")
s.bitir()
