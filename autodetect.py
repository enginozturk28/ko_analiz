# -*- coding: utf-8 -*-
"""KO Takip — bölgeleri oyun görüntüsünden kendiliğinden bulma.

Kutu çizdirmek yerine her bölge kendi yapısından tanınır:
  self / hud  : sol üstte renkli can barı + altında mavi mana barı (SelfBars); ad satırı barların hemen üstünde
  party_hp    : alt alta can + mana barı çiftleri (PartyHP) — panel oyunda nereye taşınırsa taşınsın bulunur
  inventory   : 7 x 4 slot ızgarası (slot aralarındaki koyu çizgilerin düzeni); altın rakamı ızgaranın üstünde
  log / chat  : alttaki sekme yazıları ("System", "Whisper") çapa alınır; okunamazsa köşeye göre varsayılan konum
  alert       : ekranın ortası (sabit oran)
Knight Online arayüzü çözünürlükle ölçeklenmez (piksel boyutu sabittir, köşelere/kenarlara tutunur); kutu boyutları
1920x1080'de, arayüz ölçeği 1.0 iken ölçülen değerlerdir. Oyun ayarlarındaki ARAYÜZ ÖLÇEĞİ (UI scale) ise her şeyi
büyütür (1.1'de slot aralığı 49 -> 54, satır aralığı 16 -> 18 piksel): ölçek, kendi can barının uzunluğundan ve
envanter slotlarının boyutundan ölçülür ve bütün ölçüler onunla çarpılır (4.15'e kadar ölçüler sabitti: ölçek
değişince envanter bulunamıyor, altın ve mesaj kutusu bölgeleri kayıyordu).
Sonuç her zaman kullanıcıya gösterilir; yanlış kutu elle düzeltilebilir.

detect(frame)            -> {"regions": {ad: [x0, y0, x1, y1]}, "info": {ad: {"how": ..., "detail": ...}}}
follow(frame, cfg, ...)  -> takip sürerken taşınan parti panelini / envanteri yeniden bulur (değişen adlar)"""
import time

import numpy as np
import cv2

import core
import detectors

FOUND, DEFAULT, MISSING = "bulundu", "varsayılan konum", "bulunamadı"
INV_PITCH = 49                     # envanter slotlarının aralığı (piksel, ölçek 1.0); slot çerçevesi 43 x 42
SELF_LEN = 193.0                   # kendi can barının uzunluğu (piksel, ölçek 1.0): arayüz ölçeği bundan ölçülür
PARTY_SLOTS = 8


def _clip(box, W, H):
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    return [max(0, x0), max(0, y0), min(W, x1), min(H, y1)]


# ------------------------------------------------------------------ arayüz ölçeği
def ui_scale(frame):
    """Oyunun arayüz ölçeği (ayarlardaki UI scale): kendi can barının uzunluğundan ölçülür; ölçülemezse None.
    Yalnızca piksel ölçer (OCR yok): takip sırasında düzenli çağrılabilir."""
    H, W = frame.shape[:2]
    sb = detectors.SelfBars()
    if not sb.analyze(np.ascontiguousarray(frame[0:min(H, 260), 0:min(W, 620)]), 1) or not sb.full_len:
        return None
    k = float(sb.full_len) / SELF_LEN
    return k if 0.75 <= k <= 1.8 else None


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
    k = float(sb.full_len) / SELF_LEN                    # arayüz ölçeği (1.0: bar 193 piksel)
    k = k if 0.75 <= k <= 1.8 else 1.0
    self_box = _clip([x0 - 14 * k, y0 - 7 * k, x0 + sb.full_len + 34 * k, y0 + dy + bh + 9 * k], W, H)
    hud_box = _clip([x0 - 14 * k, y0 - 29 * k, x0 + sb.full_len - 66 * k, y0 - 7 * k], W, H)
    name = None
    if hud_box[3] - hud_box[1] >= 8:
        name = core.read_hud(np.ascontiguousarray(frame[hud_box[1]:hud_box[3], hud_box[0]:hud_box[2]]))
    return self_box, hud_box, {"hp": round(s[0]["pct"]), "mp": round(s[0].get("mp") or 0), "name": name, "scale": k}


# ------------------------------------------------------------------ parti paneli
def find_party(frame, exclude=None, strips=True, scale=1.0):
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
            k = scale
            pitch = ph.pitch or 51.0 * k
            y0 = slots[0]["y"]
            best = (_clip([ox + ph.tx0 - 12 * k, y0 - 8 * k, ox + ph.tx0 + max(ph.full_len, 107 * k) + 30 * k,
                           y0 + pitch * PARTY_SLOTS], W, H), len(slots))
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
    comps = [(int(x), int(y), int(w), int(h)) for x, y, w, h, _a in st[1:] if 34 <= w <= 78 and 33 <= h <= 77 and abs(w - h) <= 4]
    if len(comps) < 4:
        return None
    # çerçeve genişliği: en çok parçanın uyduğu boyut (yükseklik genişlikten 1 piksel küçüktür)
    fits = lambda w0: [c for c in comps if abs(c[2] - w0) <= 2 and abs(c[3] - (w0 - 1)) <= 3]
    cand_w = range(34, 79) if not scale else range(int(round(43 * scale)) - 3, int(round(43 * scale)) + 4)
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


