# -*- coding: utf-8 -*-
"""5.0 — mesaj kutusunun RENK kipi: yazı, zeminden rengine göre ayrılır (detectors.LineReader, color=True).

Oyun mesaj kutusundaki yazıyı beş kesin renkle çizer. 4.22'ye kadar yazı parlaklığa göre ayrılıyordu (yerel kontrast):
kutu karartılmamışsa (saydam zemin) arkadaki sahnenin parlak pikselleri de 'yazı' sayılıyor, sahne değiştikçe satırların
imzası oynuyordu; kaydırma çubuğunun düğmeleri okunan alana girdiğinde de aynı şey oluyordu (4.22'nin nedeni).

1) palet katmanları, 'görüntü kayıpsız mı' ölçüsü, ızgaranın satırlar arası boşluktan ölçülmesi
2) koyu kutu: satırların rengi kesin bilinir; yalnızca MOR satır coin / drop adayıdır (mavi 'Recovered' satırı değil)
3) saydam (karartılmamış) kutu, arkası her karede değişen parlak sahne: eski maske şaşar, renk kipi şaşmaz
4) kayıplı görüntü (JPEG'den geçmiş): okuyucu kendiliğinden eski maskeye döner (4.22 gibi çalışır)
5) palette olmayan renkte yazı: rengi öğrenilir, satırları görülür
6) kaydırma çubuğu okunan alana girse de yazı sayılmaz · ızgara bir piksellik oynamayla yenilenmez · kesik satır beklenir
7) gerçek kareler (varsa): ikinci bilgisayarın saydam kutusu"""
import os, sys, glob, json
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import numpy as np, cv2
import core, detectors

s = Sayac()
if ortak.yazi_tipi(13) is None:
    s.atla("ekran yazı tipi (Tahoma / Arial) bulunamadı: mesaj kutusu çizilemedi")
    s.bitir()
core.ocr_lines = lambda imgs: ["?"] * len(imgs)              # (Tesseract gerekmez: satırların metni bu testin konusu değil)

W, H = 1000, 700
KOSE = (W - 2, H - 73)
BOLGE = [KOSE[0] - 489, KOSE[1] - 272, KOSE[0], KOSE[1]]
AKIS = ["Using Light Feet", "40 SP Used", "Picked up 708 Coins.", "Deruvish received 6395 damage", "140 SP Recovered",
        "NaughtyThief got Potion of Soul", "Using Spike", "100 SP Used", "Picked up 760 Coins.", "90 SP Recovered",
        "SilentBoss got Salamander Staff", "Picked up 822 Coins.", "Earned 6022 Experience Points", "Using Thrust", "50 SP Used",
        "Picked up 672 Coins.", "Deruvish received 4829 damage", "60 HP Recovered", "Picked up Potion of Soul",
        "SilentArcher got Potion of Soul", "Using Minor Healing", "245 HP Damage", "Picked up 1350 Coins.", "Using Shock",
        "20 SP Used", "Deruvish received 1727 damage", "Picked up Shard", "SilentArcher got Shard", "Using Magic Hammer",
        "Picked up 834 Coins.", "170 SP Recovered", "Deruvish received 7516 damage", "Using Strength Of Wolf", "Picked up 646 Coins."]
SINIF = {ortak.OYUN_SARI: core.PAL_YELLOW, ortak.OYUN_KIRMIZI: core.PAL_RED, ortak.OYUN_MOR: core.PAL_VIOLET,
         ortak.OYUN_BEYAZ: core.PAL_WHITE, ortak.OYUN_MAVI: core.PAL_BLUE}


def kare(i, arka=None, n=17, kes=0, sag=38, satirlar=None):
    """Akışın i. anı: kutuda son n satır görünür (her adımda bir satır kayar). Dönüş: okuyucuya verilen kesit.
    kes: bölgenin alt kenarı bu kadar piksel yukarıda (en alttaki satırı keser) · sag: sağdan kırpılan (kaydırma çubuğu)."""
    rows = (satirlar or AKIS)[i:i + n]
    img = ortak.mesaj_kutusu(KOSE[0], KOSE[1], W=W, H=H, satirlar=rows, palet=True, arka=arka)
    return np.ascontiguousarray(img[BOLGE[1] - kes:BOLGE[3] - kes, BOLGE[0]:BOLGE[2] - sag])


