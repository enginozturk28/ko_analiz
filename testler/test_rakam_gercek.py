# -*- coding: utf-8 -*-
"""Rakam okuyucu ve coin sağlaması GERÇEK oyun kareleriyle (uzun test; Tesseract ve yerel veri gerekir).

Veri depoda yoktur (testler/veri/, başka oyuncuların adlarını içerir); yoksa ilgili bölüm atlanır:
  mesaj_kutusu_1/   kayıpsız mesaj kutusu kareleri, arayüz ölçeği 1,0   (0*.png)
  olcek110_1/       kayıpsız mesaj kutusu (log_*.png) + altın alanı (altin_*.png) kareleri, arayüz ölçeği 1,1
  olcek100_1/       aynısı, arayüz ölçeği 1,0 (200 saniyelik farm: 32 coin satırı, altın 34 kez değişir)
  altin_tesseract_1/  Tesseract'ın YANLIŞ okuduğu 22 gerçek altın kesiti (ölçek 1,0) + kararmış envanter örneği (ölçek 1,1)

Denetlenen: okuyucu, Tesseract'ın okuduğu HİÇBİR değerle çelişmez; coin olmayan satırı coin sanmaz; öğrendikten sonra
coin satırlarının çoğunu okur. Son bölüm kareleri GERÇEK takipçiden geçirir: her coin satırının tutarı cüzdandaki
artışla birebir tutmalıdır (sağlamanın dayandığı varsayım).
4.20: aynı kareler ASIL kipte de geçirilir (değeri önce okuyucu okur): sayım değişmemeli, Tesseract çağrıları azalmalı;
Tesseract'ın yanlış okuduğu gerçek örnekleri okuyucu doğru okumalıdır."""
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
    return rows


print("1) mesaj kutusu, arayüz ölçeği 1,0 (kayıpsız kareler)")
f1 = sorted(glob.glob(os.path.join(ortak.VERI, "mesaj_kutusu_1", "0*.png")))
satir1 = []
if f1:
    satir1 = mesaj_kutusu("ölçek 1,0", f1, 0.9)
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
    okuyucu110 = sh.reader                              # (5. bölüm: kararmış envanter örneği bu şekillerle okunur)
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

