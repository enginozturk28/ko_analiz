# -*- coding: utf-8 -*-
"""KO Takip — rakam okuyucu (4.19: gölge kip · 4.20: hazır olduğu alanda ASIL okuyucu, Tesseract yedek).

Oyunun yazıları hep aynı yazı tipiyle çizilir: bir rakam her seferinde (neredeyse) aynı piksellerden oluşur. Tesseract
ise genel amaçlı bir okuyucudur: her çağrıda ayrı bir süreç başlar (~85 ms) ve nadiren de olsa rakam karıştırır.
Bu modül rakamları ŞEKLİNDEN tanır: yazıyı harflere böler, her harfi daha önce öğrendiği rakam şekilleriyle karşılaştırır.

Şekiller kullanıcının KENDİ ekranında öğrenilir (hazır şablon dağıtılmaz): arayüz ölçeği, çözünürlük ve yazı tipi
bilgisayardan bilgisayara değişir. Öğretmen Tesseract'tır: onun okuduğu sayı ile yazının harf sayısı tutuyorsa her
harf o rakamın örneği sayılır. Tek tük yanlış okuma şablonu bozmaz: bir şekil ancak aynı etiketle birkaç kez
görülünce 'biliniyor' sayılır; başka bir rakamın şekline benzeyen örnek 'çelişki' diye atılır.

4.19'da okuyucu yalnızca ÖĞRENİYOR ve Tesseract'la KARŞILAŞTIRILIYORDU (bkz. Shadow; sonuçlar Raporlar/rakam_golge
altında). Uyum tam çıktı, arayüz ölçeği 1.0'da ise yanılan Tesseract oldu: 4.20'den itibaren on rakamı da öğrendiği
alanda (altın / mesaj kutusundaki coin tutarı) değeri ÖNCE bu okuyucu okur; emin olmadığında Tesseract okur.

Kavramlar
  mürekkep haritası  ink_map(): yazı pikselleri 0..1 (renk ve zemin parlaklığından bağımsız)
  harf (glyph)       mürekkep haritasında, sütun boşluklarıyla ayrılan parça: (x0, x1, y0, y1)
  kelime             harf aralığı dar, kelime aralığı geniştir (satır yüksekliğine göre)
  şekil kümesi       GlyphSet: etiket -> o etiketin görülen biçimleri (ortalama yama, kaç kez görüldü)"""
import os, re, json, time, base64, pickle, threading, collections
import numpy as np
import cv2

import safeio

INK_T = 0.30            # bir piksel bu değerin üstündeyse 'yazı'
GAP_LOW = 0.25          # sütunun en parlak pikseli bunun altındaysa sütun boştur (harf arası)
GAP_MIN = 0.45          # ... ya da bunun altında ve iki komşusundan da sönükse (birbirine değen harfler: '4' ile '0')
FLOOR = 0.20            # yamada bunun altındaki mürekkep sıfır sayılır (zeminden kalan parazit karşılaştırmayı bozmasın)
MIN_H = 5               # bundan kısa yazı okunmaz (piksel)
SAME_T = 0.12           # örnek ile kendi şablonu arasındaki fark en çok bu kadar olur (0 = aynı, 1 = hiç örtüşmüyor)
NEW_T = 0.07            # bu farkın altındaysa aynı biçimin örneğidir (ortalamaya katılır); üstündeyse yeni biçim
MARGIN = 0.05           # en iyi etiket ile ikinci etiket arasındaki fark en az bu kadar olmalı
# Gerçek karelerde ölçülen farklar (30.11.2026): aynı rakam / kelime kendi şablonuna en çok 0,07 (yarı saydam kutunun
# arkasından görüntü geçen eski kayıt; güncel kayıtta 0,002), başka bir rakama en az 0,15; coin olmayan satırların
# kelimeleri kalıp kelimelere en az 0,32 uzakta. Eşikler bu aralığın içinde, kendi şablonuna yakın tarafta tutulur.
WORD_SAME_T = 0.12      # kalıp kelimeler ('Picked', 'up', 'Coins.')
WORD_NEW_T = 0.08
TRUST_N = 3             # bir biçim bu kadar kez aynı etiketle görülünce 'biliniyor'
MAX_VAR = 10            # etiket başına en çok biçim (arayüz ölçeği değişince eskiler düşer)


EDGE_MAX = 0.35         # ink_map(inner): kesitin sağ ucundaki parlak parça en çok bu kadar geniş olabilir (kesit genişliğine oran)


