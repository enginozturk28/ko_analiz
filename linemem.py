# -*- coding: utf-8 -*-
"""KO Takip — satır belleği (5.0): mesaj kutusunda DAHA ÖNCE GÖRÜLMÜŞ satırı Tesseract'a sormadan tanır.

Oyun aynı yazıyı her seferinde birebir aynı piksellerle çizer. Renk kipinde (detectors.LineReader) bir satırın kendi
rengindeki ÇEKİRDEK pikselleri (tam palet rengi) arkadaki sahneden bağımsızdır; bunlardan çıkan anahtar ile satırın metni
bire bir eşleşir (ölçüm, iki bilgisayar: 6.912 satır görüntüsü = 85 anahtar = 85 metin; saydam zeminli kutuda 2.304 = 291
= 291). Bu yüzden harf harf okumaya gerek yoktur:

  * TAM SATIR: anahtar -> metin. '<ad> got <eşya>', 'Picked up <eşya>', 'Using <beceri / iksir>' gibi satırlar bir
    oturumda birkaç farklı yazıdan ibarettir; ilk görüldüğünde Tesseract okur, sonra bellekten gelir.
  * YOK SAYILAN KALIP: içindeki sayı her seferinde değişen ve hiçbir işe yaramayan satırlar ('1727 damage', '100 SP Used',
    '60 HP Recovered', 'Earned 6022 Experience Points') tam satır olarak ezberlenemez; bunların DEĞİŞMEYEN ucu
    (satırın sonu; sarı satırlarda başı) öğrenilir ve o uçla biten / başlayan satır okunmadan geçilir.
    Kalıp yalnızca Tesseract'ın okuduğu ve takipçinin 'işe yaramaz' dediği satırlardan, en az iki kez görülünce öğrenilir;
    aynı uçla işe yarar bir satır görülürse kalıp silinir ve bir daha öğrenilmez. Coin / drop rengindeki (mor) satırlar
    hiçbir zaman yok sayılmaz; 'Using' ile başlayan satırların sonundan kalıp çıkarılmaz (bir beceriyle bir iksirin adı
    aynı kelimeyle bitebilir).
  * Coin satırları burada tutulmaz: tutarı rakam okuyucu (digits.py) okur.

Bellek bilgisayara özgüdür (yazı tipi bilgisayardan bilgisayara değişebiliyor: satır aralığı birinde 16, öbüründe 15
piksel) ve dosyada saklanır (satir_bellek.dat: yalın veri). Görüntü düzeni (boyut, arayüz ölçeği, satır aralığı)
değişirse eski bellek kullanılmaz.

GÖLGE kip (shadow=True): bellek yalnızca DENETLENİR. Her satır eskisi gibi Tesseract'la okunur; belleğin vereceği yanıt
onunla karşılaştırılır ve sayılır (aynı / farklı / yok sayılacaktı ama işe yarardı). Sayım değişmez."""
import os, time, pickle, difflib, threading, collections

import numpy as np

import safeio

VERSION = 1
MAX_LINES = 4000                 # bellekteki tam satır sayısı (en eski kullanılan atılır)
MAX_PATTERNS = 400
TAIL = 2.6                       # uç kalıbının genişliği: satır aralığının bu katı (16 piksel aralıkta 42 piksel)
CONFIRM = 2                      # bir uç kaç kez 'işe yaramaz' görülünce yok sayılan kalıp olur
VIOLET, YELLOW = 2, 0            # core.PAL_VIOLET, core.PAL_YELLOW (döngüsel içe aktarma olmasın diye burada)


def row_key(layer, top, pitch):
    """Bir satırın anahtarı: (genişlik, bitler) ve sol kenarı — satırın ızgara bandındaki ÇEKİRDEK piksellerinden.
    layer: satırın kendi renginin katmanı (bool, kare boyutunda) · top: ızgaradaki satır başı. Satır karenin içinde tam
    görünmüyorsa (üstte / altta kesik) None: yarım satırın anahtarı tam satırınkiyle tutmaz."""
    P = int(round(pitch))
    a, b = int(top) - 1, int(top) - 1 + P
    if a < 0 or b > layer.shape[0]:
        return None
    m = layer[a:b]
    cols = np.flatnonzero(m.any(axis=0))
    if len(cols) < 3:
        return None
    m = m[:, cols[0]:cols[-1] + 1]
    return (int(m.shape[1]), np.packbits(m).tobytes()), m, int(cols[0])


def end_key(m, pitch, tail=True):
    """Satır maskesinin (row_key'in kırpılmış maskesi) uç kalıbı: son (tail) ya da ilk TAIL x aralık sütunu."""
    w = min(m.shape[1], max(8, int(round(TAIL * pitch))))
    part = m[:, -w:] if tail else m[:, :w]
    return (int(w), np.packbits(part).tobytes())


