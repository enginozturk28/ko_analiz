# -*- coding: utf-8 -*-
"""KO Takip — bölgeleri oyun görüntüsünden kendiliğinden bulma.

Kutu çizdirmek yerine her bölge kendi yapısından tanınır:
  self / hud  : sol üstte renkli can barı + altında mavi mana barı (SelfBars); ad satırı barların hemen üstünde
  party_hp    : alt alta can + mana barı çiftleri (PartyHP) — panel oyunda nereye taşınırsa taşınsın bulunur
  inventory   : 7 x 4 slot ızgarası (slot aralarındaki koyu çizgilerin düzeni); altın rakamı ızgaranın üstünde
  log / chat  : alttaki sekme yazıları ("System", "Whisper") çapa alınır; okunamazsa köşeye göre varsayılan konum
  alert       : ekranın ortası (sabit oran)
Knight Online arayüzü çözünürlükle ölçeklenmez (piksel boyutu sabittir, köşelere/kenarlara tutunur); kutu boyutları
1920x1080'de ölçülen değerlerdir. Sonuç her zaman kullanıcıya gösterilir; yanlış kutu elle düzeltilebilir.

detect(frame)            -> {"regions": {ad: [x0, y0, x1, y1]}, "info": {ad: {"how": ..., "detail": ...}}}
follow(frame, cfg, ...)  -> takip sürerken taşınan parti panelini / envanteri yeniden bulur (değişen adlar)"""
import time

import numpy as np
import cv2

import core
import detectors

FOUND, DEFAULT, MISSING = "bulundu", "varsayılan konum", "bulunamadı"
INV_PITCH = 49                     # envanter slotlarının aralığı (piksel); slot çerçevesi 43 x 42
PARTY_SLOTS = 8


def _clip(box, W, H):
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    return [max(0, x0), max(0, y0), min(W, x1), min(H, y1)]


# ------------------------------------------------------------------ kendi barların + ad
def find_self(frame):
    """(self kutusu, hud kutusu, ayrıntı) ya da None."""
    H, W = frame.shape[:2]
    area = frame[0:min(H, 220), 0:min(W, 560)]
    sb = detectors.SelfBars()
    s = sb.analyze(np.ascontiguousarray(area), 1)
    if not s:
        return None
    x0, y0 = sb.tx0, s[0]["y"]
    dy, bh = sb.dy or 16, sb.bar_h or 12
    self_box = _clip([x0 - 14, y0 - 7, x0 + sb.full_len + 34, y0 + dy + bh + 9], W, H)
    hud_box = _clip([x0 - 14, y0 - 29, x0 + sb.full_len - 66, y0 - 7], W, H)
    name = None
    if hud_box[3] - hud_box[1] >= 8:
        name = core.read_hud(np.ascontiguousarray(frame[hud_box[1]:hud_box[3], hud_box[0]:hud_box[2]]))
    return self_box, hud_box, {"hp": round(s[0]["pct"]), "mp": round(s[0].get("mp") or 0), "name": name}


# ------------------------------------------------------------------ parti paneli
def find_party(frame, exclude=None, strips=True):
    """Tüm görüntüde parti panelini arar: (kutu, üye sayısı) ya da None. En az 2 üye (tek çift yanlış pozitif olabilir).
    exclude: aranmayacak kutu (ör. kendi barların). Önce tüm görüntüye, bulunamazsa örtüşen dikey şeritlere bakılır
    (kalabalık/renkli sahnelerde başka mavi şeyler panelin sütununu gölgeleyebiliyor)."""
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
        if len(slots) >= 2 and (best is None or len(slots) > best[1]):
            pitch = ph.pitch or 51.0
            y0 = slots[0]["y"]
            best = (_clip([ox + ph.tx0 - 12, y0 - 8, ox + ph.tx0 + max(ph.full_len, 107) + 30, y0 + pitch * PARTY_SLOTS], W, H),
                    len(slots))
        if x is None and best:
            break
    return best


