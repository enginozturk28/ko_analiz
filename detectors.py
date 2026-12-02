# -*- coding: utf-8 -*-
"""Ek algılayıcılar: kayan yazı kutusu okuyucu (log/sohbet), parti can barları, Genie mesajları."""
import re, time, collections

import numpy as np
import cv2

import core


def _strict(a, b):
    """Piksel olarak aynı satır mı? (her 8 piksellik blok yakın olmalı: tek rakam farkı bile ayırır)"""
    return float(np.abs(a - b).reshape(12, 16, 8).mean(axis=(0, 2)).max())


def _loose(a, b):
    """Gevşek karşılaştırma (arkadan geçen parlaklık, kaydırma çubuğu gibi lekelere dayanıklı): yazı bulunan blokların
    en iyi dörtte üçünün ortalama farkı. Boş bloklar sayılmaz: core.sig_dist bütün 16 bloğun en iyi 12'sine bakar ve
    kısa satırlarda (16 bloğun 4'ü yazı) birbirinden farklı iki satırı 'aynı' sayar; bu yüzden yanlış kaymalar
    seçilebiliyordu."""
    d = np.abs(a - b).reshape(12, 16, 8).mean(axis=(0, 2))
    ink = np.maximum(a, b).reshape(12, 16, 8).mean(axis=(0, 2)) >= 6.0
    d = np.sort(d[ink])
    if len(d) == 0:
        return 0.0
    return float(d[:max(1, int(np.ceil(len(d) * 0.75)))].mean())