def ink_map(bgr, inner=False):
    """Yazı piksellerinin 0..1 haritası. Zemin yerel olarak çıkarılır (yarı saydam kutunun arkasından geçen görüntü
    haritayı bozmasın), parlaklık satırın kendi en parlak yazısına göre ölçeklenir (mavi / sarı / beyaz yazı aynı çıkar).

    inner: kesitin SAĞ kenarına değen parlak parça haritadan silinir ve parlaklık ölçeğine katılmaz. Altın alanında
    kullanılır: kesitin sağ ucuna komşu kutunun çerçevesi girer. Envanter karardığında (bir onay penceresi açıkken) altın
    yazısı sönükleşir ama o çerçeve parlak kalır; ölçek ona göre alınınca rakamlar yazı eşiğinin altında kalıyor, okuyucu
    hiçbir harf bulamıyordu (gerçek kayıt: 01.12.2026 01:11:53; yazı 42, çerçeve 128). Olağan görüntüde harita
    DEĞİŞMEZ: ölçeği yine rakamların kendisi belirler (öğrenilmiş şekiller geçerli kalır)."""
    if bgr is None or bgr.size == 0:
        return np.zeros((0, 0), np.float32)
    mx = bgr.max(axis=2) if bgr.ndim == 3 else bgr
    mx = mx.astype(np.float32)
    k = max(5, (min(mx.shape[0], 40) // 2) | 1)             # yazının çizgi kalınlığından geniş pencere
    bg = cv2.morphologyEx(mx, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    d = mx - bg
    if inner and d.size:
        col = d.max(axis=0)
        hi = 0.5 * float(col.max())
        x = col.size
        while x > 0 and hi > 0 and col[x - 1] >= hi:
            x -= 1
        if 0 < col.size - x <= EDGE_MAX * col.size:
            d[:, x:] = 0.0
    pk = float(np.percentile(d, 99.5)) if d.size else 0.0
    if pk < 24:                                              # yazı yok (düz zemin)
        return np.zeros_like(mx)
    return np.clip(d / pk, 0.0, 1.0)


COLOR_TOL = 12.0        # ink_color: pikselin 's x renk' ışınından sapması (kanal başına) en çok bu kadar olabilir ...
COLOR_REL = 0.15        # ... ya da yazının o pikseldeki payıyla orantılı pay (parlak piksel mutlak olarak daha çok sapar)
COLOR_SMAX = 1.06       # yazının kendi renginden PARLAK piksel yazı değildir (açık pembe / leylak zemin; pay: renk ölçüm hatası)


def ink_color(bgr, color, tol=COLOR_TOL, rel=COLOR_REL, smax=COLOR_SMAX):
    """Yazı piksellerinin 0..1 haritası, RENKTEN: bir piksel 's x renk' ise (yazının o pikseldeki payı s) değeri s'dir;
    rengin ışınına uymayan piksel (zemin, başka renkte yazı, kaydırma çubuğu) sıfırdır.

    Neden (5.0, gerçek oturum 03.12.2026): ink_map yazıyı PARLAKLIĞA göre ayırır. Mesaj kutusu karartılmamışsa (saydam
    zemin) ve arkasındaki sahne parlaksa harflerin koyu kenar çizgisi ile sahne arasındaki fark harflerin çevresinde bir
    pus bırakır; 'up' ile tutar arasındaki boşluk kapanır, satır dört kelimeye bölünemez ve coin satırı tanınmaz
    (o oturumda coin satırlarının %23'ü, parlak bir sahnede %84'ü Tesseract'a kaldı). Oyun yazıyı tek, kesin bir renkle
    ve koyu bir kenar çizgisiyle çizer: harfin kenar yumuşatması o rengin kararmış tonlarıdır (ışın üzerinde), sahne ise
    değildir.
    Ölçüm (435 etiketli gerçek coin satırı; iki bilgisayar, iki yazı boyutu, koyu ve saydam kutu): parlaklık haritası
    54, bu harita 435 satırı doğru okudu; yanlış okuma yok. Koyu kutuda iki harita aynı şekilleri verir (rakam farkı
    <= 0,004; eşik 0,12): öğrenilmiş şablonlar geçerli kalır.
    Pay neden orantılı: sabit pay iki bilgisayardan birinde yetmedi (14: yumuşatma pikselleri eleniyor, 30: koyu nötr
    zemin haritaya giriyor). Koyu gri bir zemin (g) ışına 0,27 x g uzaktadır; orantılı pay bunu g > ~44 için dışarıda
    bırakır, daha koyusu ise yazı eşiğinin (INK_T) altında kalır.
    Sınırı: zeminin kendisi yazının rengine yakınsa (mor gök, leylak sis) renkle ayrılamaz: harita dolar, satır
    bölünemez ve okuma 'emin değil' çıkar (yanlış tutar çıkmaz: her rakam şablona uymak zorundadır); çağıran o zaman
    parlaklık haritasını, o da olmazsa Tesseract'ı dener (bkz. DigitReader.read_coin_line)."""
    if bgr is None or bgr.size == 0 or bgr.ndim != 3:
        return np.zeros((0, 0), np.float32)
    v = np.asarray(color, np.float32).reshape(3)
    vv = float(v @ v)
    if vv <= 0:
        return np.zeros(bgr.shape[:2], np.float32)
    p = bgr.astype(np.float32)
    s = (p @ v) / vv
    res = np.abs(p - s[..., None] * v).max(axis=2)
    ok = (res <= np.maximum(float(tol), float(rel) * float(v.max()) * s)) & (s <= float(smax))
    return np.where(ok, np.clip(s, 0.0, 1.0), 0.0).astype(np.float32)


def _runs(v, thr=0):
    """Mantıksal / sayısal dizide eşiğin üstündeki aralıklar: [(başlangıç, bitiş)]."""
    on = np.asarray(v) > thr
    if not on.any():
        return []
    d = np.diff(np.concatenate(([0], on.astype(np.int8), [0])))
    return list(zip(np.where(d == 1)[0].tolist(), np.where(d == -1)[0].tolist()))


def text_band(ink):
    """Yazının satır aralığı (y0, y1) ya da None. Kesiti baştan sona geçen yatay çizgiler (çerçeve) yazı sayılmaz."""
    if ink.size == 0:
        return None
    B = ink > INK_T
    w = B.shape[1]
    rows = B.sum(axis=1)
    rows[rows > 0.7 * w] = 0
    best = None
    for a, b in _runs(rows):
        if b - a >= MIN_H and (best is None or b - a > best[1] - best[0]):
            best = (a, b)
    return best


def glyphs(ink, band=None):
    """Yazıyı harflere böler: [(x0, x1, y0, y1)] soldan sağa. Kesitin kenarına değen ya da yazıya göre çok geniş
    parçalar (simge, çerçeve köşesi) atılır."""
    band = band or text_band(ink)
    if band is None:
        return []
    a, b = band
    sub = ink[a:b]
    H, W = sub.shape
    # Harf arası: sütunun en parlak pikseli sönükse. Bazı harf çiftleri birbirine değer ('4'ün yatay çizgisi sağındaki
    # rakama): aradaki sütun tam boş değildir ama iki komşusundan da sönüktür (yerel en düşük).
    col = np.concatenate(([1.0], sub.max(axis=0), [1.0]))
    mid = col[1:-1]
    gap = (mid < GAP_LOW) | ((mid < GAP_MIN) & (mid <= col[:-2]) & (mid <= col[2:]))
    out = []
    for x0, x1 in _runs(~gap):
        if x1 - x0 > 1.6 * H:
            continue
        if (x0 == 0 or x1 == W) and x1 - x0 > 0.5 * H:
            continue
        part = sub[:, x0:x1]
        if float(part.max()) < 0.5:                          # çekirdeği olmayan sönük leke
            continue
        rr = _runs((part > INK_T).any(axis=1))               # (üst satırdan sarkan kuyruk gibi ayrı lekeler alınmaz)
        if not rr:
            continue
        y0, y1 = max(rr, key=lambda r: r[1] - r[0])
        out.append((x0, x1, a + y0, a + y1))
    return out


def body_height(gl):
    """Harf gövdesinin tipik yüksekliği: ortanca. (En yükseğe göre ölçmek yanıltır: alanın kenarındaki simge parçası
    yazıdan yüksek olabilir; virgül / nokta gibi küçük işaretler de ortancayı değiştirmez.)"""
    hs = sorted(g[3] - g[2] for g in gl)
    return hs[len(hs) // 2] if hs else 0


def words(gl):
    """Harfleri kelimelere böler. Kelime aralığı satır yüksekliğinin ~yarısı, harf aralığı 1-2 pikseldir."""
    if not gl:
        return []
    gap = max(3.0, 0.45 * body_height(gl))
    out, cur = [], [gl[0]]
    for p, g in zip(gl, gl[1:]):
        if g[0] - p[1] >= gap:
            out.append(cur)
            cur = [g]
        else:
            cur.append(g)
    out.append(cur)
    return out


NUM_RE = re.compile(r"^d{1,3}(sddd)*$")


def plausible(kinds):
    """Sayının YAZIMI tutarlı mı? kinds: soldan sağa 'd' (rakam) / 's' (ayraç) dizisi. Oyun binlikleri ayırır
    ('12,300,963'): ayraç varsa baştaki öbek 1-3, sonrakiler tam 3 hanedir. Üstü kısmen örtülmüş bir sayıdan geriye
    kalan parça ('12,30' · ',963') çoğu kez bu kurala uymaz: okunmuş sayılmaz. Hiç ayraç yoksa denetlenemez (kabul)."""
    return "s" not in kinds or bool(NUM_RE.match(kinds))


def number_glyphs(gl):
    """Sayı alanındaki (altın) rakam harfleri: en kalabalık harf öbeği alınır, binlik ayraçları (virgül / nokta: kısa ve
    satırın altında) atılır. Dönüş: (rakam harfleri, ayraç sayısı)."""
    parts, _lead = number_parts(gl)
    return [g for g, k in parts if k == "d"], sum(1 for _g, k in parts if k == "s")


def number_parts(gl):
    """Sayı alanının parçaları. Dönüş: ([(harf, tür)], öbeğin SOL ucundan atılan yabancı parça sayısı); tür: 'd' rakam ·
    's' ayraç. Yazı yoksa / sayının ortasında yabancı parça varsa ([], 0)."""
    if not gl:
        return [], 0
    H = body_height(gl)
    groups, cur = [], [gl[0]]
    for p, g in zip(gl, gl[1:]):
        if g[0] - p[1] > max(4.0, 0.9 * H):
            groups.append(cur)
            cur = [g]
        else:
            cur.append(g)
    groups.append(cur)
    grp = max(groups, key=len)
    H = body_height(grp)
    body = [g for g in grp if abs((g[3] - g[2]) - H) <= 2]
    if not body:
        return [], 0
    tops, bots = sorted(g[2] for g in body), sorted(g[3] for g in body)
    top, bot = tops[len(tops) // 2], bots[len(bots) // 2]
    kinds = []                                              # 'd' rakam · 's' ayraç · 'x' yazıya ait olmayan parça
    for g in grp:
        if abs(g[2] - top) <= 2 and abs(g[3] - bot) <= 2:
            kinds.append("d")
        elif g[3] - g[2] <= 0.6 * H and g[2] >= top + 0.45 * H:
            kinds.append("s")
        else:
            kinds.append("x")
    lead = 0
    while kinds and kinds[0] == "x":                        # öbeğin ucundaki yabancı parçalar (simge, çerçeve) atılır
        kinds.pop(0)
        grp = grp[1:]
        lead += 1
    while kinds and kinds[-1] == "x":
        kinds.pop()
        grp = grp[:-1]
    if "x" in kinds:                                        # sayının ORTASINDA yabancı parça: alan güvenilir değil
        return [], 0
    return list(zip(grp, kinds)), lead


def _clean(p):
    """Zemin parazitini (FLOOR altı) sıfırlar; kalan 0..1 aralığına yeniden yayılır."""
    return np.ascontiguousarray(np.clip((p - FLOOR) / (1.0 - FLOOR), 0.0, 1.0), dtype=np.float32)


def patch(ink, g):
    x0, x1, y0, y1 = g
    return _clean(ink[y0:y1, x0:x1])


def distance(p, t):
    """İki harf yaması arasındaki fark: 0 = aynı, 1 = hiç örtüşmüyor. Kenar eşiği yüzünden yama 1 piksel geniş / dar ya da
    kaymış çıkabilir: en çok 1 piksellik boyut farkına izin verilir ve en iyi hizalama aranır."""
    hp, wp = p.shape
    ht, wt = t.shape
    if abs(hp - ht) > 1 or abs(wp - wt) > 1:
        return 9.0
    H, W = max(hp, ht) + 2, max(wp, wt) + 2
    T = np.zeros((H, W), np.float32)
    T[1:1 + ht, 1:1 + wt] = t
    tot = float(p.sum() + t.sum())
    if tot <= 0:
        return 9.0
    best = 9.0
    for dy in range(0, H - hp + 1):
        for dx in range(0, W - wp + 1):
            P = np.zeros((H, W), np.float32)
            P[dy:dy + hp, dx:dx + wp] = p
            d = float(np.abs(P - T).sum()) / tot
            if d < best:
                best = d
    return best


class GlyphSet(object):
    """Bir yazı alanının (altın alanı / mesaj kutusu) öğrenilmiş şekilleri: etiket -> [[ortalama yama, görülme sayısı]]."""

    def __init__(self):
        self.cls = {}
        self.conflicts = 0

    def match(self, p):
        """Dönüş: (etiket, fark, ikinci etiketin farkı, o biçim kaç kez görüldü). Hiç şekil yoksa (None, 9, 9, 0)."""
        best, second = (None, 9.0, 0), 9.0
        for lab, vs in self.cls.items():
            d, n = 9.0, 0
            for img, cnt in vs:
                x = distance(p, img)
                if x < d:
                    d, n = x, cnt
            if d < best[1]:
                second = best[1]
                best = (lab, d, n)
            elif d < second:
                second = d
        return best[0], best[1], second, best[2]

    def read(self, p, same_t=SAME_T):
        """Yamanın etiketi; emin değilse None (bilinmeyen şekil, az görülmüş şekil ya da iki etikete birden yakın).
        Karar yalnızca GÜVENİLEN biçimlere (TRUST_N kez görülmüş) dayanır; başka bir etiketin herhangi bir biçimi
        (az görülmüş olsa da) aynı ölçüde yakınsa karar verilmez."""
        best, d_best = None, 9.0
        any_d = {}
        for lab, vs in self.cls.items():
            d_tr = d_any = 9.0
            for img, cnt in vs:
                x = distance(p, img)
                if x < d_any:
                    d_any = x
                if cnt >= TRUST_N and x < d_tr:
                    d_tr = x
            any_d[lab] = d_any
            if d_tr < d_best:
                best, d_best = lab, d_tr
        if best is None or d_best > same_t:
            return None
        if any(d - d_best < MARGIN for lab, d in any_d.items() if lab != best):
            return None
        return best

    def learn(self, p, label, new_t=NEW_T):
        """Örneği etiketin şekillerine katar. Dönüş: 'same' (bilinen biçim) | 'new' (yeni biçim) | 'conflict' (başka bir
        etiketin BİLİNEN biçimine daha çok benziyor: öğretmen yanılmış olabilir, örnek atılır)."""
        lab, d, _d2, n = self.match(p)
        if lab is not None and lab != label and d <= NEW_T and n >= TRUST_N:
            self.conflicts += 1
            return "conflict"
        vs = self.cls.setdefault(label, [])
        bi, bd = -1, 9.0
        for i, (img, _cnt) in enumerate(vs):
            x = distance(p, img)
            if x < bd:
                bi, bd = i, x
        if bi >= 0 and bd <= new_t and vs[bi][0].shape == p.shape:
            img, cnt = vs[bi]
            k = min(cnt, 30)
            vs[bi] = [(img * k + p) / (k + 1), cnt + 1]
            return "same"
        if bi >= 0 and bd <= new_t:                          # aynı biçim, 1 piksel farklı kesilmiş: yalnızca sayılır
            vs[bi][1] += 1
            return "same"
        vs.append([p.astype(np.float32), 1])
        if len(vs) > MAX_VAR:                                # en az görülen biçim düşer (eski arayüz ölçeği)
            vs.remove(min(vs[:-1], key=lambda v: v[1]))
        return "new"

    def known(self, label):
        return any(cnt >= TRUST_N for _img, cnt in self.cls.get(label, ()))

    def count(self):
        return sum(len(v) for v in list(self.cls.values()))   # (kopya: özet başka iş parçacığından istenirken yeni etiket eklenebilir)

    def dump(self):
        return {"cls": {lab: [[img.shape, img.astype(np.float32).tobytes(), int(cnt)] for img, cnt in vs]
                        for lab, vs in self.cls.items()}, "conflicts": int(self.conflicts)}

    @classmethod
    def load(cls, d):
        s = cls()
        try:
            for lab, vs in (d.get("cls") or {}).items():
                s.cls[str(lab)] = [[np.frombuffer(raw, np.float32).reshape(tuple(shape)).copy(), int(cnt)]
                                   for shape, raw, cnt in vs]
            s.conflicts = int(d.get("conflicts") or 0)
        except Exception:
            return cls()
        return s


COIN_WORDS = ("Picked", "up", None, "Coins.")       # coin satırının kelimeleri (None = tutar)


class DigitReader(object):
    """Rakam okuyucu. İki ayrı şekil kümesi tutar: 'gold' (envanterdeki altın alanı) ve 'log' (mesaj kutusu): yazı tipi
    boyutu ve rengi iki alanda farklıdır."""

    def __init__(self):
        self.sets = {"gold": GlyphSet(), "log": GlyphSet(), "hp": GlyphSet()}       # 'hp' (5.0): kendi can barının yazısı
        self.last_ink = None             # son coin satırının tutarını veren harita (bkz. read_coin_line)

    # ---------------------------------------------------------------- sayı alanı (altın)
    def _number(self, bgr):
        ink = ink_map(bgr, inner=True)
        digs, sep = number_glyphs(glyphs(ink))
        return ink, digs, sep

    def read_number(self, bgr, kind="gold"):
        """Alandaki sayı (int) ya da None (yazı yok / bir rakamdan emin değil / sayı bütün görünmüyor olabilir).

        4.20'den itibaren bu değer Tesseract'a sorulmadan KULLANILIR; bu yüzden yalnızca rakamların tanınması yetmez,
        sayının BÜTÜN göründüğünden de emin olunmalıdır. Üstünden imleç / ipucu penceresi geçen bir alandan geriye kalan
        parça da düzgün rakamlardan oluşur ('12,300,963' -> '300,963'). Şu durumlarda okunmuş sayılmaz (gerçek 540
        karenin hiçbirinde görülmediler):
          * rakamların satırında, kesitin SOL kenarında yazı var (sayı sağa yaslıdır, büyüdükçe sola uzar: kesitten
            taşıyor olabilir; kenara değen geniş parçaları glyphs() sessizce atar)
          * sayının hemen solunda yabancı bir parça var (rakamın üstünü örten imleç)
          * ayraçlar üçer hane ayırmıyor (bkz. plausible) ya da sayı sıfırla başlıyor"""
        ink = ink_map(bgr, inner=True)
        parts, lead = number_parts(glyphs(ink))
        digs = [g for g, k in parts if k == "d"]
        if not digs or len(digs) > 10 or lead or not plausible("".join(k for _g, k in parts)):
            return None
        if float(ink[min(g[2] for g in digs):max(g[3] for g in digs), 0].max()) > INK_T:
            return None
        s = self.sets[kind]
        out = []
        for g in digs:
            lab = s.read(patch(ink, g))
            if lab is None or not lab.isdigit():
                return None
            out.append(lab)
        if len(out) > 1 and out[0] == "0":
            return None
        return int("".join(out))

    def learn_number(self, bgr, value, kind="gold"):
        """Öğretmenin (Tesseract) okuduğu değerle alanın harflerini eşler. Harf sayısı tutmuyorsa öğrenilmez (False)."""
        ink, digs, _sep = self._number(bgr)
        txt = str(int(value))
        if len(digs) != len(txt):
            return False
        s = self.sets[kind]
        for g, ch in zip(digs, txt):
            s.learn(patch(ink, g), ch)
        return True

    # ---------------------------------------------------------------- 'şimdi/en çok' yazısı (kendi can barın; 5.0)
    # Bar üstündeki beyaz yazı ('1770/2067'): rakamlar ve bölü işareti. Girdi, kesitin EN KÜÇÜK kanalıdır (beyaz yazı
    # yüksek, renkli bar düşük; bkz. detectors.SelfBars.number_image). Gerçek karelerde (kayıpsız 8 + ekran görüntüsü 46;
    # arayüz ölçeği 1.0 ve 1.1) yazı her seferinde Tesseract'ın okuduğu harf sayısına bölündü.
    RATIO_RE = re.compile(r"^(0|[1-9][0-9]{0,5})/([1-9][0-9]{0,5})$")

    def read_ratio(self, grey, kind="hp"):
        """Yazı -> (şimdi, en çok) ya da None (bir harften emin değil / yazım 'sayı/sayı' değil / şimdi > en çok)."""
        ink = ink_map(grey)
        gl = glyphs(ink)
        if not 3 <= len(gl) <= 13:
            return None
        s = self.sets[kind]
        out = []
        for g in gl:
            lab = s.read(patch(ink, g))
            if lab is None:
                return None
            out.append(lab)
        m = self.RATIO_RE.match("".join(out))
        if not m:
            return None
        cur, top = int(m.group(1)), int(m.group(2))
        return (cur, top) if cur <= top else None

    def learn_ratio(self, grey, cur, top, kind="hp"):
        """Öğretmenin (Tesseract) okuduğu '<şimdi>/<en çok>' ile yazının harflerini eşler. Harf sayısı tutmuyorsa False."""
        ink = ink_map(grey)
        gl = glyphs(ink)
        txt = "%d/%d" % (int(cur), int(top))
        if len(gl) != len(txt):
            return False
        s = self.sets[kind]
        for g, ch in zip(gl, txt):
            s.learn(patch(ink, g), ch)
        return True

    # ---------------------------------------------------------------- coin satırı (mesaj kutusu)
    @staticmethod
    def _line(bgr, color=None):
        """(mürekkep haritası, kelimeler). color verilirse harita renkten çıkar (ink_color), yoksa parlaklıktan (ink_map)."""
        ink = ink_map(bgr) if color is None else ink_color(bgr, color)
        return ink, words(glyphs(ink))

    @staticmethod
    def _word_patch(ink, w):
        x0, x1 = w[0][0], w[-1][1]
        y0, y1 = min(g[2] for g in w), max(g[3] for g in w)
        return _clean(ink[y0:y1, x0:x1])

    def _read_coin(self, ink, ws):
        s = self.sets["log"]
        if len(ws) != len(COIN_WORDS):
            return False, None
        for w, name in zip(ws, COIN_WORDS):
            if name and s.read(self._word_patch(ink, w), WORD_SAME_T) != "w:" + name:
                return False, None
        out = []
        for g in ws[2]:
            lab = s.read(patch(ink, g))
            if lab is None or not lab.isdigit():
                return True, None
            out.append(lab)
        return True, int("".join(out))

    def read_coin_line(self, bgr, color=None):
        """Satır bir coin satırı mı, tutarı ne? Dönüş: (coin_mi, tutar).
          coin_mi: True / False / None (None = kalıp kelimeler henüz öğrenilmedi, karar verilemez)
          tutar:   int ya da None (coin satırı ama bir rakamdan emin değil)
        color (5.0): satırın yazı rengi (BGR; mesaj kutusu okuyucusu renk kipindeyken verir). Verilirse harita önce
        RENKTEN çıkarılır (ink_color: arkadaki sahne ve kaydırma çubuğu haritaya girmez); o haritayla tutar okunamazsa
        eski harita (parlaklık) da denenir. İki harita da aynı şablonlarla karşılaştırılır: hangisinden gelirse gelsin
        okunan tutar şablona uymuş tutardır. self.last_ink: tutarı veren harita ('renk' | 'parlaklik' | None)."""
        self.last_ink = None
        s = self.sets["log"]
        if not all(s.known("w:" + w) for w in COIN_WORDS if w):
            return None, None
        first = None
        if color is not None:
            first = self._read_coin(*self._line(bgr, color))
            if first[1] is not None:
                self.last_ink = "renk"
                return first
        res = self._read_coin(*self._line(bgr))
        if res[1] is not None:
            self.last_ink = "parlaklik"
            return res
        return bool(res[0] or (first is not None and first[0])), None

    def learn_coin_line(self, bgr, amount, color=None):
        """Tesseract'ın 'Picked up <amount> Coins.' diye okuduğu satırdan rakamları ve kalıp kelimeleri öğrenir.
        color verilmişse şekiller renk haritasından alınır (saydam kutuda zeminden etkilenmez); o harita satırı dört
        kelimeye bölemiyorsa eskisi gibi parlaklık haritasından."""
        txt = str(int(amount))
        ink, ws = self._line(bgr, color)
        if color is not None and (len(ws) != len(COIN_WORDS) or len(ws[2]) != len(txt)):
            ink, ws = self._line(bgr)
        if len(ws) != len(COIN_WORDS) or len(ws[2]) != len(txt):
            return False
        s = self.sets["log"]
        for g, ch in zip(ws[2], txt):
            s.learn(patch(ink, g), ch)
        for w, name in zip(ws, COIN_WORDS):
            if name:
                s.learn(self._word_patch(ink, w), "w:" + name, WORD_NEW_T)
        return True

    # ---------------------------------------------------------------- hazır şekiller (5.0)
    def seed(self, kind, shapes, count=TRUST_N - 1):
        """Hazır şekilleri (bkz. hazir_rakam) kümeye ekler; yalnızca o etiketin HİÇ şekli yoksa. Dönüş: eklenen etiket sayısı.
        count < TRUST_N: hazır şekil körü körüne kullanılmaz; bu bilgisayarda öğretmenin (Tesseract) aynı rakamı bir
        kez doğrulamasıyla 'biliniyor' olur (GlyphSet.learn o biçimin sayacını artırır). Yazı tipi farklıysa doğrulama
        hiç gelmez: hazır şekil kullanılmadan kalır, okuyucu kendi şekillerini eskisi gibi öğrenir.
        shapes: {etiket: ((yükseklik, genişlik), base64(float32 yama))}"""
        st = self.sets[kind]
        n = 0
        for lab, (shape, raw) in (shapes or {}).items():
            if st.cls.get(lab):
                continue
            try:
                img = np.frombuffer(base64.b64decode(raw), np.float32).reshape(tuple(shape)).copy()
            except Exception:
                continue
            st.cls[str(lab)] = [[img, int(count)]]
            n += 1
        return n

    # ---------------------------------------------------------------- saklama
    def dump(self):
        return {"v": 1, "sets": {k: s.dump() for k, s in self.sets.items()}}

    def load(self, d):
        if isinstance(d, dict) and d.get("v") == 1:
            for k in self.sets:
                self.sets[k] = GlyphSet.load((d.get("sets") or {}).get(k) or {})
        return self

    def ready(self, kind):
        """O alanda 0-9 rakamlarının kaçı biliniyor."""
        return sum(1 for ch in "0123456789" if self.sets[kind].known(ch))


class _Plain(pickle.Unpickler):
    """Yalnızca yalın veri (sözlük, liste, bayt, sayı) okur: dosya değiştirilmiş olsa bile kod çalıştırılamaz."""

    def find_class(self, module, name):
        raise pickle.UnpicklingError("beklenmeyen tür: %s.%s" % (module, name))


def save(reader, path, profile):
    """Öğrenilen şekilleri dosyaya yazar. profile: şekillerin geçerli olduğu görüntü düzeni (ör. '1920x1080@1.10')."""
    try:
        d = dict(reader.dump(), profile=str(profile), saved=time.time())
        safeio.write(path, pickle.dumps(d, protocol=4))      # diske zorlanır (elektrik kesintisinde yarım kalmasın)
        return True
    except Exception:
        return False


def load(path, profile):
    """Dosyadaki şekiller; düzen (çözünürlük / arayüz ölçeği) değişmişse ya da dosya okunamıyorsa boş okuyucu."""
    r = DigitReader()
    try:
        with open(path, "rb") as f:
            d = _Plain(f).load()
        if isinstance(d, dict) and d.get("profile") == str(profile):
            r.load(d)
    except Exception:
        pass
    return r


class Shadow(object):
    """Rakam okuyucunun çalışma zamanı: Tesseract'tan ÖĞRENİR, onunla KARŞILAŞTIRILIR ve (4.20, primary=True) hazır
    olduğunda ASIL okuyucu olur.

    4.19 (gölge kip): okuyucu yalnızca Tesseract'ın yanında çalışıp uyumu kaydediyordu; sayım Tesseract'ındı.
    4.20 (asıl kip): altın ve coin tutarı ÖNCE şablonlardan okunur (read_gold / coin_text); okuyucu emin değilse (şekil
    henüz öğrenilmedi, alan örtülü) eskisi gibi Tesseract okur ve okuyucu ondan öğrenmeye devam eder. Gerekçe (gerçek
    oturumlar, 01.12.2026): arayüz ölçeği 1.0'da Tesseract altını 14 dakikada 129 okumanın 12'sinde yanlış okudu
    ('860,788' -> 60788; baştaki 8'ler düşüyor), 3'ü 2 okudu; şablon okuyucu hepsinde doğruydu ve bir gecede 2.830
    altın + 2.733 coin okumasında Tesseract'la hiç çelişmedi. Her VERIFY_EVERY okumada bir Tesseract da çalıştırılır:
    uyum izlenir, yeni şekiller öğrenilir (çelişen etiket reddedilir: bkz. GlyphSet.learn).
    Sayaçlar (alan başına):
      tpl     şablonla okundu (asıl kip)
      ocr     Tesseract'la okundu (okuyucu emin değildi / hazır değildi; asıl kip)
      verify  şablonla okunan değer ayrıca Tesseract'la denetlendi (asıl kip)
      same    ikisi aynı değeri okudu
      diff    farklı okudular (örnek görüntü saklanır: hangisinin haklı olduğuna sonradan bakılır)
      unsure  okuyucu emin değildi (bilinmeyen / az görülmüş şekil)
      learn   bu okumadan şekil öğrenildi
      skip    harf sayısı tutmadığı için öğrenilemedi
    Coin satırı tanıma (kalıp kelimelerle): hit = coin satırını tanıdı, miss = tanıyamadı, false = coin olmayan satırı
    coin sandı, ok = coin olmayan satıra coin demedi.

    Okuma iş parçacığı (line / gold) ile arayüz (summary) aynı anda çalışabilir: sayaçlar kilit altındadır.
    Raporlar/rakam_golge altına yazılanlar: ozet.json (bu çalışmanın ve BÜTÜN çalışmaların toplam sayaçları),
    farklar.jsonl + PNG'ler (farklı okunan / tanınamayan / emin olunamayan alanların kayıpsız görüntüleri; en çok KEEP)."""
    KEEP = 300                       # klasörde tutulan örnek görüntü (en çok; dolunca en eskiler silinir: bkz. _sample)
    KEEP_RUN = 40                    # bir çalışmada aynı türden en çok bu kadar örnek saklanır
    KEEP_UNSURE = 60                 # ... bunların en çok kaçı 'emin değil' örneği olabilir (bir çalışmada)
    SAVE_EVERY = 120.0
    VERIFY_EVERY = 25                # asıl kipte kaç okumada bir Tesseract'la denetlenir
    VERIFY_HP = 150                  # can yazısı (5.0): kaç şablon okumasında bir denetlenir (gösterim değeri; ~5 dakikada bir)
    FIELDS = ("gold", "coin", "line", "hp")

    def __init__(self, path=None, profile="", out_dir=None, primary=False):
        self.path, self.profile, self.out_dir = path, str(profile), out_dir
        self.primary = bool(primary)
        self._vg = self._vc = self._vh = 0   # denetim sayaçları (altın / coin satırı / can yazısı)
        self.reader = load(path, profile) if path else DigitReader()
        self.seeded = self._seed()       # hazır şekiller (5.0): eklenen rakam sayısı
        self.st = {k: collections.Counter() for k in self.FIELDS}
        self.base = {k: collections.Counter() for k in self.FIELDS}       # önceki çalışmaların toplamı (aynı düzen)
        self._lock = threading.Lock()
        self._saved = time.time()
        self._dirty = False
        self._n_samples = 0
        self._n_unsure = 0
        self._files = []                 # klasördeki örnek görüntüler, eskiden yeniye (adları zaman damgasıyla başlar)
        self._run = collections.Counter()   # bu çalışmada tür başına saklanan örnek sayısı
        self._seq = 0
        if out_dir:
            try:
                self._files = sorted((f for f in os.listdir(out_dir) if f.endswith(".png")), key=self._order)
                self._n_samples = len(self._files)
                self._seq = max([self._order(f)[1] for f in self._files] or [0])       # sıra numarası çalışmalar boyunca sürer
            except OSError:
                pass
            try:
                with open(os.path.join(out_dir, "ozet.json"), encoding="utf-8") as f:
                    old = json.load(f)
                if isinstance(old, dict) and old.get("profile") == self.profile:
                    for k in self.FIELDS:
                        self.base[k].update({a: int(b) for a, b in ((old.get("toplam") or {}).get(k) or {}).items()})
            except (OSError, ValueError, TypeError):
                pass

    def _seed(self):
        """Altın alanının hazır rakam şekillerini ekler (bkz. hazir_rakam, DigitReader.seed). Şekiller yalnızca arayüz
        ölçeğine bağlıdır (çözünürlüğe değil): düzen 'GxY@ölçek' biçimindeyse ve o ölçeğin hazır şekilleri varsa."""
        try:
            import hazir_rakam
            if "@" not in self.profile:
                return 0
            return self.reader.seed("gold", hazir_rakam.GOLD.get(self.profile.rsplit("@", 1)[-1]))
        except Exception:
            return 0

    def _sample(self, kind, bgr, teacher, mine):
        """Alanın kayıpsız görüntüsünü ve iki okumayı saklar (sonradan bakmak için).
        5.0: kayıt DÖNERLİDİR. Klasörde en çok KEEP görüntü tutulur; dolunca en eskiler (farklar.jsonl'deki satırlarıyla
        birlikte) silinir. Bir çalışmada aynı türden en çok KEEP_RUN örnek saklanır (tek bir sorun bütün klasörü
        doldurup öbür türlerin örneklerini silmesin). 4.22'ye kadar sınır bütün çalışmaların toplamıydı: klasör bir kez
        dolunca (gerçek kullanım: 02.12.2026, 38 dakikada 277 'satir_tanimadi') sonraki hiçbir sorunun görüntüsü
        saklanmıyordu."""
        if not self.out_dir or bgr is None or self._run[kind] >= self.KEEP_RUN:
            return
        try:
            os.makedirs(self.out_dir, exist_ok=True)
            self._run[kind] += 1
            self._seq += 1
            name = "%s_%s_%03d" % (time.strftime("%Y%m%d_%H%M%S"), kind, self._seq)
            cv2.imwrite(os.path.join(self.out_dir, name + ".png"), bgr)
            with open(os.path.join(self.out_dir, "farklar.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": round(time.time(), 2), "alan": kind, "tesseract": teacher, "sablon": mine,
                                    "dosya": name + ".png"}, ensure_ascii=False) + "\n")
            self._files.append(name + ".png")
            self._trim()
            self._n_samples = len(self._files)
        except Exception:
            pass

    @staticmethod
    def _order(name):
        """Örnek dosyasının sırası: (zaman damgası, sıra numarası). Ad: '<YYYYAAGG_SSDDSS>_<tür>_<sıra>.png'."""
        try:
            return name[:15], int(name[:-4].rsplit("_", 1)[-1])
        except ValueError:
            return name[:15], 0

    def _trim(self):
        """Klasörde KEEP'ten fazla örnek varsa en eskileri ve farklar.jsonl'deki satırlarını siler."""
        old = self._files[:max(0, len(self._files) - self.KEEP)]
        if not old:
            return
        self._files = self._files[len(old):]
        gone = set(old)
        for f in old:
            try:
                os.remove(os.path.join(self.out_dir, f))
            except OSError:
                pass
        p = os.path.join(self.out_dir, "farklar.jsonl")
        try:
            with open(p, encoding="utf-8") as f:
                lines = f.readlines()
            keep = []
            for l in lines:
                try:
                    if json.loads(l).get("dosya") not in gone:
                        keep.append(l)
                except (ValueError, AttributeError):
                    continue
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                f.writelines(keep)
            os.replace(p + ".tmp", p)
        except OSError:
            pass

    def _unsure(self, kind, field, bgr, teacher):
        """Okuyucu on rakamı da bildiği hâlde emin olamadı: neden olduğuna bakmak için birkaç örnek saklanır."""
        if self.reader.ready(field) == 10 and self._n_unsure < self.KEEP_UNSURE:
            self._n_unsure += 1
            self._sample(kind, bgr, teacher, None)

    def trusted(self, kind):
        """Okuyucu bu alanı okumaya HAZIR mı: on rakamın onu da öğrenilmiş (kind: 'gold' | 'log')."""
        return self.reader.ready(kind) == 10

    def read_gold(self, bgr, teacher=None):
        """ASIL okuma (4.20): altın alanındaki sayı, şablonlardan. Okuyucu hazır değilse ya da bu görüntüden emin
        değilse None (çağıran Tesseract'la okur ve gold() ile öğretir).
        teacher: fn(bgr) -> değer | None (Tesseract). Her VERIFY_EVERY okumada bir çağrılır ve sonucu karşılaştırılır;
        dönen değer YİNE şablonun okuduğudur (denetim okuması sayımı değiştirmez)."""
        if not self.primary or not self.trusted("gold"):
            return None
        try:
            v = self.reader.read_number(bgr, "gold")
        except Exception:
            v = None
        if v is None:
            return None
        with self._lock:
            self._vg += 1
            due = teacher is not None and self._vg % self.VERIFY_EVERY == 0
            self.st["gold"]["tpl"] += 1
            self._dirty = True
        if due:
            try:
                t = teacher(bgr)
            except Exception:
                t = None
            if t is not None:
                self.gold(bgr, t, verify=True)
        return v

    def coin_text(self, bgr, teacher=None, color=None):
        """ASIL okuma (4.20): satır bir coin satırıysa ve tutarı şablonlardan kesin okunuyorsa oyunun yazdığı biçimde
        metni ('Picked up 742 Coins.'); değilse None (satır Tesseract'la okunur ve line() ile öğretilir).
        teacher: fn(bgr) -> core.parse_line sonucu (Tesseract). Her VERIFY_EVERY coin satırında bir çağrılır ve sonucu
        karşılaştırılır; dönen metin YİNE şablonun okuduğudur (denetim okuması sayımı değiştirmez).
        color (5.0): satırın yazı rengi; verilirse rakamlar renkten ayrılır (bkz. DigitReader.read_coin_line). 'renk'
        sayacı: tutarı renk haritasının verdiği okumalar."""
        if not self.primary or not self.trusted("log"):
            return None
        try:
            is_coin, amount = self.reader.read_coin_line(bgr, color)
            by_color = self.reader.last_ink == "renk"
        except Exception:
            return None
        if not is_coin or not amount or amount <= 0:
            return None
        with self._lock:
            self._vc += 1
            due = teacher is not None and self._vc % self.VERIFY_EVERY == 0
            self.st["coin"]["tpl"] += 1
            if by_color:
                self.st["coin"]["renk"] += 1
            self._dirty = True
        if due:
            try:
                self.line(bgr, teacher(bgr), verify=True, color=color)
            except Exception:
                pass                                         # (öğretmen çalışmadı: denetim atlanır, okuma geçerlidir)
        return "Picked up %d Coins." % amount

    # ---------------------------------------------------------------- kendi can barının yazısı (5.0)
    def hp_ready(self):
        """Can yazısını okumaya hazır mı: on rakam ve bölü işareti öğrenilmiş."""
        return self.reader.ready("hp") == 10 and self.reader.sets["hp"].known("/")

    def read_hp(self, grey, teacher=None):
        """ASIL okuma: can barının üstündeki 'şimdi/en çok' yazısı, şablonlardan: (şimdi, en çok). Okuyucu hazır değilse
        ya da bu görüntüden emin değilse None (çağıran Tesseract'la okur ve hp() ile öğretir).
        teacher: fn(grey) -> (şimdi, en çok) | None (Tesseract). Her VERIFY_HP okumada bir çağrılır ve karşılaştırılır;
        dönen değer YİNE şablonun okuduğudur."""
        if not self.primary or not self.hp_ready():
            return None
        try:
            v = self.reader.read_ratio(grey, "hp")
        except Exception:
            v = None
        if v is None:
            return None
        with self._lock:
            self._vh += 1
            due = teacher is not None and self._vh % self.VERIFY_HP == 0
            self.st["hp"]["tpl"] += 1
            self._dirty = True
        if due:
            try:
                t = teacher(grey)
            except Exception:
                t = None
            if t is not None:
                self.hp(grey, t, verify=True)
        return v

    def hp(self, grey, value, verify=False):
        """Tesseract'ın okuduğu (şimdi, en çok) ile karşılaştır, sonra bu okumadan öğren (bkz. gold)."""
        try:
            value = (int(value[0]), int(value[1]))
            mine = self.reader.read_ratio(grey, "hp")
            key = "unsure" if mine is None else "same" if mine == value else "diff"
            if key == "diff":
                self._sample("can", grey, "%d/%d" % value, "%d/%d" % mine)
            learned = False if (verify and key == "diff") else self.reader.learn_ratio(grey, value[0], value[1], "hp")
            with self._lock:
                self.st["hp"][key] += 1
                self.st["hp"]["learn" if learned else "skip"] += 1
                if self.primary:
                    self.st["hp"]["verify" if verify else "ocr"] += 1
                self._dirty = True
        except Exception:
            with self._lock:
                self.st["hp"]["error"] += 1

    def gold(self, bgr, value, verify=False):
        """Tesseract'ın (oylamayla) okuduğu altın değeri ile karşılaştır, sonra bu okumadan öğren.
        verify: bu, şablonla okunmuş bir değerin denetimidir (asıl kip); değilse Tesseract asıl okumayı yapmıştır."""
        try:
            mine = self.reader.read_number(bgr, "gold")
            key = "unsure" if mine is None else "same" if mine == int(value) else "diff"
            if key == "diff":
                self._sample("altin", bgr, int(value), mine)
            elif key == "unsure":
                self._unsure("altin_emin_degil", "gold", bgr, int(value))
            # Denetimde okuyucu KENDİNDEN EMİN okumuştu; Tesseract başka okuduysa o etiket öğretilmez (ölçek 1.0'da
            # yanılan hep Tesseract'tı). Asıl okumayı Tesseract yaptıysa (okuyucu emin değildi) eskisi gibi öğrenilir.
            learned = False if (verify and key == "diff") else self.reader.learn_number(bgr, value, "gold")
            with self._lock:
                self.st["gold"][key] += 1
                self.st["gold"]["learn" if learned else "skip"] += 1
                if self.primary:
                    self.st["gold"]["verify" if verify else "ocr"] += 1
                self._dirty = True
        except Exception:
            with self._lock:
                self.st["gold"]["error"] += 1

    def line(self, bgr, parsed, verify=False, color=None):
        """Mesaj kutusundan Tesseract'la okunan bir satır. parsed: core.parse_line sonucu (ya da None).
        verify: bu, şablonla okunmuş bir coin satırının denetimidir (asıl kip); değilse satırı Tesseract okumuştur.
        color (5.0): satırın yazı rengi (okuma ve öğrenme renk haritasından; bkz. DigitReader.read_coin_line)."""
        try:
            is_coin = bool(parsed) and parsed[0] == "coin"
            guess, mine = self.reader.read_coin_line(bgr, color)
            lk = None
            if guess is not None:
                lk = ("hit" if guess else "miss") if is_coin else ("false" if guess else "ok")
                if lk == "false":
                    self._sample("satir_yanlis", bgr, None, mine)
                elif lk == "miss":
                    self._sample("satir_tanimadi", bgr, int(parsed[1]), None)
            ck = learned = None
            if is_coin:
                if guess and mine is not None:
                    ck = "same" if mine == int(parsed[1]) else "diff"
                    if ck == "diff":
                        self._sample("coin", bgr, int(parsed[1]), mine)
                else:
                    ck = "unsure"
                    if guess:
                        self._unsure("coin_emin_degil", "log", bgr, int(parsed[1]))
                learned = False if (verify and ck == "diff") else self.reader.learn_coin_line(bgr, parsed[1], color)
            with self._lock:
                if lk:
                    self.st["line"][lk] += 1
                if ck:
                    self.st["coin"][ck] += 1
                    self.st["coin"]["learn" if learned else "skip"] += 1
                    self._dirty = True
                if self.primary and (verify or is_coin):
                    self.st["coin"]["verify" if verify else "ocr"] += 1
                    self._dirty = True
        except Exception:
            with self._lock:
                self.st["coin"]["error"] += 1

    def summary(self):
        """Bu çalışmanın sayaçları + ("total") önceki çalışmalarla birlikte toplam."""
        r = self.reader
        with self._lock:
            cur = {k: dict(self.st[k]) for k in self.FIELDS}
            tot = {k: dict(self.base[k] + self.st[k]) for k in self.FIELDS}
        return {"gold": cur["gold"], "coin": cur["coin"], "line": cur["line"], "hp": cur["hp"], "total": tot,
                "primary": self.primary,
                # (hp: on rakam + bölü işareti = 11)
                "ready": {"gold": r.ready("gold"), "log": r.ready("log"), "hp": r.ready("hp") + int(r.sets["hp"].known("/"))},
                "shapes": {"gold": r.sets["gold"].count(), "log": r.sets["log"].count(), "hp": r.sets["hp"].count()},
                "conflicts": {"gold": r.sets["gold"].conflicts, "log": r.sets["log"].conflicts, "hp": r.sets["hp"].conflicts},
                "profile": self.profile, "seeded": self.seeded}

    def flush(self, force=False):
        """Öğrenilenleri ve özet sayaçları ara ara diske yazar."""
        if not self._dirty or (not force and time.time() - self._saved < self.SAVE_EVERY):
            return
        self._saved, self._dirty = time.time(), False
        if self.path:
            save(self.reader, self.path, self.profile)
        if self.out_dir:
            try:
                os.makedirs(self.out_dir, exist_ok=True)
                sm = self.summary()
                out = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "profile": self.profile, "toplam": sm["total"],
                       "bu_calisma": {k: sm[k] for k in self.FIELDS}, "bilinen_rakam": sm["ready"], "sekil": sm["shapes"],
                       "celiski": sm["conflicts"], "saklanan_ornek": self._n_samples}
                safeio.write(os.path.join(self.out_dir, "ozet.json"), json.dumps(out, ensure_ascii=False, indent=1))
            except Exception:
                pass
