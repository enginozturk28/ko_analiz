# -*- coding: utf-8 -*-
"""5.0 — satır belleği (linemem): daha önce görülmüş mesaj satırı Tesseract'a sorulmadan tanınır; içindeki sayı değişen ve
hiçbir işe yaramayan satırlar (hasar, SP / HP, deneyim) değişmeyen ucundan tanınıp okunmadan geçilir.

1) anahtar ve bellek: öğrenme, tanıma, yok sayılan kalıplar ve emniyetleri, dosyada saklama
2) okuyucu + takipçi (çizilmiş akış, Tesseract yerine 'doğru metni veren' sahte okuyucu): bellek KAPALI / GÖLGE / AÇIK
   aynı sayımı verir; açıkken Tesseract yalnızca ilk kez görülen satırlar için çağrılır; gölgede hiçbir şey değişmez
3) emniyet: ilk kez görülen işe yarar satır (Magic Hammer, envanter dolu yazısı) her zaman okunur
4) çalışma zamanı: 'line_memory' ayarı, dosya, durum özeti
5) gerçek 200 saniyelik kayıt (varsa; gerçek Tesseract): dört geçişte aynı sayım, gölgede sıfır yanılgı"""
import os, sys, json, glob, shutil, pickle, tempfile
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import numpy as np
import core, detectors, linemem, tracker

s = Sayac()
if ortak.yazi_tipi(13) is None:
    s.atla("ekran yazı tipi (Tahoma / Arial) bulunamadı: mesaj kutusu çizilemedi")
    s.bitir()
V, Y, R, W_, B = core.PAL_VIOLET, core.PAL_YELLOW, core.PAL_RED, core.PAL_WHITE, core.PAL_BLUE

print("1) anahtar ve bellek")


def maske(text, renk=ortak.OYUN_MOR, w=420):
    """Bir satırın çekirdek maskesi (çizilmiş), ızgara bandında: (katman, satır başı)."""
    img = np.zeros((40, w, 3), np.uint8)
    ortak.oyun_yazisi_kesin(img, text, 8, 12, 13, renk)
    lay = core.palette_layers(img)[{ortak.OYUN_SARI: Y, ortak.OYUN_KIRMIZI: R, ortak.OYUN_MOR: V, ortak.OYUN_BEYAZ: W_, ortak.OYUN_MAVI: B}[renk]]
    return lay, 13


def anahtar(text, renk=ortak.OYUN_MOR):
    lay, top = maske(text, renk)
    return linemem.row_key(lay, top, 16.0)


k1, k2, k3 = anahtar("SilentBoss got Potion of Soul"), anahtar("SilentBoss got Potion of Soul"), anahtar("SilentBoss got Potion of Sou1")
s("aynı yazı aynı anahtarı verir; tek harf değişince anahtar değişir", k1[0] == k2[0] and k1[0] != k3[0])
lay, top = maske("Picked up 742 Coins.")
s("satır karenin içinde tam değilse (üstte / altta kesik) anahtar verilmez", linemem.row_key(lay, 0, 16.0) is None
  and linemem.row_key(lay, lay.shape[0] - 6, 16.0) is None and linemem.row_key(np.zeros((40, 100), bool), 13, 16.0) is None)
t1 = linemem.end_key(anahtar("Deruvish received 1727 damage", ortak.OYUN_BEYAZ)[1], 16.0)
t2 = linemem.end_key(anahtar("Deruvish received 6395 damage", ortak.OYUN_BEYAZ)[1], 16.0)
t3 = linemem.end_key(anahtar("Deruvish received 6395 damages", ortak.OYUN_BEYAZ)[1], 16.0)
s("sayı değişse de satırın sonu (uç kalıbı) aynıdır; sonu değişirse değişir", t1 == t2 and t1 != t3)

mem = linemem.LineMemory()


def ogret(m, text, renk, kind, n=1):
    cls = {ortak.OYUN_SARI: Y, ortak.OYUN_KIRMIZI: R, ortak.OYUN_MOR: V, ortak.OYUN_BEYAZ: W_, ortak.OYUN_MAVI: B}[renk]
    key, mk, _x = anahtar(text, renk)
    store = kind == "useful" or (kind == "noise" and cls not in (V, Y) and not any(ch.isdigit() for ch in text))
    for _ in range(n):
        m.learn(cls, key, mk, 16.0, text, useful=kind != "noise", store=store)
    return cls, key, mk