class LineReader(object):
    """Kayan bir yazı kutusundan (mesaj kutusu, sohbet) yalnızca YENİ satırları okur.

    KO'da satırlar sabit aralıklıdır (1080p'de 15 px). Satırlar bu ızgaraya oturtulur; böylece bir satır
    bir karede soluk kalıp görünmese bile satır sırası kaymaz. Her ızgara satırı için 'okundu' işareti
    tutulur ve kutu kaydıkça satırla birlikte taşınır: mavi (coin/drop) bir satır yalnızca bir kez sayılır,
    ilk karede gözden kaçmışsa bir sonraki karede yine (tek kez) sayılır.
    Hizalama bulunamazsa birkaç kare beklenir; yine olmazsa görünen satırlar 'okundu' sayılıp devam edilir
    (çift saymaktansa nadiren bir satır kaçırmak)."""
    MAX_WAIT = 3
    HIST = 4                        # önceki kaç karenin satırlarıyla karşılaştırılır
    RUN_MIN = 4                     # kısmi hizalama: kutunun dibinden yukarı art arda en az bu kadar satır birebir eşleşmeli
    HOLD_MAX = 8                    # altta yarım görünen satır en çok bu kadar kare bekletilir (sonra olduğu gibi okunur)
    # Bir satırın yazı yüksekliğinin (alt uzantılarıyla: g, p, y) satır aralığına oranı: 16 px aralıkta 13 px, 18 px'te
    # 14 px. En alttaki satırın görünen kısmı bundan kısaysa yazısı KESİKTİR ('Picked up' -> 'Picked un', 'got' -> 'aot'
    # ya da daha kötüsü): olduğu gibi okunmaz, yukarı kayana kadar bekletilir (bkz. _held).
    FULL = 0.8
    TRACE_N = 8                     # teşhis: son kaç okumanın karesi ve kararı saklanır (bkz. trace)

    def __init__(self, crop_right=38):
        self.crop_right = crop_right
        self.prev = None                # (imzalar, mavi, okundu, satır_var)
        self.blue_hist = collections.deque(maxlen=self.HIST)   # son karelerin satırları [(satır_no, imza)]
        self.recorder = None            # teşhis: fn(kare, karar_sözlüğü)
        self.pitches = collections.deque(maxlen=60)
        self._ph = None                 # [sin, cos] toplamı (faz için)
        self._phase = None              # ızgaranın sabitlenmiş konumu (bkz. _grid)
        self._p = None                  # sabitlenmiş satır aralığı (bkz. _pitch)
        self.rows_avg = None
        self._skip_run = 0              # art arda atlanan kare sayısı
        self.fails = 0
        self.gaps = 0
        self.cache = collections.deque(maxlen=300)        # (imza, metin)
        self.stats = {"rows": 0, "blue": 0, "ocr": 0, "align_fail": 0, "last": "", "cached": 0,
                      "skipped": 0, "late": 0, "pitch": 0.0, "veto": 0, "giveup": 0, "partial": 0, "held": 0,
                      "cut": 0,                # cut: en alttaki satırın yazısının kesik göründüğü kare sayısı
                      "tpl": 0,                # tpl: Tesseract'a gitmeden şablonlardan okunan satır (bkz. pre_text)
                      "scroll": 0}             # scroll: kutunun kaydığı ve hizalamanın bulunduğu kare sayısı (4.22)
        # Teşhis (4.22): son TRACE_N okumanın (an, kare, durum, kayma, satır sayısı, okunan yeni satır) kaydı. Hizalamadan
        # vazgeçildiğinde çağıran bunu diske yazar (Tracker._save_giveup): vazgeçmeden ÖNCEKİ kareler ve aralarındaki
        # süre görülür. 4.21'e kadar yalnızca son hizalanan kare ile vazgeçilen kare saklanıyordu; aradaki karelerde ne
        # olduğu (kutu kaç satır kaydı, okuma ne kadar gecikti) bilinemiyordu. durum: "ok" | "ilk" | "atla" | "hizasiz" |
        # "vazgec". Kareler her turda yeniden kesildiği için burada tutulan yalnızca başvurudur (kopya değil).
        self.trace = collections.deque(maxlen=self.TRACE_N)
        self._hold = None               # altta yarım görünen, bekletilen satır: [imza, kaç karedir]
        self._ok_frame = None           # son hizalanan kare (teşhis için)
        self.on_giveup = None           # teşhis: fn(son_hizalanan_kare, şimdiki_kare) — hizalamadan vazgeçildiğinde
        self.on_text = None             # fn(satır_görüntüsü, metin, mavi_mi): Tesseract'la okunan her satır (rakam okuyucu)
        # fn(satır_görüntüsü, mavi_mi) -> metin | None: satır Tesseract'a gitmeden ÖNCE sorulur (4.20: rakam okuyucu coin
        # satırını şablonlardan okuyabiliyorsa metni döndürür; o satır için Tesseract çağrılmaz)
        self.pre_text = None
        # Son karede en alttaki satır BEKLETİLDİ mi (yarım / yazısı kesik: bir sonraki satır gelince okunacak). Coin
        # sağlaması bunu sorar (4.21): satırı bekleyen bir toplama 'kaçtı' sayılıp cüzdandan eklenmesin.
        self.held_now = False

    def reset(self, grid=False):
        """Satır hafızasını siler (görünen satırlar yeniden 'okunmuş' sayılır). grid: kutunun kendisi değişti (bölge
        ya da arayüz ölçeği): satır aralığı ve ızgara da yeniden ölçülür."""
        self.prev = None
        self.fails = 0
        self.blue_hist.clear()
        self._hold = None
        if grid:
            self.pitches.clear()
            self._p = self._ph = self._phase = None
            self.rows_avg = None

    def _cached(self, sig):
        for s, t in self.cache:
            d = np.abs(s - sig).reshape(12, 16, 8).mean(axis=(0, 2))
            if d.max() < 8.0:                                 # sıkı eşleşme: rakam farkı bile eşleşmez
                return t
        return None

    def _pitch(self, runs, prof):
        """Satır aralığı (kareler boyunca kararlı tahmin; ilk kareler için None).

        Blokların üst kenarları gerçek satır başlarıdır; bunlara en iyi oturan periyot aranır (tarak uydurma).
        4.12'ye kadar aralık, ardışık satır başlarının farkından çıkarılıyordu: yanlış bölünmüş bloklar (bkz.
        core.grid_rows) 11-13 px'lik farklar ürettiği için 16 px'lik kutuda aralık 14 px sanılıyor, satırlar ızgaraya
        yanlış oturuyor ve eski satırlar 'yeni' diye yeniden sayılıyordu.
        Kutu baştan sona bitişik satırlarla doluysa (blok sayısı az) aralık, yazı yoğunluğunun dikey periyodundan
        bulunur."""
        est = core.pitch_estimate(runs, prof)
        if est is not None:
            self.pitches.append(est)
        if len(self.pitches) < 5:
            return None
        m = float(np.median(self.pitches))
        if abs(m - round(m)) <= 0.3:                          # oyun satırları tam piksel aralıkla çizer; sapma ölçüm payıdır
            m = float(round(m))
        # Aralık SABİT tutulur; yalnızca belirgin biçimde değişirse (arayüz ölçeği değişti) yenilenir. 4.14'e kadar eşik
        # dardı (±0,15): arayüz ölçeği 1.1'de gerçek aralık 18 pikselken tek kare ölçümleri 17,9-18,3 arasında oynuyor,
        # ortanca eşiğin iki yanına geçtikçe ızgara 18,0 <-> 18,2 arasında gidip geliyordu. Her geçişte satır imzaları
        # kayıyor, okuyucu HİÇ DEĞİŞMEYEN kutuyu bile bir önceki kareyle eşleştiremeyip vazgeçiyordu (saatte ~35 kez).
        if self._p is None or abs(m - self._p) > 0.3:
            if self._p is not None:                           # ızgara değişti: satır hafızası eski ızgaraya göreydi
                self.prev = None
                self.blue_hist.clear()
            self._p = m
        self.stats["pitch"] = round(self._p, 2)
        return self._p

    def _grid(self, runs, p):
        """Izgaranın konumu (satır başlarının satır aralığına göre yeri); bulunamazsa None.
        Ölçüm kareler boyunca yumuşatılır ve SABİT tutulur: yalnızca 0,75 pikselden fazla kayarsa (kutu taşındı)
        yenilenir. Böylece aynı satır her karede aynı piksellerden okunur; ölçümdeki küçük oynama satır imzalarını
        bir piksel kaydırıp hizalamayı bozamaz."""
        starts = [a for a, _b in runs if a > 0]               # üst kenarda kesilmiş bloğun başı gerçek satır başı değildir
        if starts:
            ang = np.array(starts, np.float64) * 2 * np.pi / p
            sc = np.array([np.sin(ang).sum(), np.cos(ang).sum()])
            self._ph = sc if self._ph is None else 0.8 * self._ph + sc
        if self._ph is None:
            return None
        ph = float((np.arctan2(self._ph[0], self._ph[1]) * p / (2 * np.pi)) % p)
        if self._phase is None or self._phase >= p or min(abs(ph - self._phase), p - abs(ph - self._phase)) > 0.75:
            if self._phase is not None:                       # ızgara kaydı: satır hafızası eski konuma göreydi
                self.prev = None
                self.blue_hist.clear()
            self._phase = ph
        return self._phase

    def _shift(self, ps, pb, ph, cs, cb, ch, whole=True):
        """Kutunun bir önceki kareye göre kaç satır kaydığı (None: bulunamadı).
        1) Piksel-sıkı karşılaştırma (hasar sayıları farklı satırlar karışmaz): iki karede de görünen satırların en az
           %85'i eşleşmeli.
        2) Kısmi hizalama: kutunun ÜST bölümü başka bir pencereyle örtülmüşse (beceri penceresi, ipucu kutusu) satırların
           çoğu eşleşmez. Yeni satırlar alttan geldiği için alt bölümün görünmesi yeter: kutunun dibinden yukarı doğru
           art arda en az RUN_MIN satır birebir eşleşiyorsa kayma oradan bulunur; en uzun eşleşme, eşitlikte en az
           kayma seçilir. (4.13'e kadar böyle karelerde hizalamadan vazgeçiliyor, o sırada gelen satırlar kaçıyordu.)
        3) Son çare: gevşek karşılaştırma (yine en az %85)."""
        N = len(cs)
        r = self._align1(ps, pb, ph, cs, cb, ch, lambda a, b: _strict(a, b) <= 10.0)
        if r is not None:
            return N - r
        best, bestn = None, 0
        for sft in range(0, N):
            n = 0
            for i in range(N - sft - 1, -1, -1):              # örtüşen bölgenin dibinden yukarı
                j = i + sft
                if not (ph[j] and ch[i]):
                    continue                                  # boş hücre koşuyu bölmez
                if pb[j] == cb[i] and _strict(ps[j], cs[i]) <= 10.0:
                    n += 1
                else:
                    break
            if n >= self.RUN_MIN and n > bestn:               # eşitlikte daha az kayma
                best, bestn = sft, n
        if best is not None:
            self.stats["partial"] += 1
            return best
        # (kesirli satır aralığında satırlar kareden kareye bir piksel oynar: orada eski, daha hoşgörülü ölçü kullanılır)
        same = (lambda a, b: _loose(a, b) <= 22.0) if whole else (lambda a, b: core.sig_dist(a, b) <= 22.0)
        r = self._align1(ps, pb, ph, cs, cb, ch, same)
        return None if r is None else N - r

    @staticmethod
    def _align1(ps, pb, ph, cs, cb, ch, same, min_ratio=0.85):
        """Izgara satırlarında kayma miktarı -> yeni satırların başladığı indeks (None: bulunamadı).
        Sadece iki karede de görünen satırlar karşılaştırılır; eşitlikte daha az kayma seçilir.
        İki koşul daha aranır (4.14): (a) en az 4 satır karşılaştırılabilmeli — 2-3 satırlık örtüşmede dönen satırlar
        ('100 SP Used' ...) yüzünden kutu 14 satır kaymış sanılıp eski satırlar yeniden okunabiliyordu; (b) örtüşen
        bölgenin EN ALT satırı eşleşmeli — satırlar yerinde değişmez, yalnızca yukarı kayar: en alttaki eski satır
        yeni yerinde durmuyorsa o kayma yanlıştır (kutunun üstünü örten duran bir pencere 'kayma yok' diye oy veriyor,
        en alta gelen yeni satır okunmadan 'okundu' sayılıyordu)."""
        N = len(cs)
        need = 4 if N >= 8 else 2
        best, bests = None, 0.0
        for sft in range(0, N):
            ov = N - sft
            ok = n = 0
            last = False
            for i in range(ov):
                j = i + sft
                if not (ph[j] and ch[i]):
                    continue
                n += 1
                last = pb[j] == cb[i] and same(ps[j], cs[i])
                if last:
                    ok += 1
            if n < need or not last:
                continue
            r = ok / float(n)
            if r >= min_ratio and r > bests + 1e-9:
                best, bests = ov, r
        return best

    def _seen_before(self, cur, cand):
        """Aday (henüz 'okundu' işareti olmayan) satırlardan, son karelerde zaten görünmüş olanlar (satır_no kümesi).
        cur: bu karenin bütün satırları [(satır_no, imza)]; cand: aday satır no'ları.
        Hizalama yanılsa bile aynı satırın yeniden sayılmasını önleyen emniyettir. Bir satır kutuda sadece yukarı
        kayar: son karelerde AYNI ya da DAHA AŞAĞI bir konumda birebir aynı satır varsa aday zaten görülmüştür.
        Yalnızca kutuda TEK olan satırlara uygulanır: aynı yazı kutuda birden çok kez geçiyorsa ('Using Minor Healing /
        100 SP Used / 60 HP Recovered' döngüsü, art arda aynı tutarda coin) eskisiyle yenisi ayırt edilemez; orada
        hizalamaya güvenilir. (4.13'te bu emniyet, dönen satırların yeni gelenlerini de 'görüldü' sayıp atlıyordu.)"""
        if not cand or not self.blue_hist:
            return set()
        sig = dict(cur)
        seen = set()
        for c in cand:
            if any(i != c and _strict(sg, sig[c]) <= 8.0 for i, sg in cur):
                continue
            for old in self.blue_hist:
                hit = [j for j, osig in old if _strict(sig[c], osig) <= 8.0]
                if len(hit) == 1 and hit[0] >= c:             # o karede de tekti ve aynı yerde / daha aşağıdaydı
                    seen.add(c)
                    break
        return seen

    def _held(self, sig, cut=False):
        """Altta yarım görünen satır bekletilsin mi? Aynı satır HOLD_MAX kareden uzun bekliyorsa (kutu kaymıyor:
        ardından yeni satır gelmedi) artık bekletilmez, olduğu gibi okunur.
        cut: satırın YAZISI kesik (bölgenin alt kenarı harflerin içinden geçiyor; bkz. FULL). Böyle bir satır olduğu
        gibi okunursa yanlış okunur, sayılmaz ve 'okundu' işaretlendiği için yukarı kayıp tam göründüğünde de
        okunmaz: KAYBOLUR. 4.19.1'e kadar her yarım satır HOLD_MAX kare (2 sn) sonra olduğu gibi okunuyordu: satırlar
        arası 2 saniyeyi geçtikçe (gerçek oyunda sık sık) en yeni satır kayboluyordu; bölgenin alt kenarı 4 piksel
        yukarıda kalan bir oturumda coin ve drop satırlarının yarısı sayılmadı. Kesik satır artık süresiz bekletilir;
        bir sonraki satır gelince yukarı kayar ve tam hâliyle okunur."""
        h = self._hold
        if h is not None and _strict(h[0], sig) <= 8.0:
            h[1] += 1
        else:
            self._hold = h = [sig, 1]
        if h[1] > self.HOLD_MAX and not cut:
            self._hold = None
            return False
        return True

    def _mark(self, frame, state, sft=None, new=0):
        """Teşhis kaydına bu okumayı ekler (bkz. trace)."""
        self.trace.append((time.time(), frame, state, sft, int(self.stats["rows"]), int(new)))

    def read(self, frame, want):
        """want(mavi_mi) -> bool : o satır okunsun mu. Dönüş: [(mavi_mi, metin)]"""
        self.held_now = False
        if self.crop_right:
            frame = frame[:, :max(40, frame.shape[1] - self.crop_right)]
        H = frame.shape[0]
        mask = core.text_mask(frame)
        runs, prof = core.segment_runs(mask)
        p = self._pitch(runs, prof)
        phase = self._grid(runs, p) if p else None
        if phase is None:                                     # ilk kareler: satır aralığı / ızgara henüz ölçülmedi
            self.stats["rows"] = len(runs)
            return []
        rows = core.grid_rows(prof, p, phase)                 # [(hücre, üst, alt, satır_başı)]
        self.stats["rows"] = len(rows)
        # kutu bir anlığına örtülmüş (ipucu penceresi vb.): bu kareyi atla, hafızayı bozma
        if self.rows_avg and len(rows) < 0.6 * self.rows_avg:
            self.stats["skipped"] += 1
            self._skip_run += 1
            if self._skip_run < 12:
                self._mark(frame, "atla")
                return []
            # ~4 sn'dir az satır var: kutu gerçekten boşalmış (yeniden giriş, ışınlanma). Eski ortalamayı
            # bırak; yoksa kutu yeniden dolana kadar gelen coin/drop satırları hiç okunmuyordu.
            self.rows_avg = None
            self.prev = None
            self.blue_hist.clear()
        self._skip_run = 0
        if rows:
            self.rows_avg = len(rows) if self.rows_avg is None else 0.9 * self.rows_avg + 0.1 * len(rows)
        N = int((H - phase) / p) + 2
        S = max(6, int(round(0.75 * p)))                      # imza penceresi: satır başından itibaren harf gövdesi
        empty = np.zeros((12, 128), np.float32)
        sigs, blue, has, span, tops = [empty] * N, [False] * N, [False] * N, [None] * N, [0] * N
        P = int(round(p))
        cmpf = [False] * N                                    # hizalamada karşılaştırılabilir: imza penceresi kutunun içinde
        for k, a, b, top in rows:
            if not 0 <= k < N:
                continue
            tops[k] = top
            # İmza, yazının kendi sınırlarından değil ızgaradaki SABİT pencereden alınır: komşu satırın uzantısı ya da
            # arkadan geçen parlaklık yazının sınırlarını oynatsa da aynı satırın imzası değişmez.
            w0, w1 = max(0, top), min(H, max(0, top) + S)
            if w1 - w0 < 3:
                w0, w1 = a, b
            sigs[k] = core.row_sig(mask[w0:w1])
            cmpf[k] = w1 - w0 >= S
            blue[k] = bool(core.row_is_blue(frame[a:b], mask[a:b]))
            has[k], span[k] = True, (a, b)
        self.stats["blue"] = sum(blue)
        cur = [(i, sigs[i]) for i in range(N) if has[i]]
        if self.prev is None or len(self.prev[0]) != N:
            self.prev = (sigs, blue, list(has), cmpf)         # ilk kare: görünenler okunmuş sayılır
            self.blue_hist.appendleft(cur)
            self._ok_frame = frame
            self._mark(frame, "ilk")
            return []
        psigs, pblue, pdone, pcmp = self.prev
        sft = self._shift(psigs, pblue, pcmp, sigs, blue, cmpf, whole=abs(p - round(p)) <= 0.15)
        if sft is None:
            self.stats["align_fail"] += 1
            self.gaps += 1
            self.fails += 1
            if self.fails <= self.MAX_WAIT:
                self._mark(frame, "hizasiz")
                return []                                     # eski hafızayla sonraki kareyi dene
            self.stats["giveup"] += 1
            self._mark(frame, "vazgec")
            if self.on_giveup:
                try:
                    self.on_giveup(self._ok_frame, frame)
                except Exception:
                    pass
            self.prev = (sigs, blue, list(has), cmpf)         # vazgeç: görünenleri okunmuş say
            self.blue_hist.appendleft(cur)
            self._ok_frame = frame
            self.fails = 0
            return []
        self.fails = 0
        if sft:
            self.stats["scroll"] += 1
        idx = N - sft
        # 'Okundu' işareti kutu kaydıkça satırla birlikte taşınır; işareti olmayan satır YENİDİR (mavi olsun olmasın).
        # 4.12'ye kadar mavi olmayan satırlar 'kaymadan sonra en altta kalan hücreler' diye seçiliyordu; ızgaranın son
        # hücresi boş kalan kutularda (kutu yüksekliği satır aralığının tam katı değilse) yeni gelen satırların çoğu
        # hiç okunmuyordu ('Using Magic Hammer', iksir ve Genie satırları eksik sayılıyordu).
        done = [pdone[i + sft] if i + sft < N else False for i in range(N)]
        cand = [i for i in range(N) if has[i] and not done[i]]
        seen = self._seen_before(cur, cand)
        out, todo, held = [], [], set()
        dec = {"idx": idx, "N": N, "new_blue": [], "veto": []}
        for i in cand:
            if not want(blue[i]):
                done[i] = True                                # istenmeyen satır: sonradan 'yeni' sanılmasın
                continue
            a, b = span[i]
            if tops[i] < 0:                                   # üst kenarda kesik: kayıp giden ESKİ satırdır, yarım okunmaz
                done[i] = True
                continue
            # Altta yarım görünen yeni satır: oyun, kutunun yüksekliği satır aralığının tam katı değilse EN YENİ satırı
            # yarım çizer (alt uzantılar kesik: 'Picked up' -> 'Picked un', 'got' -> 'aot' okunur ve satır sayılmaz).
            # Bir sonraki satır gelince yukarı kayıp tam görünür; o zaman okunur. Kutu kaymıyorsa HOLD_MAX kare sonra
            # olduğu gibi okunur; yazısı kesikse (görünen kısım bir satırın yazı yüksekliğinden kısa) hiç 'olduğu gibi'
            # okunmaz: bir sonraki satır gelene kadar bekletilir.
            if b >= H - 1 and tops[i] - 1 + P > H:
                cut = H - max(0, tops[i]) < int(round(self.FULL * p))
                if cut:
                    self.stats["cut"] += 1
                if self._held(sigs[i], cut):
                    self.stats["held"] += 1
                    held.add(i)
                    continue
            if i in seen:                                     # hizalama yanılsa bile: bu satır zaten görülmüştü
                done[i] = True
                self.stats["veto"] += 1
                dec["veto"].append(i)
                continue
            if blue[i]:
                if i < idx:
                    self.stats["late"] += 1                   # önceki karede soluk kalmış / yarım görünmüş satır
                dec["new_blue"].append(i)
            text = None if blue[i] else self._cached(sigs[i])
            if text is not None:
                self.stats["cached"] += 1
            else:
                raw = frame[max(0, a - 2):b + 2]
                if self.pre_text is not None:
                    try:
                        text = self.pre_text(raw, blue[i])
                    except Exception:
                        text = None
                if text is not None:
                    self.stats["tpl"] += 1
                else:
                    todo.append((len(out), i, core.prep_for_ocr(raw, 4), raw))
            done[i] = True
            out.append((blue[i], text))
        if todo:
            # bu turun bütün yeni satırları tek Tesseract çağrısında okunur (satır başına süreç başlatılmaz)
            for (pos, i, _im, raw), text in zip(todo, core.ocr_lines([t[2] for t in todo])):
                text = (text or "").strip()
                self.stats["ocr"] += 1
                if not blue[i]:
                    self.cache.append((sigs[i], text))
                out[pos] = (blue[i], text)
                if self.on_text:
                    try:
                        self.on_text(raw, text, blue[i])
                    except Exception:
                        pass
        if out:
            self.stats["last"] = out[-1][1][:40]
        self.prev = (sigs, blue, done, cmpf)
        self._ok_frame = frame
        self._mark(frame, "ok", sft, len(out))
        self.held_now = bool(held)
        if held:                                              # bekletilen satır henüz okunmadı: 'görüldü' geçmişine girmez
            cur = [(i, sg) for i, sg in cur if i not in held]
        self.blue_hist.appendleft(cur)
        if self.recorder:
            dec["out"] = [t for b, t in out if b]
            self.recorder(frame, dec)
        return out