def oynat(rd, kareler, isin=6):
    """İlk kareyle ısıtır (satır aralığı, ızgara), sonra kareleri verir. Dönüş: her karede okunan [(mor_mu, metin)]."""
    for _ in range(isin):
        rd.read(kareler[0], lambda b: True)
    return [rd.read(k, lambda b: True) for k in kareler[1:]]


print("1) palet katmanları, 'kayıpsız mı' ölçüsü, ızgara")
img = np.zeros((30, 120, 3), np.uint8)
for j, c in enumerate(core.LOG_PALETTE):                                     # (harf kalınlığında, 2 piksellik çizgiler)
    img[4:6, 4 + 20 * j:14 + 20 * j] = c                                     # tam renk
    img[14:16, 4 + 20 * j:14 + 20 * j] = tuple(int(v * 0.714) for v in c)    # kenar tonu (kararmış)
    img[24:26, 4 + 20 * j:14 + 20 * j] = tuple(min(255, v + 6) if v < 250 else v - 6 for v in c)   # yakın ama tam değil
lay = core.palette_layers(img)
s("katman yalnızca TAM renkteki pikselleri alır (ton ve yakın renk girmez)", all(int(l.sum()) == 20 and l[4:6].sum() == 20 for l in lay),
  [int(l.sum()) for l in lay])
kar = np.full((30, 120, 3), 235, np.uint8)
kar[5:25, 10:50] = 255                                       # parlak zeminde doymuş beyaz bir leke: komşusunda koyu piksel yok
kar[8:12, 80:84] = 10
kar[9:11, 84:100] = 255                                      # koyu kenar çizgisinin yanında beyaz: yazı
lk = core.palette_layers(kar)[core.PAL_WHITE]
s("katman, komşuluğunda koyu piksel olmayan aynı renkli pikselleri almaz (karın / göğün doymuş beyazı yazı değildir)",
  int(lk[5:25, 10:50].sum()) == 0 and int(lk[9:11, 84:86].sum()) == 4, (int(lk[5:25, 10:50].sum()), int(lk[9:11, 84:100].sum())))
koyu0 = kare(0)
ex, near, cal = core.palette_exact(koyu0)
s("çizilmiş (kayıpsız) kutuda yakın renkteki piksellerin hepsi tam renktedir", near > 1000 and ex == near and cal == core.LOG_PALETTE, (ex, near, cal))
jpg = cv2.imdecode(cv2.imencode(".jpg", koyu0, [cv2.IMWRITE_JPEG_QUALITY, 85])[1], cv2.IMREAD_COLOR)
ex2, near2, _c = core.palette_exact(jpg)
s("JPEG'den geçmiş aynı görüntüde renkler kesin değildir (yakın renkteki pikseller ya yok ya da çoğu tam değil)",
  near2 < 150 or ex2 < 0.7 * near2, (ex2, near2))
kayik = koyu0.copy()
kayik[(koyu0 == np.array(ortak.OYUN_SARI, np.uint8)).all(axis=2)] = (0, 254, 254)        # ekran kartı sarıyı bir birim koyu çiziyor
ex3, near3, cal3 = core.palette_exact(kayik)
s("renk bir birim kaymışsa ölçülen palet onu izler (katmanlar boş kalmaz)", cal3[core.PAL_YELLOW] == (0, 254, 254) and ex3 >= 0.9 * near3
  and int(core.palette_layers(kayik, cal3)[core.PAL_YELLOW].sum()) > 100, (cal3, ex3, near3))
