# -*- coding: utf-8 -*-
"""KO Takip testlerinin ortak araçları.

Testler düz betiklerdir: her biri tek başına çalışır (python testler/test_karakter.py), sonucu satır satır yazar ve
hata varsa 1 ile çıkar. Hepsini birden çalıştırmak için: python testler/calistir.py

Kurallar:
  * Testler ÇALIŞAN UYGULAMAYA ve kişisel dosyalara (ko_takip.json, gecmis.json, esyalar.json, Raporlar) dokunmaz.
    Dosya yazan test, yolları gecici_klasor() ile geçici bir klasöre çevirir.
  * Oyundan alınmış gerçek görüntüler depoda YOKTUR (başka oyuncuların adlarını ve sohbetini içerir). Gerçek görüntü
    isteyen bölümler testler/veri/ ve Raporlar/Goruntuler klasörlerine bakar; yoksa o bölüm 'atlandı' diye geçilir.
"""
import os, sys, glob, time, tempfile, collections

sys.dont_write_bytecode = True
KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if KOK not in sys.path:
    sys.path.insert(0, KOK)
VERI = os.path.join(KOK, "testler", "veri")


class Sayac(object):
    """Denetim sayacı: s = Sayac(); s("ad", koşul, ek_bilgi); ... ; s.bitir()"""

    def __init__(self):
        self.hatalar = []
        self.n = 0
        self.atlanan = []

    def __call__(self, ad, tamam, ek=""):
        self.n += 1
        print(("  TAMAM  " if tamam else "  HATA   ") + ad + (" · " + str(ek)[:300] if ek != "" and not tamam else ""))
        if not tamam:
            self.hatalar.append(ad)
        return bool(tamam)

    def atla(self, neden):
        self.atlanan.append(neden)
        print("  ATLANDI  " + neden)

    def bitir(self):
        print("\nSONUÇ: %s · %d denetim%s" % ("TAMAM" if not self.hatalar else "HATA (%d): %s" % (len(self.hatalar), "; ".join(self.hatalar)),
                                             self.n, " · %d bölüm atlandı" % len(self.atlanan) if self.atlanan else ""))
        sys.exit(1 if self.hatalar else 0)


def gecici_klasor(onek="kt_test_"):
    """Uygulamanın dosya yollarını (ayar, geçmiş, eşyalar, raporlar, durum) geçici bir klasöre çevirir; klasörü döndürür.
    ko_takip'i içe aktaran her test, motoru kurmadan ÖNCE bunu çağırmalıdır."""
    import runtime as kt
    d = tempfile.mkdtemp(prefix=onek)
    os.makedirs(os.path.join(d, "Raporlar"), exist_ok=True)
    kt.APP_DIR = d
    kt.CFG_PATH = os.path.join(d, "ko_takip.json")
    kt.ITEMS_PATH = os.path.join(d, "esyalar.json")
    kt.HISTORY_PATH = os.path.join(d, "gecmis.json")
    kt.STATUS_PATH = os.path.join(d, "durum.json")
    kt.ERR_LOG = os.path.join(d, "hata_kaydi.txt")
    kt.CAPTURE_DIAG_PATH = os.path.join(d, "yakalama_teshis.txt")
    kt.REPORT_DIR = os.path.join(d, "Raporlar")
    kt.SHOT_DIR = os.path.join(d, "Raporlar", "Goruntuler")
    return d


# ------------------------------------------------------------------ takipçi (oyun olmadan)
def bilinen(tr, main="", members=""):
    """Sınama kısayolu: karakter (sol üstten okunmuş gibi) ve parti üyeleri (yazımı kesinleşmiş gibi) önceden tanınır.
    5.0'a kadar bunu Ayarlar'daki 'Karakter adı' ve 'Bilinen adlar' yapardı; o ayarlar 5.1'de kaldırıldı. Uygulamada
    karakter sol üstten okunur, üyeler panelden tanınır; yazım, drop satırında görülünce ya da 'Bu kişi aslında X'
    birleştirmesiyle kesinleşir."""
    with tr.lock:
        kesin_adlar(tr.names, (members or "").split(","))
        if (main or "").strip():
            tr._set_main(tr.names.add_main(main.strip(), fixed=True), "ekran", quiet=True)
    return tr


