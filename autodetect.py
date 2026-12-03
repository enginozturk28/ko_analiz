# -*- coding: utf-8 -*-
"""KO Takip — bölgeleri oyun görüntüsünden kendiliğinden bulma.

Kutu çizdirmek yerine her bölge kendi yapısından tanınır:
  self / hud  : sol üstte renkli can barı + altında mavi mana barı (SelfBars); ad satırı barların hemen üstünde
  party_hp    : alt alta can + mana barı çiftleri (PartyHP) — panel oyunda nereye taşınırsa taşınsın bulunur
  inventory   : 7 x 4 slot ızgarası (slot aralarındaki koyu çizgilerin düzeni); altın rakamı ızgaranın üstünde
  log         : kutunun sağ alt köşesi kaydırma çubuğundan (yalnızca piksel; kutu köşede olmak zorunda değil: 4.22);
                çubuk görünmüyorsa sohbet gibi sekme yazılarından
  chat        : alttaki sekme yazıları ("Whisper" ...) çapa alınır; okunamazsa köşeye göre varsayılan konum
  alert       : ekranın ortası (sabit oran)
Knight Online arayüzü çözünürlükle ölçeklenmez (piksel boyutu sabittir, köşelere/kenarlara tutunur); kutu boyutları
1920x1080'de, arayüz ölçeği 1.0 iken ölçülen değerlerdir. Oyun ayarlarındaki ARAYÜZ ÖLÇEĞİ (UI scale) ise her şeyi
büyütür (1.1'de slot aralığı 49 -> 54, satır aralığı 16 -> 18 piksel): ölçek, kendi can barının uzunluğundan ve
envanter slotlarının boyutundan ölçülür ve bütün ölçüler onunla çarpılır (4.15'e kadar ölçüler sabitti: ölçek
değişince envanter bulunamıyor, altın ve mesaj kutusu bölgeleri kayıyordu).
Sonuç her zaman kullanıcıya gösterilir; yanlış kutu elle düzeltilebilir.

detect(frame)            -> {"regions": {ad: [x0, y0, x1, y1]}, "info": {ad: {"how": ..., "detail": ...}}}
refit(frame, cfg)        -> oyun görüntüsünün BOYUTU değişince (yeni monitör / çözünürlük / pencere boyutu) bütün bölgeler
Follower.step(...)       -> takip sürerken taşınan parti panelini / envanteri, ölçek ve boyut değişimini izler"""
import time

import numpy as np
import cv2

import core
import detectors

FOUND, DEFAULT, MISSING = "bulundu", "varsayılan konum", "bulunamadı"
INV_PITCH = 49                     # envanter slotlarının aralığı (piksel, ölçek 1.0); slot çerçevesi 43 x 42
PARTY_SLOTS = 8


def _clip(box, W, H):
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    return [max(0, x0), max(0, y0), min(W, x1), min(H, y1)]


# ------------------------------------------------------------------ arayüz ölçeği
SCALE_MIN, SCALE_MAX = 0.75, 1.8


def _self_bars(frame):
    """Sol üstteki kendi barların: (SelfBars, kayıt) ya da (None, None). Barlar oyunda hep aynı yerde durur; yalnızca
    o konuma oturan aday kabul edilir (gökyüzü ya da başka bir pencere bar sanılmasın: bkz. SelfBars.analyze)."""
    H, W = frame.shape[:2]
    sb = detectors.SelfBars()
    s = sb.analyze(np.ascontiguousarray(frame[0:min(H, 260), 0:min(W, 640)]), 1, home=True)
    k = sb.scale() if s else None
    return (sb, s[0]) if s and SCALE_MIN <= k <= SCALE_MAX else (None, None)


def ui_scale(frame):
    """Oyunun arayüz ölçeği (ayarlardaki UI scale): kendi can barının sağ ucundan ölçülür; ölçülemezse None.
    Yalnızca piksel ölçer (OCR yok): takip sırasında düzenli çağrılabilir."""
    sb, _s = _self_bars(frame)
    return sb.scale() if sb else None


# ------------------------------------------------------------------ kendi barların + ad
def self_boxes(k, W, H):
    """Arayüz ölçeği k iken kendi barlarının ve ad satırının kutuları: (self, hud). Bu pencere oyunda taşınamaz;
    kutular ölçülen satırlardan değil SABİT yerinden hesaplanır (ölçümdeki 1-2 piksellik oynama kutuyu kaydırmasın).
    Ad kutusu barın sol kenarından başlar (çerçevenin sol süsü yazı sanılmasın) ve barın sağ ucuna kadar sürer (uzun
    adlar kesilmesin: 4.17'ye kadar kutu 154k'da bitiyor, 15+ harfli adların sonu dışarıda kalıyordu)."""
    return (_clip([13 * k, 29 * k, 254 * k, 73 * k], W, H), _clip([27 * k, 7 * k, 218 * k, 29 * k], W, H))


def find_self(frame):
    """(self kutusu, hud kutusu, ayrıntı) ya da None."""
    H, W = frame.shape[:2]
    sb, s = _self_bars(frame)
    if not s:
        return None
    k = sb.scale()
    self_box, hud_box = self_boxes(k, W, H)
    name = None
    if hud_box[3] - hud_box[1] >= 8:
        name = core.read_hud(np.ascontiguousarray(frame[hud_box[1]:hud_box[3], hud_box[0]:hud_box[2]]))
    return self_box, hud_box, {"hp": round(s["pct"]), "mp": round(s.get("mp") or 0), "name": name, "scale": k}


# ------------------------------------------------------------------ parti paneli
PARTY_PITCH = 51.0                 # üyeler arası dikey aralık (piksel, ölçek 1.0)