f = [145, 568, 0, 24, 0, 0, 0, 0, 4, 240, 69, 418, 114, 132, 363, 43]         # gerçek katlanmış yoğunluk (alt uzantı 3. satırda)
s("ızgara boşluktan: alt uzantıların küçük tepesi boşluğu bölse de yazının başı bulunur (her kaydırmada)",
  all(core.gap_phase(np.roll(f, r)) == (9 + r) % 16 for r in range(16)), [core.gap_phase(np.roll(f, r)) for r in range(16)])
s("yazı yoksa ızgara ölçülmez", core.gap_phase([0] * 16) is None)
tops = [core.grid_top(1.4999999999999951, 15.0, k) for k in range(1, 20)]
s("ızgara satır başları tutarlı yuvarlanır (faz tam buçuğa denk gelse de hepsi aynı kesirde)", len(set(t % 15 for t in tops)) == 1, [t % 15 for t in tops])
eski = [int(round(1.4999999999999951 + (k - 1) * 15.0)) for k in range(1, 20)]
s("ön koşul: 4.22'nin yuvarlaması aynı fazda satırları dönüşümlü bir piksel kaydırıyordu", len(set(t % 15 for t in eski)) == 2, [t % 15 for t in eski])

print("2) koyu kutu: satır renkleri ve akış")
rd = detectors.LineReader(crop_right=0, color=True)
kareler = [kare(i) for i in range(0, 15)]
okunan = oynat(rd, kareler)
st = rd.stats
s("renk kipi devrede (kareler renk kipiyle okundu), hizalama temiz", rd._mode and st["color"] >= 14 and st["align_fail"] == 0 and st["giveup"] == 0
  and st["veto"] == 0 and st["partial"] == 0, {k: st[k] for k in ("color", "legacy", "align_fail", "giveup", "veto", "partial", "scroll")})
s("her kaymada tam bir yeni satır okunur", [len(o) for o in okunan] == [1] * 14, [len(o) for o in okunan])
beklenen = ["Coins" in t or " got " in t or t.startswith("Picked up") for t in AKIS[17:17 + 14]]
s("yalnızca MOR satır coin / drop adayıdır: mavi 'Recovered' ve öbür renkler değil", [o[0][0] for o in okunan] == beklenen,
  list(zip([o[0][0] for o in okunan], AKIS[17:31])))
son = AKIS[14:14 + 17]
gorunen = [c for c in rd.cls if c >= 0]
s("görünen her satırın rengi doğru (sarı / kırmızı / mor / beyaz / mavi)", gorunen[-12:] == [SINIF[ortak.oyun_rengi(t)] for t in son][-12:],
  (gorunen, [SINIF[ortak.oyun_rengi(t)] for t in son]))
rd0 = detectors.LineReader(crop_right=0)
okunan0 = oynat(rd0, kareler)
s("eski maske (color=False) aynı karelerde eskisi gibi çalışır; mavimsi her satırı 'mavi' sayar", rd0.stats["color"] == 0 and rd0.stats["legacy"] > 0
  and [len(o) for o in okunan0] == [1] * 14 and sum(o[0][0] for o in okunan0) > sum(beklenen), (rd0.stats["legacy"], sum(o[0][0] for o in okunan0)))

print("3) saydam (karartılmamış) kutu: arkası her karede değişen parlak sahne")
arkalar = [ortak.zemin(W, H, ("orman", "gok")[i % 2], 10 + i) for i in range(15)]
saydam = [kare(i, arka=arkalar[i]) for i in range(15)]
rd = detectors.LineReader(crop_right=0, color=True)
okunan = oynat(rd, saydam)
st = rd.stats
s("renk kipi: hizalama temiz, her kaymada tam bir yeni satır, renkler doğru", st["align_fail"] == 0 and st["giveup"] == 0 and st["veto"] == 0
  and [len(o) for o in okunan] == [1] * 14 and [o[0][0] for o in okunan] == beklenen, ({k: st[k] for k in ("align_fail", "giveup", "veto", "partial")}, [len(o) for o in okunan]))