c, k, m_ = ogret(mem, "SilentBoss got Potion of Soul", ortak.OYUN_MOR, "useful")
s("öğrenilen satır bellekten tanınır", mem.lookup(c, k) == "SilentBoss got Potion of Soul" and mem.lookup(c, anahtar("SilentBoss got Shard")[0]) is None)
c, k, m_ = ogret(mem, "Picked up 742 Coins.", ortak.OYUN_MOR, "coin")
s("coin satırı ezberlenmez (tutarı her seferinde başkadır)", mem.lookup(c, k) is None)
c, k, m_ = ogret(mem, "Deruvish received 1727 damage", ortak.OYUN_BEYAZ, "noise")
s("işe yaramaz satırın ucu bir kez görülünce henüz yok sayılmaz", not mem.ignorable(c, m_, 16.0))
c2, k2_, m2 = ogret(mem, "Deruvish received 6395 damage", ortak.OYUN_BEYAZ, "noise")
c3, k3_, m3 = anahtar("Deruvish received 42 damage", ortak.OYUN_BEYAZ)[0], None, anahtar("Deruvish received 42 damage", ortak.OYUN_BEYAZ)[1]
s("iki kez görülünce kalıp olur: aynı uçla biten, hiç görülmemiş satır da yok sayılır", mem.ignorable(W_, m3, 16.0) and mem.summary()["kalip"] == 1)
s("içinde sayı olan işe yaramaz satır tam satır olarak ezberlenmez", mem.lookup(c2, k2_) is None)
c, k, m_ = ogret(mem, "Casting failed", ortak.OYUN_KIRMIZI, "noise")
s("içinde sayı olmayan işe yaramaz satır ezberlenir (bir dahaki sefere okunmaz)", mem.lookup(c, k) == "Casting failed")
vm = anahtar("Stranger received 99 damage", ortak.OYUN_MOR)[1]
s("coin / drop rengindeki (mor) satır hiçbir zaman yok sayılmaz", not mem.ignorable(V, vm, 16.0))
for _ in range(3):
    ogret(mem, "Using Thrust", ortak.OYUN_SARI, "useful")
    ogret(mem, "Usinq Light Feet", ortak.OYUN_SARI, "noise")          # Tesseract 'Using'i bozuk okudu: işe yaramaz göründü
s("'Using' ile başlayan (bozuk okunsa da) sarı satırdan kalıp çıkmaz: Magic Hammer satırı yok sayılamaz",
  not mem.ignorable(Y, anahtar("Using Magic Hammer", ortak.OYUN_SARI)[1], 16.0) and not mem.ignorable(Y, anahtar("Using Light Feet", ortak.OYUN_SARI)[1], 16.0))
s("sarı ya da mor bir satır 'işe yaramaz' okunduysa ezberlenmez (yanlış okuma kalıcı olmasın)",
  mem.lookup(Y, anahtar("Usinq Light Feet", ortak.OYUN_SARI)[0]) is None)
for n in (6022, 5190):
    ogret(mem, "Earned %d Experience Points" % n, ortak.OYUN_SARI, "noise")
s("'Using' ile başlamayan sarı satır (deneyim) BAŞINDAN tanınıp yok sayılır", mem.ignorable(Y, anahtar("Earned 4869 Experience Points", ortak.OYUN_SARI)[1], 16.0)
  and not mem.ignorable(Y, anahtar("Using Spike", ortak.OYUN_SARI)[1], 16.0))
ogret(mem, "Storm warning: 5 damage", ortak.OYUN_BEYAZ, "useful")     # aynı uçla biten İŞE YARAR bir satır görüldü
s("aynı uçla işe yarar bir satır görülürse kalıp silinir ve bir daha öğrenilmez", not mem.ignorable(W_, m3, 16.0)
  and (ogret(mem, "Deruvish received 1 damage", ortak.OYUN_BEYAZ, "noise", n=3), mem.ignorable(W_, m3, 16.0))[1] is False)