print("4) 4.20, asıl kip GERÇEK karelerle (ölçek 1,0): değeri önce okuyucu okur, Tesseract yedek")
D1 = os.path.join(ortak.VERI, "olcek100_1")
okuyucu100 = None
if os.path.exists(os.path.join(D1, "meta.json")):
    import copy, time
    import tracker
    meta = json.load(open(os.path.join(D1, "meta.json"), encoding="utf-8"))
    reg, pad = meta["regions"]["log"], meta["pad"]
    x_off, y_off = reg[0] - pad[0], reg[1] - pad[1]
    kes = (712 - y_off, 1004 - y_off, reg[0] - x_off, reg[2] - x_off)      # satır kesmeyen mesaj kutusu bölgesi (bkz. test_olcek100_gercek)
    logs = [(t, os.path.join(D1, "log_%05d.png" % n)) for n, t in meta["frames"]]
    golds = [(t, os.path.join(D1, "altin_%05d.png" % n)) for n, t in meta["gold"]]

    def oynat(primary, reader=None, adim=0.25):
        """Kareleri KENDİ zaman damgalarıyla gerçek takipçiden geçirir (takipçinin saati karelerden yürür: bekletme /
        seyreltme kuralları gerçek hızında işler). Tesseract çağrıları sayılır. Dosya yazılmaz."""
        saat = ortak._Saat(logs[0][0] - 1.0)
        tracker.time = saat
        n = {"altin": 0, "satir": 0}
        asil_g, asil_l = core.read_gold, core.ocr_lines

        def read_gold(fr):
            n["altin"] += 1
            return asil_g(fr)

        def ocr_lines(imgs):
            imgs = list(imgs)
            n["satir"] += len(imgs)
            return asil_l(imgs)

        core.read_gold, core.ocr_lines = read_gold, ocr_lines
        try:
            tr = ortak.takipci(main="SilentArcher", inv_enabled=False, gold_enabled=True)
            sh = digits.Shadow(primary=primary)
            if reader is not None:
                sh.reader = copy.deepcopy(reader)
            tr.digits = sh
            gi, gcur, last = 0, None, logs[0][0] - adim
            for t, f in logs:
                if t - last < adim:
                    continue
                last = saat.t = t
                tr.process_log(np.ascontiguousarray(ortak.oku(f)[kes[0]:kes[1], kes[2]:kes[3]]))
                while gi < len(golds) and golds[gi][0] <= t:
                    gcur = ortak.oku(golds[gi][1])
                    gi += 1
                if gcur is not None:
                    tr.process_gold(gcur)
                tr.check_timers()
            saat.t = last + 99
            tr._flush_pending(saat.t)
            sn = tr.snapshot()
        finally:
            core.read_gold, core.ocr_lines = asil_g, asil_l
            tracker.time = time
        return {"tutarlar": [a for _t, a in tr.coin_log], "coin": sn["coins"], "bozuk": sn["coin_bad"], "altin": (sn["gold_start"], sn["gold_now"], sn["gold_net"]),
                "saglama": sn["recon"], "tess_altin": n["altin"], "tess_satir": n["satir"], "okuyucu": dict(tr.log_reader.stats),
                "rakam": sn["digits"], "sh": sh}

    golge = oynat(False)                                # 4.19: sayım Tesseract'ın, okuyucu gölgede
    ilk = oynat(True)                                   # asıl kip, şablonlar BOŞ başlar (çalışırken öğrenir)
    rd, kararli = copy.deepcopy(ilk["sh"].reader), None
    # Bu kısa kayıtta (32 coin satırı) mesaj kutusunun on rakamından biri hiç geçmiyor. Eksik şekiller aynı ölçekteki
    # BAŞKA kayıttan (mesaj_kutusu_1) öğrenilir; gerçek kullanımda da şekiller oturumlar boyunca birikir (rakam_sablon.dat).
    ek = digits.Shadow()
    ek.reader = rd
    for _ in range(digits.TRUST_N):
        for crop, text in satir1:
            ek.line(crop, core.parse_line(text))
    print("   mesaj kutusu şekilleri: bu kayıttan %d rakam, öteki kayıtla birlikte %d rakam · çelişki %d" % (
        ilk["sh"].reader.ready("log"), rd.ready("log"), rd.sets["log"].conflicts))
    for _ in range(4):                                  # kısa kayıt: mesaj kutusunun on rakamı ancak birkaç geçişte üçer kez görülür
        hazir = rd.ready("gold") == 10 and rd.ready("log") == 10
        gecis = oynat(True, rd)
        if hazir:
            kararli = gecis
            break
        rd = gecis["sh"].reader
    for ad, r_ in (("gölge", golge), ("asıl, boş şablon", ilk), ("asıl, hazır şablon", kararli)):
        if r_:
            print("   %-19s coin %d (%d satır) · altın %s · Tesseract: altın %d kez, satır %d · şablon satır %d · %s" % (
                ad, r_["coin"], len(r_["tutarlar"]), r_["altin"], r_["tess_altin"], r_["tess_satir"], r_["okuyucu"].get("tpl", 0), r_["rakam"]["gold"]))
    s("gölge kip (4.19 davranışı): 32 coin satırı, sağlama farkı 0", len(golge["tutarlar"]) == 32 and golge["saglama"]["diff"] == 0
      and golge["saglama"]["wallet"] == golge["altin"][2] == golge["coin"], (len(golge["tutarlar"]), golge["saglama"]))
    s("asıl kip boş şablonla başlasa da sayım aynı: tutarlar, altın, sağlama", ilk["tutarlar"] == golge["tutarlar"] and ilk["altin"] == golge["altin"]
      and ilk["saglama"]["diff"] == 0 and ilk["bozuk"] == 0, (ilk["altin"], golge["altin"]))
    s("... altın için Tesseract daha az çağrılır (okuyucu hazır olunca o okur)", ilk["tess_altin"] < golge["tess_altin"]
      and ilk["rakam"]["gold"].get("tpl", 0) >= 10 and ilk["rakam"]["gold"].get("diff", 0) == 0, (ilk["tess_altin"], golge["tess_altin"], ilk["rakam"]["gold"]))
    if kararli:
        s("hazır şablonla: tutarlar, altın ve sağlama birebir aynı", kararli["tutarlar"] == golge["tutarlar"] and kararli["altin"] == golge["altin"]
          and kararli["saglama"]["diff"] == 0 and kararli["bozuk"] == 0, (kararli["altin"], kararli["saglama"]))
        g = kararli["rakam"]["gold"]
        s("hazır şablonla altın: Tesseract yalnızca denetim için çağrılır (en çok 2 kez; gölgede %d)" % golge["tess_altin"],
          kararli["tess_altin"] <= 2 and g.get("tpl", 0) >= 30 and not g.get("ocr") and g.get("diff", 0) == 0, (kararli["tess_altin"], g))
        c = kararli["rakam"]["coin"]
        s("hazır şablonla coin satırları: en az 28'i şablondan okunur, Tesseract'a giden satır o kadar azalır",
          c.get("tpl", 0) >= 28 and kararli["okuyucu"].get("tpl") == c.get("tpl") and c.get("diff", 0) == 0
          and kararli["tess_satir"] <= golge["tess_satir"] - 25, (c, kararli["tess_satir"], golge["tess_satir"]))
    else:
        s.atla("mesaj kutusunun on rakamı bu kısa kayıtta öğrenilemedi: hazır şablonla geçiş yapılamadı")
    if (kararli or ilk)["sh"].reader.ready("gold") == 10:
        okuyucu100 = (kararli or ilk)["sh"].reader