def _party_slots(ph, slots, scale=None):
    """Bulunan bar düzeni gerçekten parti paneli mi? Öyleyse (panelin üyeleri, üye aralığı), değilse None.

    Üyeler eşit aralıkla alt alta dizilidir (en çok 8); bar uzunluğu ve üye aralığı arayüz ölçeğiyle orantılıdır (ölçek
    1.0: bar 108, aralık 51 piksel). Başka renkli şeyler (beceri çubuğundaki simgeler, başka pencerelerdeki listeler)
    bu oranlara uymaz: 4.17'ye kadar solo oynarken beceri çubuğu '5 kişilik parti' sanılıp parti bölgesi oraya
    taşınabiliyordu. Hoşgörülü olunan durumlar (gerçek kayıtlardan): aradaki bir üye o an görülememiş olabilir (aralık
    2-3 katı ölçülür), panelin bir yanı başka pencereyle örtülü olabilir (bar kısa ölçülür), aynı sütunda uzakta başka
    bir mavi şerit 'üye' sanılmış olabilir (öbeğin dışında kalır, sayılmaz).
    scale: biliniyorsa arayüz ölçeği (kendi can barından); bilinmiyorsa bar uzunluğundan çıkarılır."""
    if len(slots) < 2 or not ph.full_len:
        return None
    rel = ph.full_len / detectors.PartyHP.BAR_LEN
    k = scale or rel
    if not SCALE_MIN - 0.05 <= k <= SCALE_MAX + 0.05 or not 0.35 * k <= rel <= 1.15 * k:
        return None
    exp = PARTY_PITCH * k                                   # beklenen üye aralığı (okuyucunun kendi ölçtüğü aralık tek bir
    ys = [s["y"] for s in slots]                            # kaymış sıradan bozulabiliyor: sıralar burada ızgaraya oturtulur)
    best, i = [], 0
    while i < len(slots):                                   # en uzun bitişik öbek (arada en çok 3 boş sıra; en çok 8 sıra)
        j = i
        while j + 1 < len(slots) and ys[j + 1] - ys[j] <= 4.4 * exp and ys[j + 1] - ys[i] <= 7.3 * exp:
            j += 1
        if j - i + 1 > len(best):
            best = slots[i:j + 1]
        i = j + 1
    if len(best) < 2:
        return None
    steps = []
    for u, v in zip(best, best[1:]):                        # sıralar ızgaraya oturmalı: her aralık beklenenin tam katına yakın
        d = (v["y"] - u["y"]) / exp
        if round(d) < 1 or abs(d - round(d)) > 0.2:
            return None
        steps.append((v["y"] - u["y"]) / float(round(d)))
    pitch = sorted(steps)[len(steps) // 2]                  # ölçülen aralık (oyun tam piksele yuvarlar: ölçek 1,1'de 57)
    return best, (pitch if abs(pitch / exp - 1.0) <= 0.12 else exp)


def find_party(frame, exclude=None, strips=True, scale=None):
    """Tüm görüntüde parti panelini arar: (kutu, üye sayısı) ya da None. En az 2 üye (tek çift yanlış pozitif olabilir).
    exclude: aranmayacak kutu (ör. kendi barların). Önce tüm görüntüye, bulunamazsa örtüşen dikey şeritlere bakılır
    (kalabalık/renkli sahnelerde başka mavi şeyler panelin sütununu gölgeleyebiliyor).
    scale: biliniyorsa arayüz ölçeği (panel onunla tutarlı olmalı). Aday, panelin oranlarına uymalı (bkz. _party_slots)
    ve bulunan kutu tek başına okunduğunda da üyeleri göstermelidir."""
    H, W = frame.shape[:2]
    img = frame
    if exclude:
        img = frame.copy()
        x0, y0, x1, y1 = exclude
        img[y0:y1, x0:x1] = 0
    sw = max(240, W // 5)
    best = None
    for x in [None] + (list(range(0, max(1, W - sw + 1), sw // 2)) if strips else []):
        part, ox = (img, 0) if x is None else (np.ascontiguousarray(img[:, x:x + sw]), x)
        ph = detectors.PartyHP()
        slots = ph.analyze(part, PARTY_SLOTS)
        got = _party_slots(ph, slots, scale)
        if got and (best is None or len(got[0]) > best[1]):
            mem, pitch = got
            k = pitch / PARTY_PITCH
            y0 = mem[0]["y"]
            box = _clip([ox + ph.tx0 - 12 * k, y0 - 8 * k, ox + ph.tx0 + max(ph.full_len, 107 * k) + 30 * k,
                         y0 + pitch * PARTY_SLOTS], W, H)
            chk = detectors.PartyHP()                      # kutu, takipte tek başına okunacak: orada da görünmeli
            if len(chk.analyze(np.ascontiguousarray(frame[box[1]:box[3], box[0]:box[2]]), PARTY_SLOTS)) >= 2:
                best = (box, len(mem))
        if x is None and best:
            break
    return best


# ------------------------------------------------------------------ envanter ızgarası
def find_inventory(frame, cols=7, rows=4, scale=None):
    """Envanterin slot ızgarasını arar: (ızgara kutusu, altın kutusu, dolu, toplam) ya da None.
    Dolu her slotun açık gri bir çerçevesi vardır ve slotlar eşit aralıkla dizilir; bu çerçeveler görüntüde ayrı
    parçalar olarak bulunur ve aynı kafese oturanlar ızgarayı verir. Boş slotlar koyudur: 7x4 pencere, 'çerçeveli ya da
    koyu' hücre sayısı en çok olan yere oturtulur.
    Ölçüler arayüz ölçeğine bağlıdır (1.0: çerçeve 43x42, aralık 49; 1.1: çerçeve 47x46, aralık 54). Çerçeve boyutu
    görüntüdeki en yaygın kare parçadan, aralık da o boyuta en iyi oturan kafesten ölçülür; scale verilirse (kendi can
    barından ölçülen ölçek) yalnızca o boyuttaki parçalara bakılır."""
    H, W = frame.shape[:2]
    g = frame.max(axis=2)
    n, _lab, st, _c = cv2.connectedComponentsWithStats((g > 85).astype(np.uint8), connectivity=8)
    # (çerçeve: ölçek 0,8'de 34, ölçek 1,8'de 77 piksel; iki uçta birkaç piksel pay)
    comps = [(int(x), int(y), int(w), int(h)) for x, y, w, h, _a in st[1:] if 32 <= w <= 84 and 31 <= h <= 83 and abs(w - h) <= 4]
    if len(comps) < 4:
        return None
    # çerçeve genişliği: en çok parçanın uyduğu boyut (yükseklik genişlikten 1 piksel küçüktür)
    fits = lambda w0: [c for c in comps if abs(c[2] - w0) <= 2 and abs(c[3] - (w0 - 1)) <= 3]
    cand_w = range(32, 85) if not scale else range(int(round(43 * scale)) - 3, int(round(43 * scale)) + 4)
    fw = max(cand_w, key=lambda w0: (len([c for c in comps if abs(c[2] - w0) <= 1 and abs(c[3] - (w0 - 1)) <= 2]),
                                     len([c for c in comps if c[2] == w0])))
    cells = [(x, y) for x, y, _w, _h in fits(fw)]
    if len(cells) < 4:
        return None
    fh = fw - 1
    off = lambda v, ref, p: ((v - ref + p / 2.0) % p) - p / 2.0     # v'nin, ref'ten geçen p aralıklı kafese uzaklığı

    def place(pitch):
        """Verilen aralıkla ızgarayı yerleştirir: (ortalama sapma, ızgara, altın, çerçeveli) ya da None."""
        k = pitch / float(INV_PITCH)                     # arayüz ölçeği (aralıktan: çerçeve boyutundan daha kesin)
        i0, i1 = int(round(6 * k)), int(round(36 * k))   # hücrenin iç bölgesi (çerçevenin içi)
        best = []
        for cx, cy in cells:                             # aynı kafese oturan en büyük küme
            grp = [(x, y) for x, y in cells if abs(off(x, cx, pitch)) <= 2.0 and abs(off(y, cy, pitch)) <= 2.0]
            if len(grp) > len(best):
                best = grp
        if len(best) < 4:
            return None
        bx, by = min(x for x, _y in best), min(y for _x, y in best)
        occ = {(int(round((x - bx) / pitch)), int(round((y - by) / pitch))) for x, y in best}

        def ok_cells(c0, r0):
            """(c0, r0) köşeli 7x4 pencerede 'çerçeveli ya da koyu (boş)' hücre sayısı ve çerçeveli sayısı."""
            ok = framed = 0
            for r in range(rows):
                for c in range(cols):
                    if (c0 + c, r0 + r) in occ:
                        ok += 1
                        framed += 1
                        continue
                    x, y = int(round(bx + (c0 + c) * pitch)), int(round(by + (r0 + r) * pitch))
                    if x < 0 or y < 0 or x + fw > W or y + fh > H:
                        continue
                    if float(g[y + i0:y + i1, x + i0:x + i1 + 1].mean()) < 40:
                        ok += 1
            return ok, framed

        cmin, cmax = min(c for c, _r in occ), max(c for c, _r in occ)
        rmin, rmax = min(r for _c, r in occ), max(r for _c, r in occ)
        cand = []
        for c0 in range(cmax - cols + 1, cmin + 1):
            for r0 in range(rmax - rows + 1, rmin + 1):
                ok, framed = ok_cells(c0, r0)
                cand.append((ok, framed, -abs(c0), -abs(r0), c0, r0))
        if not cand:
            return None
        ok, framed, _a, _b, c0, r0 = max(cand)
        if framed < 4 or ok < cols * rows - 2:
            return None
        x0, y0 = int(round(bx + c0 * pitch - 3 * k)), int(round(by + r0 * pitch - 3 * k))
        grid = [x0, y0, x0 + int(round(cols * pitch)), y0 + int(round(rows * pitch))]
        if grid[0] < 0 or grid[1] < 0 or grid[2] > W or grid[3] > H:
            return None
        inside = [(x, y) for x, y in best if c0 <= round((x - bx) / pitch) < c0 + cols and r0 <= round((y - by) / pitch) < r0 + rows]
        err = float(np.mean([abs(off(x, bx, pitch)) + abs(off(y, by, pitch)) for x, y in inside])) if inside else 9.0
        gold = _clip([x0 + 44 * k, y0 - 40 * k, x0 + 157 * k, y0 - 20 * k], W, H)
        return err, grid, gold, framed

    # Aralık çerçeve boyutundan yaklaşık bilinir (49 x ölçek); çevresindeki adaylardan, ızgarası geçerli olan ve
    # çerçevelere en iyi oturan seçilir (eşitlikte beklenen değere en yakın olan).
    p0 = INV_PITCH * fw / 43.0
    res = []
    for pitch in np.arange(round(p0) - 3.0, round(p0) + 3.5, 0.5):
        r = place(float(pitch))
        if r:
            res.append((round(r[0], 2), abs(float(pitch) - p0), r))
    if not res:
        return None
    _err, grid, gold, framed = min(res, key=lambda t: (t[0], t[1]))[2]
    return grid, gold, framed, cols * rows


# ------------------------------------------------------------------ mesaj ve sohbet kutuları
def _words(img, scale=3):
    """OCR ile kelimeler ve konumları: [(kelime, x, y, w, h)]"""
    if core.pytesseract is None:
        return []
    try:
        d = core.pytesseract.image_to_data(core.prep_for_ocr(img, scale), config="--psm 11", timeout=12,
                                           output_type=core.pytesseract.Output.DICT)
    except Exception:
        return []
    out = []
    for i, t in enumerate(d["text"]):
        t = (t or "").strip()
        if len(t) >= 3:
            out.append((t, d["left"][i] // scale, d["top"][i] // scale, d["width"][i] // scale, d["height"][i] // scale))
    return out


LEFT_TABS = (("whisper", 246), ("shout", 305), ("party", 359), ("clan", 414), ("alliance", 458), ("chatroom", 509))
RIGHT_TABS = (("system", 76), ("status", 190))       # sağ kenardan uzaklık


def tab_scale(frame):
    """Arayüz ölçeği, alttaki sekme yazılarının konumundan (YEDEK yöntem; OCR kullanır, yavaştır): kendi can barı da
    envanter de ölçülemiyorsa kullanılır. Sol sekmeler ekranın sol kenarına, sağ sekmeler sağ kenarına ölçekle orantılı
    uzaklıkta durur. En az iki sekme yazısı aynı ölçeği göstermelidir; yoksa None."""
    H, W = frame.shape[:2]
    y0 = max(0, H - 190)
    ks = []
    for t, x, _y, _w, _h in _words(frame[y0:H, 0:W]):
        t = t.lower().strip("._|")
        for key, ex in LEFT_TABS:
            if core._ratio(t, key) >= 0.8 and x < W * 0.5:
                ks.append(x / float(ex))
        for key, ex in RIGHT_TABS:
            if core._ratio(t, key) >= 0.8 and x > W * 0.5:
                ks.append((W - x) / float(ex))
    ks = sorted(k for k in ks if SCALE_MIN <= k <= SCALE_MAX)
    if len(ks) < 2:
        return None
    med = ks[len(ks) // 2]
    near = [k for k in ks if abs(k - med) <= 0.05 * med]
    return float(np.mean(near)) if len(near) >= 2 else None


# ------------------------------------------------------------------ mesaj kutusunun kaydırma çubuğu (4.22)
# Mesaj kutusu oyunda SÜRÜKLENEBİLİR ve yeri karaktere göre saklanır: köşede durmak zorunda değildir (gerçek oturumlarda
# sağ kenardan 20-27 piksel içeride ve köşedeki yerinden 24 piksel yukarıda görüldü). 4.21'e kadar bölgenin sağ kenarı
# 'ekranın kenarı' sayılıyordu: kutu içerideyken kaydırma çubuğunun düğmeleri okuyucunun karesine giriyor, rakam okuyucu
# coin satırlarını tanıyamıyor (3.207 satırın 52'si) ve hizalama bozuluyordu (bkz. testler/test_kutu_kose.py).
# Kutunun sağındaki kaydırma çubuğu her zaman aynı piksellerle çizilir:
#   iz       : iki ince dikey çizgi (parlaklık ~30), aralarında 9k piksel; çizgilerin hemen içi ve dışı koyudur (1-8)
#   düğmeler : izin altında turuncu ▼, onun altında MAVİ 'en alta in' düğmesi (parlak camgöbeği bir benek)
# Sol çizgi kutunun sağ kenarından 19k, mavi beneğin üst satırı kutunun alt kenarından 16k piksel uzaktadır. Böylece
# kutunun sağ alt köşesi OCR'sız, birkaç milisaniyede ve piksel kesinliğinde bulunur (ölçüler 1920x1080'de, arayüz
# ölçeği 1.0 ve 1.1'de, köşedeki ve taşınmış kutularda ölçüldü).
BAR_GAP = 9.0                      # izin iki çizgisi arası (ölçek 1.0)
BAR_X1 = 17.0                      # sol çizgiden bölgenin sağ kenarına (kutunun sağ kenarının 2 piksel içi; köşede W - 2)
BAR_Y1 = 16.0                      # mavi beneğin üst satırından bölgenin alt kenarına (kutunun alt kenarı; köşede H - 73k)
BAR_MIN = 40.0                     # iz en az bu kadar satırda görülmeli (küçültülmüş ya da üstü örtülü kutu da bulunsun)


def find_log_bar(frame, scale=1.0, near=None):
    """Mesaj kutusunun kaydırma çubuğundan kutunun SAĞ ALT köşesi: (x1, y1) = bölgenin sağ ve alt kenarı; bulunamazsa None.
    Yalnızca piksel ölçer (OCR yok): takip sırasında düzenli çağrılabilir.
    near: (x1, y1) verilirse yalnızca o köşenin çevresinde aranır; verilmezse karenin sağ yarısında (sohbet kutusunun
    böyle bir çubuğu yoktur; envanter gibi pencerelerin çerçevesindeki benzer çizgiler kısadır ve altlarında mavi düğme
    olmaz).
    Emniyet: iz deseni satır satır aranır (çizgi + hemen içi / dışı koyu), en az BAR_MIN·k satırda tutmalı ve izin
    altında mavi düğme bulunmalıdır. Kutunun alt bölümü örtülüyse (düğme görünmüyor) None döner: çağıran eski yeri korur."""
    H, W = frame.shape[:2]
    k = float(scale or 1.0)
    if near is None:
        xa, xb, ya, yb = int(W * 0.45), W, int(H * 0.2), H
    else:
        nx, ny = int(near[0]), int(near[1])
        xa, xb = max(0, nx - int(round(240 * k))), min(W, nx + int(round(220 * k)))
        ya, yb = max(0, ny - int(round(560 * k))), min(H, ny + int(round(200 * k)))
    need = int(round(BAR_MIN * k))
    if xb - xa < 40 or yb - ya < need:
        return None
    mx = frame[ya:yb, xa:xb].max(axis=2).astype(np.int16)
    n = mx.shape[1]
    d0 = int(round(BAR_GAP * k))
    bridge = int(round(30 * k))
    # Kutu YARI SAYDAMDIR: zemini karanlık sahnede 5, gündüz / çimenlik sahnede 50-120 parlaklığındadır. Desen bu yüzden
    # görece tanımlanır (gerçek görüntülerde ölçüldü): çizgi, hemen dışındaki zeminden en az 5 parlak; izin içi çizginin
    # %60'ından koyu ve dış zeminden açık değil (izin kendi koyu dolgusu vardır).
    for d in (d0, d0 - 1, d0 + 1):                           # (ölçekli çizimde aralık bir piksel oynayabilir)
        if d < 5 or n < d + 4:
            continue
        L, R = mx[:, 1:n - d - 1], mx[:, 1 + d:n - 1]         # sol / sağ çizgi adayları (aynı satırda, d piksel arayla)
        A, B = mx[:, 2:n - d], mx[:, d:n - 2]                 # çizgilerin hemen içi
        O1, O2 = mx[:, 0:n - d - 2], mx[:, 2 + d:n]           # hemen dışı
        hi = np.maximum(L, R)
        ok = ((L >= 15) & (R >= 15) & (hi <= 235) & (np.abs(L - R) <= np.maximum(15, (hi * 35) // 100))
              & (A * 10 <= L * 6 - 40) & (B * 10 <= R * 6 - 40)
              & (O1 <= L - 5) & (O2 <= R - 5) & (A <= O1 + 2) & (B <= O2 + 2))
        sc = ok.sum(axis=0)
        for c in sorted((int(c) for c in np.flatnonzero(sc >= need)), key=lambda c: -int(sc[c]))[:6]:
            rows = [int(r) for r in np.flatnonzero(ok[:, c])]
            best, s, p = (0, 0), rows[0], rows[0]             # en uzun koşu (birkaç satırlık boşluk köprülenir)
            for r in rows[1:]:
                if r - p > 4:
                    if p - s > best[0]:
                        best = (p - s, p)
                    s = r
                p = r
            if p - s > best[0]:
                best = (p - s, p)
            if best[0] + 1 < need:
                continue
            e = best[1]
            for r in rows:                                    # izin alt ucu: arkadan geçen parlaklık deseni birkaç satır
                if e < r <= e + bridge:                       # bozabilir; hemen altındaki satırlar da izdendir
                    e = r
            xl, last = xa + c + 1, ya + e                     # sol çizginin sütunu, izin görüldüğü en alt satır
            sub = frame[last + 1:min(H, last + 1 + int(round(110 * k))), xl + 1:xl + d].astype(np.int16)
            if sub.shape[0] < 3 or sub.shape[1] < 3:
                continue
            # mavi 'en alta in' düğmesi: izin sütunlarında, izin altında parlak camgöbeği bir benek (birkaç satır)
            cy = (sub[:, :, 0] >= 170) & (sub[:, :, 1] >= 130) & (sub[:, :, 2] <= 120) & (sub[:, :, 0] - sub[:, :, 2] >= 90)
            on = [int(r) for r in np.flatnonzero(cy.sum(axis=1) >= 2)]
            if len(on) < 3:
                continue
            top = end = on[0]
            for r in on[1:]:
                if r - end > 1:
                    break
                end = r
            if not 3 <= end - top + 1 <= int(round(14 * k)) + 2:
                continue
            return (min(W, xl + int(round(BAR_X1 * k))), min(H, last + 1 + top + int(round(BAR_Y1 * k))))
    return None


def find_docked(frame, scale=1.0):
    """Alttaki sekme yazılarından mesaj (log) ve sohbet kutularını bulur.
    Dönüş: {"log": (kutu, nasıl), "chat": (kutu, nasıl)} — sekme okunamazsa köşeye göre varsayılan konum.
    scale: arayüz ölçeği; kutular köşelere tutunur ve ölçekle büyür (1.1'de mesaj kutusunun alt kenarı H-73 değil
    H-80'dedir: sabit ölçülerle bölge sekme çubuğuna 7 piksel taşıyordu).
    4.22: mesaj kutusunun yeri önce kaydırma çubuğundan aranır (find_log_bar): kutu köşede değilse de gerçek sağ alt
    köşesi bulunur. Çubuk görünmüyorsa eski yöntem (sekme yazıları, köşeye yaslı kutu) geçerlidir."""
    H, W = frame.shape[:2]
    k = float(scale or 1.0)
    y_off = max(0, H - int(round(80 * k)) - 6)
    ws = _words(frame[y_off:max(y_off + 10, H - int(round(28 * k))), 0:W])
    def find(key, ex):
        """Sekme yazısı. OCR aynı yazıyı bazen iki kez (biri kaymış) verir: beklenen yere en yakın olan alınır."""
        c = [(x, y + y_off) for t, x, y, w, h in ws if core._ratio(t.lower().strip("._|"), key) >= 0.8]
        return min(c, key=lambda p: abs(p[0] - ex) + 2 * abs(p[1] - (H - 65 * k))) if c else None
    out = {}

    def anchor(table, left, yfix):
        """Bulunan sekme kelimelerinden (beklenen konuma göre) kayma: (dx listesi, hizalanmış y listesi)."""
        dx, yy = [], []
        for key, ex in table:
            p = find(key, ex)
            if p and (p[0] < W * 0.5) == left:
                dx.append(p[0] - ex)
                yy.append(p[1] + yfix)
        return dx, yy

    # Sekme yazıları: sağda All / Status / Item / System (mesaj kutusunun altında), solda Whisper / Shout / Party /
    # Clan / Alliance / Chatroom (sohbet yazı alanının altında).
    rdx, ry = anchor([(key, W - ex * k) for key, ex in RIGHT_TABS], False, 4 * k)
    ldx, ly = anchor([(key, ex * k) for key, ex in LEFT_TABS], True, 0)
    home = int(round(H - 73 * k))                    # kutular yerindeyken (ekranın altına yaslı) alt kenarları

    def bottom(ys):
        """Sekme yazılarının ortancasından kutunun alt kenarı (tek bir yazının kaymış okunması sonucu bozmasın).
        Kutu yerindeyse (ekranın altına yaslı) sekme yazısının birkaç piksel farklı okunması gerçek bir taşınma
        değil OCR oynamasıdır: bilinen konuma oturtulur."""
        if not ys:
            return home
        y = int(round(sorted(ys)[len(ys) // 2] - 8 * k))
        return home if abs(y - home) <= 8 else y

    # 4.19.2: her kutunun alt kenarı KENDİ sekme yazılarından bulunur. 4.19.1'e kadar iki tarafın yazıları birlikte
    # oylanıyordu ('iki kutu da alta aynı hizada tutunur'): sohbet tarafı (altı yazı) çoğunlukta olduğu için mesaj
    # kutusunun yerini de o belirliyordu. Sohbet kutusu oyunda başka bir yükseklikte durabilir: gerçek bir oyunda
    # (ölçek 1.0) sol sekmeler 13 piksel yukarıdaydı, mesaj kutusu bölgesi 11 piksel yukarıda bulundu ve alt kenarı
    # EN YENİ satırı ortasından kesti; coin ve drop satırlarının yarısı sayılmadı.
    y1 = bottom(ry) if ry else bottom(ly)
    yc = bottom(ly) if ly else y1
    box = _clip([W - 491 * k, y1 - 272 * k, W - 2, y1], W, H)
    # 4.22: kutunun gerçek sağ alt köşesi (kaydırma çubuğundan; piksel kesinliğinde). Köşedeki yerine 2 pikselden yakınsa
    # bilinen yere oturtulur (ölçekli çizimde yuvarlama bir piksel oynatabilir; köşedeki kutunun bölgesi hep aynı kalsın).
    bar = find_log_bar(frame, k)
    if bar:
        bx = W - 2 if abs(bar[0] - (W - 2)) <= 2 else bar[0]
        by = home if abs(bar[1] - home) <= 2 else bar[1]
        box = _clip([bx - 489 * k, by - 272 * k, bx, by], W, H)
    fit = fit_log_box(frame, box)                 # kutu oyunda genişletilmiş / daraltılmış olabilir
    box = fit or box
    if not bar:
        box = fit_log_bottom(frame, box, k) or box    # (emniyet) alt kenar yine de bir satırı kesiyorsa aşağı alınır
    out["log"] = (box, FOUND if (ry or fit or bar) else DEFAULT)
    dx = sorted(ldx)[len(ldx) // 2] if ldx else 0
    if abs(dx) <= 8:
        dx = 0
    out["chat"] = (_clip([193 * k + dx, yc - 163 * k, 570 * k + dx, yc], W, H), FOUND if ly else DEFAULT)
    return out


def log_text_left(frame, box, min_rows=5):
    """Mesaj kutusundaki satırların GERÇEK başlangıç x'i (oyun görüntüsünde), bulunamazsa None.

    Kutudaki satırlar sola yaslıdır: hepsi aynı x'ten başlar ve kutunun iç boşluğu yüzünden her satır başının solunda
    en az ~9 piksel yazısız bir şerit vardır. Her piksel satırında 'solunda boşluk olan ve en az 20 piksel süren yazı
    başlangıçları' bulunur; satırların çoğunda aynı x'e düşen başlangıç satır başıdır (kelime başları satırdan satıra
    değişir, toplanmaz; kutunun parlak zemine komşu kenarı ince bir şerittir, 20 piksel sürmez).
    Neden gerekli: oyundaki mesaj kutusu genişletilebilir / daraltılabilir. Bölge eski genişlikte kalırsa her satırın
    başı kesilir ('SilentArcher got Raptor' -> 'wcher got Raptor') ya da bölgeye kutunun dışındaki oyun dünyası girer.
    (4.14'e kadar her satırda ilk yazıdan sola doğru yüründüğü için, kutunun solundaki zemin parlak / desenliyken
    yürüyüş zemine taşıyor ve ölçüm yapılamıyordu.)"""
    H, W = frame.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in box]
    xs, xe = max(0, x1 - 900), min(W, max(x0 + 40, x1 - 38))
    y0, y1 = max(0, y0), min(H, y1)
    if y1 - y0 < 30 or xe - xs < 80 or x0 >= xe:
        return None
    m = core.text_mask(frame[y0:y1, xs:xe])
    n = m.shape[1]
    G = 9                                                # satır başının solunda en az bu kadar yazısız piksel
    c = np.cumsum(m, axis=1, dtype=np.int32)
    cp = np.pad(c, ((0, 0), (G + 1, G)), mode="edge")
    cp[:, :G + 1] = 0
    starts = m & ((cp[:, G:G + n] - cp[:, :n]) == 0)     # yazı pikseli + önceki G sütun boş
    starts[:, :G] = False
    ends = m & ((cp[:, 2 * G + 1:2 * G + 1 + n] - cp[:, G + 1:G + 1 + n]) == 0)   # yazı pikseli + sonraki G sütun boş
    hist = np.zeros(n, np.float32)
    for y in range(m.shape[0]):
        sx = np.flatnonzero(starts[y])
        if not len(sx):
            continue
        ex = np.flatnonzero(ends[y])
        i = np.searchsorted(ex, sx)
        ok = i < len(ex)
        long_enough = np.zeros(len(sx), bool)
        long_enough[ok] = ex[i[ok]] - sx[ok] >= 20           # en az 20 piksel süren yazı (kelime / sayı öbeği)
        hist[sx[long_enough]] += 1
    sm = hist.copy()
    sm[1:] += hist[:-1]
    sm[:-1] += hist[1:]
    x = int(sm.argmax())
    text_rows = int(m.any(axis=1).sum())
    if sm[x] < max(min_rows * 5, 0.3 * text_rows):
        return None                                      # satırlar aynı hizada başlamıyor: güvenilmez (kutu boş / başka pencere)
    lo = max(0, x - 2)
    seg = hist[lo:x + 2]                                 # tepe, yumuşatılmış toplamda bir sütun yanda olabilir
    left = lo + int(np.flatnonzero(seg >= 0.25 * seg.max())[0])
    return left + xs


def fit_log_box(frame, box, pad=8):
    """Mesaj kutusu bölgesinin sol kenarını satırların gerçek başlangıcına oturtur. Dönüş: yeni kutu ya da None
    (değişiklik gerekmiyor / ölçülemedi)."""
    x = log_text_left(frame, box)
    if x is None:
        return None
    nx = max(0, x - pad)
    if abs(nx - int(box[0])) < 4 or int(box[2]) - nx < 200:
        return None
    return [nx, int(box[1]), int(box[2]), int(box[3])]


def fit_log_bottom(frame, box, scale=1.0):
    """Mesaj kutusu bölgesinin alt kenarı EN ALTTAKİ yazı satırını kesiyorsa kenar o satırın altına alınır.
    Dönüş: yeni kutu ya da None (kesilen satır yok / emin olunamadı).

    Neden (4.19.2): en yeni satır hep en alttadır. Bölgenin alt kenarı onu keserse satır yarım okunur ve sayılmaz;
    gerçek bir oturumda coin ve drop satırlarının yarısı böyle kayboldu (bkz. find_docked). Bölge elle de böyle
    çizilebilir. Takip sırasında Follower bunu düzenli denetler: bölge kendiliğinden düzelir.
    Kesilen şeyin bir MESAJ SATIRI olduğundan emin olunur:
      * kenarın üstünde en az çeyrek satır yüksekliğinde yazı vardır (kutunun altındaki sekme yazıları kenardan SONRA
        başlar: kenar onlara değse de üstünde yazı olmaz),
      * yazı öbeği bir satırdan yüksek değildir,
      * üstündeki satırlarla aynı x'ten başlar (mesaj satırları sola yaslıdır; sekme yazıları başka yerde başlar).
    Kenar en çok bir satır aşağı iner ve altındaki ilk yazıya (sekme çubuğu) girmez."""
    H, W = frame.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in box]
    P = 16.0 * float(scale or 1.0)                   # satır aralığı (ölçek 1.0'da 16 piksel)
    xa, xb = max(0, x0), min(W, max(x0 + 40, x1 - 38))
    ya, yb = max(0, y1 - int(round(5 * P))), min(H, y1 + int(round(1.6 * P)))
    e0 = y1 - ya                                     # kenarın şerit içindeki piksel satırı
    if e0 < int(P) or yb - y1 < 3 or xb - xa < 80:
        return None
    m = core.text_mask(frame[ya:yb, xa:xb])
    on = m.sum(axis=1) >= 2
    if not (on[e0 - 1] and on[e0]):
        return None                                  # kenar yazıyı kesmiyor
    a = e0 - 1
    while a > 0 and on[a - 1]:
        a -= 1
    e = e0
    while e < len(on) and on[e]:
        e += 1
    if e >= len(on) or e0 - a < max(3, int(round(0.25 * P))) or e - a > 1.3 * P:
        return None

    def left(s, t):
        cols = np.flatnonzero(m[s:t].sum(axis=0) >= 2)
        return int(cols[0]) if len(cols) else None

    lefts, i = [], 0
    while i < a:                                     # kenarın üstündeki tam satırların başladığı x
        if not on[i]:
            i += 1
            continue
        s = i
        while i < a and on[i]:
            i += 1
        if 0.4 * P <= i - s <= 1.3 * P and s > 0:
            x = left(s, i)
            if x is not None:
                lefts.append(x)
    x = left(a, e)
    if len(lefts) < 2 or x is None or abs(x - sorted(lefts)[len(lefts) // 2]) > 6:
        return None
    ny = max(a + int(round(P)), e + 1)               # satırın hücresinin sonu (alt uzantılar için pay)
    nxt = next((j for j in range(e, len(on)) if on[j]), None)
    if nxt is not None:
        ny = min(ny, nxt - 1)                        # altındaki yazıya (sekme çubuğu) girme
    ny = min(H, ya + ny)
    return [x0, y0, x1, ny] if ny - y1 >= 2 else None


def fit_log_corner(frame, box, corner):
    """Mesaj kutusu bölgesini kutunun gerçek sağ alt köşesine (find_log_bar) taşır: kutu oyunda sürüklenmiş, karakter
    değişince başka yerde açılmış ya da bölgenin sağ kenarı ekran kenarında kalmış olabilir. Bölgenin boyutu korunur
    (kutu taşınmıştır); sol kenar sonra satırların gerçek başlangıcına oturtulur (kutunun genişliği de değişmiş olabilir).
    Dönüş: yeni kutu ya da None (fark 3 pikselden az: dokunulmaz)."""
    H, W = frame.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in box]
    dx, dy = int(corner[0]) - x1, int(corner[1]) - y1
    if abs(dx) < 3 and abs(dy) < 3:
        return None
    nb = _clip([x0 + dx, y0 + dy, x1 + dx, y1 + dy], W, H)
    if nb[2] - nb[0] < 200 or nb[3] - nb[1] < 60:
        return None
    return fit_log_box(frame, nb) or nb


def _log_rows(frame, box):
    """Mesaj kutusunda kaç yazı satırı var (doğrulama için)."""
    x0, y0, x1, y1 = box
    crop = frame[y0:y1, x0:max(x0 + 40, x1 - 38)]
    if crop.size == 0:
        return 0
    return len(core.segment_rows(core.text_mask(crop)))


# ------------------------------------------------------------------ hepsi
def detect(frame, cols=7, rows=4):
    """Tüm bölgeleri bulur. Bulunamayan bölge 'regions'a girmez (çağıran eski değeri korur)."""
    H, W = frame.shape[:2]
    regions, info = {}, {}
    s = find_self(frame)
    # Arayüz ölçeği bütün kutuların yerini belirler. Kaynak sırası: kendi can barı (kesin) > envanter slotlarının aralığı >
    # alttaki sekme yazılarının konumu (OCR; yedek). 4.17'ye kadar barlar bulunamayınca (mana düşükken bulunamıyordu)
    # ölçek 1.0 sayılıyor, ölçeği farklı olan oyunda mesaj kutusu birkaç piksel kaymış (son satırı kırpılmış) bulunuyordu.
    k = s[2]["scale"] if s else None
    inv = find_inventory(frame, cols, rows, scale=k) or (find_inventory(frame, cols, rows) if k else None)
    src = "kendi can barından"
    if k is None and inv:
        k, src = (inv[0][2] - inv[0][0]) / float(cols * INV_PITCH), "envanter slotlarından"
    if k is None:
        k, src = tab_scale(frame), "sekme yazılarından"
    if k is None or not SCALE_MIN <= k <= SCALE_MAX:
        k, src = 1.0, ""
    if s:
        regions["self"], regions["hud"] = s[0], s[1]
        info["self"] = {"how": FOUND, "detail": "can %%%d · mana %%%d%s" % (
            s[2]["hp"], s[2]["mp"], (" · arayüz ölçeği ×%.2f" % k).replace(".", ",") if abs(k - 1.0) >= 0.03 else "")}
        info["hud"] = {"how": FOUND, "detail": s[2]["name"] or "ad satırı (şu an okunamadı)"}
    else:
        # barlar şu an görünmüyor (can ve mana birlikte boş / üstü örtülü) ama oyundaki yerleri bellidir
        regions["self"], regions["hud"] = self_boxes(k, W, H)
        note = ("ölçek %s ölçüldü (×%.2f)" % (src, k)).replace(".", ",") if src else "ölçek ölçülemedi, ×1,00 sayıldı"
        info["self"] = {"how": DEFAULT, "detail": "barlar şu an görünmüyor; %s" % note}
        info["hud"] = {"how": DEFAULT, "detail": "ad satırının oyundaki yeri"}
    p = find_party(frame, exclude=regions.get("self"), scale=k)
    if p:
        regions["party_hp"] = p[0]
        info["party_hp"] = {"how": FOUND, "detail": "%d üye" % p[1]}
    else:
        info["party_hp"] = {"how": MISSING, "detail": "şu an partide değilsin; partiye girince kendiliğinden bulunur"}
    if inv:
        regions["inventory"], regions["gold"] = inv[0], inv[1]
        info["inventory"] = {"how": FOUND, "detail": "%d × %d ızgara · %d / %d dolu" % (cols, rows, inv[2], inv[3])}
        g = core.read_gold(np.ascontiguousarray(frame[inv[1][1]:inv[1][3], inv[1][0]:inv[1][2]]))
        info["gold"] = {"how": FOUND, "detail": core.fmt_int(g) if g is not None else "rakam şu an okunamadı"}
    else:
        info["inventory"] = {"how": MISSING, "detail": "envanter penceresi kapalı (oyunda envanteri aç ve yeniden tara)"}
        info["gold"] = {"how": MISSING, "detail": "envanter açılınca bulunur"}
    for name, (box, how) in find_docked(frame, k).items():
        regions[name] = box
        info[name] = {"how": how, "detail": ""}
    n = _log_rows(frame, regions["log"])
    info["log"]["detail"] = "%d yazı satırı" % n if n else "yazı satırı görünmüyor — kutuyu kontrol et"
    lb = regions["log"]
    off = (W - 2 - lb[2], int(round(H - 73 * k)) - lb[3])     # (4.22) kutu köşede değilse: sağdan / alttan kaç piksel içeride
    if info["log"]["how"] == FOUND and (off[0] > 2 or abs(off[1]) > 2):
        info["log"]["detail"] += " · kutu köşede değil (sağdan %d, alttan %d piksel içeride)" % off
    info["chat"]["detail"] = "Genie mesajları buradan okunur"
    regions["alert"] = _clip([W * 0.34, H * 0.35, W * 0.66, H * 0.654], W, H)
    info["alert"] = {"how": "sabit alan", "detail": "ölüm ve bağlantı kutusunun çıktığı yer"}
    return {"regions": regions, "info": info, "size": [W, H], "scale": round(k, 3), "scale_src": src}


# ------------------------------------------------------------------ oyun görüntüsünün boyutu değişti
def size_ok(size):
    return isinstance(size, (list, tuple)) and len(size) == 2 and all(isinstance(v, int) and v >= 200 for v in size)


def _reanchor(box, ow, oh, W, H):
    """Eski boyuttaki (ow x oh) kutuyu yeni boyuta, tutunduğu köşeye göre taşır: ekranın sağ yarısındaki kutu sağ
    kenara, alt yarısındaki kutu alt kenara olan uzaklığını korur (oyun arayüzü köşelere tutunur; ölçeklenmez)."""
    x0, y0, x1, y1 = [int(v) for v in box]
    dx = W - ow if (x0 + x1) / 2.0 > ow / 2.0 else 0
    dy = H - oh if (y0 + y1) / 2.0 > oh / 2.0 else 0
    return _clip([x0 + dx, y0 + dy, x1 + dx, y1 + dy], W, H)


def refit(frame, cfg):
    """Oyun görüntüsünün boyutu değişti (yeni monitör / çözünürlük / pencere boyutu): kayıtlı bölgeler eski boyuta
    göredir (sağa ve alta tutunan mesaj kutusu, sohbet, envanter artık başka yerdedir). Bütün bölgeler yeni görüntüde
    yeniden bulunur; o an bulunamayanlar (kapalı envanter, parti paneli, eski yöntemin parti tablosu) eski yerlerinden
    tutundukları köşeye göre taşınır (envanter / parti açılınca Follower yerini kesinleştirir).
    Dönüş: {ad: kutu, ..., "ui_scale": ölçek, "size": [W, H], "moved": [köşeye göre taşınan adlar]}
    Görüntüde oyunun arayüzü tanınamıyorsa (ne kendi barların ne alttaki sekme yazıları bulundu: yükleme ekranı, karakter
    seçimi, oyun yerine başka bir pencere) HİÇBİR ŞEY değiştirilmez ({} döner): kayıtlı bölgeler rastgele bir görüntüye
    göre bozulmasın; çağıran sonra yeniden dener."""
    H, W = frame.shape[:2]
    r = detect(frame, int(cfg.get("inv_cols", 7)), int(cfg.get("inv_rows", 4)))
    if r["info"]["self"]["how"] != FOUND and r["info"]["log"]["how"] != FOUND:
        return {}
    out = dict(r["regions"])
    old, moved = cfg.get("regions_size"), []
    for name, box in (cfg.get("regions") or {}).items():
        if name not in out and core._valid_box(box) and size_ok(old):
            out[name] = _reanchor(box, old[0], old[1], W, H)
            moved.append(name)
    out.update(ui_scale=r["scale"], size=[W, H], moved=moved)
    return out


# ------------------------------------------------------------------ takip sırasında izleme
class Follower(object):
    """Takip sürerken taşınan pencereleri yeniden bulur (parti paneli ve envanter oyunda sürüklenebilir).
    Yalnızca mevcut bölge bir süredir bir şey göstermiyorsa ve seyrek aralıklarla arar.
    4.10: mesaj kutusunun genişliği de izlenir (kutu genişletilince satır başları kesiliyordu).
    4.15: oyunun arayüz ölçeği de izlenir. Ölçek değişince bütün pencereler büyür / küçülür ve yer değiştirir; kayıtlı
    bölgeler eski ölçeğe göre kalırsa mesaj kutusu bölgesi sekme çubuğuna taşar, envanter hücreleri kayar (sayım
    şaşar), altın okunamaz. Ölçek iki ölçümde üst üste farklı çıkarsa mesaj ve sohbet kutuları ile (açıksa) envanter
    yeniden bulunur; dönen sözlükte "ui_scale" anahtarı yeni ölçektir (bölge değildir: çağıran ayara yazar).
    4.22: mesaj kutusunun YERİ de izlenir (kaydırma çubuğundan, yalnızca piksel; bkz. find_log_bar): kutu oyunda
    sürüklenince ya da karakter değişince başka yerde açılınca bölge arkasından gider. O güne kadar bölgenin sağ kenarı
    ekran kenarında kalıyor, kaydırma çubuğu okuyucunun karesine giriyordu."""
    PARTY_EVERY, INV_EVERY, LOG_EVERY, SCALE_EVERY = 10.0, 30.0, 12.0, 30.0
    LOG_CONFIRM = 2.0                # mesaj kutusunun köşesi için bulunan yeni yer bu kadar saniye sonra doğrulanır (5.0)

    def __init__(self):
        self._party_t = self._inv_t = self._log_t = self._scale_t = 0.0
        self._party_empty = self._inv_hidden = None
        self._log_new = self._scale_new = self._size_new = None
        self._size_t = -1e9                  # boyut uyarlaması en son ne zaman denendi
        self._n = 0

    def step(self, frame, cfg, party_slots, inv_visible, now=None, window=True, eager=False):
        """party_slots: mevcut parti bölgesinde görülen üye sayısı (None: okunmadı); inv_visible: envanter görünüyor mu.
        window: kare oyun penceresinden mi (pencere bulunamayıp tüm ekran okunuyorsa boyut değişimi izlenmez: ekranın
        boyutu oyunun boyutu değildir). Dönüş: {ad: yeni kutu} (boşsa değişiklik yok). cfg'ye çağıran yazar.
        eager (5.0): takibin İLK turları. Mesaj kutusunun köşesi (kaydırma çubuğu) LOG_EVERY beklenmeden ölçülür; art
        arda iki kare aynı yeri gösterirse bölge hemen taşınır. Kutunun yeri oyunda karakter başına saklanır: kayıtlı
        bölge başka karakterden kalmışsa eskiden ancak ~13. saniyede düzeliyor, o an okuyucunun satır hafızası
        sıfırlandığı için bölgenin dışında kalmış en yeni 1-2 satır okunmadan 'okundu' sayılıyordu (gerçek oturumlar,
        03.12.2026: bir başlangıçta 2 toplama / 2.942 coin, öbüründe 1 toplama). Hızlı denetimde yalnızca köşe ölçülür
        (kesin yapısal kanıt); genişlik ve alt kenar denetimleri olağan aralığında kalır."""
        now = now or time.time()
        out = {}
        # 4.18: oyun görüntüsünün boyutu değiştiyse (çözünürlük / pencere boyutu) kayıtlı bölgelerin hiçbiri geçerli
        # değildir: hepsi yeniden bulunur (bkz. refit). Pencere sürüklenirken geçilen ara boyutlara tepki verilmesin diye
        # yeni boyut iki denetimde üst üste görülmelidir. Bu denetim 'auto_follow' kapalıyken de yapılır.
        H, W = frame.shape[:2]
        size = cfg.get("regions_size")
        if window and size_ok(size) and [W, H] != list(size):
            if self._size_new != (W, H):
                self._size_new = (W, H)
                return out
            if now - self._size_t < 10.0:                    # az önce denendi, arayüz tanınamadı: 10 sn'de bir yeniden
                return out
            self._size_t = now
            ch = refit(frame, cfg)
            if ch:
                self._size_new = None
                self._scale_new = self._log_new = self._party_empty = self._inv_hidden = None
            return ch
        self._size_new = None
        if not cfg.get("auto_follow", True):
            return out
        if now - self._scale_t >= self.SCALE_EVERY:
            self._scale_t = now
            k, cur = ui_scale(frame), float(cfg.get("ui_scale") or 1.0)
            if k is None or abs(k - cur) < 0.04:
                self._scale_new = None
            elif self._scale_new is None or abs(k - self._scale_new) >= 0.02:
                self._scale_new = k                       # bir kez daha aynı çıkarsa gerçekten değişmiştir
            else:
                self._scale_new = None
                out["ui_scale"] = round(k, 3)
                for name, (box, how) in find_docked(frame, k).items():
                    if how == FOUND:                      # sekme yazıları okunamadıysa kayıtlı (belki elle çizilmiş) kutu kalır
                        out[name] = box
                inv = find_inventory(frame, int(cfg.get("inv_cols", 7)), int(cfg.get("inv_rows", 4)), scale=k)
                if inv:
                    out["inventory"], out["gold"] = inv[0], inv[1]
                return out
        if party_slots is not None:
            self._party_empty = None if party_slots else (self._party_empty or now)
            if self._party_empty and now - self._party_empty >= 8 and now - self._party_t >= self.PARTY_EVERY:
                self._party_t = now
                self._n += 1                              # ayrıntılı (şeritli) arama dakikada bir, hızlısı her seferinde
                p = find_party(frame, exclude=cfg["regions"].get("self"), strips=self._n % 6 == 0,
                               scale=float(cfg.get("ui_scale") or 0) or None)
                if p and p[0] != list(cfg["regions"].get("party_hp") or []):
                    out["party_hp"] = p[0]
        if inv_visible is not None and cfg.get("inv_enabled"):
            self._inv_hidden = None if inv_visible else (self._inv_hidden or now)
            if self._inv_hidden and now - self._inv_hidden >= 20 and now - self._inv_t >= self.INV_EVERY:
                self._inv_t = now
                inv = find_inventory(frame, int(cfg.get("inv_cols", 7)), int(cfg.get("inv_rows", 4)))
                if inv and inv[0] != list(cfg["regions"].get("inventory") or []):
                    out["inventory"], out["gold"] = inv[0], inv[1]
        if (eager or now - self._log_t >= self.LOG_EVERY) and cfg["regions"].get("log"):
            self._log_t = now
            box, k = cfg["regions"]["log"], cfg.get("ui_scale")
            # 4.22: önce kutunun gerçek sağ alt köşesi (kaydırma çubuğu: kutu oyunda taşınmış / köşede değil), sonra
            # genişlik (4.10). Çubuk görünmüyorsa eski denetimler: genişlik ve alt kenar (4.19.2: en alttaki satırı kesen
            # bölge kendiliğinden düzelir). Çubuk görünürken alt kenar ondan bellidir: alt kenar denetimi yapılmaz (ikisi
            # bölgeyi sırayla bir aşağı bir yukarı çekmesin; her değişiklik okuyucunun satır hafızasını sıfırlar).
            bar = find_log_bar(frame, k, near=(box[2], box[3]))
            corner = fit_log_corner(frame, box, bar) if bar else None
            if eager:
                fit = corner
            elif bar:
                fit = corner or fit_log_box(frame, box)
            else:
                fit = fit_log_box(frame, box) or fit_log_bottom(frame, box, k)
            if fit and fit == self._log_new:              # iki denetim üst üste aynı sonucu verdi: gerçekten değişmiş
                out["log"], self._log_new = fit, None
            else:
                self._log_new = fit
                if corner:
                    # (5.0) Kutunun köşesi başka yerde görünüyor: doğrulama LOG_EVERY yerine LOG_CONFIRM saniye sonra
                    # yapılır. Bölge yanlış yerdeyken en yeni satırlar geç okunur, düzeltme anında okunmamış olanlar
                    # kaybolur; bekleme ne kadar kısaysa kayıp o kadar az. Kutu sürüklenirken iki ölçüm tutmaz: beklenir.
                    # (İlk turların hızlı denetimi iki kareyi tutturamadıysa olağan denetim de böylece çabuk gelir.)
                    self._log_t = now - self.LOG_EVERY + self.LOG_CONFIRM
        return out