TMP = tempfile.mkdtemp(prefix="kt_bellek_")
yol = os.path.join(TMP, "satir_bellek.dat")
m1 = linemem.LineMemory(yol, "1920x1080@1.00", shadow=False)
c, k, _m = ogret(m1, "NaughtyThief got Potion of Soul", ortak.OYUN_MOR, "useful")
ogret(m1, "100 SP Used", ortak.OYUN_KIRMIZI, "noise", n=2)
m1.flush(force=True)
m2 = linemem.LineMemory(yol, "1920x1080@1.00")
s("bellek dosyada saklanır ve yeniden yüklenir (satırlar ve kalıplar)", os.path.exists(yol) and m2.lookup(c, k) == "NaughtyThief got Potion of Soul"
  and m2.ignorable(R, anahtar("40 SP Used", ortak.OYUN_KIRMIZI)[1], 16.0))
s("başka görüntü düzeninin (ölçek / boyut) belleği kullanılmaz", linemem.LineMemory(yol, "2560x1440@1.00").summary()["satir"] == 0)


class Kotu(object):
    def __reduce__(self):
        return (os.system, ("echo calisti > %s" % os.path.join(TMP, "calisti.txt"),))


with open(yol, "wb") as f:
    pickle.dump({"v": 1, "profile": "1920x1080@1.00", "lines": [Kotu()]}, f)
m3_ = linemem.LineMemory(yol, "1920x1080@1.00")
s("dosyaya kod gömülmüşse çalıştırılmaz, bellek boş açılır", m3_.summary()["satir"] == 0 and not os.path.exists(os.path.join(TMP, "calisti.txt")))
with open(yol, "wb") as f:
    f.write(b"bozuk")
s("bozuk dosya sorun çıkarmaz", linemem.LineMemory(yol, "1920x1080@1.00").summary()["satir"] == 0)
asil_max, linemem.MAX_LINES = linemem.MAX_LINES, 5
mm = linemem.LineMemory()
for i in range(9):
    ogret(mm, "SilentBoss got Item %c" % (65 + i), ortak.OYUN_MOR, "useful")
linemem.MAX_LINES = asil_max
s("bellek sınırlıdır: en eski satırlar atılır", mm.summary()["satir"] == 5 and mm.lookup(V, anahtar("SilentBoss got Item I")[0]) is not None
  and mm.lookup(V, anahtar("SilentBoss got Item A")[0]) is None)

print("2) okuyucu + takipçi: bellek kapalı / gölge / açık")
W, H = 1000, 700
KOSE = (W - 2, H - 73)
BOLGE = [KOSE[0] - 489, KOSE[1] - 272, KOSE[0], KOSE[1]]
DONGU = ["Using Light Feet", "40 SP Used", "Picked up %d Coins.", "Deruvish received %d damage", "140 SP Recovered", "Using Thrust",
         "NaughtyThief got Potion of Soul", "Using Spike", "100 SP Used", "Picked up %d Coins.", "Deruvish received %d damage",
         "90 SP Recovered", "Picked up Potion of Soul", "SilentArcher got Potion of Soul", "Earned %d Experience Points"]
AKIS = []
for tur in range(7):                                         # yedi kez dönen akış: sayılar her seferinde başka
    for j, t in enumerate(DONGU):
        AKIS.append(t % (700 + 37 * tur + 11 * j) if "%d" in t else t)
AKIS[40] = "Using Magic Hammer"                              # akışın ortasında, ilk kez görülen işe yarar satırlar
AKIS[62] = "SilentBoss got Mirage Dagger"
okuma = {"metin": [], "n": 0, "satir": 0}


def sahte_ocr(imgs):
    """Tesseract yerine: turun yeni satırlarının GERÇEK metnini verir (bir çağrı = bir Tesseract süreci)."""
    imgs = list(imgs)
    okuma["n"] += 1
    okuma["satir"] += len(imgs)
    return [okuma["metin"].pop(0) if okuma["metin"] else "" for _ in imgs]


core.ocr_lines = sahte_ocr
KARELER = {}