m_koyu, _l = rd._layers(kare(3))
m_say, _l = rd._layers(kare(3, arka=arkalar[4]))
s("yazı maskesi arkadaki sahneden bağımsız: koyu ve saydam kutuda birebir aynı", bool((m_koyu == m_say).all()) and int(m_koyu.sum()) > 1000, int((m_koyu != m_say).sum()))
rd0 = detectors.LineReader(crop_right=0)
okunan0 = oynat(rd0, saydam)
st0 = rd0.stats
s("ön koşul: eski maske aynı karelerde şaşıyor (hizalama hatası / eksik ya da fazla satır)", st0["align_fail"] + st0["veto"] + st0["partial"] + st0["giveup"] > 0
  or [len(o) for o in okunan0] != [1] * 14, ({k: st0[k] for k in ("align_fail", "giveup", "veto", "partial")}, [len(o) for o in okunan0]))

# kar: zeminin kendisi doymuş beyaz piksellerle dolu (beyaz yazının rengi). Harflerin kenar çizgisine komşu beyaz zemin
# pikselleri beyaz katmana karışabilir (yalnızca beyaz satırların imzasını etkiler); satır kaçmamalı, renk şaşmamalı.
karli = [kare(i, arka=ortak.zemin(W, H, "kar", 40 + i)) for i in range(15)]
rd = detectors.LineReader(crop_right=0, color=True)
okunan = oynat(rd, karli)
duz = [b for o in okunan for b, _t in o]
s("kar (doymuş beyaz zemin): hiçbir satır kaçmaz, mor satırlar doğru tanınır, vazgeçme yok", len(duz) == 14 and duz == beklenen and rd.stats["giveup"] == 0,
  ([len(o) for o in okunan], {k: rd.stats[k] for k in ("align_fail", "giveup", "veto", "partial")}))

print("4) kayıplı görüntü: eski maskeye dönülür")
kayipli = [cv2.imdecode(cv2.imencode(".jpg", k, [cv2.IMWRITE_JPEG_QUALITY, 85])[1], cv2.IMREAD_COLOR) for k in kareler]
rd = detectors.LineReader(crop_right=0, color=True)
okunan = oynat(rd, kayipli)
s("renkler kesin değilse renk kipi hiç kullanılmaz (4.22 gibi okur)", rd.stats["color"] == 0 and rd.stats["legacy"] > 10 and rd._exact is False
  and sum(len(o) for o in okunan) >= 12, ({k: rd.stats[k] for k in ("color", "legacy")}, rd._exact, [len(o) for o in okunan]))
rd = detectors.LineReader(crop_right=0, color=True)
oynat(rd, kareler[:6])
n0 = rd.stats["legacy"]
for i in range(4 * rd.EXACT_EVERY):                          # görüntü kaynağı bozuldu (ölçeklenmiş pencere): birkaç ölçüm sonra dönülür
    rd.read(kayipli[6 + i % 6], lambda b: True)
s("oturum ortasında görüntü kayıplı olursa birkaç ölçüm sonra eski maskeye geçilir", rd._exact is False and rd.stats["legacy"] > n0, (rd._exact, rd.stats["legacy"] - n0))
bos = detectors.LineReader(color=True)
s("kutuda yazı yokken karar verilmez", bos._color_mode(np.zeros((272, 400, 3), np.uint8)) is False and bos._exact is None)
rd = detectors.LineReader(crop_right=0, color=True)
oynat(rd, kayipli[:6])
for i in range(8):                                           # görüntü düzeldi: tek ölçüm yeter
    rd.read(kareler[6 + i % 6], lambda b: True)
s("eski maskedeyken kayıpsız görüntü gelince renk kipine hemen dönülür", rd._exact is True and rd.stats["color"] > 0, (rd._exact, rd.stats["color"]))

print("5) palette olmayan renkte yazı")
YESIL = (0, 255, 0)