else:
    s.atla("testler/veri/olcek100_1 yok")

print("5) Tesseract'ın YANLIŞ okuduğu gerçek altın kesitleri ve kararmış envanter")
D5 = os.path.join(ortak.VERI, "altin_tesseract_1")
if os.path.exists(os.path.join(D5, "meta.json")):
    m5 = json.load(open(os.path.join(D5, "meta.json"), encoding="utf-8"))
    if okuyucu100 is not None:
        res = [(o["dogru"], okuyucu100.read_number(ortak.oku(os.path.join(D5, o["dosya"]))), core.read_gold(ortak.oku(os.path.join(D5, o["dosya"]))))
               for o in m5["ornekler"]]
        yanlis = [(d, t) for d, _g, t in res if t != d]
        print("   %d örnek · okuyucu doğru %d · Tesseract yanlış %d (ör. %s)" % (len(res), sum(1 for d, g, _t in res if g == d), len(yanlis), yanlis[:3]))
        s("okuyucu %d örneğin hepsini doğru okur (şekiller BAŞKA bir kayıttan öğrenildi)" % len(res), len(res) >= 20 and all(g == d for d, g, _t in res),
          [(d, g) for d, g, _t in res if g != d][:5])
        s("Tesseract aynı örneklerin çoğunu yanlış okur (4.19'da 'Altın net'i çökerten okumalar)", len(yanlis) >= 0.7 * len(res), len(yanlis))
    else:
        s.atla("ölçek 1,0 şekilleri öğrenilemedi (olcek100_1 yok): yanlış okunan örnekler denetlenemedi")
    k = m5.get("kararmis")
    if k:
        dim = ortak.oku(os.path.join(D5, k["dosya"]))
        duz = digits.number_glyphs(digits.glyphs(digits.ink_map(dim)))
        ic = digits.number_glyphs(digits.glyphs(digits.ink_map(dim, inner=True)))
        s("kararmış envanter: düz haritada rakam bulunamaz; komşu çerçeve sayılmayınca 8 rakam + 2 ayraç", len(duz[0]) == 0 and len(ic[0]) == 8 and ic[1] == 2,
          (len(duz[0]), len(ic[0]), ic[1]))
        r_ = digits.DigitReader()
        for _ in range(3):
            r_.learn_number(dim, k["dogru"])
        s("kararmış sayının rakamları ayrı ayrı tanınır (kendi şekilleriyle doğru okunur)", r_.read_number(dim) == k["dogru"], r_.read_number(dim))
        if f2:
            ink = digits.ink_map(dim, inner=True)
            lab = [okuyucu110.sets["gold"].read(digits.patch(ink, g)) for g in ic[0]]
            bilinen = [(ch, l) for ch, l in zip(str(k["dogru"]), lab) if okuyucu110.sets["gold"].known(ch)]
            s("kararmış rakamlar OLAĞAN görüntüden öğrenilmiş şekillerle tanınır (bilinen %d rakamın hepsi)" % len(bilinen),
              len(bilinen) >= 5 and all(ch == l for ch, l in bilinen), list(zip(str(k["dogru"]), lab)))
else:
    s.atla("testler/veri/altin_tesseract_1 yok")
s.bitir()