def tahmin(tr, ad):
    """Ekrandan doğrulanmamış karakter adı (drop satırlarından çıkarılmış gibi): yanlış olabilir, ekrandaki ad düzeltir."""
    with tr.lock:
        tr._set_main(tr.names.add_main(ad, fixed=True), "drop", quiet=True)
    return tr


def kesin_adlar(nb, names):
    """İsim defterine yazımı KESİN parti üyeleri ekler (okunan her ad önce bunlara bağlanır)."""
    import core
    for nm in [n for n in (core._clean_name(x) for x in names) if len(n) >= 3]:
        key = nb._near(nm, 0.85) or nm
        nb.party.add(nm, key)
        nb.party.fixed[key] = nm
        nb.soft.discard(key)
    return nb


def takipci(main="", members="", items=None, **cfg_over):
    """Dosyaya dokunmayan bir Tracker: (tr). tr.olaylar = yayınlanan (tür, metin, seviye) listesi."""
    import core, itemdb, tracker
    cfg = dict(core.DEFAULT_CONFIG)
    cfg["regions"] = dict(core.DEFAULT_CONFIG["regions"])
    cfg.update(shots_enabled=False, cost_enabled=False)
    cfg.update(cfg_over)
    db = itemdb.ItemDB()
    for name, price, kw in items or (("Mirage Dagger", 400000, {"valuable": True}), ("Wings of Harpy", 100, {}),
                                     ("Potion of Soul", 5000, {"track": True}), ("Raptor", 250000, {"valuable": True})):
        db.set(name, price, **kw)
    olaylar = []
    tr = tracker.Tracker(cfg, lambda k, t, l="info": olaylar.append((k, t, l)), db)
    tr.olaylar = olaylar
    bilinen(tr, main, members)
    # Takipçi, mesaj kutusu hizalanamayınca teşhis görüntüsünü uygulamanın KENDİ klasörüne (Raporlar/teshis_hizalama)
    # yazar ve yalnızca son 20 olayı saklar. Test takipçisi oraya yazmamalı: kullanıcının gerçek olaylarını döndürüp
    # siler (1.12.2026'da gerçek karelerle yapılan denemeler dört gerçek olayı böyle sildi).
    tr.log_reader.on_giveup = None
    return tr


class _Saat(object):
    """tracker modülünün gördüğü saat: time() sabit bir anı döndürür, gerisi gerçek time modülüdür."""

    def __init__(self, t):
        self.t = t

    def time(self):
        return self.t

    def __getattr__(self, name):
        return getattr(time, name)


def panel(tr, adlar, now=None, tekrar=1, can=None):
    """Parti panelinde bu adlar okunmuş gibi davranır ('tekrar' kez). Takipçinin GERÇEK panel işleme kodu çalışır
    (Tracker.process_party_hp: kişi sayısı, ad oylaması, can uyarıları, karakter / liste denetimleri); yalnızca ekran
    okuyan iki işlev (bar bulma, ad OCR'ı) hazır sonuç döndürür.
    adlar: slot sırasıyla okunan yazılar (None = o slotun adı okunamadı) · can: {slot: can yüzdesi} (varsayılan 90)
    now: panelin okunduğu an (sanal saat; verilmezse şimdi)."""
    import tracker
    slots = [{"slot": i, "y": 10 + 51 * i, "pct": float((can or {}).get(i, 90)), "bar": True} for i in range(len(adlar))]
    names = {i: n for i, n in enumerate(adlar) if n}
    hp, real = tr.hp, tracker.time
    a0, r0 = hp.analyze, hp.read_names
    hp.analyze = lambda fr, max_slots=8: [dict(x) for x in slots]
    hp.read_names = lambda fr, sl, force=False, variant=0: dict(names)
    if now is not None:
        tracker.time = _Saat(now)
    try:
        for _ in range(tekrar):
            with tr.lock:
                tr._pn["t"] = 0.0                # (ad okuması her çağrıda yapılsın)
            tr.process_party_hp(None)
    finally:
        hp.analyze, hp.read_names, tracker.time = a0, r0, real