# ------------------------------------------------------------------ Genie
GENIE_STOP = re.compile(r"ha?s?st[o0]p+[e3]d?us[i1l]n[gq][gq][e3]n[i1l][e3]", re.I)
GENIE_START = re.compile(r"us[e3]d[gq][e3]n[i1l][e3]", re.I)


USE_RE = re.compile(r"^[^A-Za-z]{0,3}[Uu][s5][il1|][nm][gq]\s*(.{3,})$")


def parse_use(text):
    """'Using Magic Hammer' / 'Using Water of favors' -> 'Magic Hammer' / 'Water of favors' ; değilse None.
    (Beceriler de 'Using Stab2' diye yazılır; hangisinin masraf olduğuna çağıran, eşya listesine bakarak karar verir.)"""
    m = USE_RE.match((text or "").strip())
    return m.group(1).strip(" .,:;") if m else None


def parse_genie(text):
    """'X has stopped using Genie.' -> ('stop', X) ; 'X used Genie.' -> ('start', X) ; değilse None"""
    ds = re.sub(r"\s+", "", text or "")
    m = GENIE_STOP.search(ds)
    if m:
        name = core._clean_name(ds[:m.start()])
        return ("stop", name) if len(name) >= 3 else None
    m = GENIE_START.search(ds)
    if m:
        name = core._clean_name(ds[:m.start()])
        return ("start", name) if len(name) >= 3 else None
    return None