def kare(i):
    if i not in KARELER:
        img = ortak.mesaj_kutusu(KOSE[0], KOSE[1], W=W, H=H, satirlar=AKIS[i:i + 17], palet=True)
        KARELER[i] = np.ascontiguousarray(img[BOLGE[1]:BOLGE[3], BOLGE[0]:BOLGE[2]])
    return KARELER[i]


def oynat(mem, adim=80, **cfg):
    tr = ortak.takipci(main="SilentArcher", inv_enabled=True, cost_enabled=True, **cfg)
    tr.log_reader.memory = mem
    okuma.update(metin=[], n=0, satir=0)
    for _ in range(6):
        tr.process_log(kare(0))
    for i in range(1, adim):
        okuma["metin"] = [AKIS[i + 16]]                       # bu karede en alta gelen yeni satır
        tr.process_log(kare(i))
    tr._flush_pending(1e12)
    sn = tr.snapshot()
    return tr, {"coin_satiri": sn["coin_lines"], "coin": sn["coins"], "drop": {k: dict(v) for k, v in sn["items"].items() if v},
                "cekic": tr.hammers}, okuma["n"], dict(tr.log_reader.stats)


tr0, sayim0, ocr0, st0 = oynat(None)
s("ön koşul: akış okunuyor (coin, drop, çekiç sayıldı; hizalama temiz)", sayim0["coin_satiri"] >= 9 and sayim0["cekic"] == 1 and sum(sum(v.values()) for v in sayim0["drop"].values()) >= 5
  and st0["align_fail"] == 0 and st0["color"] > 50, (sayim0, {k: st0[k] for k in ("align_fail", "color", "legacy")}))
mg = linemem.LineMemory(shadow=True)
trg, sayimg, ocrg, stg = oynat(mg)
oz = mg.summary()
s("GÖLGE: sayım ve Tesseract çağrıları bellek kapalıyken olduğu gibi (hiçbir şey değişmez)", sayimg == sayim0 and ocrg == ocr0 and stg["mem"] == 0 and stg["mem_skip"] == 0,
  (sayimg, ocrg, ocr0))
s("GÖLGE: belleğin yanıtları denetlendi: tanıdıklarının hepsi aynı, yok sayacaklarının hepsi işe yaramaz", oz.get("same", 0) >= 15 and not oz.get("diff")
  and oz.get("skip_ok", 0) >= 15 and not oz.get("skip_bad"), oz)
ma = linemem.LineMemory(shadow=False)
tra, sayima, ocra, sta = oynat(ma)
s("AÇIK: sayım aynı", sayima == sayim0, (sayima, sayim0))
s("AÇIK: Tesseract çağrısı belirgin azalır (%d -> %d); bellekten tanınan ve okunmadan geçilen satırlar var" % (ocr0, ocra),
  ocra <= 0.6 * ocr0 and sta["mem"] >= 15 and sta["mem_skip"] >= 15, (ocr0, ocra, {k: sta[k] for k in ("mem", "mem_skip", "ocr", "cached")}))
trb, sayimb, ocrb, stb = oynat(ma)
coin_satiri = sum(1 for t in AKIS[17:96] if "Coins" in t)
s("AÇIK, ısınmış bellek (ikinci oturum): Tesseract yalnızca coin satırları için çağrılır (%d; coin satırı %d)" % (ocrb, coin_satiri),
  sayimb == sayim0 and ocrb <= coin_satiri + 1, (ocrb, coin_satiri, {k: stb[k] for k in ("mem", "mem_skip", "ocr")}))
s("çizilmiş akışta bellek özeti: tanınan / okunmadan geçilen / yeni", ma.summary()["hit"] > 0 and ma.summary()["skip"] > 0 and ma.summary()["satir"] >= 8, ma.summary())