class LineMemory(object):
    """Bkz. modül açıklaması. İş parçacığı güvenlidir (okuyan döngü yazar, arayüz özet ister)."""

    def __init__(self, path=None, profile="", shadow=True):
        self.path, self.profile, self.shadow = path, str(profile), bool(shadow)
        self.lines = collections.OrderedDict()               # (renk, genişlik, bitler) -> [metin, kaç kez]
        self.patterns = {}                                   # (renk, 'tail' | 'head', genişlik, bitler) -> kaç kez
        self.banned = set()                                  # işe yarar bir satırda görülmüş uçlar: bir daha kalıp olmaz
        self._lock = threading.Lock()
        self._dirty = False
        self._saved = time.time()
        # hit: bellekten tanındı · miss: bellekte yok (Tesseract okudu) · skip: yok sayılan kalıba uydu
        # same / diff: (gölge) belleğin metni Tesseract'ınkiyle aynı / farklı · skip_bad: (gölge) yok sayılacaktı ama
        # işe yarar bir satırdı · learn: belleğe yazılan satır · pattern: öğrenilen kalıp
        self.st = collections.Counter()
        self.diffs = collections.deque(maxlen=20)             # (bellek metni, Tesseract metni): son farklar
        if path:
            self._load()

    # ------------------------------------------------------------------ soru
    def lookup(self, cls, key):
        """Tam satır: metni ya da None."""
        with self._lock:
            e = self.lines.get((cls,) + key)
            if e is None:
                return None
            self.lines.move_to_end((cls,) + key)
            return e[0]

    def ignorable(self, cls, m, pitch):
        """Satır, yok sayılan bir kalıba uyuyor mu (mor satır hiçbir zaman)."""
        if cls == VIOLET:
            return False
        k = (cls, "head" if cls == YELLOW else "tail") + end_key(m, pitch, tail=cls != YELLOW)
        with self._lock:
            return self.patterns.get(k, 0) >= CONFIRM

    # ------------------------------------------------------------------ öğrenme
    def learn(self, cls, key, m, pitch, text, useful, store):
        """Tesseract bir satırı okudu. useful: takipçi bu satırı kullanıyor (coin, drop, 'Using', Genie, envanter).
        store: tam satır olarak ezberlensin (coin satırı ezberlenmez: tutarı her seferinde başkadır)."""
        text = (text or "").strip()
        if not text:
            return
        with self._lock:
            if store:
                k = (cls,) + key
                e = self.lines.get(k)
                if e is None:
                    self.lines[k] = [text, 1]
                    self.st["learn"] += 1
                    while len(self.lines) > MAX_LINES:
                        self.lines.popitem(last=False)
                else:
                    e[1] += 1
                self._dirty = True
            if cls == VIOLET:
                return
            first = (text.lower().split() or [""])[0]
            # 'Using' ile başlayan (ya da Tesseract'ın öyle bir kelimeyi bozuk okuduğu: 'Usinq', 'Uslng') sarı satırdan kalıp
            # çıkarılmaz: bir beceri satırının başı, sayılması gereken bir iksir satırının başıyla aynıdır.
            usinglike = difflib.SequenceMatcher(None, first, "using").ratio() >= 0.5
            for side in ("tail", "head"):
                pk = (cls, side) + end_key(m, pitch, tail=side == "tail")
                if useful:
                    if pk in self.patterns:
                        del self.patterns[pk]
                    self.banned.add(pk)
                    self._dirty = True
                    continue
                # yok sayılan kalıp yalnızca: sarı satırda BAŞTAN ('Using' ile başlamıyorsa), öbür renklerde SONDAN
                if side != ("head" if cls == YELLOW else "tail") or (cls == YELLOW and usinglike):
                    continue
                if pk in self.banned or len(self.patterns) >= MAX_PATTERNS:
                    continue
                self.patterns[pk] = self.patterns.get(pk, 0) + 1
                if self.patterns[pk] == CONFIRM:
                    self.st["pattern"] += 1
                self._dirty = True

    def compare(self, mine, teacher):
        """Gölge: belleğin metni ile Tesseract'ın aynı satır için okuduğu."""
        same = (mine or "").strip() == (teacher or "").strip()
        with self._lock:
            self.st["same" if same else "diff"] += 1
            if not same:
                self.diffs.append((mine, teacher))

    def count(self, what, n=1):
        with self._lock:
            self.st[what] += n

    # ------------------------------------------------------------------ özet / saklama
    def summary(self):
        with self._lock:
            d = dict(self.st)
            d.update(satir=len(self.lines), kalip=sum(1 for v in self.patterns.values() if v >= CONFIRM), golge=self.shadow,
                     farklar=[list(x) for x in self.diffs][-5:])
            return d

    def flush(self, force=False):
        if not self.path or not self._dirty or (not force and time.time() - self._saved < 60.0):
            return
        with self._lock:
            d = {"v": VERSION, "profile": self.profile,
                 "lines": [(k[0], k[1], k[2], v[0], int(v[1])) for k, v in self.lines.items()],
                 "patterns": [(k[0], k[1], k[2], k[3], int(v)) for k, v in self.patterns.items()],
                 "banned": [tuple(k) for k in self.banned]}
            self._dirty = False
            self._saved = time.time()
        try:
            safeio.write(self.path, pickle.dumps(d, protocol=4))
        except Exception:
            pass

    def _load(self):
        try:
            with open(self.path, "rb") as f:
                d = _Plain(f).load()
            if not isinstance(d, dict) or d.get("v") != VERSION or d.get("profile") != self.profile:
                return
            for cls, w, bits, text, n in d.get("lines") or []:
                self.lines[(int(cls), int(w), bytes(bits))] = [str(text), int(n)]
            for cls, side, w, bits, n in d.get("patterns") or []:
                self.patterns[(int(cls), str(side), int(w), bytes(bits))] = int(n)
            for cls, side, w, bits in d.get("banned") or []:
                self.banned.add((int(cls), str(side), int(w), bytes(bits)))
        except Exception:
            self.lines.clear()
            self.patterns.clear()
            self.banned.clear()


class _Plain(pickle.Unpickler):
    """Yalnızca yalın veri okur: dosya değiştirilmiş olsa bile kod çalıştırılamaz."""

    def find_class(self, module, name):
        raise pickle.UnpicklingError("beklenmeyen tür: %s.%s" % (module, name))