# ------------------------------------------------------- parti can barları
class PartyHP(object):
    """Parti panelindeki can barlarının doluluk oranını piksel sayarak ölçer (OCR yok).
    Panel düzeni (her üye): renkli can barı, hemen altında mavi mana barı, altında sınıf simgesi + ad.

    4.2: can barı her zaman kırmızı değildir — etki altındaki üyelerde TURUNCU ya da MOR çizilir (eski sürüm
    sadece kırmızıya bakıyordu: o üyeler hiç görülmüyor, canları izlenmiyordu). Artık renk yerine YAPIYA bakılır:
    mavi olmayan doygun renkli bir şerit + hemen altında aynı sol kenardan başlayan mavi mana barı = bir üye.
    Canı 0 olan (ölü) üye mana barından tanınır; böylece slot sayısı = partideki kişi sayısıdır."""
    # Ölçüler arayüz ölçeği 1.0 içindir; panel oyunun arayüz ölçeğiyle büyür (ölçek = bar uzunluğu / 108; bkz. scale).
    # 4.17'ye kadar ad satırının yeri sabitti: ölçek 1.1'de kesit adın altını kırpıyor, doğru okuma oranı düşüyordu
    # (gerçek görüntülerde tam doğru okuma %61-67 -> ölçekli kesitle %81-83).
    NAME_Y = (24, 42)             # ad satırı: can barının üst kenarından itibaren
    NAME_X = 16                   # barın sol başından itibaren (sınıf simgesinin sağı)
    NAME_X1 = 122                 # ad satırının sağ sınırı (barın sol başından): seçili üyenin sarı çerçevesi 124'te başlar;
                                  # panelin gösterdiği en uzun ad (15 harf) ~105'te biter
    BAR_LEN = 108.0               # can barının tam uzunluğu
    REQUIRE_ICON = True           # tek üyelik sonuçta sınıf simgesi de aranır (yanlış pozitif olmasın)
    MANA_H = (2, 12)              # mana barının yüksekliği (piksel aralığı; ölçek 1.8'e kadar)

    def _clean(self, mask):
        return self._open(mask)

    def __init__(self):
        self.tx0 = None           # barın sol başı
        self.full_end = None      # dolu barın sağ ucu (tx0 + görülen en uzun bar)
        self.full_len = 0         # görülen en uzun bar (panel taşınsa da geçerli)
        self.pitch = None         # üyeler arası dikey aralık (kesirli)
        self.dy = None            # can barı üstü -> mana barı üstü
        self.y0 = None
        self.bar_h = 8
        self.names = {}           # slot -> okunan ad

    def scale(self):
        """Panelin arayüz ölçeği (bar uzunluğundan); henüz ölçülemediyse 1.0."""
        k = self.full_len / self.BAR_LEN if self.full_len else 1.0
        return k if 0.75 <= k <= 1.8 else 1.0

    @staticmethod
    def red_mask(fr):
        """Can barı pikseli: doygun ve mavi olmayan her renk (kırmızı, turuncu, mor...)."""
        b, g, r = (fr[:, :, i].astype(np.int16) for i in range(3))
        mx = np.maximum(np.maximum(b, g), r)
        mn = np.minimum(np.minimum(b, g), r)
        return (mx > 95) & (mx - mn > 55) & (b - r <= 45)

    @staticmethod
    def mana_mask(fr):
        b, g, r = (fr[:, :, i].astype(np.int16) for i in range(3))
        return (b > 100) & (b - r > 60) & (b - g > 25)

    @staticmethod
    def _open(mask, w=8):
        """En az w piksel uzunluğundaki yatay şeritleri bırakır (ad yazıları, seçili üyenin sarı çerçevesinin
        dikey kenarları, sınıf simgelerinin ayrıntıları elenir)."""
        k = np.ones((1, w), np.uint8)
        return cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, k).astype(bool)

    @staticmethod
    def _row_runs(row):
        """Bir satırdaki kesintisiz True şeritleri: [(sol, sağ)]"""
        xs = np.flatnonzero(row)
        if not len(xs):
            return []
        cut = np.flatnonzero(np.diff(xs) > 1)
        starts = np.concatenate(([xs[0]], xs[cut + 1]))
        ends = np.concatenate((xs[cut], [xs[-1]]))
        return list(zip(starts.tolist(), ends.tolist()))

    @classmethod
    def _runs(cls, mask, hmin, hmax):
        """Yatay şerit bantları: [(üst, alt, sol, sağ)] — her bantta orta satırın en uzun şeridi."""
        on = mask.any(axis=1)
        bands, s = [], None
        for y, v in enumerate(on):
            if v and s is None:
                s = y
            elif not v and s is not None:
                bands.append((s, y))
                s = None
        if s is not None:
            bands.append((s, len(on)))
        out = []
        for a, b in bands:
            if not hmin <= b - a <= hmax:
                continue
            rr = cls._row_runs(mask[(a + b) // 2])
            if rr:
                x0, x1 = max(rr, key=lambda r: r[1] - r[0])
                out.append((a, b, x0, x1))
        return out

    @staticmethod
    def _icon(strip, y, off, k=1.0):
        """Can barı y'de olan üyenin ad satırındaki sınıf simgesi (camgöbeği zeminli küçük kare) var mı? (k: ölçek)"""
        box = strip[y + int(22 * k):y + int(round(44 * k)), max(0, off - 2):off + int(round(20 * k))]
        if not box.size:
            return False
        b, g, r = (box[:, :, i].astype(np.int16) for i in range(3))
        return int(((g > 110) & (b > 110) & (r < g - 40) & (np.abs(g - b) < 70)).sum()) >= 25 * k * k

    def _slot_edge(self, dark, y, off):
        """Boş bar yuvasının sağ çerçevesi görünüyor mu? Üye yuvasının sağında ince bir çerçeve çizgisi vardır (koyu
        değildir); oyun dünyasındaki koyu bir alanda yoktur. Listenin ucunda 'iki barı da boş üye' sayılacak yer için
        aranır: panelin 'Party' başlık satırındaki simgeler sınıf simgesi sanılıp başlık 'ölü üye' sayılmasın
        (4 kişilik parti 5 kişi görünüyordu)."""
        seg = dark[y:y + self.bar_h, off + self.full_len:off + self.full_len + 6]
        return bool(seg.size) and float((~seg).any(axis=1).mean()) >= 0.6

    def _hp_above(self, col, dark, m_top, off):
        """Mana barının (m_top) üstündeki can barı: (üst, alt, uzunluk) ya da None.
        col/dark: panel sütununa kırpılmış 'renkli' ve 'koyu' maskeler; off: bar sol kenarının bu kırpımdaki x'i."""
        rows = []
        for y in range(max(0, m_top - 32), max(0, m_top - 2)):          # (ölçek 1.8'de can barı ~27 piksel yukarıda)
            ln = 0
            for x0, x1 in self._row_runs(col[y]):
                if abs(x0 - off) <= 3:
                    ln = x1 - x0 + 1
                    break
            rows.append((y, ln))
        best = None                                    # mana barına en yakın, >= 3 satırlık renkli bant
        y = len(rows) - 1
        while y >= 0:
            if rows[y][1] >= 6:
                e = y
                while y >= 0 and rows[y][1] >= 6:
                    y -= 1
                if e - y >= 3:
                    grp = rows[y + 1:e + 1]
                    best = (grp[0][0], grp[-1][0] + 1, int(np.median([g[1] for g in grp])))
                    break
            else:
                y -= 1
        return best

    def analyze(self, fr, max_slots=8):
        """Dönüş: [{"slot": i, "y": can barının üstü, "pct": 0-100, "bar": can_barı_görüldü_mü, "mana": bool}]
        (en fazla max_slots; slot sayısı = partideki kişi sayısı).
        Yöntem: önce mavi mana barları bulunur (rengi sabittir), sol kenarları panelin sütununu verir; her mana
        barının hemen üstündeki şeridin doluluğu can oranıdır. Oyun dünyasındaki renkli efektler, ad yazıları ve
        sınıf simgeleri bu yapıya uymadığı için can barı sanılmaz."""
        H, W = fr.shape[:2]
        cand = self._runs(self._clean(self.mana_mask(fr)), *self.MANA_H)
        if cand:
            lefts = [c[2] for c in cand]
            best = max(lefts, key=lambda x: sum(1 for v in lefts if abs(v - x) <= 2))
            n = sum(1 for v in lefts if abs(v - best) <= 2)
            if n >= 2 or self.tx0 is None or not any(abs(v - self.tx0) <= 3 for v in lefts):
                self.tx0 = int(best)
        if self.tx0 is None:
            return []
        # ikinci geçiş: sadece panelin sütunu (yandaki efektler bantları bozmasın). Bar uzunluğu henüz
        # bilinmiyorsa ilk turda tüm genişliğe bakılır, uzunluk öğrenilince dar sütunla bir kez daha okunur.
        x_lo = max(0, self.tx0 - 3)
        off = self.tx0 - x_lo
        for _pass in (0, 1):
            wide = not self.full_len
            x_hi = W if wide else min(W, self.tx0 + max(self.full_len, 60) + 6)
            strip = fr[:, x_lo:x_hi]
            col = self._clean(self.red_mask(strip))
            dark = strip.max(axis=2) < 60
            bm = self._clean(self.mana_mask(strip))
            mana = [m for m in self._runs(bm, *self.MANA_H) if abs(m[2] - off) <= 3]
            raw, dys, hs = [], [], []
            for m in mana:
                hp = self._hp_above(col, dark, m[0], off)
                if hp:
                    dys.append(m[0] - hp[0])
                    hs.append(hp[1] - hp[0])
                raw.append((m, hp))
            if dys:
                self.dy, self.bar_h = int(np.median(dys)), max(4, int(np.median(hs)))
                self.full_len = max([self.full_len] + [m[3] - off + 1 for m, _h in raw] + [h[2] for _m, h in raw if h])
                # barın tam uzunluğu: yuvanın sağındaki çerçeve çizgisine kadar (çizgide can ve mana satırları ne renkli
                # ne koyudur). Bulunursa kesin değer odur; bulunamazsa (bölge barı kesiyorsa) görülen en uzun bar.
                edges = []
                for m, hp in raw:
                    hy0 = hp[0] if hp else m[0] - self.dy
                    if hy0 < 0:
                        continue
                    hy1 = hy0 + self.bar_h
                    e = ~col[hy0:hy1].any(axis=0) & ~bm[m[0]:m[1]].any(axis=0) \
                        & (dark[hy0:hy1].mean(axis=0) < 0.2) & (dark[m[0]:m[1]].mean(axis=0) < 0.2)
                    ex = np.flatnonzero(e[off + 30:])
                    if len(ex):
                        edges.append(int(ex[0]) + 30)
                if edges and 60 <= sorted(edges)[len(edges) // 2] <= 220:
                    self.full_len = sorted(edges)[len(edges) // 2]
            if not (wide and self.full_len):
                break
        dy = self.dy or 14
        if self.full_len < 30:
            return []
        self.full_end = self.tx0 + self.full_len - 1
        span = float(self.full_len)
        found = {}
        for m, hp in raw:
            if hp and hp[2] < self.full_len - 5:        # barın boş kısmı koyu olmalı (yuva); değilse bar değildir
                rest = dark[(hp[0] + hp[1]) // 2, off + hp[2] + 1:off + self.full_len]
                if rest.size and rest.mean() < 0.7:
                    continue
            mp = min(100.0, (m[3] - off + 1) / span * 100.0)
            if hp:
                found[hp[0]] = {"y": hp[0], "pct": min(100.0, hp[2] / span * 100.0), "bar": True, "mana": True, "mp": mp}
                continue
            y = m[0] - dy                               # can barı görünmüyor: yuvası koyuysa canı 0 (ölü üye)
            if y < 0:
                continue
            seg = dark[y:y + self.bar_h, off:off + self.full_len]
            if seg.size and seg.mean() >= 0.8:
                found[y] = {"y": y, "pct": 0.0, "bar": False, "mana": True, "mp": mp}
        if not found:
            return []
        ys = sorted(found)
        if len(ys) >= 2:
            d = np.diff(ys).astype(np.float64)
            d = d[(d > 20) & (d < 420)]
            if len(d):                                  # kesirli tutulur: yuvarlanınca 5. üyede ızgara kayıyordu
                base = float(d.min())
                k = np.maximum(1.0, np.round(d / base))
                ok = np.abs(d / k - base) <= 3.0
                if ok.any():
                    self.pitch = float((d / k)[ok].mean())
        self.y0 = ys[0]
        if self.pitch:
            # manası 0 olan üye: ızgara konumunda renkli can barı + altında koyu (boş) mana yuvası
            kmax = int(round((ys[-1] - ys[0]) / self.pitch))
            for k in range(-1, kmax + 2):
                y = int(round(ys[0] + k * self.pitch))
                if y < 0 or y + dy + 4 > H or any(abs(y - v) <= 4 for v in found):
                    continue
                hp = self._hp_above(col, dark, y + dy, off)
                mseg = dark[y + dy:y + dy + 4, off:off + self.full_len]
                if hp and abs(hp[0] - y) <= 3 and hp[2] >= 8 and mseg.size and mseg.mean() >= 0.8:
                    found[hp[0]] = {"y": hp[0], "pct": min(100.0, hp[2] / span * 100.0), "bar": True, "mana": False}
                    continue
                # iki barı da boş üye (ölü / uzakta): can ve mana yuvaları koyu. Listenin ortasındaysa yeter;
                # uçlardaysa altında sınıf simgesi de aranır (oyun dünyasındaki koyu alan üye sanılmasın).
                hseg = dark[y:y + self.bar_h, off:off + self.full_len]
                if hseg.size and mseg.size and hseg.mean() >= 0.85 and mseg.mean() >= 0.85 \
                        and (0 <= k <= kmax or (self._icon(strip, y, off, self.scale()) and self._slot_edge(dark, y, off))):
                    found[y] = {"y": y, "pct": 0.0, "bar": False, "mana": False}
            ys = sorted(found)
        if len(found) == 1 and self.REQUIRE_ICON and not self._icon(strip, ys[0], off, self.scale()):
            return []                                   # tek başına mavi şerit + simge yok: parti paneli değil
        slots = []
        for y in ys:
            s = found[y]
            s["slot"] = int(round((y - ys[0]) / self.pitch)) if self.pitch else len(slots)
            slots.append(s)
        return slots[:max_slots]

    def name_images(self, fr, slots, variant=0):
        """Her üyenin ad satırını OCR'a hazırlar: [(slot, görüntü)].
        Ad satırının yeri barın ölçülen kalınlığından DEĞİL sabit düzenden hesaplanır: kalınlık ölçümü 8-10 piksel
        arasında oynadığında kesit yazının üstünü kırpıyor ya da alttaki üyenin çerçevesini içine alıyordu.
        Kesit sağda NAME_X1'de biter (4.20): 4.19.2'ye kadar bölgenin sağ kenarına kadar uzanıyor, SEÇİLİ üyenin sarı
        çerçevesinin sağ kenarı kesitin içine düşüyor ve adın sonuna harf diye okunuyordu ('SilentBoss' ->
        'SilentBosslh' / 'SilentBossi'; çerçeve durduğu sürece aynı yanlış: panelde hayalet üye adayı). Gerçek
        karelerde (1.169 üye) ikili okumanın doğruluğu ölçek 1.0 kaydında 285 -> 300 / 300, ekran görüntülerinde
        631 -> 652 / 869; hiçbir ad kısalmadı. (Adı yazının bittiği yerde, boşluğa bakarak kesmek de denendi: parlak
        zeminde ve sönük yeşil adlarda adı ortasından kesebiliyor: 'PressNaughtyHun' -> 'PressNau'; kullanılmadı.)
        variant 1: ikili (Otsu) görüntü — aynı yazının farklı bir okuması; oylamaya çeşitlilik katar."""
        H, W = fr.shape[:2]
        k = self.scale()
        x0 = min(W - 10, (self.tx0 or 0) + int(round(self.NAME_X * k)))
        x1 = min(W, (self.tx0 or 0) + int(round(self.NAME_X1 * k)))
        if x1 - x0 < 40:                                      # (panel bölgenin sağına dayalı / ölçek henüz ölçülmedi)
            x1 = W
        out = []
        for s in slots:
            y0 = s["y"] + int(round(self.NAME_Y[0] * k))
            y1 = min(H, s["y"] + int(round(self.NAME_Y[1] * k)) + (1 if k > 1.02 else 0))
            if y1 - y0 < 8:
                continue
            img = core.prep_for_ocr(fr[y0:y1, x0:x1], 4)
            if variant:
                img = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
            out.append((s["slot"], img))
        return out

    def read_names(self, fr, slots, force=False, variant=0):
        """Ad satırlarını okur: {slot: ad}. Bütün üyeler tek Tesseract çağrısında okunur. Yazı oyun dünyasının
        üstüne çizildiği için (arkası sabit değil) tek okuma güvenilmezdir; ne zaman okunacağına ve okumaların
        oylanmasına çağıran karar verir (tracker.process_party_hp).
        Okunan metnin TAMAMI kullanılır: Tesseract adın ortasına boşluk koyarsa ('Silent Boss') eskiden yalnızca
        ilk parça ('Silent') alınıyordu."""
        imgs = self.name_images(fr, slots, variant)
        names = {}
        for (slot, _im), t in zip(imgs, core.ocr_lines([im for _s, im in imgs])):
            nm = core._clean_name(t)
            if len(nm) >= 3:
                names[slot] = nm
        self.names = names
        return names


class SelfBars(PartyHP):
    """Sol üstteki kendi can ve mana barların. Parti panelindekiyle aynı düzen (renkli can barı, altında mavi
    mana barı) ama barların üstünde '1755/2034' gibi beyaz yazı durur; bu yüzden doluluk satır satır değil
    SÜTUN oyu ile ölçülür: bir sütunda barın herhangi bir satırı renkliyse o sütun doludur (yazı barın üst ve
    alt satırlarına değmez). Barın tam uzunluğu, koyu yuvanın bittiği yerden (çerçeve) bulunur.
    analyze() en fazla tek kayıt döndürür: {"pct": can %, "mp": mana %, "bar": can barı dolu mu görüldü}.

    4.18: barlar ARKA PLANDAN ve DOLULUKTAN bağımsız bulunur. 4.17'ye kadar önce 'en az 20 mavi piksel içeren satırlar'
    aranıyor, barın sol kenarı da o satırlardaki İLK mavi pikselden alınıyordu. Bu yüzden
      * manası düşük karakterde (bar 20 pikselden kısa) barlar hiç bulunamıyordu: 'Otomatik bul' kendi barını ve
        arayüz ölçeğini bulamıyor, ölçeği 1.0 sayıp mesaj kutusunu yanlış yere koyuyordu;
      * gökyüzü mavimsi / mor olan bölgelerde (El Morad) barın solunda görünen gök pikselleri 'barın başı' sanılıyor
        ya da gökyüzünün kendisi bar sanılıp ölçek yanlış ölçülüyordu;
      * can barı MOR çizildiğinde (etki altında; soluk renk) yazının çevresi 'boş' sayılıp can %95 yerine %34
        okunuyordu.
    Şimdi çapa, DÜZ SOL KENARLI renkli dikdörtgendir (birkaç piksellik mana ya da can kalıntısı yeter); aday, yuva
    yapısıyla doğrulanır: iki bar aynı sol kenardan başlar, boş kısımları koyudur ve ikisi de aynı sütundaki çerçeve
    çizgisinde biter. İki bar da boşken (can 0, mana 0) yuvalar en son görüldükleri yerde aranır."""

    HOME_X, HOME_Y, HOME_LEN = 27.0, 36.0, 193.0      # ölçek 1.0'da barın sol kenarı, can barının üstü, bar uzunluğu
    HOME_RIGHT = HOME_X + HOME_LEN                    # barın sağ ucu (çerçeve çizgisi): ölçek = sağ uç / 220

    def __init__(self):
        PartyHP.__init__(self)
        self._geo = None              # son bulunan yuvalar: (kare boyutu, can üst, can alt, mana üst, mana alt, sol, uzunluk)
        self.at_home = False          # son bulunan barlar oyun penceresinin sol üstündeki yerinde mi (bkz. analyze)

    @staticmethod
    def _run_from(col, x0, gap=2):
        """x0'dan sağa, en çok 'gap' sütunluk boşlukla süren şeridin uzunluğu."""
        n, miss, last = len(col), 0, x0 - 1
        for x in range(x0, n):
            if col[x]:
                last, miss = x, 0
            else:
                miss += 1
                if miss > gap:
                    break
        return last - x0 + 1

    @staticmethod
    def _rects(mask, min_w=3, hmin=5, hmax=26):
        """Düz sol kenarlı renkli dikdörtgenler: [(üst, alt, sol)]. Her satırda 'solu boş olan ve en az min_w piksel
        süren' şerit başlangıçları bulunur; aynı sütunda (±1) art arda hmin..hmax satır süren başlangıçlar bir
        dikdörtgenin sol kenarıdır. Gökyüzü gibi düzensiz renkli alanların başlangıçları satırdan satıra değişir."""
        st = mask.copy()
        st[:, 1:] &= ~mask[:, :-1]                    # şeridin başladığı piksel (solu boş)
        for d in range(1, min_w):                     # ... ve en az min_w piksel sürüyor
            st[:, :-d] &= mask[:, d:]
            st[:, -d:] = False
        wide = st.copy()                              # sol kenar bir piksel oynayabilir (köşe yuvarlaması)
        wide[:, 1:] |= st[:, :-1]
        wide[:, :-1] |= st[:, 1:]
        out = []
        for x in np.flatnonzero(st.sum(axis=0) >= hmin - 1):
            ys = np.flatnonzero(wide[:, x])
            if len(ys) < hmin:
                continue
            cut = np.flatnonzero(np.diff(ys) > 1)
            a = np.concatenate(([ys[0]], ys[cut + 1]))
            b = np.concatenate((ys[cut], [ys[-1]])) + 1
            for y0, y1 in zip(a.tolist(), b.tolist()):
                if hmin <= y1 - y0 <= hmax and int(st[y0:y1, x].sum()) >= 0.6 * (y1 - y0):
                    out.append((y0, y1, int(x)))
        return out

    @staticmethod
    def _grow(mask, a, b, x0, lo, hi):
        """Barın satır aralığını (a, b) yukarı / aşağı, barın sol ucunda renk süren satırlar boyunca genişletir.
        (Barın en üst ve en alt satırı açık / koyu tonludur: sıkı renk ölçüsüne girmez ama yazının arkasında barın
        sürdüğünü gösteren satırlar bunlardır.)"""
        lo, hi = max(0, lo), min(mask.shape[0], hi)
        row = lambda y: int(mask[y, x0:x0 + 8].sum()) >= 5
        while a - 1 >= lo and row(a - 1):
            a -= 1
        while b < hi and row(b):
            b += 1
        return a, b

    def scale(self):
        """Barların ölçtüğü arayüz ölçeği (yalnızca barlar yerindeyken anlamlı; bkz. at_home): barın sağ ucu / 220.
        Sağ uç (çerçeve çizgisi) barın doluluğundan ve sol kenarın bir piksellik oynamasından etkilenmez."""
        return (self.tx0 + self.full_len) / self.HOME_RIGHT if self.full_len and self.tx0 is not None else None

    def analyze(self, fr, max_slots=1, home=False):
        """home: 'fr' oyun görüntüsünün SOL ÜST köşesidir (kesitin (0, 0)'ı oyunun (0, 0)'ı). Barlar oyunda hep aynı
        yerde durur (ölçekle orantılı: sol kenar 27k, can barının üstü 36k); bu durumda yalnızca o konuma oturan
        aday kabul edilir, başka yerdeki benzer şekiller (gökyüzü, başka pencere) bar sayılmaz."""
        H, W = fr.shape[:2]
        blue, red = self.mana_mask(fr), self.red_mask(fr)
        mx, mn = fr.max(axis=2), fr.min(axis=2)
        dark = mx < 60
        # can yuvasının İÇİNDE 'renkli' ölçüsü daha hoşgörülüdür (soluk mor bar: parlaklık ~90, doygunluk ~50)
        sat = (mx >= 70) & ((mx.astype(np.int16) - mn) >= 35) & ~blue
        mrect, hrect = self._rects(blue), self._rects(red)
        best = None
        for kind, rects, mates in (("mp", mrect, hrect), ("hp", hrect, mrect)):
            for y0, y1, x0 in rects:
                r = self._try(blue, sat, dark, kind, y0, y1, x0, mates)
                if r is None:
                    continue
                k = (r[5] + r[6]) / self.HOME_RIGHT
                at_home = abs(r[5] - self.HOME_X * k) <= 6 and abs(r[1] - self.HOME_Y * k) <= 6
                if home and not at_home:
                    continue
                r = (r[0] + (2.0 if at_home else 0.0),) + r[1:] + (at_home,)
                if best is None or r[0] > best[0]:
                    best = r
        if best is None:
            return self._empty(dark, (H, W))
        _sc, hy0, hy1, my0, my1, x0, full, hp_len, mp_len, self.at_home = best
        self.tx0, self.y0, self.dy, self.bar_h, self.full_len = x0, hy0, my0 - hy0, hy1 - hy0, full
        self.full_end = x0 + full - 1
        self._geo = ((H, W), hy0, hy1, my0, my1, x0, full)
        span = float(full)
        return [{"slot": 0, "y": int(hy0), "pct": min(100.0, hp_len / span * 100.0), "bar": hp_len >= 3, "mana": True,
                 "mp": min(100.0, mp_len / span * 100.0)}]

    def _try(self, blue, sat, dark, kind, y0, y1, x0, mates):
        """Çapa dikdörtgeninden (kind: "mp" mana | "hp" can) iki yuvayı kurar ve doğrular.
        Dönüş: (puan, can üst, can alt, mana üst, mana alt, sol, tam uzunluk, can uzunluğu, mana uzunluğu) ya da None."""
        H = dark.shape[0]
        bh = y1 - y0
        gap = max(2, int(round(bh / 3.0)))               # iki bar arasındaki boşluk (ölçek 1.0: bar 12, boşluk 4 piksel)
        mate = None                                       # eş bar: aynı sol kenarda, dikeyde beklenen uzaklıkta
        for py0, py1, px in mates:
            if abs(px - x0) > 2:
                continue
            d = (y0 - py1) if kind == "mp" else (py0 - y1)
            if 1 <= d <= gap + 5 and abs((py1 - py0) - bh) <= max(3, bh // 3):
                mate = (py0, py1)
                break
        if kind == "mp":
            my0, my1 = y0, y1
            hy0, hy1 = mate if mate else (my0 - gap - bh, my0 - gap)
            hy0, hy1 = self._grow(sat, max(0, hy0), max(1, hy1), x0, my0 - gap - bh - 3, my0 - 1)
        else:
            hy0, hy1 = self._grow(sat, y0, y1, x0, y0 - 3, y1 + 3)
            bh = hy1 - hy0
            gap = max(2, int(round(bh / 3.0)))
            my0, my1 = mate if mate else (hy1 + gap, hy1 + gap + bh)
        if hy0 < 0 or my1 > H or hy1 - hy0 < 4:
            return None
        hcol = sat[hy0:hy1].any(axis=0)
        mcol = blue[my0:my1].any(axis=0)
        hp_len = self._run_from(hcol, x0) if hcol[x0:x0 + 3].any() else 0
        mp_len = self._run_from(mcol, x0) if mcol[x0:x0 + 3].any() else 0
        # yuvanın (barın tam) uzunluğu: sağdaki çerçeve çizgisine kadar. Çerçeve sütununda iki barın satırları da
        # ne renkli ne koyudur; barın içinde (yazı olan sütunlar dahil) üst/alt satırlar hep renkli ya da koyudur.
        edge = ~hcol & ~mcol & (dark[hy0:hy1].mean(axis=0) < 0.2) & (dark[my0:my1].mean(axis=0) < 0.2)
        ex = np.flatnonzero(edge[x0 + 30:])
        full = int(ex[0]) + 30 if len(ex) else 0
        if not 100 <= full <= 360 or not 8.0 <= full / float(bh) <= 26.0 or max(hp_len, mp_len) > full + 2:
            return None                                   # çerçeve bulunamadı / oranlar bar düzenine uymuyor
        for ln, (a, b) in ((hp_len, (hy0, hy1)), (mp_len, (my0, my1))):
            rest = dark[a:b, x0 + ln:x0 + full]
            if rest.shape[1] >= 6 and rest.mean() < (0.3 if ln else 0.45):
                return None                               # barın boş kısmı koyu olmalı (yuva)
        return (1.0 + (1.0 if mate else 0.0) + (0.5 if hp_len and mp_len else 0.0),
                hy0, hy1, my0, my1, x0, full, hp_len, mp_len)

    def _empty(self, dark, shape):
        """İki bar da boş (can 0, mana 0): çapa olacak renk yok. Yuvalar en son görüldükleri yerde hâlâ koyuysa ve
        çerçeve çizgisi yerindeyse can 0 / mana 0 döner (ölüm, can barından böyle de tanınır)."""
        g = self._geo
        if not g or g[0] != shape:
            return []
        _s, hy0, hy1, my0, my1, x0, full = g
        if dark[hy0:hy1, x0:x0 + full].mean() >= 0.6 and dark[my0:my1, x0:x0 + full].mean() >= 0.6 \
                and dark[hy0:hy1, x0 + full:x0 + full + 2].mean() < 0.5:
            return [{"slot": 0, "y": int(hy0), "pct": 0.0, "bar": False, "mana": True, "mp": 0.0}]
        return []

    def numbers(self, fr):
        """Can barının üstündeki 'şimdi/en çok' yazısını okur: (1755, 2034) ya da None. (OCR: seyrek çağır.)"""
        if self.tx0 is None or self.y0 is None or not self.full_len:
            return None
        y0, y1 = max(0, self.y0 + 1), min(fr.shape[0], self.y0 + self.bar_h - 1)
        crop = fr[y0:y1, self.tx0:min(fr.shape[1], self.tx0 + self.full_len)]
        if crop.size == 0:
            return None
        mn = crop.min(axis=2)                           # beyaz yazı: en küçük kanal yüksek; renkli bar: düşük
        big = cv2.resize(mn, None, fx=5, fy=5, interpolation=cv2.INTER_CUBIC)
        big = cv2.copyMakeBorder(255 - big, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)
        txt = core.ocr_text(big, psm=7).replace("O", "0").replace("o", "0").replace(" ", "")
        m = re.search(r"(\d{1,6})[/|lI](\d{2,6})", txt)
        if not m:
            return None
        cur, mx = int(m.group(1)), int(m.group(2))
        return (cur, mx) if 0 <= cur <= mx else None


# ---------------------------------------------------------------- envanter
class InventoryReader(object):
    """Ana envanter ızgarasındaki (varsayılan 7 sütun x 4 satır) dolu/boş slotları piksel ölçerek sayar.
    Boş slot: neredeyse siyah. Dolu slot: gri çerçeve + simge (koyu eşyalarda bile çerçeve görünür).
    Envanter penceresi kapalıysa (bölgede oyun dünyası varsa) 'görünmüyor' döner."""

    PITCH = 49                    # oyundaki slot aralığı (piksel, arayüz ölçeği 1.0; 1.1'de 54)

    def __init__(self, cols=7, rows=4):
        self.cols, self.rows = cols, rows

    def cells(self, fr):
        H, W = fr.shape[:2]
        cw, ch = W / float(self.cols), H / float(self.rows)
        # Bölge otomatik bulunduysa tam kafes boyutundadır (sütun x 49, satır x 49): hücre, slotun gri çerçevesini de
        # içine alacak kadar geniş kesilir; böylece koyu renkli bir eşya 'boş' sanılmaz. Elle çizilmiş (yaklaşık)
        # bölgede komşu slot taşmasın diye daha içeriden kesilir.
        # (arayüz ölçeği değişince aralık 49 olmaz; otomatik bulunan kafesin hücreleri her ölçekte karedir)
        exact = abs(cw - ch) < 1.0 and cw >= 0.8 * self.PITCH
        m = 0.05 if exact else 0.12
        out = []
        for r in range(self.rows):
            for c in range(self.cols):
                x0, y0 = int(c * cw), int(r * ch)
                x1, y1 = int((c + 1) * cw), int((r + 1) * ch)
                mx, my = int(round(cw * m)), int(round(ch * m))      # kenar boşluğu: komşu slot taşmasın
                out.append(fr[y0 + my:y1 - my, x0 + mx:x1 - mx])
        return out

    def gutter_level(self, fr):
        """Slotlar arasındaki aralıkların parlaklığı (envanter açıksa koyu)."""
        H, W = fr.shape[:2]
        g = fr.max(axis=2)
        vals = []
        for c in range(1, self.cols):
            x = int(c * W / float(self.cols))
            vals.append(g[:, max(0, x - 2):x + 2].ravel())
        for r in range(1, self.rows):
            y = int(r * H / float(self.rows))
            vals.append(g[max(0, y - 2):y + 2, :].ravel())
        v = np.concatenate(vals) if vals else g.ravel()
        return float(np.percentile(v, 40))

    def read(self, fr):
        """Dönüş: {"visible": bool, "used": n, "total": n, "cells": [True/False...]}"""
        total = self.cols * self.rows
        if fr is None or fr.size == 0 or fr.shape[0] < self.rows * 8 or fr.shape[1] < self.cols * 8:
            return {"visible": False, "used": 0, "total": total, "cells": []}
        cells = []
        for cell in self.cells(fr):
            g = cell.max(axis=2)
            bright = (g > 60).mean()
            cells.append(bool(bright > 0.04 or g.std() > 22))
        gut = self.gutter_level(fr)
        visible = gut < 45 and (sum(cells) < total or self._framed(fr))
        return {"visible": visible, "used": sum(cells), "total": total, "cells": cells, "gutter": gut}

    def _framed(self, fr):
        """Tamamen doluysa ek kontrol: her slotun kenarında gri çerçeve var mı (oyun dünyasında olmaz)."""
        ok = 0
        for cell in self.cells(fr):
            g = cell.max(axis=2).astype(np.int16)
            h, w = g.shape
            if h < 8 or w < 8:
                continue
            ring = np.concatenate([g[:3].ravel(), g[-3:].ravel(), g[:, :3].ravel(), g[:, -3:].ravel()])
            inner_edge = np.abs(np.diff(g, axis=1)).mean()
            if np.percentile(ring, 50) > 50 or inner_edge > 8:
                ok += 1
        return ok >= len(self.cells(fr)) * 0.8