def ekran_adi(tr, ad, tekrar=1, ikinci=None):
    """Sol üstteki ad satırından 'ad' okunmuş gibi davranır (OCR yerine). ikinci: ikinci hazırlığın okuduğu (varsayılan aynı)."""
    import core
    asil = core.read_hud_all
    core.read_hud_all = lambda fr, which=None: [ad, ad if ikinci is None else ikinci]     # (iki hazırlık tek seferde)
    try:
        for _ in range(tekrar):
            with tr.lock:
                tr._hud["t"] = 0.0
            tr.read_main_name(None)
    finally:
        core.read_hud_all = asil


def satirlar(tr, *lines):
    for l in lines:
        tr.handle_line(l)


def kisiler(tr):
    """{görünen ad: {eşya: adet}} (boş olmayanlar)"""
    return {w: dict(c) for w, c in tr.snapshot()["items"].items() if c}


# ------------------------------------------------------------------ gerçek görüntüler (varsa)
def sabit_kareler():
    """testler/veri/tam_ekran klasöründeki seçilmiş tam ekran görüntüleri (yoksa boş liste). Yerleşim testleri bunları
    kaynak alır: sonuç, uygulama o sırada yeni görüntü kaydetse de değişmez."""
    d = os.path.join(VERI, "tam_ekran")
    return sorted(glob.glob(os.path.join(d, "*.jpg")) + glob.glob(os.path.join(d, "*.png")))


def gercek_kareler(en_cok=None):
    """Uygulamanın olay anlarında kaydettiği tam ekran görüntüleri (Raporlar/Goruntuler); yoksa testler/veri/tam_ekran."""
    out = []
    for d in (os.path.join(KOK, "Raporlar", "Goruntuler"), os.path.join(VERI, "tam_ekran")):
        out += sorted(glob.glob(os.path.join(d, "*.jpg")) + glob.glob(os.path.join(d, "*.png")))
        if out:
            break
    if en_cok and len(out) > en_cok:
        step = len(out) / float(en_cok)
        out = [out[int(i * step)] for i in range(en_cok)]
    return out


def oku(path):
    import numpy as np, cv2
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)


def tesseract_var():
    import core
    return bool(core.tesseract_version())


# ------------------------------------------------------------------ çizilmiş (sentetik) oyun arayüzü
# Gerçek görüntülerden ölçülen düzen (arayüz ölçeği 1.0; oyun penceresinin sol üstüne göre):
#   bar yuvaları x 27..219 (193 piksel) · can barı satır 36..47 · mana barı satır 52..63 · aralarında gri çizgi (satır 50)
#   yuvanın sağında dikey çerçeve çizgisi (x 220) · ad satırı 'Lv70 Ad' barların üstünde (satır ~12..26, x 32'den)
RENK = {"kirmizi": (40, 30, 200), "mor": (135, 55, 125), "turuncu": (30, 120, 220), "mavi": (225, 55, 30)}       # BGR