def yesilli(i):
    img = ortak.mesaj_kutusu(KOSE[0], KOSE[1], W=W, H=H, satirlar=AKIS[i:i + 12], palet=True)
    for j, t in enumerate(("Nation Point +5", "Clan notice: war at 21:00", "Event started")):
        ortak.oyun_yazisi_kesin(img, t, BOLGE[0] + 8, KOSE[1] - 12 - (12 + 3 - j) * 16, 13, YESIL)
    return np.ascontiguousarray(img[BOLGE[1]:BOLGE[3], BOLGE[0]:BOLGE[2] - 38])


rd = detectors.LineReader(crop_right=0, color=True)
for _ in range(6):
    rd.read(yesilli(0), lambda b: True)
ilk = rd.stats["rows"]
for i in range(20):
    rd.read(yesilli(0), lambda b: True)
s("ön koşul: yeşil satırlar başta görülmüyordu (palet dışı)", ilk == 12, ilk)
s("düz renkli yeni yazı rengi birkaç karede öğrenilir, satırları görülür", YESIL in rd.extra and rd.stats["extra"] == 1 and rd.stats["rows"] == 15, (rd.extra, rd.stats["rows"]))
s("öğrenilen renkteki satırlar coin / drop adayı sayılmaz", all(c != core.PAL_VIOLET for c in rd.cls[:6]) and max(rd.cls) == 5, rd.cls)
rd = detectors.LineReader(crop_right=0, color=True)
for i in range(30):
    rd.read(kare(0, arka=arkalar[i % 15]), lambda b: True)
s("saydam kutunun arkasındaki sahne 'yeni yazı rengi' diye öğrenilmez", rd.extra == [], rd.extra)

print("6) kaydırma çubuğu · ızgaranın kararlılığı · kesik satır")
rd = detectors.LineReader(crop_right=0, color=True)
genis = [kare(i, sag=0) for i in range(15)]                 # okunan alan kaydırma çubuğunu da içeriyor (4.21'in hatası)
okunan = oynat(rd, genis)
mask, _l = rd._layers(genis[3])
s("kaydırma çubuğunun düğmeleri (turuncu, camgöbeği) yazı sayılmaz", int(mask[:, -30:].sum()) == 0 and rd.stats["veto"] == 0 and rd.stats["partial"] == 0
  and [len(o) for o in okunan] == [1] * 14, (int(mask[:, -30:].sum()), [len(o) for o in okunan]))
rd = detectors.LineReader(crop_right=0, color=True)
ayracli = list(AKIS)
ayracli[20:20] = ["You have lost the [Blood of wolf] item(s)", "[Quest] {Hunt} |Deruvish| (12/40)"]
k2 = [kare(i, satirlar=ayracli) for i in range(0, 16)]
okunan = oynat(rd, k2)
faz0 = rd._phase
s("olağan harflerden yukarı taşan harfler (köşeli ayraç) görününce ızgara yenilenmez, satır hafızası silinmez",
  rd._phase == faz0 and "ilk" not in [t[2] for t in rd.trace] and [len(o) for o in okunan] == [1] * 15, (faz0, rd._phase, [t[2] for t in rd.trace], [len(o) for o in okunan]))
rd = detectors.LineReader(crop_right=0, color=True)
kesik = [kare(i, kes=18) for i in range(0, 15)]             # bölgenin alt kenarı en alttaki satırın harflerini kesiyor
okunan = oynat(rd, kesik)
duz = [b for o in okunan for b, _t in o]
s("alt kenarın kestiği satır 'olduğu gibi' okunmaz, bekletilir; yukarı kayınca bir kez okunur", rd.stats["cut"] >= 13 and rd.stats["held"] >= 13
  and [len(o) for o in okunan] == [0] + [1] * 13 and duz == ["Coins" in t or " got " in t or t.startswith("Picked up") for t in AKIS[17:30]],
  ({k: rd.stats[k] for k in ("cut", "held")}, [len(o) for o in okunan], duz))
import tracker
s("takipçi mesaj kutusunu renk kipiyle okur; 'log_color' ayarıyla kapatılabilir", ortak.takipci().log_reader.color is True
  and ortak.takipci(log_color=False).log_reader.color is False and ortak.takipci().chat_reader.color is False)