print("3) emniyet")
s("ilk kez görülen 'Using Magic Hammer' okunur ve sayılır (öbür 'Using' satırları ezberlenmişken)", sayima["cekic"] == 1 and sayimb["cekic"] == 1)
s("ilk kez görülen değerli drop okunur ve sayılır", any("Mirage Dagger" in v for v in sayima["drop"].values()), sayima["drop"])
m5 = linemem.LineMemory(shadow=False)
tr5, _s5, _o5, _st5 = oynat(m5, adim=60)
n_once = okuma["n"]
AKIS.append("Inventory is full.")
ozel = ortak.mesaj_kutusu(KOSE[0], KOSE[1], W=W, H=H, satirlar=AKIS[60:76] + ["Inventory is full."], palet=True)
okuma["metin"] = ["Inventory is full."]
tr5.cfg["inv_msg"] = True
tr5.process_log(np.ascontiguousarray(ozel[BOLGE[1]:BOLGE[3], BOLGE[0]:BOLGE[2]]))
s("hiç görülmemiş 'envanter dolu' yazısı (beyaz, işe yaramaz satırların renginde) okunur ve uyarı verir", okuma["n"] == n_once + 1 and tr5.state["inv"]
  and any("ENVANTER DOLU" in o[1] for o in tr5.olaylar), (okuma["n"] - n_once, tr5.olaylar[-2:]))
s("takipçinin ölçüsü: coin / işe yarar / işe yaramaz", [tr5._line_kind(t) for t in ("Picked up 742 Coins.", "SilentBoss got Shard", "Picked up Shard",
  "Using Magic Hammer", "Using Thrust", "Deruvish received 5 damage", "100 SP Used", "Inventory is full.")] ==
  ["coin", "useful", "useful", "useful", "useful", "noise", "noise", "useful"])

print("4) çalışma zamanı")
TMP2 = ortak.gecici_klasor("kt_bellek2_")
import runtime as kt
core.APP_DIR = TMP2
for kip, beklenen in (("golge", True), ("acik", False), ("kapali", None), (None, False)):
    cfg = dict(core.DEFAULT_CONFIG, regions_size=[1920, 1080], ui_scale=1.0, digit_shadow=False)
    if kip:
        cfg["line_memory"] = kip
    t = ortak.takipci()
    t.cfg = cfg
    kt.attach_observers(t, cfg)
    m = t.log_reader.memory
    s("line_memory=%s: %s" % (kip or "(ayarsız)", "bellek yok" if beklenen is None else ("gölge" if beklenen else "açık")),
      (m is None) if beklenen is None else (m is not None and m.shadow is beklenen and m.path == os.path.join(TMP2, "satir_bellek.dat")
                                             and m.profile == "1920x1080@1.00"))
s("varsayılan: satır belleği açık (deneme sürümünde gölgeydi; gerçek oturumlarda fark çıkmayınca açıldı)",
  core.DEFAULT_CONFIG["line_memory"] == "acik" and core.DEFAULT_CONFIG.get("cfg_rev") == 1)


def ayar_dosyasi(icerik):
    p = os.path.join(TMP2, "ayar_%d.json" % len(os.listdir(TMP2)))
    with open(p, "w", encoding="utf-8") as f:
        json.dump(icerik, f)
    return core.load_config(p)


c1 = ayar_dosyasi({"line_memory": "golge", "fps": 4})
s("ilk deneme sürümünün yazdığı 'gölge' (dosyada düzen numarası yok) bir kez 'açık'a çevrilir", c1["line_memory"] == "acik"
  and c1["cfg_rev"] == 1 and c1["fps"] == 4, (c1["line_memory"], c1.get("cfg_rev")))
c2 = ayar_dosyasi({"line_memory": "golge", "cfg_rev": 1})
s("düzen numarası olan dosyadaki 'gölge' elle seçilmiştir: korunur", c2["line_memory"] == "golge")
s("4.22'nin ayar dosyası (anahtar yok) açık başlar; 'kapalı' korunur; geçersiz değer açık sayılır",
  ayar_dosyasi({"fps": 3})["line_memory"] == "acik" and ayar_dosyasi({"line_memory": "kapali"})["line_memory"] == "kapali"
  and ayar_dosyasi({"line_memory": "bozuk", "cfg_rev": 1})["line_memory"] == "acik")