def find_docked(frame, scale=1.0):
    """Alttaki sekme yazılarından mesaj (log) ve sohbet kutularını bulur.
    Dönüş: {"log": (kutu, nasıl), "chat": (kutu, nasıl)} — sekme okunamazsa köşeye göre varsayılan konum.
    scale: arayüz ölçeği; kutular köşelere tutunur ve ölçekle büyür (1.1'de mesaj kutusunun alt kenarı H-73 değil
    H-80'dedir: sabit ölçülerle bölge sekme çubuğuna 7 piksel taşıyordu)."""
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
    # Clan / Alliance / Chatroom (sohbet yazı alanının altında). İki kutu da alta aynı hizada tutunur; alt kenar,
    # bulunan TÜM sekme yazılarının ortancasından hesaplanır (tek bir yazının kaymış okunması sonucu bozmasın).
    rdx, ry = anchor((("system", W - 76 * k), ("status", W - 190 * k)), False, 4 * k)
    ldx, ly = anchor((("whisper", 246 * k), ("shout", 305 * k), ("party", 359 * k), ("clan", 414 * k), ("alliance", 458 * k),
                      ("chatroom", 509 * k)), True, 0)
    ys = sorted(ry + ly)
    home = int(round(H - 73 * k))                    # kutular yerindeyken (ekranın altına yaslı) alt kenarları
    y1 = int(round(ys[len(ys) // 2] - 8 * k)) if ys else home
    # Kutular yerindeyse (ekranın altına yaslı) sekme yazısının birkaç piksel farklı okunması gerçek bir taşınma
    # değil OCR oynamasıdır: bilinen konuma oturt. (Alt kenar birkaç piksel yukarı kayarsa en yeni satır kırpılır.)
    if abs(y1 - home) <= 8:
        y1 = home
    box = _clip([W - 491 * k, y1 - 272 * k, W - 2, y1], W, H)
    fit = fit_log_box(frame, box)                 # kutu oyunda genişletilmiş / daraltılmış olabilir
    out["log"] = (fit or box, FOUND if (ry or fit) else DEFAULT)
    dx = sorted(ldx)[len(ldx) // 2] if ldx else 0
    if abs(dx) <= 8:
        dx = 0
    out["chat"] = (_clip([193 * k + dx, y1 - 163 * k, 570 * k + dx, y1], W, H), FOUND if ly else DEFAULT)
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
    k = s[2].get("scale", 1.0) if s else 1.0             # arayüz ölçeği (kendi can barının uzunluğundan)
    if s:
        regions["self"], regions["hud"] = s[0], s[1]
        info["self"] = {"how": FOUND, "detail": "can %%%d · mana %%%d%s" % (
            s[2]["hp"], s[2]["mp"], (" · arayüz ölçeği ×%.2f" % k).replace(".", ",") if abs(k - 1.0) >= 0.03 else "")}
        info["hud"] = {"how": FOUND, "detail": s[2]["name"] or "ad satırı (şu an okunamadı)"}
    else:
        info["self"] = {"how": MISSING, "detail": "sol üstteki can/mana barları görünmüyor"}
        info["hud"] = {"how": MISSING, "detail": "karakter adı satırı bulunamadı"}
    p = find_party(frame, exclude=regions.get("self"), scale=k)
    if p:
        regions["party_hp"] = p[0]
        info["party_hp"] = {"how": FOUND, "detail": "%d üye" % p[1]}
    else:
        info["party_hp"] = {"how": MISSING, "detail": "şu an partide değilsin; partiye girince kendiliğinden bulunur"}
    inv = find_inventory(frame, cols, rows, scale=k if s else None) or (find_inventory(frame, cols, rows) if s else None)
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
    info["chat"]["detail"] = "Genie mesajları buradan okunur"
    regions["alert"] = _clip([W * 0.34, H * 0.35, W * 0.66, H * 0.654], W, H)
    info["alert"] = {"how": "sabit alan", "detail": "ölüm ve bağlantı kutusunun çıktığı yer"}
    return {"regions": regions, "info": info, "size": [W, H], "scale": round(k, 3)}


# ------------------------------------------------------------------ takip sırasında izleme
class Follower(object):
    """Takip sürerken taşınan pencereleri yeniden bulur (parti paneli ve envanter oyunda sürüklenebilir).
    Yalnızca mevcut bölge bir süredir bir şey göstermiyorsa ve seyrek aralıklarla arar.
    4.10: mesaj kutusunun genişliği de izlenir (kutu genişletilince satır başları kesiliyordu).
    4.15: oyunun arayüz ölçeği de izlenir. Ölçek değişince bütün pencereler büyür / küçülür ve yer değiştirir; kayıtlı
    bölgeler eski ölçeğe göre kalırsa mesaj kutusu bölgesi sekme çubuğuna taşar, envanter hücreleri kayar (sayım
    şaşar), altın okunamaz. Ölçek iki ölçümde üst üste farklı çıkarsa mesaj ve sohbet kutuları ile (açıksa) envanter
    yeniden bulunur; dönen sözlükte "ui_scale" anahtarı yeni ölçektir (bölge değildir: çağıran ayara yazar)."""
    PARTY_EVERY, INV_EVERY, LOG_EVERY, SCALE_EVERY = 10.0, 30.0, 12.0, 30.0

    def __init__(self):
        self._party_t = self._inv_t = self._log_t = self._scale_t = 0.0
        self._party_empty = self._inv_hidden = None
        self._log_new = self._scale_new = None
        self._n = 0

    def step(self, frame, cfg, party_slots, inv_visible, now=None):
        """party_slots: mevcut parti bölgesinde görülen üye sayısı (None: okunmadı); inv_visible: envanter görünüyor mu.
        Dönüş: {ad: yeni kutu} (boşsa değişiklik yok). cfg'ye çağıran yazar."""
        now = now or time.time()
        out = {}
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