def hud_ciz(img, k=1.0, hp=0.8, mp=0.6, ad="SilentArcher", lv=70, hp_renk="kirmizi", yazi=True):
    """img'in sol üstüne oyunun 'kendi barların' penceresini çizer (ölçek k; hp / mp: 0..1 doluluk). img döner."""
    import cv2
    R = lambda v: int(round(v * k))
    cv2.rectangle(img, (R(10), R(4)), (R(246), R(82)), (22, 26, 22), -1)                 # pencere gövdesi (koyu)
    cv2.rectangle(img, (R(24), R(32)), (R(222), R(67)), (95, 100, 92), -1)               # yuvaların çerçevesi (gri)
    for top, frac, renk in ((36, hp, RENK[hp_renk]), (52, mp, RENK["mavi"])):
        y0, y1, x0, x1 = R(top), R(top + 12), R(27), R(27) + R(193)
        img[y0:y1, x0:x1] = (0, 0, 0)                                                    # boş yuva: siyah
        n = int(round((x1 - x0) * max(0.0, min(1.0, frac))))
        if n > 0:
            img[y0:y1, x0:x0 + n] = renk
            img[y0, x0:x0 + n] = tuple(min(255, int(c * 1.25) + 30) for c in renk)      # üst satır açık tonlu
        if yazi:                                                                         # bar üstündeki 'şimdi/en çok' yazısı
            t = "%d/%d" % (int(2067 * frac), 2067)
            fs = 0.36 * k
            (tw, th), _b = cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
            cv2.putText(img, t, (x0 + ((x1 - x0) - tw) // 2, y1 - max(1, (y1 - y0 - th) // 2)), cv2.FONT_HERSHEY_SIMPLEX, fs,
                        (255, 255, 255), 1, cv2.LINE_AA)
    if ad:
        yazi_ciz(img, "Lv%d %s" % (lv, ad), R(32), R(11), int(round(13 * k)), (205, 225, 225))
    return img


_FONT = {}


def yazi_ciz(img, text, x, y, px, bgr):
    """img'e (yerinde) düz bir ekran yazı tipiyle yazı çizer: (x, y) yazının sol üstü, px yazı yüksekliği. Oyunun yazı tipine
    benzeyen Tahoma / Arial kullanılır; yoksa OpenCV'nin çizgi yazı tipine düşülür (onun 0'ı çizgilidir: OCR '@' okur)."""
    import numpy as np, cv2
    try:
        from PIL import Image, ImageDraw, ImageFont
        f = _FONT.get(px)
        if f is None:
            for name in ("tahoma.ttf", "arial.ttf", "DejaVuSans.ttf"):
                try:
                    f = ImageFont.truetype(name, px)
                    break
                except OSError:
                    continue
            _FONT[px] = f or False
        if f:
            w, h = int(f.getlength(text)) + 4, px + 6
            x1, y1 = min(img.shape[1], x + w), min(img.shape[0], y + h)
            if x1 - x < 4 or y1 - y < 4:
                return img
            pil = Image.fromarray(np.ascontiguousarray(img[y:y1, x:x1][:, :, ::-1]))
            ImageDraw.Draw(pil).text((0, 0), text, font=f, fill=(bgr[2], bgr[1], bgr[0]))
            img[y:y1, x:x1] = np.asarray(pil)[:, :, ::-1]
            return img
    except ImportError:
        pass
    cv2.putText(img, text, (x, y + px), cv2.FONT_HERSHEY_SIMPLEX, px / 27.0, bgr, 1, cv2.LINE_AA)
    return img


# ------------------------------------------------------------------ oyundaki gibi çizilmiş yazı (rakam okuyucu testleri)
_YT = {}
SARI, MAVI, BEYAZ = (60, 200, 235), (245, 170, 150), (235, 235, 235)        # BGR: altın · coin/drop satırı · düz satır


def yazi_tipi(px):
    """Oyunun yazı tipine benzeyen bir ekran yazı tipi (Tahoma / Arial); yoksa None."""
    if px not in _YT:
        _YT[px] = None
        try:
            from PIL import ImageFont
            for name in ("tahoma.ttf", "arial.ttf", "DejaVuSans.ttf"):
                try:
                    _YT[px] = ImageFont.truetype(name, px)
                    break
                except OSError:
                    continue
        except ImportError:
            pass
    return _YT[px]


def oyun_yazisi(img, text, x, y, px, bgr):
    """Yazıyı OYUNDAKİ GİBİ çizer (yazi_ciz'den farkı): her harf tam piksele oturur (aynı harf her yerde aynı
    piksellerdir), harfler arasında 1 piksel, kelimeler arasında ~yarım satır boşluk vardır. Dönüş: yazının bittiği x."""
    import numpy as np
    from PIL import Image, ImageDraw
    f = yazi_tipi(px)
    pil = Image.fromarray(np.ascontiguousarray(img[:, :, ::-1]))
    d = ImageDraw.Draw(pil)
    cx = int(x)
    for ch in text:
        if ch == " ":
            cx += int(round(px * 0.5))
            continue
        d.text((cx, y), ch, font=f, fill=(bgr[2], bgr[1], bgr[0]))
        cx += int(round(f.getlength(ch))) + 1
    img[:] = np.asarray(pil)[:, :, ::-1]
    return cx


def yazi_genisligi(text, px):
    f = yazi_tipi(px)
    return sum(int(round(px * 0.5)) if ch == " " else int(round(f.getlength(ch))) + 1 for ch in text)


def altin_alani(deger, px=13, tohum=0):
    """Envanterdeki altın alanı: koyu panel, üstte çerçeve çizgisi, sağda simge parçası, sağa yaslı sarı sayı
    ('12,300,963'). tohum: zemindeki hafif parazit (aynı tohum = birebir aynı görüntü)."""
    import numpy as np, cv2
    img = np.full((22, 150, 3), (14, 15, 13), np.uint8)
    img[1, :] = (40, 42, 38)
    img[3:22, 128:150] = (26, 52, 44)
    cv2.circle(img, (140, 5), 9, (150, 140, 20), 2)
    rng = np.random.RandomState(tohum)
    img = np.clip(img.astype(np.int16) + rng.randint(-2, 3, img.shape), 0, 255).astype(np.uint8)
    txt = format(int(deger), ",")
    oyun_yazisi(img, txt, 122 - yazi_genisligi(txt, px), 2, px, SARI)
    return img


def mesaj_satiri(text, renk=MAVI, px=13, tohum=1, x=8):
    """Mesaj kutusundan bir satır: yarı saydam kutunun arkasından geçen (kareden kareye değişen) koyu zemin üstünde yazı."""
    import numpy as np
    img = (zemin(420, px + 7, "gece", tohum).astype(np.float32) * 0.9).astype(np.uint8)
    oyun_yazisi(img, text, x, 1, px, renk)
    return img


def zemin(W, H, tur="orman", tohum=1):
    """Oyun dünyası yerine geçen arka plan: 'orman' (yeşil-kahve gürültü) · 'gok' (El Morad'ın mavimsi-mor göğü:
    mana barının mavisiyle karışan renk) · 'gece' (koyu) · 'kar' (parlak)."""
    import numpy as np, cv2
    rng = np.random.RandomState(tohum)
    base = {"orman": (40, 90, 60), "gok": (225, 150, 160), "gece": (22, 18, 16), "kar": (235, 235, 240)}[tur]
    small = rng.normal(0, 18, (max(2, H // 24), max(2, W // 24), 3))
    noise = cv2.resize(small.astype("float32"), (W, H), interpolation=cv2.INTER_CUBIC)
    return np.clip(np.array(base, "float32")[None, None, :] + noise + rng.normal(0, 4, (H, W, 3)), 0, 255).astype("uint8")


# ------------------------------------------------------------------ envanter ızgarası (5.0)
def envanter_ciz(dolu=(), k=1.0, cols=7, rows=4, kat=1.0):
    """Envanterin slot ızgarasını oyundaki gibi çizer (yalnızca ızgara: bölgenin kendisi). Ölçüler gerçek karelerden
    (ölçek 1.0, hücre 49 piksel): hücreler arasında 2 piksellik gri AYRAÇ çizgisi (parlaklık ~42), iki yanında ikişer
    piksel siyah şerit; boş slotun içi neredeyse siyah (~8), dolu slotta açık gri çerçeve ve renkli simge.
    dolu: dolu slotların sıra numaraları (0..cols*rows-1) · kat: karartma (onay kutusu açıkken pencere kararır)."""
    import numpy as np
    p = int(round(49 * k))
    img = np.zeros((rows * p, cols * p, 3), np.uint8)
    rng = np.random.RandomState(7)
    for r in range(rows):
        for c in range(cols):
            x0, y0 = c * p, r * p
            ic = img[y0 + 2:y0 + p - 4, x0 + 2:x0 + p - 4]                       # hücrenin içi (çerçeve dahil)
            ic[:] = 8
            if r * cols + c in set(dolu):
                ic[:] = (85, 85, 85)
                ic[1:-1, 1:-1] = (153, 153, 153)
                ic[2:-2, 2:-2] = (85, 85, 85)
                ic[3:-3, 3:-3] = rng.randint(20, 240, (ic.shape[0] - 6, ic.shape[1] - 6, 3))
            img[y0:y0 + p, x0 + p - 2:x0 + p] = 42                               # sağ ayraç
            img[y0 + p - 2:y0 + p, x0:x0 + p] = 42                               # alt ayraç
    return (img.astype(np.float32) * kat).astype(np.uint8) if kat != 1.0 else img


# ------------------------------------------------------------------ oyunun onay penceresi (5.0)
PENCERE_KALIP = (13, 35, 11, 33, 52, 65, 68, 40, 32, 13)     # çerçevenin kesiti, DIŞTAN İÇE (ölçek 1.0; gerçek görüntülerden)


def pencere_ciz(img, k=1.0, yazi="Disconnected from server (3) (0)", merkez=None, dugme=True):
    """img'e (yerinde) oyunun onay penceresini çizer: 'Disconnected from server' / 'Press OK to teleport back…' bu
    pencerede çıkar. Opak çerçeve (dört kenarda aynı kalıp: koyu çizgi - gri sırt - koyu çizgi), koyu iç alan, beyaz yazı,
    Confirm düğmesi. Ölçüler gerçek ekran görüntülerinden (ölçek 1.0: dış boyut 345 x 285, sırtlar arası 332 x 270).
    merkez: pencerenin ortası (x, y); verilmezse img'in ortası. Pencere img'in dışına taşarsa taşan kısmı çizilmez."""
    import numpy as np, cv2
    H, W = img.shape[:2]
    cx, cy = merkez or (W // 2, H // 2)
    w, h = int(round(345 * k)), int(round(285 * k))
    n = max(6, int(round(len(PENCERE_KALIP) * k)))
    kal = np.interp(np.linspace(0, len(PENCERE_KALIP) - 1, n), np.arange(len(PENCERE_KALIP)), PENCERE_KALIP)
    d = np.zeros((h, w, 3), np.uint8)
    rng = np.random.RandomState(11)
    d[:] = np.clip(18 + rng.randint(-4, 5, (h, w, 1)), 0, 255)                          # iç alan: koyu, hafif dokulu
    for i, v in enumerate(kal):
        v = int(round(v))
        cv2.rectangle(d, (i, i), (w - 1 - i, h - 1 - i), (int(v * 0.92), v, int(v * 0.96)), 1)
    px = max(9, int(round(13 * k)))
    if yazi:
        for j, satir in enumerate(yazi.split("\n")):
            yazi_ciz(d, satir, int(round(28 * k)), int(round(78 * k)) + j * (px + 3), px, (235, 235, 235))
    if dugme:
        bw, bh = int(round(98 * k)), int(round(26 * k))
        bx, by = (w - bw) // 2, h - int(round(52 * k))
        cv2.rectangle(d, (bx, by), (bx + bw, by + bh), (38, 52, 46), -1)
        cv2.rectangle(d, (bx, by), (bx + bw, by + bh), (95, 120, 110), 1)
        yazi_ciz(d, "Confirm", bx + int(round(26 * k)), by + int(round(5 * k)), px, (150, 215, 230))
    x0, y0 = cx - w // 2, cy - h // 2
    ax0, ay0, ax1, ay1 = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if ax1 > ax0 and ay1 > ay0:
        img[ay0:ay1, ax0:ax1] = d[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0]
    return img


# ------------------------------------------------------------------ mesaj kutusunun kaydırma çubuğu (4.22)
def kutu_zemini(W=1000, H=700, tur=None, kat=1.0):
    """Mesaj kutusunun arkası: tur None ise oyundaki gibi neredeyse siyah (parlaklık ~6); 'orman' / 'kar' ise yarı saydam
    kutunun arkasından görünen parlak dünya (kat: karartma)."""
    import numpy as np
    if tur is None:
        rng = np.random.RandomState(4)
        return np.clip(6 + rng.randint(-2, 3, (H, W, 3)), 0, 255).astype(np.uint8)
    return (zemin(W, H, tur, 5).astype(np.float32) * kat).astype(np.uint8)


def kaydirma_cubugu(img, x1, y1, k=1.0, boy=250, dugme=True):
    """Mesaj kutusunun kaydırma çubuğunu oyundaki gibi çizer; (x1, y1) = bölgenin sağ / alt kenarı (kutunun sağ kenarının
    2 piksel içi ve kutunun alt kenarı). Ölçüler gerçek karelerden alındı (ölçek 1.0 ve 1.1): iki ince çizgi (zeminden
    ~25 parlak) 9k arayla, aralarında zeminden koyu dolgu ve dipte turuncu tutamaç; izin altında turuncu ▼ düğmesi, onun
    altında mavi benekli 'en alta in' düğmesi (dugme=False: benek yok — kutunun altı örtülü). img yerinde değişir."""
    import numpy as np, cv2
    R = lambda v: int(round(v * k))
    xl, d = x1 - R(17), R(9)
    y_end = y1 - R(46)                               # izin son satırı
    y_top = max(2, y_end - R(boy))
    seg = img[y_top:y_end + 1].astype(np.float32)
    bg = seg[:, xl - 2:xl].max(axis=2).mean(axis=1)                           # satırın zemin parlaklığı
    seg[:, xl + 1:xl + d] *= 0.3                                               # izin koyu dolgusu
    for x in (xl, xl + d):
        seg[:, x] = np.clip(bg + 25, 0, 255)[:, None]
    img[y_top:y_end + 1] = np.clip(seg, 0, 255).astype(np.uint8)
    img[max(y_top, y_end - R(24)):y_end + 1, xl + 2:xl + d - 1] = (20, 150, 215)    # tutamaç (turuncu), izin dibinde
    for top in (y_end + R(5), y1 - R(20)):                                    # ▼ düğmesi · mavi düğme (koyu gövde, çerçeve)
        a, b = xl - R(3), xl + d + R(3) + 1
        img[top:top + R(15), a:b] = (40, 55, 70)
        img[top, a + 2:b - 2] = (85, 160, 190)
        img[top + R(15) - 1, a + 2:b - 2] = (10, 60, 100)
        img[top:top + R(15), a] = (55, 160, 210)
        img[top:top + R(15), b - 1] = (5, 60, 85)
    cv2.fillConvexPoly(img, np.array([[xl + 2, y_end + R(8)], [xl + d - 2, y_end + R(8)], [xl + d // 2, y_end + R(14)]]), (20, 150, 210))
    if dugme:
        img[y1 - R(16):y1 - R(16) + max(4, R(5)), xl + 2:xl + d - 1] = (250, 222, 60)     # mavi benek
    return img


MESAJ_SATIRLARI = ["Using Light Feet", "40 SP Used", "Picked up 708 Coins.", "Using Thrust", "Deruvish received 6395 damage",
                   "140 SP Recovered", "Picked up 672 Coins.", "NaughtyThief got Potion of Soul", "Using Spike", "100 SP Used",
                   "Picked up 760 Coins.", "90 SP Recovered", "SilentBoss got Salamander Staff", "Picked up 822 Coins."]


# Oyunun mesaj kutusunda kullandığı beş KESİN renk (BGR; bkz. core.LOG_PALETTE): satırın türüne göre
OYUN_SARI, OYUN_KIRMIZI, OYUN_MOR, OYUN_BEYAZ, OYUN_MAVI = (0, 255, 255), (59, 59, 255), (255, 155, 155), (255, 255, 255), (255, 101, 101)


def oyun_rengi(text):
    """Bir mesaj satırının oyundaki rengi: coin / drop mor, 'Using ...' / deneyim sarı, hasar ve harcama kırmızı,
    geri kazanım mavi, öbürleri ('<mob> received N damage') beyaz."""
    if "Coins" in text or " got " in text or text.startswith("Picked up"):
        return OYUN_MOR
    if text.startswith("Using") or text.startswith("Earned"):
        return OYUN_SARI
    if "Recovered" in text:
        return OYUN_MAVI
    if "Used" in text or "HP Damage" in text or "lost" in text or "failed" in text:
        return OYUN_KIRMIZI
    return OYUN_BEYAZ


OYUN_TONLARI = (1.0, 0.859, 0.714, 0.565, 0.4)       # oyunun kenar yumuşatma tonları (255 -> 219, 182, 144, 102)


def oyun_yazisi_kesin(img, text, x, y, px, bgr):
    """Yazıyı oyunun ÇİZDİĞİ GİBİ çizer (5.0'ın renk kipi için): harfin gövdesi TAM 'bgr' rengindedir, kenar pikselleri
    rengin sabit tonlarıdır ve arkadaki zeminle karışır (koyu kutuda siyahla, saydam kutuda sahneyle); harfin çevresinde
    oyundaki gibi koyu bir kenar çizgisi vardır. Harfler tam piksele oturur (aynı harf her yerde aynı pikseller),
    aralarında 1 piksel vardır. Dönüş: yazının bittiği x. (Yalnızca satırın şeridi işlenir: hızlıdır.)"""
    import numpy as np, cv2
    from PIL import Image, ImageDraw
    f = yazi_tipi(px)
    H, W = img.shape[:2]
    x, y = int(x), int(y)
    x0, y0 = max(0, x - 3), max(0, y - 3)
    x1, y1 = min(W, x + yazi_genisligi(text, px) + 6), min(H, y + px + 9)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return x
    cov = Image.new("L", (x1 - x0, y1 - y0), 0)
    d = ImageDraw.Draw(cov)
    cx = x
    for ch in text:
        if ch == " ":
            cx += int(round(px * 0.5))
            continue
        d.text((cx - x0, y - y0), ch, font=f, fill=255)
        cx += int(round(f.getlength(ch))) + 1
    c = np.asarray(cov).astype(np.float32) / 255.0
    roi = img[y0:y1, x0:x1]
    cizgi = cv2.dilate((c >= 0.30).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)      # harfin koyu kenar çizgisi
    roi[cizgi] = (roi[cizgi].astype(np.float32) * 0.12).astype(np.uint8)
    ton = np.zeros_like(c)
    for esik, t in ((0.30, 0.4), (0.48, 0.565), (0.64, 0.714), (0.78, 0.859), (0.93, 1.0)):
        ton[c >= esik] = t
    out = roi.astype(np.float32) * (1.0 - ton[..., None]) + np.array(bgr, np.float32)[None, None, :] * ton[..., None]
    roi[:] = np.where(ton[..., None] > 0, np.round(out), roi).astype(np.uint8)
    roi[ton >= 1.0] = bgr                                    # gövde: tam renk (yuvarlama payı yok)
    return cx


def mesaj_kutusu(x1, y1, sol=None, yazi=True, W=1000, H=700, satirlar=None, palet=False, arka=None):
    """Kaydırma çubuğu (x1, y1) köşesinde olan, satırları 'sol'dan başlayan (verilmezse kutunun olağan genişliği: 489)
    çizilmiş mesaj kutusu. Yazı tipi yoksa yalnızca çubuk çizilir.
    palet: satırlar oyunun kesin renkleriyle çizilir (5.0'ın renk kipi bunlara bakar); değilse eski testlerin iki rengiyle.
    arka: kutunun arkası (W x H görüntü; verilmezse oyundaki gibi neredeyse siyah) — KARARTILMAMIŞ, saydam zeminli kutu."""
    img = kaydirma_cubugu(kutu_zemini(W, H) if arka is None else arka.copy(), x1, y1)
    rows = MESAJ_SATIRLARI if satirlar is None else satirlar
    if yazi and yazi_tipi(13) is not None:
        x = (x1 - 489 if sol is None else sol) + 8
        for i, t in enumerate(rows):
            yy = y1 - 12 - (len(rows) - i) * 16
            if palet:
                oyun_yazisi_kesin(img, t, x, yy, 13, oyun_rengi(t))
            else:
                oyun_yazisi(img, t, x, yy, 13, MAVI if "Coins" in t or " got " in t else BEYAZ)
    return img