t = ortak.takipci()
kt.attach_observers(t, dict(core.DEFAULT_CONFIG, regions_size=[1920, 1080], ui_scale=1.0, digit_shadow=False, line_memory="acik"))
k, mk, _x = anahtar("SilentBoss got Potion of Soul")
t.log_reader.memory.learn(V, k, mk, 16.0, "SilentBoss got Potion of Soul", useful=True, store=True)
t.finish()
s("oturum bitince bellek dosyaya yazılır; durum özetinde görünür", os.path.exists(os.path.join(TMP2, "satir_bellek.dat"))
  and t.status_dict(False)["satir_bellegi"]["satir"] == 1 and "mem" in t.status_dict(False)["okuyucu_kipi"], t.status_dict(False).get("satir_bellegi"))
t.mem_dir = os.path.join(TMP2, "Raporlar", "satir_golge")
t._mem_issue("diff", V, mk, "bellekteki", "okunan")
s("gölgede görülen yanılgının örneği kaydedilir (maske + iki metin)", len(glob.glob(os.path.join(t.mem_dir, "*_diff_*.png"))) == 1
  and "bellekteki" in open(os.path.join(t.mem_dir, "farklar.jsonl"), encoding="utf-8").read())

print("5) gerçek 200 saniyelik kayıt")
D = os.path.join(ortak.VERI, "olcek100_1")
if not os.path.exists(os.path.join(D, "meta.json")) or not ortak.tesseract_var():
    s.atla("testler/veri/olcek100_1 yok (yerel kayıt) ya da Tesseract yok")
else:
    import importlib
    importlib.reload(core)                                   # (gerçek Tesseract: sahte okuyucu geri alınır)
    importlib.reload(detectors)
    importlib.reload(tracker)
    meta = json.load(open(os.path.join(D, "meta.json"), encoding="utf-8"))
    ESKI, pad, frames = meta["regions"]["log"], meta["pad"], meta["frames"]
    x_off, y_off = ESKI[0] - pad[0], ESKI[1] - pad[1]
    x0, y0, x1, y1 = ESKI[0] - x_off, 735 - y_off, ESKI[2] - x_off, 1007 - y_off
    kk, last = [], frames[0][1] - 0.25
    for num, tt in frames:
        if tt - last >= 0.25:
            last = tt
            kk.append(np.ascontiguousarray(ortak.oku(os.path.join(D, "log_%05d.png" % num))[y0:y1, x0:x1]))

    def gercek(mem):
        tr = ortak.takipci(main="SilentArcher", inv_enabled=True, cost_enabled=True)
        tr.log_reader.memory = mem
        l0 = core.OCR_STATS["launch"]
        for fr in kk:
            tr.process_log(fr)
        tr._flush_pending(1e12)
        sn = tr.snapshot()
        return (sn["coin_lines"], sn["coins"], sum(sum(c.values()) for c in sn["items"].values())), core.OCR_STATS["launch"] - l0, dict(tr.log_reader.stats)

    g0, l0, _st = gercek(None)
    mg = linemem.LineMemory(shadow=True)
    gg, lg, _st = gercek(mg)
    ma = linemem.LineMemory(shadow=False)
    ga, la, _st = gercek(ma)
    gb, lb, stb = gercek(ma)
    print("   sayım %s · Tesseract çağrısı: kapalı %d · gölge %d · açık %d · açık (ısınmış) %d · gölge özeti %s" % (g0, l0, lg, la, lb, mg.summary()))
    s("gerçek kayıt: dört geçişte de aynı sayım (coin satırı, coin, drop)", g0 == gg == ga == gb and g0[0] >= 30, (g0, gg, ga, gb))
    s("gerçek kayıt, gölge: belleğin hiçbir yanıtı Tesseract'tan farklı değil; yok saydığı hiçbir satır işe yaramıyor",
      not mg.summary().get("diff") and not mg.summary().get("skip_bad") and mg.summary().get("same", 0) >= 40 and mg.summary().get("skip_ok", 0) >= 80, mg.summary())
    s("gerçek kayıt, açık: Tesseract çağrısı azalır; ısınmış bellekle yalnızca coin satırları okunur (rakam okuyucusuz testte)",
      la < l0 and lb <= g0[0] + 2 and stb["mem"] >= 50 and stb["mem_skip"] >= 100, (l0, la, lb, {k: stb[k] for k in ("mem", "mem_skip", "ocr")}))
shutil.rmtree(TMP, ignore_errors=True)
shutil.rmtree(TMP2, ignore_errors=True)
s.bitir()