print("7) gerçek kareler: ikinci bilgisayarın saydam zeminli kutusu")
A1 = os.path.join(ortak.VERI, "arkadas_1", "hizalama")
filmler = sorted(glob.glob(os.path.join(A1, "*_bilgi.json")))
if not filmler:
    s.atla("ikinci bilgisayarın kareleri yok (testler/veri/arkadas_1)")
else:
    say = {False: {"ok": 0, "diger": 0}, True: {"ok": 0, "diger": 0}}
    tam = yakin = 0
    anahtar = {}
    for bj in filmler:
        info = json.load(open(bj, encoding="utf-8"))
        film = ortak.oku(bj.replace("_bilgi.json", "_film.png"))
        fr, y = [], 0
        for k in info["kareler"]:
            fr.append(np.ascontiguousarray(film[y:y + k["yukseklik"], :k["genislik"]]))
            y += k["yukseklik"] + info["ayrac"]
        for renk in (False, True):
            rd = detectors.LineReader(crop_right=0, color=renk)
            for _ in range(6):
                rd.read(fr[0], lambda b: True)
            rd.trace.clear()
            for f1 in fr[1:]:
                rd.read(f1, lambda b: True)
            for t in rd.trace:
                say[renk]["ok" if t[2] == "ok" else "diger"] += 1
        e, n, _c = core.palette_exact(fr[0])
        tam, yakin = tam + e, yakin + n
    s("saydam kutunun kareleri kayıpsızdır: yakın renkteki piksellerin hepsi tam renkte", yakin > 20000 and tam >= 0.99 * yakin, (tam, yakin))
    s("gerçek karelerde renk kipi eski maskeden daha çok kare hizalar (%d / %d)" % (say[True]["ok"], say[False]["ok"]),
      say[True]["ok"] >= say[False]["ok"] and say[False]["ok"] >= 40, say)

print("7) gerçek film: oyunda yazı boyutu oturum sürerken değiştirildi (5.0)")
FD = os.path.join(ortak.VERI, "font_degisimi_1")
if not os.path.exists(os.path.join(FD, "bilgi.json")):
    s.atla("testler/veri/font_degisimi_1 yok (yerel kayıt: 03.12.2026 20:47, satır aralığı 16 -> 18 piksel)")
else:
    # Kara kutu kaydı: dört kare eski boyutta (16 px), dört kare yeni boyutta (18 px); AYNI satırlar baştan çizilmiş.
    # Deneme 1'de: üç hizasız kare, vazgeçme; sonraki yanlış kaymalar bir coin satırını iki kez saydırdı.
    info = json.load(open(os.path.join(FD, "bilgi.json"), encoding="utf-8"))
    film = ortak.oku(os.path.join(FD, "film.png"))
    fr, y = [], 0
    for k in info["kareler"]:
        fr.append(np.ascontiguousarray(film[y:y + k["yukseklik"], :k["genislik"]]))
        y += k["yukseklik"] + info["ayrac"]
    for renk in (True, False):
        rd = detectors.LineReader(crop_right=0, color=renk)
        yeni = []
        for f1 in [fr[0]] * 6 + fr[1:4]:
            yeni += rd.read(f1, lambda b: True)
        once = (rd.stats["pitch"], len(yeni))
        for f1 in fr[4:] + [fr[7]] * 8:
            yeni += rd.read(f1, lambda b: True)
        st = rd.stats
        s("%s: yeni aralığa vazgeçmeden geçilir (16 -> 18 px), hiçbir satır yeniden okunmaz" % ("renk kipi" if renk else "eski maske"),
          once == (16.0, 0) and st["pitch"] == 18.0 and st["regrid"] == 1 and st["giveup"] == 0 and st["align_fail"] == 0 and not yeni
          and rd.trace[-1][2] == "ok", (once, {k: st[k] for k in ("pitch", "regrid", "giveup", "align_fail")}, len(yeni), rd.trace[-1][2]))
s.bitir()
