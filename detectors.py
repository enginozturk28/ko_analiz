# -*- coding: utf-8 -*-
"""Ek algılayıcılar: kayan yazı kutusu okuyucu (log/sohbet), parti can barları, Genie mesajları."""
import re, time, collections

import numpy as np
import cv2

import core
import linemem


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

    # 5.0 — renk kipi (color=True; mesaj kutusu okuyucusunda açıktır): yazı, zeminden RENGİNE göre ayrılır: maske
    # yalnızca TAM palet rengindeki piksellerdir (harflerin çekirdeği; core.palette_layers), her satırın rengi kesin
    # bilinir ve ızgara satırlar arası boşluktan ölçülür (core.gap_phase). Kutunun arkasındaki sahne (karartılmamış,
    # saydam zeminli kutu) ve kaydırma çubuğunun düğmeleri maskeye girmez. Görüntü kayıpsız değilse (renkler oyunun
    # çizdiği gibi değilse: bkz. core.palette_exact) okuyucu kendiliğinden eski maskeye (yerel kontrast) döner ve 4.22
    # gibi çalışır.
    EXACT_EVERY = 20                # 'görüntü kayıpsız mı' bu kadar karede bir yeniden ölçülür
    EXACT_MIN = 0.9                 # tam renkteki piksellerin yakın renktekilere oranı (kayıpsız: 1,00 · kayıplı: <= 0,6)
    EXACT_NEAR = 150                # karar için gereken en az (renkli) yazı pikseli
    EXACT_INK = 600                 # palet renginde yazı yokken 'yazıya benzer' bu kadar piksel varsa renk kipi kullanılamaz
    EXTRA_MAX = 6                   # oturumda öğrenilebilecek ek yazı rengi sayısı (bkz. _learn_colors)

    def __init__(self, crop_right=38, color=False):
        self.crop_right = crop_right
        self.color = bool(color)
        self._exact = None              # None: henüz ölçülemedi · True: kayıpsız (renk kipi) · False: eski maske
        self._exact_votes = collections.deque(maxlen=3)
        self._exact_n = 0
        self._mode = False              # son karede renk kipi kullanıldı mı
        self.palette = core.LOG_PALETTE  # ölçülen palet (bkz. core.palette_exact)
        self._fold = None               # satır aralığına katlanmış yazı yoğunluğu (yumuşatılmış; bkz. _grid)
        self._gp = [None, 0]            # başka bir ızgara konumu kaç karedir üst üste ölçülüyor
        self.extra = []                 # oturumda öğrenilen ek yazı renkleri (BGR): palette olmayan düz renkli yazı
        self._extra_seen = collections.Counter()
        self.cls = []                   # son karenin satır renkleri: ızgara hücresi -> palet sırası (-1: yok / eski maske)
        # satır belleği (5.0; bkz. linemem.LineMemory). judge: fn(metin) -> "coin" | "useful" | "noise" (takipçi bu satırı
        # kullanıyor mu). İkisi de bağlıysa ve renk kipi açıksa çalışır. on_mem_issue: fn(tür, renk, maske, bellek, okunan)
        # — gölgede belleğin yanıldığı satırlar (teşhis örneği saklamak için).
        self.memory = None
        self.judge = None
        self.on_mem_issue = None
        self.prev = None                # (imzalar, mavi, okundu, satır_var)
        self.blue_hist = collections.deque(maxlen=self.HIST)   # son karelerin satırları [(satır_no, imza)]
        self.pitches = collections.deque(maxlen=60)
        self._ph = None                 # [sin, cos] toplamı (faz için)
        self._phase = None              # ızgaranın sabitlenmiş konumu (bkz. _grid)
        self._p = None                  # sabitlenmiş satır aralığı (bkz. _pitch)
        self.follow_pitch = True        # satır aralığındaki ani değişim izlensin mi (bkz. _pitch; sohbet kutusunda kapalı)
        self._jump = []                 # kilitli aralıktan uzak çıkan art arda tek kare tahminleri (bkz. _pitch)
        self._moving = False            # bu karede satır aralığı değişiyor görünüyor: kare okunmaz
        self.rows_avg = None
        self._skip_run = 0              # art arda atlanan kare sayısı
        self.fails = 0
        self.gaps = 0
        self.cache = collections.deque(maxlen=300)        # (imza, metin)
        self.stats = {"rows": 0, "blue": 0, "ocr": 0, "align_fail": 0, "last": "", "cached": 0,
                      "skipped": 0, "late": 0, "pitch": 0.0, "veto": 0, "giveup": 0, "partial": 0, "held": 0,
                      "cut": 0,                # cut: en alttaki satırın yazısının kesik göründüğü kare sayısı
                      "tpl": 0,                # tpl: Tesseract'a gitmeden şablonlardan okunan satır (bkz. pre_text)
                      "scroll": 0,             # scroll: kutunun kaydığı ve hizalamanın bulunduğu kare sayısı (4.22)
                      "color": 0,              # color: renk kipiyle okunan kare sayısı (5.0) · legacy: eski maskeyle
                      "legacy": 0, "extra": 0,  # extra: oturumda öğrenilen ek yazı rengi sayısı
                      "mem": 0, "mem_skip": 0,  # mem: bellekten tanınan satır · mem_skip: okunmadan geçilen (işe yaramaz) satır
                      "regrid": 0}              # regrid: satır aralığı birden değişti, ızgara yeniden kuruldu (bkz. _pitch)
        # Teşhis (4.22): son TRACE_N okumanın (an, kare, durum, kayma, satır sayısı, okunan yeni satır) kaydı. Hizalamadan
        # vazgeçildiğinde çağıran bunu diske yazar (Tracker._save_giveup): vazgeçmeden ÖNCEKİ kareler ve aralarındaki
        # süre görülür. 4.21'e kadar yalnızca son hizalanan kare ile vazgeçilen kare saklanıyordu; aradaki karelerde ne
        # olduğu (kutu kaç satır kaydı, okuma ne kadar gecikti) bilinemiyordu. durum: "ok" | "ilk" | "atla" | "hizasiz" |
        # "vazgec" | "aralik" (5.0: satır aralığı değişiyor görünüyor; bkz. _pitch). Kareler her turda yeniden kesildiği
        # için burada tutulan yalnızca başvurudur (kopya değil).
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
            self._fold, self._gp = None, [None, 0]
            self._jump, self._moving = [], False

    def coin_color(self):
        """Coin / drop satırlarının yazı rengi (BGR), son kare renk kipiyle okunduysa; değilse None. Rakam okuyucu coin
        tutarını bu renkten ayırır (bkz. digits.ink_color): saydam kutunun arkasındaki sahne rakamlara karışmaz."""
        if not self._mode:
            return None
        try:
            return tuple(int(v) for v in self.palette[core.PAL_VIOLET])
        except (IndexError, TypeError, ValueError):
            return None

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
        self._moving = False
        if est is not None:
            # 5.0 — aralık BİRDEN değişti mi (oyunda yazı boyutu ya da arayüz ölçeği değiştirildi)? Kutu baştan çizilir;
            # eski aralığa göre kurulmuş ızgarada hiçbir kare hizalanamaz. Ortanca 60 karelik pencerede ancak yarısı
            # dolunca döner: o arada okuyucu üst üste vazgeçiyor, yanlış kaymalar aynı satırı iki kez saydırıyordu
            # (gerçek oturum, 03.12.2026 20:47: yazı boyutu 16 -> 18 piksel; 12 hizasız kare, 3 vazgeçme, okuma uyarısı,
            # 968 coin'lik satır iki kez). Tek kare tahmini gerçek kayıtlarda çok kararlıdır (3.468 kare, iki ölçek, koyu
            # ve saydam kutu: hepsi gerçek aralığın ±0,05 pikselinde; 1 piksel uzakta TEK kare yok). Bu yüzden art arda
            # PITCH_JUMP_N kare aynı YENİ aralığı gösterirse hemen ona geçilir: ızgara ve satır hafızası sıfırlanır, o an
            # görünen satırlar okunmuş sayılır (vazgeçme yok, çift sayım yok). Karar verilene kadar gelen kareler okunmaz
            # (eski ızgarayla hizalanamazlar). Ölçümler birbirini tutmuyorsa eski yöntem (ortanca) karar verir.
            # Yalnızca MAKUL bir değişim aday sayılır (eski aralığın 0,6 - 1,6 katı: yazı boyutu, arayüz ölçeği). Satırları
            # birbirine değen sık yazıda tek kare tahmini arada bir aralığın KATINI verir (32, 48: yapay sınamada görüldü);
            # böyle ölçümler eskisi gibi ortancaya katılır ve orada etkisiz kalır.
            # follow_pitch: yalnızca mesaj kutusunda açıktır. Sohbet kutusunun (satırlar seyrek, sarmalı, karışık renkli)
            # tek kare tahminleri gerçek karelerle ölçülmedi: orada eski yöntem (ortanca) sürer.
            if self.follow_pitch and self._p is not None and abs(est - self._p) >= self.PITCH_JUMP and 0.6 <= est / self._p <= 1.6:
                self._jump.append(est)
                last = self._jump[-self.PITCH_JUMP_N:]
                if len(last) >= self.PITCH_JUMP_N and max(last) - min(last) <= 0.5:
                    self.reset(grid=True)
                    self.pitches.extend(last)
                    self.stats["regrid"] += 1
                elif len(self._jump) <= self.PITCH_JUMP_WAIT:
                    self._moving = True
                    return self._p
                else:
                    self.pitches.append(est)
            else:
                self._jump = []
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

    PITCH_JUMP = 1.0                # tek kare tahmini kilitli aralıktan bu kadar (piksel) uzaksa: aralık değişiyor olabilir
    PITCH_JUMP_N = 3                # ... art arda bu kadar kare aynı yeni aralığı gösterirse hemen ona geçilir
    PITCH_JUMP_WAIT = 8             # karar bu kadar karede verilemezse beklemekten vazgeçilir (ortanca karar verir)
    GAP_CONFIRM = 4                 # renk kipi: başka bir ızgara konumu bu kadar kare üst üste ölçülürse kutu taşınmıştır

    def _grid_gap(self, prof, p):
        """Renk kipinde ızgaranın konumu: satırlar arası boşluktan, tam sayı (core.gap_phase). Yoğunluk kareler boyunca
        yumuşatılır; kilitlenen konum, başka bir konum GAP_CONFIRM kare üst üste ölçülmedikçe değişmez."""
        P = int(round(p))
        fold = np.bincount(np.arange(len(prof)) % P, weights=prof.astype(np.float64), minlength=P)
        self._fold = fold if self._fold is None or len(self._fold) != P else 0.7 * self._fold + fold
        ph = core.gap_phase(self._fold)
        if ph is None:
            return self._phase
        if self._phase is None or self._phase != int(self._phase):
            self._phase = ph
        elif min(abs(ph - self._phase), P - abs(ph - self._phase)) >= 2:
            # (Bir piksellik fark kutunun taşındığını göstermez: köşeli ayraç gibi olağan harflerden bir piksel yukarı
            # taşan harfler görünürken boşluk bir satır kısa ölçülür. Izgara yalnızca belirgin bir kaymada yenilenir;
            # yenilenirse satır hafızası silinir ve o an görünen satırlar okunmuş sayılır.)
            self._gp = [ph, self._gp[1] + 1] if self._gp[0] == ph else [ph, 1]
            if self._gp[1] >= self.GAP_CONFIRM:
                self._phase, self._gp = ph, [None, 0]
                self.prev = None                              # ızgara kaydı: satır hafızası eski konuma göreydi
                self.blue_hist.clear()
        else:
            self._gp = [None, 0]
        return self._phase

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

    def _mem_note(self, mk, text, p):
        """Bir satırın metni belli oldu (Tesseract, rakam şablonu ya da eski önbellek): satır belleği öğrenir; gölge kipte
        belleğin o satır için vereceği yanıt denetlenir. mk: (renk, anahtar, maske, yok sayılacak mıydı, bellekteki metin)."""
        if mk is None or not text:
            return
        cls, key, m, skip, guess = mk
        mem = self.memory
        try:
            kind = self.judge(text)                           # "coin" | "useful" | "noise"
        except Exception:
            return
        noise = kind == "noise"
        if skip:                                              # (yalnızca gölgede buraya gelinir: asıl kipte satır okunmaz)
            mem.count("skip_ok" if noise else "skip_bad")
            if not noise and self.on_mem_issue:
                self.on_mem_issue("skip", cls, m, "", text)
        elif guess is not None:
            mem.compare(guess, text)
            if guess.strip() != text.strip() and self.on_mem_issue:
                self.on_mem_issue("diff", cls, m, guess, text)
        else:
            mem.count("miss")
        # Tam satır olarak ezberlenenler: takipçinin kullandığı satırlar (drop, "Using ...", Genie ...; coin hariç: tutarı
        # değişir) ve içinde sayı olmayan işe yaramaz satırlar. Coin / drop rengindeki ya da sarı bir satır "işe yaramaz"
        # çıktıysa Tesseract yanlış okumuş olabilir: ezberlenmez, bir dahaki sefere yeniden okunur.
        store = kind == "useful" or (noise and cls not in (core.PAL_VIOLET, core.PAL_YELLOW) and not any(ch.isdigit() for ch in text))
        mem.learn(cls, key, m, p, text, useful=not noise, store=store)

    def _mark(self, frame, state, sft=None, new=0):
        """Teşhis kaydına bu okumayı ekler (bkz. trace)."""
        self.trace.append((time.time(), frame, state, sft, int(self.stats["rows"]), int(new)))

    def _color_mode(self, frame):
        """Bu karede renk kipi kullanılsın mı (bkz. sınıfın başı).
        Kanıt seyrek ölçülür: yazı tam palet renklerindeyse (core.palette_exact) görüntü kayıpsızdır; renkler dağılmışsa
        ya da yazıya benzer çok piksel olduğu hâlde hiçbiri palet renginde değilse (EXACT_INK) renk kipi kullanılamaz.
        Renk kipine TEK olumlu ölçümle girilir (rastlantıyla tutmaz); renk kipinden üç olumsuz ölçüm üst üste gelirse
        çıkılır. Kutuda yazı yokken karar değişmez. Kip değişince satır hafızası sıfırlanır (imzalar başka maskeden çıkar)."""
        if not self.color:
            return False
        self._exact_n += 1
        if self._exact is None or self._exact_n % (self.EXACT_EVERY if self._exact else 5) == 0:
            ex, near, cal = core.palette_exact(frame)
            if near >= self.EXACT_NEAR:
                good = ex >= self.EXACT_MIN * near
            elif int(core.text_mask(frame).sum()) >= self.EXACT_INK:
                good = False
            else:
                good = None
            if good:
                self._exact, self.palette = True, cal
                self._exact_votes.clear()
            elif good is False:
                self._exact_votes.append(False)
                if not self._exact or len(self._exact_votes) >= self._exact_votes.maxlen:
                    self._exact = False
        mode = bool(self._exact)
        if mode != self._mode:
            self._mode = mode
            self.reset(grid=True)
        return mode

    def _layers(self, frame):
        """Renk kipi: (bütün yazı pikselleri, renk katmanları)."""
        layers = core.palette_layers(frame, tuple(self.palette) + tuple(self.extra))
        mask = layers[0].copy()
        for l in layers[1:]:
            mask |= l
        return mask, layers

    def _learn_colors(self, frame, mask, p, phase):
        """Palette OLMAYAN renkte yazı var mı? Oyun yazıyı düz renkle çizer: bir satır bandında yerel kontrastı olan
        (eski maske) ama hiçbir palet rengine uymayan pikseller varsa ve bunların çoğu TEK bir kesin renkteyse, o renk
        bilinmeyen bir yazı rengidir. Üç ayrı karede görülünce oturumun paletine eklenir: satırları artık görülür ve
        eskisi gibi okunur. (Saydam kutunun arkasındaki sahne de palete uymaz ama düz renkli değildir: eklenmez.)"""
        if len(self.extra) >= self.EXTRA_MAX:
            return
        left = core.text_mask(frame) & ~cv2.dilate(mask.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        lp = left.sum(axis=1)
        if int(lp.sum()) < 30:
            return
        H = frame.shape[0]
        P = int(round(p))
        mp = mask.sum(axis=1)
        for k in range(int((H - phase) / p) + 2):
            y0 = core.grid_top(phase, p, k)
            a, b = max(0, y0), min(H, y0 + P)
            if b - a < 6 or int(lp[a:b].sum()) < 30 or int(mp[a:b].sum()) >= 10:
                continue
            px = frame[a:b][left[a:b]].astype(np.int32)
            keys, cnt = np.unique(px[:, 0] * 65536 + px[:, 1] * 256 + px[:, 2], return_counts=True)
            i = int(cnt.argmax())
            c = (int(keys[i]) // 65536, (int(keys[i]) // 256) % 256, int(keys[i]) % 256)
            if cnt[i] < 15 or cnt[i] < 0.25 * len(px) or max(c) < 170:
                continue
            self._extra_seen[c] += 1
            if self._extra_seen[c] >= 3 and c not in self.extra:
                self.extra.append(c)
                self.stats["extra"] = len(self.extra)
                if len(self.extra) >= self.EXTRA_MAX:
                    return

    def read(self, frame, want):
        """want(mavi_mi) -> bool : o satır okunsun mu. Dönüş: [(mavi_mi, metin)]
        'mavi': coin / drop satırının rengi (renk kipinde tam olarak mor (255,155,155); eski maskede mavimsi her satır)."""
        self.held_now = False
        if self.crop_right:
            frame = frame[:, :max(40, frame.shape[1] - self.crop_right)]
        H = frame.shape[0]
        layers = None
        if self._color_mode(frame):
            mask, layers = self._layers(frame)
            self.stats["color"] += 1
        else:
            mask = core.text_mask(frame)
            self.stats["legacy"] += 1
        runs, prof = core.segment_runs(mask)
        p = self._pitch(runs, prof)
        if self._moving:                                      # satır aralığı değişiyor görünüyor: karar verilene kadar bekle
            self._mark(frame, "aralik")
            return []
        whole = bool(p) and abs(p - round(p)) < 1e-6
        phase = (self._grid_gap(prof, p) if layers is not None and whole else self._grid(runs, p)) if p else None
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
        cls = [-1] * N
        lprof = [l.sum(axis=1) for l in layers] if layers is not None else None
        for k, a, b, top in rows:
            if not 0 <= k < N:
                continue
            tops[k] = top
            # İmza, yazının kendi sınırlarından değil ızgaradaki SABİT pencereden alınır: komşu satırın uzantısı ya da
            # arkadan geçen parlaklık yazının sınırlarını oynatsa da aynı satırın imzası değişmez.
            w0, w1 = max(0, top), min(H, max(0, top) + S)
            if w1 - w0 < 3:
                w0, w1 = a, b
            cmpf[k] = w1 - w0 >= S
            if layers is None:
                sigs[k] = core.row_sig(mask[w0:w1])
                blue[k] = bool(core.row_is_blue(frame[a:b], mask[a:b]))
            else:
                # renk kipi: satırın rengi, bandında en çok pikseli olan palet rengidir; imza yalnızca O rengin
                # piksellerinden çıkar (arkadaki sahneden başka renkte bir piksel karışmaz)
                c = int(np.argmax([int(lp[a:b].sum()) for lp in lprof]))
                cls[k] = c
                sigs[k] = core.row_sig(layers[c][w0:w1])
                blue[k] = c == core.PAL_VIOLET
            has[k], span[k] = True, (a, b)
        self.cls = cls
        if layers is not None and self.stats["color"] % 5 == 1:
            self._learn_colors(frame, mask, p, phase)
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
            beyond = tops[i] - 1 + P > H                      # hücrenin altı bölgenin dışında kalıyor
            if layers is None:
                partial = beyond and b >= H - 1               # ... ve yazı alt kenara değiyor
            else:
                # Renk kipinde maske harflerin ÇEKİRDEĞİDİR: kesik bir harfin görünen son piksel satırı çekirdek olmayabilir
                # (kenar yumuşatması), yani 'alt kenara değiyor' ölçüsü kaçırabilir. Önce ölçüye bakılır (görünen kısım
                # bir satırın yazı yüksekliğinden kısa mı), sonra kenara bir piksel payla.
                partial = beyond and (H - max(0, tops[i]) < int(round(self.FULL * p)) or b >= H - 2)
            if partial:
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
                continue
            if blue[i]:
                if i < idx:
                    self.stats["late"] += 1                   # önceki karede soluk kalmış / yarım görünmüş satır
            # 5.0 — satır belleği (yalnızca renk kipinde; bkz. linemem): bu satır daha önce görülmüş bir satırın aynısı mı
            # (metni bellekten), işe yaramadığı öğrenilmiş bir kalıba mı uyuyor (okunmadan geçilir)? Gölge kipte bellek
            # yalnızca denetlenir: satır eskisi gibi okunur, belleğin yanıtı onunla karşılaştırılır (bkz. _mem_note).
            mk = None
            if layers is not None and self.memory is not None and self.judge is not None:
                rk = linemem.row_key(layers[cls[i]], tops[i], p)
                if rk is not None:
                    skip = self.memory.ignorable(cls[i], rk[1], p)
                    mk = (cls[i], rk[0], rk[1], skip, None if skip else self.memory.lookup(cls[i], rk[0]))
            if mk is not None and not self.memory.shadow:
                if mk[3]:
                    done[i] = True
                    self.memory.count("skip")
                    self.stats["mem_skip"] += 1
                    continue
                if mk[4] is not None:
                    done[i] = True
                    self.memory.count("hit")
                    self.stats["mem"] += 1
                    out.append((blue[i], mk[4]))
                    continue
            text = None if blue[i] else self._cached(sigs[i])
            if text is not None:
                self.stats["cached"] += 1
                self._mem_note(mk, text, p)
            else:
                raw = frame[max(0, a - 2):b + 2]
                if self.pre_text is not None:
                    try:
                        text = self.pre_text(raw, blue[i])
                    except Exception:
                        text = None
                if text is not None:
                    self.stats["tpl"] += 1
                    self._mem_note(mk, text, p)
                else:
                    todo.append((len(out), i, core.prep_for_ocr(raw, 4), raw, mk))
            done[i] = True
            out.append((blue[i], text))
        if todo:
            # bu turun bütün yeni satırları tek Tesseract çağrısında okunur (satır başına süreç başlatılmaz)
            for (pos, i, _im, raw, mk), text in zip(todo, core.ocr_lines([t[2] for t in todo])):
                text = (text or "").strip()
                self.stats["ocr"] += 1
                if not blue[i]:
                    self.cache.append((sigs[i], text))
                out[pos] = (blue[i], text)
                self._mem_note(mk, text, p)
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
        out = []
        for slot, crop in self._name_crops(fr, slots):
            img = core.prep_for_ocr(crop, 4)
            if variant:
                img = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
            out.append((slot, img))
        return out

    def _name_crops(self, fr, slots):
        """Üyelerin ad satırı kesitleri: [(slot, kesit)] (bkz. name_images)."""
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
            out.append((s["slot"], fr[y0:y1, x0:x1]))
        return out

    def name_sigs(self, fr, slots, prev=None):
        """Her üyenin ad satırının yazı imzası (5.0; bkz. core.text_sig): {slot: imza}. Bir üyenin imzası çıkarılamıyorsa
        (ad görünmüyor, görüntü kayıpsız değil) None: 'aynı mı' sorusu yanıtlanamaz, adlar eskisi gibi okunur.
        prev (önceki imzalar) verilirse her üye ESKİ imzasının rengiyle sorulur (kendi adın sarı, öbürleri beyazdır).
        Adlar oyun dünyasının üstüne çizilir (arkası sabit değildir) ama imza yalnızca yazının kesin renkli, gölgeli
        piksellerinden çıkar: kayıpsız 200 karede üç üyenin imzası da hiç değişmedi."""
        if fr is None or not slots:
            return None
        out = {}
        try:
            for slot, crop in self._name_crops(fr, slots):
                old = (prev or {}).get(slot)
                sig = core.text_sig(crop, old[0] if old else None)
                if sig is None:
                    return None
                out[slot] = sig
        except Exception:
            return None
        return out if len(out) == len(slots) else None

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

    def number_image(self, fr):
        """Can barının üstündeki 'şimdi/en çok' yazısının kesiti, EN KÜÇÜK kanal olarak (beyaz yazı: yüksek; renkli bar:
        düşük) ya da None (bar bulunmadı). Bu görüntü hem Tesseract'a (numbers) hem rakam okuyucuya (5.0;
        digits.Shadow.read_hp) verilir."""
        if fr is None or self.tx0 is None or self.y0 is None or not self.full_len:
            return None
        y0, y1 = max(0, self.y0 + 1), min(fr.shape[0], self.y0 + self.bar_h - 1)
        crop = fr[y0:y1, self.tx0:min(fr.shape[1], self.tx0 + self.full_len)]
        if crop.size == 0:
            return None
        return np.ascontiguousarray(crop.min(axis=2))

    def numbers(self, fr, grey=None):
        """Can barının üstündeki 'şimdi/en çok' yazısını Tesseract'la okur: (1755, 2034) ya da None. (seyrek çağır.)
        grey: number_image() sonucu (verilmezse fr'den alınır)."""
        mn = grey if grey is not None else self.number_image(fr)
        if mn is None:
            return None
        big = cv2.resize(mn, None, fx=5, fy=5, interpolation=cv2.INTER_CUBIC)
        big = cv2.copyMakeBorder(255 - big, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)
        txt = core.ocr_text(big, psm=7).replace("O", "0").replace("o", "0").replace(" ", "")
        m = re.search(r"(\d{1,6})[/|lI](\d{2,6})", txt)
        if not m:
            return None
        cur, mx = int(m.group(1)), int(m.group(2))
        return (cur, mx) if 0 <= cur <= mx else None


# ---------------------------------------------------------------- envanter
# ------------------------------------------------------------------ envanter slotundaki '+N' seviye etiketi (5.2)
# Oyun, + seviyesi olan eşyanın (silah, zırh ...) slotunun sol üst köşesine '+N' yazar; drop satırında seviye yazmaz.
# Yazıyı oyun kendi çizer: arayüz ölçeği 1.0'da (slot aralığı 49 piksel) rakamlar her bilgisayarda aynı piksellerdir ve
# yazının rengi TAMDIR (beyaz / sarı / mor; kenar yumuşatması yazıdan ayrı, başka tonlardadır). Bu yüzden etiket, tam
# renkle maskelenip rakam kalıplarıyla BİREBİR karşılaştırılarak okunur: benzerlik eşiği, öğrenme ya da Tesseract
# gerekmez (Tesseract bu 8 piksellik rakamları okuyamıyor: 61 etiketin 9'u). Kalıplar 10.12.2026 kaydından çıkarıldı
# (testler/veri/seviye_kayit_1): slotların sol altındaki ADET yazıları aynı yazı tipindedir ve on rakamın hepsini
# içerir; etiketlerdeki 1, 4, 5 ve 7 onlarla piksel piksel aynıdır. Başka arayüz ölçeklerinde kalıplar tutmaz: etiket
# 'tanınmadı' olur, seviye işlenmez (dropun varsayılan seviyesi kalır).
# (5.4) KÜÇÜK YAZI: oyunun yazı boyutu küçültülmüşse (arayüz ölçeği yine 1.0, slot aralığı yine 49) etiket bir boy
# küçük çizilir: rakamlar 7 satır, '+' işaretinin yatay çizgisi 5 piksel ve DİKEY çizgisi de tam renktedir. 5.3'e kadar
# bu etiketler 'yok' sayılıyordu (2560x1440 oynayan bir arkadaşın kaydı, 13.12.2026: iki ekipman dropu 'etiketsiz').
# Kalıplar aynı gün iki bilgisayardan çıkarıldı (89 karelik envanter kaydı: adet yazılarında on rakamın hepsi; etiketlerdeki
# 1, 5, 6 ve 7 onlarla ve arkadaşın görüntüsündeki 1 ve 6 ile piksel piksel aynı). İki yazı boyu ayrı ayrı aranır.
GRADE_COLORS = ((255, 255, 255), (0, 255, 255), (199, 124, 200))        # BGR: beyaz, sarı, mor
GRADE_TOL = 6
GRADE_DIGITS = {
    "0": (".###..", "#...#.", "#...#.", "#...##", "#...##", "#...#.", "#...#.", ".###.."),
    "1": (".##.", "###.", ".##.", ".##.", ".##.", ".##.", ".##.", "####"),
    "2": ("####..", "....#.", "....#.", "....#.", "...##.", "..##..", ".##...", "######"),
    "3": ("####.", "....#", "....#", "..##.", "....#", "....#", "....#", "####."),
    "4": ("...##.", "..###.", ".#.##.", "...##.", "#..##.", "######", "...##.", "...##."),
    "5": ("#####", "##...", "##...", "####.", "....#", "....#", "....#", "####."),
    "6": ("..###.", ".#....", "#.....", "#####.", "#...##", "#...##", "#...#.", ".###.."),
    "7": ("######", "....#.", "...##.", "...#..", "..##..", "..#...", ".##...", "##...."),
    "8": (".####.", "#...#.", "#...#.", ".###..", "#...#.", "#...##", "#...#.", ".###.."),
    "9": (".###.", "#...#", "#...#", "#...#", ".####", "....#", "...##", "###.."),
}
GRADE_DIGITS_S = {               # küçük yazı (7 satır)
    "0": ("###.", "#..#", "...#", "...#", "...#", "#..#", "###."),
    "1": (".#..", "##..", ".#..", ".#..", ".#..", ".#..", "####"),
    "2": ("###.", "...#", "...#", "..#.", "..#.", ".#..", "####"),
    "3": ("###.", "...#", "....", ".##.", "...#", "...#", "###."),
    "4": ("...#.", "..##.", ".#.#.", "...#.", "#####", "...#.", "...#."),
    "5": ("####", "#...", "###.", "...#", "...#", "...#", "###."),
    "6": (".###", "#...", "###.", "...#", "#..#", "#..#", ".##."),
    "7": ("####", "...#", "..#.", "..#.", ".#..", ".#..", "#..."),
    "8": (".###.", ".#..#", ".#..#", "..##.", "....#", "#...#", ".###."),
    "9": (".###.", "....#", "#...#", "....#", ".####", "...#.", ".##.."),
}
GRADE_MAX = 15                   # (itemdb.MAX_GRADE ile aynı)
GRADE_EXTRA = 4                  # rakam kutusunda, kalıpta olmayan en çok bu kadar piksel (alttaki simgeden karışan)
# Küçük rakamlar daha az pikseldir ve birbirine yakındır: 4 karışan pikselle '0' 5, '3' 0 ya da 2 okunabiliyordu (bağımsız
# inceleme, 13.12.2026: bütün birleşimler denendi; 3 ve altında yanlış okuma yok). Gerçek kayıtlarda görülen karışma 2 piksel.
GRADE_EXTRA_S = 2
_GRADE_TPL, _GRADE_TPL_S = [], []


def _grade_templates(small=False):
    out, src = (_GRADE_TPL_S, GRADE_DIGITS_S) if small else (_GRADE_TPL, GRADE_DIGITS)
    if not out:
        out.extend((d, np.array([[ch == "#" for ch in row] for row in rows], bool)) for d, rows in sorted(src.items()))
    return out


def _grade_digits(g, small=False):
    """'+' işaretinin sağındaki 8 (küçük yazıda 7) satırlık şerit (tam renk maskesi) -> sayı | None. İlk rakam şeridin başında olmalıdır;
    ikinci rakam (10 ve üstü) ilkinin hemen ardından gelir.
    Beyaz yazının altındaki simge de beyaz olabilir (gümüş balta, kalkan): simgenin tam beyaz birkaç pikseli rakamın
    kutusuna karışır (gerçek kayıt: '+7'nin sağ alt köşesinde 2 fazladan piksel). Bu yüzden kalıbın BÜTÜN pikselleri
    maskede bulunmalı, maskede kalıpta olmayan en çok GRADE_EXTRA piksel olabilir; birden çok kalıp uyuyorsa en az
    fazlalığı olan, o da tek değilse hiçbiri seçilir. Parça kalıptan genişse (sağına piksel bitişmiş) okuma o rakamda biter."""
    cols = g.any(axis=0)
    out, i, n, limit = "", 0, g.shape[1], 4
    while i < n and len(out) < 2:
        if not cols[i]:
            i += 1
            if i > limit:
                break
            continue
        j = i
        while j < n and cols[j]:
            j += 1
        seg, cand, inside = g[:, i:j], [], 0
        for d, t in _grade_templates(small):
            w = t.shape[1]
            if seg.shape[1] < w or (t & ~seg[:, :w]).any():
                continue
            extra = int((seg[:, :w] & ~t).sum())
            inside += 1
            if extra <= (GRADE_EXTRA_S if small else GRADE_EXTRA):
                cand.append((extra, -w, d, w))
        cand.sort()
        # (küçük yazı: parçanın içinde birden çok kalıp bütünüyle varsa ve hiçbiri birebir değilse karar verilmez: '3'e
        # karışan dört piksel onu iki fazlalıklı bir '0' yapabiliyor; '3' kalıbı da hâlâ içindedir)
        if small and inside > 1 and cand and cand[0][0] > 0:
            cand = []
        if not cand or (len(cand) > 1 and cand[1][0] == cand[0][0]):
            if out == "1":                                    # '+1x'in ikinci rakamı okunamadı: '+1' diye uydurulmaz
                return None
            break
        _e, _w, d, w = cand[0]
        out += d
        if seg.shape[1] != w:                                 # sağına başka piksel bitişmiş: devamı güvenilmez
            if out == "1":
                return None
            break
        i, limit = j, j + 3
    if not out or int(out) > GRADE_MAX:
        return None
    return int(out)


def read_grade(cell):
    """Envanter slotunun (hücre görüntüsü, BGR; ızgara hücresinin tamamı) sol üst köşesindeki '+N' etiketi.
    Dönüş: (N | None, durum). durum: "ok" okundu · "yok" etiket yok (istiflenen eşya, + seviyesi olmayan eşya, boş
    slot) · "taninmadi" '+' işareti var ama rakam kalıplara uymuyor (başka arayüz ölçeği / üstü örtülü).
    Oyunun iki yazı boyu da okunur (bkz. GRADE_DIGITS ve GRADE_DIGITS_S)."""
    if cell is None or getattr(cell, "ndim", 0) != 3 or cell.shape[0] < 20 or cell.shape[1] < 34:
        return None, "yok"
    a = cell[:20, :34].astype(np.int16)
    found = False
    for col in GRADE_COLORS:
        m = np.abs(a - np.array(col, np.int16)).max(axis=2) <= GRADE_TOL
        if int(m.sum()) < 12:
            continue
        for y in range(6, 15):
            for x in range(1, 8):
                # '+' işaretinin yatay çizgisi: tam 7 piksel; üstü ve altı bu renkte boştur (dikey çizgi başka tondadır)
                if not m[y, x:x + 7].all() or m[y, x - 1] or m[y, x + 7] or m[y - 1, x:x + 7].any() or m[y + 1, x:x + 7].any():
                    continue
                found = True
                v = _grade_digits(m[y - 4:y + 4, x + 8:x + 26])
                if v is not None:
                    return v, "ok"
        for y in range(6, 15):                                # küçük yazı: yatay çizgi tam 5 piksel, dikey çizgi de tam renkte
            for x in range(1, 10):
                if not m[y, x:x + 5].all() or m[y, x - 1] or m[y, x + 5] or not m[y - 2:y + 3, x + 2].all() \
                        or m[y - 3, x + 2] or m[y + 3, x + 2] or m[y - 1, x:x + 2].any() or m[y - 1, x + 3:x + 5].any() \
                        or m[y + 1, x:x + 2].any() or m[y + 1, x + 3:x + 5].any():
                    continue
                found = True
                v = _grade_digits(m[y - 3:y + 4, x + 8:x + 26], True)
                if v is not None:
                    return v, "ok"
    return None, ("taninmadi" if found else "yok")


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

    # 5.0 — envanter penceresi AÇIK mı: ızgaranın ayraç çizgileri.
    # Her hücre sınırında, hücre dolu da olsa boş da olsa, aynı kalıp vardır: ince gri bir çizgi (parlaklık ~41) ve iki
    # yanında neredeyse siyah birer şerit (ölçek 1.0: '0 1 41 42 1 0'). Oyun dünyasında altı dikey ve üç yatay sınırın
    # hepsinde, boydan boya böyle bir çizgi bulunmaz.
    # 4.22'ye kadar ölçü 'slot aralıkları koyu mu' idi (gutter < 45): koyu bir sahnenin (gece, taş duvar, çimen) önünde
    # KAPALI envanter 'açık ve 26-28/28 dolu' okunuyordu. Sonuç: yanlış ENVANTER DOLU uyarısı ve altın alanında oyun
    # dünyasının her turda Tesseract'la okunması; yavaş bir bilgisayarda (2.12.2026, 4.22) okuma turu 0,6 sn'den 3 sn'ye
    # çıktı, 36 dakikada mesaj kutusu satırlarının dörtte biri kaçtı. Envanter AFK farmda kendiliğinden de kapanır (Genie
    # Transformation Scroll basınca): 'envanteri açık tut' denemez.
    # Ölçüm (iki bilgisayarın 278 ekran görüntüsü + kayıpsız kareler, ölçek 1.0 ve 1.1): açık envanterde 6/6 dikey ve
    # 3/3 yatay sınır tutuyor (çizgi boyunca oran 0,92-0,95); kapalıyken ya da başka bir pencere varken 0 (oran <= 0,04).
    # 268 görüntüde 'karar puanı' (4. en iyi dikey ve 2. en iyi yatay sınırın oranı) iki kümedir: 116 görüntüde 0,1'in
    # altında, 150 görüntüde 0,9'un üstünde; arada yalnızca ikisi var (0,28 ve 0,37): ızgaranın çoğunu örten büyük bir
    # eşya ipucu kutusu (slotlar zaten sayılamaz). Eşik bu boşluğun ortasındadır.
    SEP_LO, SEP_HI = 18, 80          # ayraç çizgisinin parlaklığı (karartılmış pencerede de: onay kutusu açıkken ~20)
    SEP_DARK = 14                    # çizginin iki yanındaki koyu şerit
    SEP_MIN = 0.5                    # sınır 'tutuyor': çizgi boyunca piksellerin en az bu oranı kalıba uyuyor
    SEP_NEED = 0.6                   # sınırların en az bu oranı tutmalı (7 sütun: 6 sınırdan 4'ü · 4 satır: 3 sınırdan 2'si)

    @staticmethod
    def _sep(g, lo, hi, dark, reach):
        """Her sütun için 'koyu - gri - koyu' ince çizgi kalıbına uyan piksellerin oranı (g: parlaklık, int)."""
        grey = (g >= lo) & (g <= hi)
        dk = g <= dark
        left, right = np.zeros_like(dk), np.zeros_like(dk)
        for d in range(1, reach + 1):
            left[:, d:] |= dk[:, :-d]
            right[:, :-d] |= dk[:, d:]
        return (grey & left & right).mean(axis=0)

    def lattice(self, fr):
        """Izgaranın ayraç çizgileri yerinde mi: (açık mı, tutan dikey sınır sayısı, tutan yatay sınır sayısı).
        Bölge otomatik bulunduysa sınırlar tam yerindedir (±3 piksel); elle çizilmiş (yaklaşık) bölgede hücrenin
        %15'i kadar pay bırakılır."""
        g = fr.max(axis=2).astype(np.int16)
        H, W = g.shape
        cw, ch = W / float(self.cols), H / float(self.rows)
        exact = abs(cw - ch) < 1.0 and cw >= 0.8 * self.PITCH
        reach = max(3, int(round(3.0 * cw / self.PITCH)))    # (büyük arayüz ölçeğinde çizgi de şeritler de kalınlaşır)
        sx = self._sep(g, self.SEP_LO, self.SEP_HI, self.SEP_DARK, reach)
        sy = self._sep(g.T, self.SEP_LO, self.SEP_HI, self.SEP_DARK, reach)
        tx = 3 if exact else max(3, int(0.15 * cw))
        ty = 3 if exact else max(3, int(0.15 * ch))

        def hits(sc, n, step, tol):
            k = 0
            for i in range(1, n):
                c = int(round(i * step))
                k += float(sc[max(0, c - tol):c + tol + 1].max()) >= self.SEP_MIN
            return k
        nx, ny = hits(sx, self.cols, cw, tx), hits(sy, self.rows, ch, ty)
        need = lambda n: 0 if n < 2 else max(1, int(np.ceil(self.SEP_NEED * (n - 1))))     # (tek sınırlı ızgarada o sınır şart)
        return (nx >= need(self.cols) and ny >= need(self.rows) and nx + ny > 0), nx, ny

    def read(self, fr):
        """Dönüş: {"visible": bool, "used": n, "total": n, "cells": [True/False...], "gutter": .., "lattice": [dikey, yatay]}
        visible: envanter penceresi bu bölgede AÇIK (ızgaranın ayraç çizgileri yerinde; bkz. lattice)."""
        total = self.cols * self.rows
        if fr is None or fr.size == 0 or fr.shape[0] < self.rows * 8 or fr.shape[1] < self.cols * 8:
            return {"visible": False, "used": 0, "total": total, "cells": []}
        cells = []
        for cell in self.cells(fr):
            g = cell.max(axis=2)
            bright = (g > 60).mean()
            cells.append(bool(bright > 0.04 or g.std() > 22))
        visible, nx, ny = self.lattice(fr)
        return {"visible": bool(visible), "used": sum(cells), "total": total, "cells": cells, "gutter": self.gutter_level(fr),
                "lattice": [int(nx), int(ny)]}


# ------------------------------------------------------ ekran ortasındaki pencere
# 5.0 — 'Bağlantı koptu' ve 'öldün' yazıları oyunun ONAY PENCERESİNDE çıkar ('Disconnected from server (3) (0)' /
# 'Press OK to teleport back to the re-spawn point.' + Confirm düğmesi). 4.22'ye kadar ekran ortası, pencere olsa da
# olmasa da, iki saniyede bir Tesseract'la okunuyordu: dakikada 30-40 süreç başlatma, yavaş bilgisayarda her biri ~0,5 sn
# ve o sırada mesaj kutusuna bakılamıyor. Artık önce pencerenin ÇERÇEVESİNE bakılır; yazı yalnızca pencere varken okunur
# (bkz. Tracker.process_alert: çerçeve görülmese de ekran ortası seyrek olarak yine okunur).
# Çerçeve opaktır ve dört kenarında aynı kalıbı taşır: koyu çizgi - gri sırt (tepe 65-80) - koyu çizgi, ~10 piksel
# (ölçek 1.0; kenarın dışındaki oyun dünyası kalıbı değiştirmez). Bir kenar = boydan boya sırt pikseli taşıyan satır /
# sütun. Ölçüm (kendi 269 ekran görüntün, arayüz ölçeği 1.0 ve 1.1): Tesseract'ın 'bağlantı koptu / öldün' okuduğu 21
# görüntünün 21'inde dört kenar da bulundu (yatay kenarlarda ~297 / ~325, dikeylerde ~209 / ~230 sırt pikseli);
# kalan 248 görüntünün 232'sinde hiçbir kenar yok, 16'sında aynı çerçeveyi taşıyan başka bir pencere açık.
DLG_LO, DLG_HI = 45, 125          # sırtın parlaklığı
DLG_DARK = 26                     # sırtın iki yanındaki koyu çizgi (ölçülen 5-15)
DLG_REACH = 7                     # koyu çizgi sırt pikselinden en çok bu kadar uzakta aranır (ölçek 1.0)
DLG_LEN_H, DLG_LEN_V = 150, 110   # bir kenar için gereken sırt pikseli (ölçek 1.0; gerçek kenarın yarısı)
DLG_APART = 100                   # karşılıklı iki kenarın arası en az bu kadar (ölçek 1.0; pencere 332 x 270)


def _long_lines(cnt, need):
    """Sayısı 'need'i bulan satırlar (sütunlar): [(konum, sayı)]; bitişik olanlar tek çizgidir (en dolusu alınır)."""
    out, i, n = [], 0, len(cnt)
    while i < n:
        if cnt[i] >= need:
            j = i
            while j + 1 < n and cnt[j + 1] >= need:
                j += 1
            k = i + int(np.argmax(cnt[i:j + 1]))
            out.append((k, int(cnt[k])))
            i = j + 1
        else:
            i += 1
    return out


def dialog_frame(bgr, k=1.0):
    """Ekran ortası kesitinde oyunun onay penceresi var mı? Dönüş: (var mı, yatay kenarlar, dikey kenarlar); kenar:
    (satır ya da sütun, sırt pikseli sayısı).
    Karar: karşılıklı iki kenar (araları en az DLG_APART) + onlara dik en az bir kenar. Dört kenar şart koşulmaz: büyük
    arayüz ölçeğinde pencerenin bir kenarı kesitin dışında kalabilir. Aynı çerçeveyi taşıyan başka pencereler de 'var'
    döndürür (yazı o zaman eskisi gibi okunur: zararı yok)."""
    if bgr is None or bgr.ndim != 3 or bgr.shape[0] < 40 or bgr.shape[1] < 40:
        return False, [], []
    try:
        k = float(k or 1.0)
    except (TypeError, ValueError):
        k = 1.0
    k = k if 0.5 <= k <= 2.5 else 1.0
    g = bgr.max(axis=2)
    mid = (g >= DLG_LO) & (g <= DLG_HI)
    dk = (g <= DLG_DARK).astype(np.uint8)
    r = max(4, int(round(DLG_REACH * k)))
    found = []
    for axis, need in ((0, DLG_LEN_H), (1, DLG_LEN_V)):
        # koyu piksel: sırtın bir yanında ve öbür yanında, en çok r uzakta (axis 0: üstünde / altında · 1: solunda / sağında)
        ker = np.ones((r + 1, 1) if axis == 0 else (1, r + 1), np.uint8)
        a = cv2.dilate(dk, ker, anchor=(0, r) if axis == 0 else (r, 0))
        b = cv2.dilate(dk, ker, anchor=(0, 0))
        ridge = mid & (a > 0) & (b > 0)
        found.append(_long_lines(ridge.sum(axis=1 - axis), int(round(need * k))))
    hs, vs = found
    apart = DLG_APART * k
    h2 = len(hs) >= 2 and hs[-1][0] - hs[0][0] >= apart
    v2 = len(vs) >= 2 and vs[-1][0] - vs[0][0] >= apart
    return bool((h2 and vs) or (v2 and hs)), hs, vs