# ------------------------------------------------------------------ envanter ızgarası
def find_inventory(frame, cols=7, rows=4):
    """Envanterin slot ızgarasını arar: (ızgara kutusu, altın kutusu, dolu, toplam) ya da None.
    Dolu her slotun açık gri bir çerçevesi vardır (43x42 piksel) ve slotlar tam 49 piksel aralıkla dizilir; bu
    çerçeveler görüntüde ayrı parçalar olarak bulunur ve 49'luk kafese oturanlar ızgarayı verir. Boş slotlar
    koyudur: 7x4 pencere, 'çerçeveli ya da koyu' hücre sayısı en çok olan yere oturtulur."""
    H, W = frame.shape[:2]
    g = frame.max(axis=2)
    n, _lab, st, _c = cv2.connectedComponentsWithStats((g > 85).astype(np.uint8), connectivity=8)
    cells = [(int(x), int(y)) for x, y, w, h, _a in st[1:] if 40 <= w <= 47 and 39 <= h <= 46]
    if len(cells) < 4:
        return None
    near = lambda a, b: abs(((a - b + INV_PITCH // 2) % INV_PITCH) - INV_PITCH // 2) <= 2
    best = []
    for cx, cy in cells:                                 # aynı kafese oturan en büyük küme
        grp = [(x, y) for x, y in cells if near(x, cx) and near(y, cy)]
        if len(grp) > len(best):
            best = grp
    if len(best) < 4:
        return None
    bx, by = min(x for x, _y in best), min(y for _x, y in best)
    occ = {(int(round((x - bx) / float(INV_PITCH))), int(round((y - by) / float(INV_PITCH)))) for x, y in best}

    def ok_cells(c0, r0):
        """(c0, r0) köşeli 7x4 pencerede 'çerçeveli ya da koyu (boş)' hücre sayısı ve çerçeveli sayısı."""
        ok = framed = 0
        for r in range(rows):
            for c in range(cols):
                if (c0 + c, r0 + r) in occ:
                    ok += 1
                    framed += 1
                    continue
                x, y = bx + (c0 + c) * INV_PITCH, by + (r0 + r) * INV_PITCH
                if x < 0 or y < 0 or x + 43 > W or y + 42 > H:
                    continue
                if float(g[y + 6:y + 36, x + 6:x + 37].mean()) < 40:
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
    x0, y0 = bx + c0 * INV_PITCH - 3, by + r0 * INV_PITCH - 3
    grid = [x0, y0, x0 + cols * INV_PITCH, y0 + rows * INV_PITCH]
    if grid[0] < 0 or grid[1] < 0 or grid[2] > W or grid[3] > H:
        return None
    gold = _clip([x0 + 44, y0 - 40, x0 + 157, y0 - 20], W, H)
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


def find_docked(frame):
    """Alttaki sekme yazılarından mesaj (log) ve sohbet kutularını bulur.
    Dönüş: {"log": (kutu, nasıl), "chat": (kutu, nasıl)} — sekme okunamazsa köşeye göre varsayılan konum."""
    H, W = frame.shape[:2]
    y_off = max(0, H - 80)
    ws = _words(frame[y_off:max(y_off + 10, H - 28), 0:W])
    def find(key, ex):
        """Sekme yazısı. OCR aynı yazıyı bazen iki kez (biri kaymış) verir: beklenen yere en yakın olan alınır."""
        c = [(x, y + y_off) for t, x, y, w, h in ws if core._ratio(t.lower().strip("._|"), key) >= 0.8]
        return min(c, key=lambda p: abs(p[0] - ex) + 2 * abs(p[1] - (H - 65))) if c else None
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
    # Clan / Alliance / Chatroom (sohbet yazı alanının altında). İki kutu da alta aynı hizada tutunur; alt kenar,
    # bulunan TÜM sekme yazılarının ortancasından hesaplanır (tek bir yazının kaymış okunması sonucu bozmasın).
    rdx, ry = anchor((("system", W - 76), ("status", W - 190)), False, 4)
    ldx, ly = anchor((("whisper", 246), ("shout", 305), ("party", 359), ("clan", 414), ("alliance", 458), ("chatroom", 509)), True, 0)
    ys = sorted(ry + ly)
    y1 = (ys[len(ys) // 2] - 8) if ys else H - 73
    # Kutular yerindeyse (ekranın altına yaslı) sekme yazısının birkaç piksel farklı okunması gerçek bir taşınma
    # değil OCR oynamasıdır: bilinen konuma oturt. (Alt kenar birkaç piksel yukarı kayarsa en yeni satır kırpılır.)
    if abs(y1 - (H - 73)) <= 8:
        y1 = H - 73
    box = _clip([W - 491, y1 - 272, W - 2, y1], W, H)
    fit = fit_log_box(frame, box)                 # kutu oyunda genişletilmiş / daraltılmış olabilir
    out["log"] = (fit or box, FOUND if (ry or fit) else DEFAULT)
    dx = sorted(ldx)[len(ldx) // 2] if ldx else 0
    if abs(dx) <= 8:
        dx = 0
    out["chat"] = (_clip([193 + dx, y1 - 163, 570 + dx, y1], W, H), FOUND if ly else DEFAULT)
    return out


def log_text_left(frame, box, min_rows=5):
    """Mesaj kutusundaki satırların GERÇEK başlangıç x'i (oyun görüntüsünde), bulunamazsa None.

    Kutudaki satırlar sola yaslıdır: hepsi aynı x'ten başlar. Her satırda, bölgenin içindeki ilk yazıdan sola doğru
    (harf/kelime aralığı 14 pikseli aşmadıkça) ilerlenir; satırların çoğu aynı x'te buluşuyorsa orası satır başıdır.
    Neden gerekli: oyundaki mesaj kutusu genişletilebilir. Bölge eski genişlikte kalırsa her satırın başı kesilir:
    'SilentArcher got Raptor' -> 'wcher got Raptor' (ad bozulur, drop sahte bir kişiye yazılır) ve
    'Picked up 1,420 Coins' hiç tanınmaz (coin ve mob sayımı durur)."""
    H, W = frame.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in box]
    xs, xe = max(0, x1 - 900), min(W, max(x0 + 40, x1 - 38))
    y0, y1 = max(0, y0), min(H, y1)
    if y1 - y0 < 30 or xe - xs < 80 or x0 >= xe:
        return None
    mask = core.text_mask(frame[y0:y1, xs:xe])
    cur = max(0, x0 - xs)
    starts = []
    for a, b in core.segment_rows(mask[:, cur:]):
        cols = np.flatnonzero(mask[a:b].any(axis=0))
        ins = cols[cols >= cur]
        if not len(ins):
            continue
        left = int(ins[0])
        for c in cols[cols < left][::-1]:
            if left - c > 14:
                break
            left = int(c)
        starts.append(left + xs)
    if len(starts) < min_rows:
        return None
    med = sorted(starts)[len(starts) // 2]
    if sum(1 for v in starts if abs(v - med) <= 2) < max(min_rows, int(0.7 * len(starts))):
        return None                              # satırlar aynı hizada değil: güvenilmez (kutu boş / başka pencere)
    return med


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
    if s:
        regions["self"], regions["hud"] = s[0], s[1]
        info["self"] = {"how": FOUND, "detail": "can %%%d · mana %%%d" % (s[2]["hp"], s[2]["mp"])}
        info["hud"] = {"how": FOUND, "detail": s[2]["name"] or "ad satırı (şu an okunamadı)"}
    else:
        info["self"] = {"how": MISSING, "detail": "sol üstteki can/mana barları görünmüyor"}
        info["hud"] = {"how": MISSING, "detail": "karakter adı satırı bulunamadı"}
    p = find_party(frame, exclude=regions.get("self"))
    if p:
        regions["party_hp"] = p[0]
        info["party_hp"] = {"how": FOUND, "detail": "%d üye" % p[1]}
    else:
        info["party_hp"] = {"how": MISSING, "detail": "şu an partide değilsin; partiye girince kendiliğinden bulunur"}
    inv = find_inventory(frame, cols, rows)
    if inv:
        regions["inventory"], regions["gold"] = inv[0], inv[1]
        info["inventory"] = {"how": FOUND, "detail": "%d × %d ızgara · %d / %d dolu" % (cols, rows, inv[2], inv[3])}
        g = core.read_gold(np.ascontiguousarray(frame[inv[1][1]:inv[1][3], inv[1][0]:inv[1][2]]))
        info["gold"] = {"how": FOUND, "detail": core.fmt_int(g) if g is not None else "rakam şu an okunamadı"}
    else:
        info["inventory"] = {"how": MISSING, "detail": "envanter penceresi kapalı (oyunda envanteri aç ve yeniden tara)"}
        info["gold"] = {"how": MISSING, "detail": "envanter açılınca bulunur"}
    for k, (box, how) in find_docked(frame).items():
        regions[k] = box
        info[k] = {"how": how, "detail": ""}
    n = _log_rows(frame, regions["log"])
    info["log"]["detail"] = "%d yazı satırı" % n if n else "yazı satırı görünmüyor — kutuyu kontrol et"
    info["chat"]["detail"] = "Genie mesajları buradan okunur"
    regions["alert"] = _clip([W * 0.34, H * 0.35, W * 0.66, H * 0.654], W, H)
    info["alert"] = {"how": "sabit alan", "detail": "ölüm ve bağlantı kutusunun çıktığı yer"}
    return {"regions": regions, "info": info, "size": [W, H]}


# ------------------------------------------------------------------ takip sırasında izleme
class Follower(object):
    """Takip sürerken taşınan pencereleri yeniden bulur (parti paneli ve envanter oyunda sürüklenebilir).
    Yalnızca mevcut bölge bir süredir bir şey göstermiyorsa ve seyrek aralıklarla arar.
    4.10: mesaj kutusunun genişliği de izlenir (kutu genişletilince satır başları kesiliyordu)."""
    PARTY_EVERY, INV_EVERY, LOG_EVERY = 10.0, 30.0, 12.0

    def __init__(self):
        self._party_t = self._inv_t = self._log_t = 0.0
        self._party_empty = self._inv_hidden = None
        self._log_new = None
        self._n = 0

    def step(self, frame, cfg, party_slots, inv_visible, now=None):
        """party_slots: mevcut parti bölgesinde görülen üye sayısı (None: okunmadı); inv_visible: envanter görünüyor mu.
        Dönüş: {ad: yeni kutu} (boşsa değişiklik yok). cfg'ye çağıran yazar."""
        now = now or time.time()
        out = {}
        if party_slots is not None:
            self._party_empty = None if party_slots else (self._party_empty or now)
            if self._party_empty and now - self._party_empty >= 8 and now - self._party_t >= self.PARTY_EVERY:
                self._party_t = now
                self._n += 1                              # ayrıntılı (şeritli) arama dakikada bir, hızlısı her seferinde
                p = find_party(frame, exclude=cfg["regions"].get("self"), strips=self._n % 6 == 0)
                if p and p[0] != list(cfg["regions"].get("party_hp") or []):
                    out["party_hp"] = p[0]
        if inv_visible is not None and cfg.get("inv_enabled"):
            self._inv_hidden = None if inv_visible else (self._inv_hidden or now)
            if self._inv_hidden and now - self._inv_hidden >= 20 and now - self._inv_t >= self.INV_EVERY:
                self._inv_t = now
                inv = find_inventory(frame, int(cfg.get("inv_cols", 7)), int(cfg.get("inv_rows", 4)))
                if inv and inv[0] != list(cfg["regions"].get("inventory") or []):
                    out["inventory"], out["gold"] = inv[0], inv[1]
        if now - self._log_t >= self.LOG_EVERY and cfg["regions"].get("log"):
            self._log_t = now
            fit = fit_log_box(frame, cfg["regions"]["log"])
            if fit and fit == self._log_new:              # iki denetim üst üste aynı sonucu verdi: gerçekten değişmiş
                out["log"], self._log_new = fit, None
            else:
                self._log_new = fit
        return out
