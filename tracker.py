# -*- coding: utf-8 -*-
"""Takipçi: tüm algılamaları birleştirir. İşçi iş parçacığı yazar, arayüz snapshot() ile okur
(ikisi de self.lock altında). Ayarlar self.cfg'den CANLI okunur: Ayarlar sekmesindeki aç/kapa
değişiklikleri takip sürerken hemen etki eder."""
import os, re, json, time, datetime, threading, collections

import numpy as np
import cv2

import core
import detectors
import digits
import sertifika
from itemdb import ItemDB, grade_label, split_grade, MAX_GRADE

MAIN = ("m", "")       # kendi karakterin (adı henüz bilinmiyorsa)
UNREAD = ("o", "?")    # drop satırındaki adı kimseye bağlanamayan droplar: tek satırda toplanır (bkz. Tracker._owner)
UNREAD_NAME = "Okunamayan ad"
SHOT_DIR = os.path.join(core.APP_DIR, "Raporlar", "Goruntuler")
SHOT_SLUG = {"oyun": "oyun", "donma": "donma", "dead": "olum", "dc": "baglanti", "parti": "parti", "genie": "genie", "envanter": "envanter",
             "can": "can", "degerli": "degerli"}


def default_itemdb(path=None):
    return ItemDB.load(path, core.ITEM_VOCAB)      # (esyalar.json yoksa) ilk açılışın yerleşik listesi


class Tracker(object):
    PICKUP_WINDOW = 4.0      # 'Picked up X' sonrası '<ad> got X' bekleme süresi (sn)

    def __init__(self, cfg, emit, itemdb=None):
        self.cfg = cfg
        self.emit = emit              # emit(kind, text, level)
        self.lock = threading.RLock()
        self.names = core.NameBook()
        self.itemdb = itemdb if itemdb is not None else default_itemdb()
        self.itemsb = core.ItemBook(self.itemdb.vocab())
        self.useb = core.ItemBook(self.itemdb.use_vocab())      # 'Using <iksir>' satırları yalnızca bunlarla eşlenir
        # 5.0: mesaj kutusu RENK kipiyle okunur (yazı zeminden rengine göre ayrılır; bkz. detectors.LineReader). Görüntü
        # kayıpsız değilse okuyucu kendiliğinden eski maskeye döner; 'log_color' ayarı kapalıysa hiç kullanılmaz.
        self.log_reader = detectors.LineReader(crop_right=38, color=bool(cfg.get("log_color", True)))
        self.log_reader.on_giveup = self._save_giveup
        self._giveup_t = 0.0
        # Teşhis (4.22): işçinin son turları (başlangıç anı, süre ms, en uzun süren iş, onun süresi) ve yavaş turların
        # özeti (bkz. note_tick). Oturumla sıfırlanmaz: uygulama açıkken biriken, yalnızca teşhis için tutulan kayıttır.
        self.ticks = collections.deque(maxlen=80)
        self.tick_stats = {"n": 0, "slow": 0, "max_ms": 0, "max_job": "", "max_t": 0.0, "last": None}
        self._reader_reset = set()        # bölgesi Kurulum'dan değiştirilen okuyucular (bkz. regions_changed)
        # Tesseract payı (5.0; bkz. _ocr_gate): mesaj kutusu DIŞINDAKİ okumaların Tesseract'ta geçirdiği süre ve en son ne
        # zaman çalıştıkları. Oturumla sıfırlanmaz; işçi bağlamadan (ocr_budget) hiçbir şeyi kısıtlamaz.
        self.ocr_budget = False
        self._ocr = {"log": collections.deque(), "last": {}, "skip": collections.Counter(), "tick": None, "sec": 0.0, "n": 0}
        # Ekran ortası (5.0; bkz. process_alert): t = en son okunduğu an · ocr = okuma sayısı · box = bunların kaçında
        # pencere çerçevesi görünüyordu · skip = pencere görünmediği için okunmayan bakış · miss = çerçeve görünmediği
        # hâlde yazının okunduğu okuma · off = kapıya bu çalışmada güvenilmiyor (her bakışta okunur)
        self._alert = {"t": 0.0, "ocr": 0, "box": 0, "skip": 0, "miss": 0, "off": False}
        self.chat_reader = detectors.LineReader(crop_right=0)
        self.chat_reader.follow_pitch = False                # (bkz. LineReader._pitch: ani aralık değişimi yalnızca mesaj kutusunda izlenir)
        self.hp = detectors.PartyHP()
        self.inv_reader = detectors.InventoryReader()
        self.selfbars = detectors.SelfBars()
        # 4.19 — ikisini de ÇALIŞMA ZAMANI bağlar (runtime.Worker); bağlanmazsa hiçbir dosya yazılmaz (testler):
        self.digits = None                # digits.Shadow: rakam okuyucu (4.20: hazır olduğunda altını ve coin tutarını o okur)
        self.recon_dir = None             # coin sağlamasının ham kaydının yazılacağı klasör (Raporlar/saglama)
        self.log_reader.on_text = self._digits_line
        self.log_reader.pre_text = self._digits_pre
        # 5.0 — satır belleği (bkz. linemem): bellek nesnesini ÇALIŞMA ZAMANI bağlar (runtime.attach_observers); burada
        # yalnızca 'bu satırı kullanıyor muyum' ölçüsü ve gölgede görülen yanılgıların kaydı bağlanır.
        self.log_reader.judge = self._line_kind
        self.log_reader.on_mem_issue = self._mem_issue
        self.mem_dir = None               # gölgede belleğin yanıldığı satırların örnekleri (Raporlar/satir_golge)
        self._mem_n = 0
        self.reset()

    GIVEUP_KEEP = 20                 # hizalama teşhisi: saklanan olay sayısı (olay başına iki küçük PNG)

    TICK_SLOW = 1.0                  # bu kadar saniyeyi aşan tur 'yavaş' sayılır (olağan tur 0,25 sn)
    FILM_SEP = 4                     # filmdeki kareler arasındaki ayraç şeridinin yüksekliği (piksel)

    def note_tick(self, t0, dt, marks):
        """Teşhis (4.22): işçinin bir turu bitti. t0: turun başladığı an · dt: süresi (sn) · marks: [(iş, ms)] turun
        işleri sırasıyla ('yakalama', 'log', 'gold', 'alert', 'izleme' ...).
        İşçi sırayla çalışır: bir iş uzarsa (OCR, disk) mesaj kutusuna o süre boyunca bakılamaz; yoğun akışta kutu
        okuyucunun köprüleyebileceğinden çok kayar ve hizalamadan vazgeçilir. 4.21'e kadar yalnızca SON turun süresi
        tutuluyordu: geçmişe dönük 'o an işçi gecikti mi' sorusu yanıtlanamıyordu."""
        top = max(marks, key=lambda m: m[1]) if marks else ("", 0)
        ms = int(dt * 1000)
        self.ticks.append((round(t0, 2), ms, top[0], int(top[1])))
        ts = self.tick_stats
        ts["n"] += 1
        if dt >= self.TICK_SLOW:
            ts["slow"] += 1
            ts["last"] = [time.strftime("%H:%M:%S", time.localtime(t0)), ms, top[0]]
        if ms > ts["max_ms"]:
            ts["max_ms"], ts["max_job"], ts["max_t"] = ms, top[0], t0

    def tick_summary(self):
        """durum.json için: tur sayısı, yavaş tur sayısı, en uzun tur (süre, en uzun işi, saati), son yavaş tur."""
        ts = self.tick_stats
        return {"sayi": ts["n"], "yavas": ts["slow"], "en_uzun_ms": ts["max_ms"], "en_uzun_is": ts["max_job"],
                "en_uzun_saat": time.strftime("%H:%M:%S", time.localtime(ts["max_t"])) if ts["max_t"] else "",
                "son_yavas": ts["last"]}

    # ------------------------------------------------------------ Tesseract payı (5.0)
    # İşçi tek sıra çalışır: bir iş Tesseract'ı beklerken mesaj kutusuna bakılamaz ve kutu o sırada kayar. Mesaj kutusu
    # dışındaki her şey (ekran ortası yazısı, can sayısı, parti adları, karakter adı, altın, sohbet) bekleyebilir ya da
    # bir sonraki turda okunabilir; kaçan mesaj satırı ise geri gelmez. Bu yüzden o okumaların Tesseract payı sınırlıdır:
    #   * bir turda Tesseract zaten çalıştıysa (mesaj kutusu satırları dahil) öbür okumalar bir sonraki tura kalır;
    #   * son OCR_WIN saniyede bu okumalar sürenin OCR_SHARE'inden fazlasını Tesseract'ta geçirdiyse yenisi başlamaz.
    # Hiçbir okuma sonsuza dek ertelenmez: OCR_STARVE'daki süreyi dolduran okuma yine çalışır (bağlantı koptu / öldü
    # denetimi en geç 8 saniyede bir).
    # Hızlı bilgisayarda (çağrı ~0,1 sn) pay dolmaz: davranış 4.22 ile aynıdır. Zayıf bilgisayarda (çağrı ~0,5 sn;
    # 2.12.2026'daki oturumda turların çoğu 2-5 sn sürmüştü) tur, mesaj kutusu + en çok bir Tesseract çağrısıdır.
    OCR_SHARE = 0.25
    OCR_WIN = 20.0
    OCR_STARVE = {"alert": 8.0, "self": 12.0, "names": 30.0, "hud": 30.0, "gold": 20.0, "chat": 3.0}

    def ocr_tick(self):
        """İşçi her turun başında çağırır: 'bu turda Tesseract çalıştı mı' ölçüsü sıfırlanır ve pay sınırı açılır."""
        self.ocr_budget = True
        self._ocr["tick"] = core.OCR_STATS["launch"]

    def _ocr_gate(self, kind, now=None):
        """Mesaj kutusu dışındaki bir okuma şimdi Tesseract'ı çağırabilir mi? (yukarıdaki kural)"""
        if not self.ocr_budget:
            return True
        now = now or time.time()
        g = self._ocr
        while g["log"] and now - g["log"][0][0] > self.OCR_WIN:
            g["log"].popleft()
        waited = now - g["last"].setdefault(kind, now)        # (ilk kez soran okuma 'aç' sayılmaz: bekleme o an başlar)
        starve = self.OCR_STARVE.get(kind, 15.0)
        if g["tick"] is not None and core.OCR_STATS["launch"] != g["tick"]:
            ok = waited >= 2.0 * starve                       # bu turda Tesseract çalıştı: sıradaki tura
        elif sum(d for _t, d in g["log"]) >= self.OCR_SHARE * self.OCR_WIN:
            ok = waited >= starve                             # pay dolu: yalnızca süresi dolan okuma
        else:
            ok = True
        if not ok:
            g["skip"][kind] += 1
        return ok

    @staticmethod
    def _ocr_mark():
        """Bir okumanın başında: Tesseract sayaçlarının o anki değeri (bkz. _ocr_done)."""
        return core.OCR_STATS["launch"], core.OCR_STATS["sec"]

    def _ocr_done(self, kind, mark):
        """Bir okuma bitti (mark: başındaki _ocr_mark). Tesseract'ı gerçekten çağırdıysa geçen süre paya yazılır
        (sohbet okuyucusu gibi çoğu karede Tesseract'a hiç gitmeyen okumalar payı tüketmez)."""
        now = time.time()
        g = self._ocr
        n, sec = core.OCR_STATS["launch"] - mark[0], max(0.0, core.OCR_STATS["sec"] - mark[1])
        g["last"][kind] = now
        if n > 0:
            g["log"].append((now, sec))
            g["sec"] += sec
            g["n"] += n

    def _ocr_call(self, kind, fn, *args):
        """Paya tabi tek çağrı: izin yoksa fn çağrılmaz ve None döner."""
        if not self._ocr_gate(kind):
            return None
        m = self._ocr_mark()
        try:
            return fn(*args)
        finally:
            self._ocr_done(kind, m)

    def ocr_summary(self, now=None):
        """durum.json için: Tesseract'ın toplam başlatılma sayısı ve süresi, mesaj kutusu dışındaki okumaların son
        OCR_WIN saniyedeki payı (%), pay yüzünden ertelenen okumalar."""
        now = now or time.time()
        g = self._ocr
        used = sum(d for t, d in list(g["log"]) if now - t <= self.OCR_WIN)
        a = self._alert
        return {"baslatma": int(core.OCR_STATS["launch"]), "sure_sn": round(core.OCR_STATS["sec"], 1),
                "diger_okuma_sn": round(g["sec"], 1), "diger_okuma_sayi": g["n"],
                "pay_yuzde": int(round(100.0 * used / self.OCR_WIN)), "ertelenen": dict(g["skip"]),
                # ekran ortası (bkz. process_alert): okuma = Tesseract'la okunan bakış · pencereli = bunların kaçında
                # pencere çerçevesi görünüyordu · atlanan = pencere yok diye okunmayan bakış · kacan = çerçeve
                # görünmediği hâlde yazının okunduğu okuma (0 olmalı) · kapi: 'kapalı' = bu çalışmada her bakışta okunuyor
                "ekran_ortasi": {"okuma": a["ocr"], "pencereli": a["box"], "atlanan": a["skip"], "kacan": a["miss"],
                                 "kapi": "kapalı" if a["off"] else "açık"},
                # adlar (bkz. read_main_name, _names_due): okuma = Tesseract'la okuma · ayni = yazının imzası son
                # okumadakiyle aynı olduğu için okunmayan bakış
                "adlar": {"karakter": {"okuma": self._hud["reads"], "ayni": self._hud["same"]},
                          "parti": {"okuma": self._pn["reads"], "ayni": self._pn["same"]}},
                # kendi can yazın (bkz. process_self): ayni = yazı değişmemişti · sablon = rakam okuyucu okudu ·
                # tesseract = Tesseract okudu
                "can_yazisi": dict(self.me_num)}

    @staticmethod
    def _png(path, img):
        """PNG yazar (cv2.imencode + dosya: klasör adında Türkçe harf olsa da çalışır; cv2.imwrite orada sessizce yazmaz)."""
        ok, buf = cv2.imencode(".png", img)
        if ok:
            with open(path, "wb") as f:
                f.write(buf.tobytes())

    def _save_giveup(self, before, now_frame):
        """Teşhis: mesaj kutusu bir önceki kareyle hizalanamayıp vazgeçildiğinde (o sırada gelen satırlar kaçmış olabilir)
        kutunun son hizalanan karesi ile şimdiki karesi saklanır: Raporlar/teshis_hizalama. Dakikada en çok bir olay,
        en çok GIVEUP_KEEP olay tutulur (eskiler silinir); böylece 'neden hizalanamadı' sonradan görülebilir.
        4.22 — 'kara kutu': iki kare nedeni göstermeye yetmiyordu (aradaki karelerde kutunun kaç satır kaydığı, okumanın
        ne kadar geciktiği bilinmiyordu). Artık ayrıca:
          <damga>_film.png   okuyucunun son kareleri alt alta (en eski üstte; aralarında FILM_SEP piksellik ayraç)
          <damga>_bilgi.json her karenin anı (vazgeçme anına göre saniye), kararı, kayması; işçinin son turlarının süresi
                             ve en uzun süren işi; bölge, arayüz ölçeği, okuyucu sayaçları
        Kareler arası süre uzunsa işçi gecikmiştir (hangi işte olduğu 'turlar'da yazar); kısaysa kutu bir karede çok
        satır kaymış ya da görüntü hizalanamayacak biçimde değişmiştir."""
        t = time.time()
        if t - self._giveup_t < 60:
            return
        self._giveup_t = t
        d = os.path.join(core.APP_DIR, "Raporlar", "teshis_hizalama")
        os.makedirs(d, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        if before is not None:
            self._png(os.path.join(d, stamp + "_once.png"), before)
        self._png(os.path.join(d, stamp + "_simdi.png"), now_frame)
        try:
            self._save_trace(d, stamp, t)
        except Exception:
            pass                                              # teşhis kaydı takibi durdurmaz
        stamps = sorted(set(f[:15] for f in os.listdir(d) if re.match(r"\d{8}_\d{6}_", f)))
        old = set(stamps[:max(0, len(stamps) - self.GIVEUP_KEEP)])
        for f in os.listdir(d):
            if f[:15] in old:
                try:
                    os.remove(os.path.join(d, f))
                except OSError:
                    pass

    def _save_trace(self, d, stamp, t):
        """Vazgeçme anının kara kutusu (bkz. _save_giveup): film + bilgi dosyası."""
        tr = [e for e in self.log_reader.trace if e[1] is not None and e[1].size]
        if tr:
            w = max(e[1].shape[1] for e in tr)
            parts = []
            for i, e in enumerate(tr):
                fr = e[1]
                if fr.shape[1] < w:
                    fr = cv2.copyMakeBorder(fr, 0, 0, 0, w - fr.shape[1], cv2.BORDER_CONSTANT, value=(0, 0, 0))
                parts.append(fr)
                if i < len(tr) - 1:
                    parts.append(np.full((self.FILM_SEP, w, 3), (255, 0, 255), np.uint8))
            self._png(os.path.join(d, stamp + "_film.png"), np.vstack(parts))
        info = {"zaman": datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S"), "surum": core.VERSION,
                "bolge": list((self.cfg.get("regions") or {}).get("log") or []), "olcek": self.cfg.get("ui_scale"),
                "goruntu": list(self.cfg.get("regions_size") or []), "ayrac": self.FILM_SEP,
                "kareler": [{"dt": round(e[0] - t, 3), "durum": e[2], "kayma": e[3], "satir": e[4], "yeni": e[5],
                             "genislik": int(e[1].shape[1]), "yukseklik": int(e[1].shape[0])} for e in tr],
                "turlar": [{"dt": round(a - t, 3), "ms": ms, "is": job, "is_ms": jms} for a, ms, job, jms in list(self.ticks)],
                "tur_ozeti": self.tick_summary(),
                "okuyucu": {k: v for k, v in self.log_reader.stats.items() if k != "last"}}
        with open(os.path.join(d, stamp + "_bilgi.json"), "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)

    # ------------------------------------------------------------ durum
    def reset(self):
        with self.lock:
            self.coins = 0
            self.coin_lines = 0
            self.coin_bad = 0
            self.items = collections.defaultdict(collections.Counter)  # ad anahtarı -> {eşya anahtarı: adet}
            # henüz kişi sayılmayan yeni adlar (aday): yazım kümeleri, bekleyen dropları ve o dropların zamanları
            self._cand = core.Clusters(core._nk)
            self._cand_items = collections.defaultdict(collections.Counter)
            self._cand_ts = collections.defaultdict(list)
            self.names.other.spell.setdefault(UNREAD[1], collections.Counter())
            self.names.other.fixed[UNREAD[1]] = UNREAD_NAME
            self.pending = collections.deque()
            self.recent_got = collections.deque(maxlen=20)
            self.events = []             # [saat, tür, metin, seviye, görüntü_yolu]
            self.shot_requests = []
            # Kendi karakterin (bkz. 'kendi karakterin' bölümü): ekranın sol üstündeki ad satırından okunur; okunamazsa drop
            # satırlarından çıkarılır. main_src: "" bilinmiyor | "drop" | "ekran" (doğrulandı). 5.0'a kadar Ayarlar'da
            # elle yazılan ad da kaynaktı ("ayar": yalnızca eski oturum kayıtlarında görülür); 5.1'de kaldırıldı.
            self.main_key = None
            self.main_src = ""
            self.mains = []              # bu oturumda ekrandan doğrulanmış karakterlerin (hep sana ait) anahtarları
            self.pair = collections.Counter()        # 'Picked up X' + '<ad> got X' eşleşmeleri: ad -> adet (o ad sensin)
            self._last_pick = None                   # son çözülen satır 'Picked up <eşya>' ise (zaman, eşya)
            # half: iki hazırlığın ilki okundu, ikincisi bir sonraki turda (5.0) · sig: adın oturduğu okumadaki yazı imzası
            # (bkz. core.text_sig) · read_t: en son okuma · same: imza aynı olduğu için atlanan okuma sayısı
            self._hud = {"votes": collections.deque(maxlen=5), "raw": {}, "t": 0.0, "fast": True, "reads": 0,
                         "half": None, "sig": None, "read_t": 0.0, "same": 0}
            self._me_missing = None      # kendi adın parti panelinde görünmüyor: ne zamandır
            self._me_warned = False
            self.party_hist = collections.deque(maxlen=128)     # (zaman, okunan kişi sayısı)
            self._party_seen, self._party_last = 0.0, 0         # panelde en son ne zaman / kaç kişilik parti görüldü
            self.ref = 0                 # referans parti sayısı: panelden kendiliğinden belirlenir (bkz. _party_count)
            self.party_now = None
            self._low_since = None
            self.state = {"dc": False, "dead": False, "party_low": False, "game": False,
                          "genie": False, "inv": False, "hp": False, "frozen": False, "selfhp": False, "read": False}
            # mesaj kutusu izlenebiliyor mu (bkz. _read_health): son vazgeçmelerin zamanları, sorunun başı / son
            # vazgeçme, biten sorun dönemlerinin toplam süresi
            self._giveups = collections.deque()
            self._giveups_h = collections.deque()             # son bir saatin vazgeçmeleri (seyrek kayıp; bkz. _read_health)
            self._slow_t = -1e9                               # 'seyrek kayıp' notunun en son yazıldığı an
            self._giveup_n = self.log_reader.stats["giveup"]
            # en alttaki satır bölgenin alt kenarında kesik mi (bkz. _cut_health): sayaç, art arda kesik kare, son an
            self._cut_n, self._cut_run, self._cut_t, self._cut_warned = self.log_reader.stats.get("cut", 0), 0, 0.0, False
            # scroll0 / fail0: son vazgeçme anında okuyucunun 'hizalanan kayma' ve 'hizalama hatası' sayaçları
            self.read = {"since": 0.0, "last": 0.0, "bad_sec": 0.0, "scroll0": 0, "fail0": 0}
            self._flags = {}                 # durum -> onu 'var' sayan kaynaklar (ölüm: "dialog" yazısı, "hp" can 0)
            self._pos = {"dc": 0, "dead": 0}
            self._neg = {"dc": 0, "dead": 0}
            self.genie = collections.OrderedDict()   # kişi anahtarı -> {"stopped", "running", "alarmed"}
            self._inv_t = 0.0
            self._inv_cool = 0.0
            self.party_hp = []
            self._hp_low = {}
            self._hp_alarmed = set()
            # parti paneli adları: okuma zamanı, slot başına oylar, son karar (oylar eşitlenince ad gidip gelmesin)
            # sig: adların oturduğu son okumadaki yazı imzaları (5.0; bkz. _names_due) · read_t: en son okuma · same: imza
            # aynı olduğu için atlanan okuma sayısı · reads: okuma sayısı
            self._pn = {"t": 0.0, "n": 0, "votes": {}, "last": {}, "variant": 0, "sig": None, "read_t": 0.0, "same": 0, "reads": 0}
            # visible: envanter penceresi şu an açık · seen: bu oturumda açık görüldü · checked: bölgeye en az bir kez bakıldı
            # · grid: ızgaranın tutan ayraç çizgileri [dikey, yatay] (5.0; bkz. detectors.InventoryReader.lattice)
            self.inv = {"visible": False, "used": 0, "total": 0, "seen": False, "eta": None, "checked": False, "grid": None}
            self._inv_hist = collections.deque(maxlen=1500)    # (zaman, dolu slot) — dolma tahmini için
            # 5.2 — + seviyesini envanterden okuma (bkz. _grade_scan): son bakıştaki slotlar · yeni dolan slotlar · benim
            # eşleşmeyi bekleyen droplarım · sayaçlar · okunan yeni seviyeler [(eşya, seviye)] (motor fiyatını sorar)
            self._inv_cells = None
            self._inv_empty = []                               # her slot art arda kaç bakıştır boş (bkz. _grade_scan)
            # _inv_since: kesintisiz görünen envanterin İKİNCİ bakışının anı (ondan sonra dolan slot 'yeni' sayılabilir) · son bakış
            self._inv_since, self._inv_last = None, 0.0
            self._inv_gone = []                                # bir slotun BOŞALDIĞI anlar (eşya taşındı / satıldı / bitti)
            self._grade_none = collections.Counter()           # eşya -> envanter görünürken etiketli slot AÇMADAN düşme sayısı
            self._grade_lab = collections.Counter()            # eşya -> etiketli ('+N') slot açtığı drop sayısı
            self._grade_sus = collections.Counter()            # eşya -> şüpheli bulunup YAZILMAYAN etiketli eşleşme sayısı
            self._grade_fills, self._grade_drops = [], []
            self.grade_stats = collections.Counter()
            self.grade_new = []
            self._inv_warned = False
            self.me = {"seen": False, "hp": None, "mp": None, "cur": None, "max": None, "t": 0.0}   # kendi can/mana
            self._hp0 = 0
            self._me_num_t = 0.0
            # can yazısı (5.0; bkz. process_self): son okunan yazının imzası ve değeri · rakam okuyucunun son denendiği an
            self._me_sig, self._me_nums, self._me_tpl_t = None, None, 0.0
            self.me_num = collections.Counter()               # ayni / sablon / tesseract: can yazısı nereden geldi
            self._self_low = None
            self._self_alarmed = False
            self.coin_log = collections.deque(maxlen=80)       # (zaman, tutar): son coin satırları (canlı akış için)
            # diğer parti üyelerine yazılan tahmini coin: kişi anahtarı -> tutar ("" = adı henüz bilinmeyen üyelerin payı)
            self.coin_est = collections.Counter()
            # bu oturumda 'masraf yapmıyor' diye işaretlenen parti üyeleri (kişi anahtarı): parti masrafı tahminine
            # katılmazlar (ör. yalnızca drop'a ortak olan ikinci karakter; bkz. _cost, set_cost_free)
            self.cost_free = set()
            # bu oturumda 'ikinci karakterim' sayılan parti üyeleri (kişi anahtarı): dropları ve tahmini coin payı 'Ben'
            # kazancına yazılır (bkz. _own, set_alt). Ayarlardaki 'my_chars' adları partide görülünce kendiliğinden eklenir
            # (bkz. _sync_alts); _alt_off = bu oturumda elle geri alınanlar (yeniden eklenmez).
            self.alts, self._alt_off = set(), set()
            self.hourly_coin_est = collections.Counter()
            self._inv_src = ""
            self._inv_full_n = 0
            self._inv_hidden_since = None
            self._inv_hidden_logged = False
            self.gold = {"start": None, "now": None, "t": None}
            # (zaman, kişi anahtarı, eşya etiketi). 4.17'ye kadar kişinin o anki GÖRÜNEN ADI yazılıyordu: ad sonradan
            # değişince (karakter adı geç okundu, yazım düzeldi) eski satırlar başka kişi gibi kalıyordu.
            self.drop_log = collections.deque(maxlen=30000)
            self.hourly_coin = collections.Counter()           # saat dilimi -> coin
            self.hourly_mobs = collections.Counter()           # saat dilimi -> kesilen mob (coin satırı)
            self.uses = collections.Counter()                  # kullanılan iksirler: eşya adı -> adet (masraf)
            self.hammers = 0                                   # 'Using Magic Hammer' sayısı (masraf)
            self.coin_b = collections.Counter()                # 10 dakikalık dilim -> coin (kazanç eğilimi çizgisi)
            self.est_b = collections.Counter()                 # 10 dakikalık dilim -> diğer üyelerin tahmini coin'i
            self._snap_key = None                              # snapshot() önbelleği (bkz. snapshot)
            self._hv = 0                                       # 'ağır' veriler (eşya, coin, olay) değişince artar
            self._snap_heavy = None
            self._gold_cand = None
            self._gold_fail = 0                                # art arda Tesseract'la okunamayan / doğrulanamayan altın okuması
            self._gold_ocr_at = 0.0                            # altın için Tesseract'ın en son çağrıldığı an
            self._gold_sig, self._gold_ok, self._gold_read_t = None, False, 0.0     # (bkz. process_gold)
            self._gold_hold = 0.0                              # alan titriyorsa bu ana kadar seyrek okunur
            self._gold_ocr_t, self._gold_ocr_v = None, 0       # Tesseract'ın bekletilen uzak değeri: ilk görüldüğü an, değer
            self._gold_seen = 0.0                              # altın alanı en son ne zaman görüldü (okundu ya da değişmemişti)
            # Coin sağlaması: mesaj kutusundan sayılan coin ile cüzdandaki artış karşılaştırılır (4.19: gözlem; 4.21: satırı
            # okunamayan coin cüzdandaki artıştan EKLENİR, bkz. _recon_fix). wallet = coin'e benzeyen artışlar · counted = o
            # sırada sayılan coin · other = büyük artışlar (NPC satışı, takas) · spent = azalışlar · n = coin'e benzeyen
            # artış sayısı · fix = sağlamadan eklenen coin (net) · fix_n = ekleme sayısı (net) · over = satırı sayılıp
            # cüzdanda karşılığı görülmeyen coin (sayımdan DÜŞÜLMEZ)
            self.recon = {"wallet": 0, "counted": 0, "other": 0, "spent": 0, "n": 0, "fix": 0, "fix_n": 0, "over": 0}
            # 5.0 — envanterin KAPALI kaldığı aralıklar (bkz. _recon_gap): n = kaç kez · sec = toplam süre · wallet = o
            # sürelerde cüzdandaki net değişim · counted = o sürelerde satırlardan sayılan coin. Sayımı değiştirmez.
            self.recon_gaps = {"n": 0, "sec": 0.0, "wallet": 0, "counted": 0}
            self._gap_closed = False                           # son altın görülmesinden beri envanter kapalı görüldü mü
            self._recon_pend = 0                               # son altın görülmesinden beri sayılan coin
            self._recon_last, self._recon_shown = (0, 0.0), 0  # (fark, ne zamandır bu değerde) · arayüzde gösterilen fark
            self._recon_base = 0                               # adımlanmış son oturmuş fark (bkz. _recon_fix)
            self._recon_open, self._recon_done, self._recon_wrote = [], [], []   # adaylar · eklenenler · 'fazla' yazılanlar
            self._recon_ctx = 0.0                              # coin'e benzeyen son cüzdan artışının anı
            self._recon_adds, self._recon_warn_t = [], 0.0     # son eklemelerin anları · son uyarının anı
            self.recon_log = collections.deque(maxlen=40)      # (an, tutar): sağlamadan eklenen coin (canlı akış için)
            self._recon_buf = []
            self._recon_t = 0.0
            self._recon_file = None
            self.paused = False
            self.paused_total = 0.0
            self._pause_t = None
            self.started = time.time()
            self.ended = None
            self.version = 0
            self.dbg = {"ticks": 0, "ms": 0, "rows": 0, "blue": 0, "ocr": 0, "last": "",
                        "align_fail": 0, "giveup": 0, "party": -1, "stage": "-", "errors": 0, "warn": "", "source": "-",
                        "chat": 0}

    # ------------------------------------------------- oturuma devam (4.17)
    STATE_V = 2
    STATE_OK = (2,)                  # okunabilen kayıt biçimleri (4.17'nin '1' biçimi 5.1'de bırakıldı: öyle bir kayıt kalmadı)
    # Oturumun SONUÇLARI: sayaçlar, akış, olaylar, süre. Anlık durumlar (can barı, envanter, süren uyarılar, okuyucunun
    # hafızası) kaydedilmez: uygulama kapalıyken oyun değişmiştir; devam edince yeniden okunur.
    _STATE_KEYS = ("coins", "coin_lines", "coin_bad", "events", "main_key", "main_src", "mains", "pair", "ref",
                   "coin_log", "coin_est", "hourly_coin_est", "hourly_coin", "hourly_mobs", "coin_b", "est_b", "gold",
                   "drop_log", "uses", "hammers", "paused_total", "started", "recon", "recon_log", "recon_gaps",
                   "grade_stats", "_grade_none", "_grade_lab", "_grade_sus")

    def dump_state(self):
        """Oturumu kaldığı yerden sürdürmek için gereken her şey (bkz. load_state). Yalnızca yalın türler içerir
        (sözlük, liste, demet, sayı, metin): dosyaya yazılır ve sürümler arasında taşınabilir."""
        def plain(v):
            if isinstance(v, collections.deque):
                return list(v)
            if isinstance(v, dict):                           # Counter / OrderedDict de
                return dict(v)
            if isinstance(v, list):
                return [list(e) if isinstance(e, list) else e for e in v]
            return v

        def cl(c):
            return {"spell": [(k, dict(v)) for k, v in c.spell.items()], "fixed": dict(c.fixed)}

        with self.lock:
            d = {k: plain(getattr(self, k)) for k in self._STATE_KEYS}
            d["items"] = {nk: dict(c) for nk, c in self.items.items() if c}
            d["cost_free"] = sorted(self.cost_free, key=repr)    # masraf yapmıyor sayılan üyeler (5.1)
            d["alts"] = sorted(self.alts, key=repr)              # 'ikinci karakterim' sayılan üyeler (5.1)
            d["cand_items"] = {k: dict(c) for k, c in self._cand_items.items() if c}
            d["cand_ts"] = {k: list(v) for k, v in self._cand_ts.items() if v}
            d["names"] = {"party": cl(self.names.party), "other": cl(self.names.other),
                          "soft": sorted(self.names.soft)}
            d["unk"], d["cand"] = cl(self.itemsb.unk), cl(self._cand)
            d["read_bad"], d["gaps"] = self.read_bad_seconds(), self.log_reader.gaps
            return {"v": self.STATE_V, "app": core.VERSION, "saved": time.time(), "paused": bool(self.paused),
                    "pause_t": self._pause_t, "data": d}

    def load_state(self, st, now=None, note=True):
        """dump_state() ile kaydedilmiş oturumu bu (yeni kurulmuş) takipçiye yükler; takip kaldığı yerden sürer.
        Kayıttan 'now'a kadar geçen süre (uygulamanın kapalı kaldığı süre; oturum duraklatılmışken kaydedildiyse
        duraklatma anından beri) DURAKLATMA sayılır: oturumun süresi ve saatlik hızlar bozulmaz.
        note: olaylara 'oturuma devam edildi' satırı yazılsın. Dönüş: duraklatma sayılan süre (sn)."""
        now = now or time.time()
        d = dict(st["data"])

        def put(c, s):
            c.spell = collections.OrderedDict((k, collections.Counter(v)) for k, v in s["spell"])
            c.fixed = dict(s["fixed"])

        def nk(v):                                           # kişi anahtarı: ('p' | 'o' | 'm', ad) ya da "" (bilinmeyen pay)
            return tuple(v) if isinstance(v, (list, tuple)) else v

        with self.lock:
            for k in self._STATE_KEYS:
                if k not in d:
                    continue
                cur, v = getattr(self, k), d[k]
                if k == "drop_log":
                    v = collections.deque(((e[0], nk(e[1]), e[2]) for e in v), maxlen=cur.maxlen)
                elif k in ("coin_est", "pair"):
                    v = collections.Counter({nk(a): b for a, b in dict(v).items()})
                elif isinstance(cur, collections.deque):
                    v = collections.deque((tuple(e) for e in v), maxlen=cur.maxlen)
                elif isinstance(cur, collections.Counter):
                    v = collections.Counter(v)
                elif k == "events":
                    v = [list(e) for e in v]
                elif k == "main_key":
                    v = tuple(v) if v is not None else None
                elif k == "mains":
                    v = [tuple(e) for e in v]
                setattr(self, k, v)
            self.items = collections.defaultdict(collections.Counter)
            for a, c in (d.get("items") or {}).items():
                self.items[nk(a)] = collections.Counter(c)
            self.cost_free = set(nk(k) for k in (d.get("cost_free") or ()))     # (5.0 ve öncesinin kayıtlarında yok)
            self.alts, self._alt_off = set(nk(k) for k in (d.get("alts") or ())), set()
            self._cand_items = collections.defaultdict(collections.Counter)
            for k, c in (d.get("cand_items") or {}).items():
                self._cand_items[k] = collections.Counter(c)
            self._cand_ts = collections.defaultdict(list)
            for k, v in (d.get("cand_ts") or {}).items():
                self._cand_ts[k] = list(v)
            nm = d.get("names") or {}
            if nm:
                put(self.names.party, nm["party"])
                put(self.names.other, nm["other"])
                self.names.soft = set(nm.get("soft") or ()) & set(self.names.party.spell)
            self.names.other.spell.setdefault(UNREAD[1], collections.Counter())
            self.names.other.fixed[UNREAD[1]] = UNREAD_NAME
            if d.get("unk"):
                put(self.itemsb.unk, d["unk"])
            if d.get("cand"):
                put(self._cand, d["cand"])
            self.read["bad_sec"] = float(d.get("read_bad") or 0.0)
            self.log_reader.gaps = int(d.get("gaps") or 0)
            r = d.get("recon") if isinstance(d.get("recon"), dict) else {}        # (4.18 kayıtlarında yok)
            self.recon = {k: int(r.get(k) or 0) for k in ("wallet", "counted", "other", "spent", "n", "fix", "fix_n", "over")}
            g = d.get("recon_gaps") if isinstance(d.get("recon_gaps"), dict) else {}       # (4.22 ve öncesinin kayıtlarında yok)
            self.recon_gaps = {"n": int(g.get("n") or 0), "sec": float(g.get("sec") or 0.0),
                               "wallet": int(g.get("wallet") or 0), "counted": int(g.get("counted") or 0)}
            self._recon_shown = self.recon["wallet"] - self.recon["counted"]
            self._recon_last = (self._recon_shown, 0.0)
            self._recon_base = self._recon_shown             # kayıttaki fark yeniden adımlanmaz (eski fark sonradan eklenmez)
            self._recon_open, self._recon_done, self._recon_wrote = [], [], []
            base = st.get("pause_t") if st.get("paused") and st.get("pause_t") else st.get("saved") or now
            gap = max(0.0, now - base)
            self.paused_total += gap
            self.paused, self._pause_t, self.ended = False, None, None
            self._snap_key = None
            self._dirty()
            self.update_itemdb(self.itemdb)                  # liste bu arada değiştiyse tanınmayan sayımlar yeni adlara
            if note:
                self.log("devam", "Oturuma kaldığı yerden devam ediliyor (%s ara verildi; bu süre duraklatma sayıldı)"
                         % core.fmt_dur(gap))
            return gap

    def pause(self):
        with self.lock:
            if not self.paused:
                self.paused, self._pause_t = True, time.time()
                self._recon_row("p", 1, self._pause_t)
                self._gold_seen = 0.0                    # duraklamada cüzdan izlenmez: aradaki değişim sağlamaya katılmaz
                self.log("bilgi", "Takip duraklatıldı")

    def resume(self):
        with self.lock:
            if self.paused:
                d = time.time() - (self._pause_t or time.time())
                self.paused_total += d
                self.paused, self._pause_t = False, None
                self._recon_row("p", 0, time.time())
                for g in self.genie.values():           # Genie sayacı duraklamada ilerlemesin
                    if g["stopped"]:
                        g["stopped"] += d
                for k in list(self._hp_low):
                    self._hp_low[k] += d
                # duraklamadayken akan satırlar sayılmasın, parti geçmişi yeniden başlasın
                self.log_reader.reset()
                self.chat_reader.reset()
                self.party_hist.clear()
                self.pending.clear()
                self._inv_full_n = 0
                self._inv_cells = None                        # (5.2) duraklamada dolan slot 'yeni drop' sayılmasın: taze bakış
                self.log("bilgi", "Takip devam ediyor")

    def active_seconds(self, now=None):
        now = now or self.ended or time.time()
        p = self.paused_total + ((now - self._pause_t) if self.paused and self._pause_t else 0)
        return max(0, int(now - self.started - p))

    def _disp(self, nk):
        """Kişi anahtarının görünen adı (kilit altında çağrılır)."""
        if nk == MAIN or (nk is not None and nk == self.main_key):
            return self.main_display()
        return self.names.display(nk)

    def _mine(self):
        """'Sen' sayılan kişi anahtarları: şimdiki karakterin, adı bilinmezken sana yazılanlar (MAIN) ve bu oturumda
        ekrandan doğrulanmış önceki karakterlerin (oturum sürerken karakter değiştirdiysen ikisi de senindir)."""
        return {MAIN, self.main_key} | set(self.mains)

    def _my_chars(self):
        """Ayarlarda kayıtlı 'karakterlerim' (my_chars), karşılaştırma anahtarıyla."""
        return set(k for k in (core._nk(x) for x in str(self.cfg.get("my_chars") or "").split(",")) if k)

    def _sync_alts(self):
        """Ayarlarda kayıtlı ikinci karakterlerinden şu an parti panelinde görülenleri bu oturumda da 'benim' sayar
        (kilit altında). Dönüş: yeni üye işaretlendi mi."""
        want = self._my_chars()
        if not want:
            return False
        mine, added = self._mine(), []
        for m in self.party_hp:
            k = m.get("key")
            if k is None or k == UNREAD or k in mine or k in self.alts or k in self._alt_off:
                continue
            if core._nk(self._disp(k)) in want:
                self.alts.add(k)
                added.append(self._disp(k))
        if added:
            self.log("bilgi", "İkinci karakterin tanındı: %s (dropları ve coin payı senin kazancına yazılıyor)" % ", ".join(added))
            self._dirty()
        return bool(added)

    def _own(self):
        """Kazancı 'senin' sayılan kişi anahtarları: _mine() + 'ikinci karakterim' işaretli parti üyeleri (kilit altında).
        (_mine() yalnızca bu bilgisayardaki karakter(ler)indir: coin satırları, panel 'sen' satırı ona göre işlenir.)"""
        self._sync_alts()
        mine = self._mine()
        return mine | set(k for k in self.alts if k not in mine)

    def set_alt(self, disp, on):
        """'disp' adlı parti üyesini 'ikinci karakterim' sayar (on) ya da işareti kaldırır: dropları ve tahmini coin
        payı 'Ben' kazancına girer / çıkar. Sayım değişmez; yalnızca kime yazıldığı. Kendi karakterin ve adı okunamayan
        üyeler işaretlenemez. Dönüş: işaret değişti mi."""
        with self.lock:
            key = self.names.find(str(disp or ""))
            if key is None or key == UNREAD or key in self._mine():
                return False
            if bool(on) == (key in self.alts):
                return False
            if on:
                self.alts.add(key)
                self._alt_off.discard(key)
            else:
                self.alts.discard(key)
                self._alt_off.add(key)
            self._dirty()
            return True

    def _move_person(self, src, dst):
        """src kişisinin bütün sayımlarını dst'ye taşır: eşyalar, zaman akışı, tahmini coin, eşleşme sayacı (kilit altında)."""
        if src in self.items:
            self.items[dst].update(self.items.pop(src))
        if any(w == src for _t, w, _l in self.drop_log):
            self.drop_log = collections.deque(((t, dst if w == src else w, l) for t, w, l in self.drop_log),
                                              maxlen=self.drop_log.maxlen)     # (maxlen korunur)
        for ctr in (self.coin_est, self.pair):
            if src in ctr:
                ctr[dst] += ctr.pop(src)
        if src in self.genie:
            self.genie.setdefault(dst, self.genie.pop(src))
        self.mains = [dst if k == src else k for k in self.mains]
        if src in self.cost_free:                             # 'masraf yapmıyor' işareti kişiyle birlikte taşınır
            self.cost_free.discard(src)
            self.cost_free.add(dst)
        if src in self.alts:                                  # 'ikinci karakterim' işareti de
            self.alts.discard(src)
            if dst not in self._mine():
                self.alts.add(dst)

    def merge_names(self, src_disp, dst_disp):
        """Drop listesinde 'Bu kişi aslında X': src'nin tüm droplarını dst'ye taşır ve yazımını öğrenir."""
        with self.lock:
            src = self.main_key if src_disp == self.main_display() and self.main_key else self.names.find(src_disp)
            dst = self.main_key if dst_disp == self.main_display() and self.main_key else self.names.find(dst_disp)
            if src is None or dst is None or src == dst or dst == UNREAD:
                return False
            self._move_person(src, dst)
            if src == UNREAD:                   # 'Okunamayan ad' bir yazım değildir: öğrenilmez; bekleyen adaylar da kapanır
                self._cand = core.Clusters(core._nk)
                self._cand_items.clear()
                self._cand_ts.clear()
            else:
                self.names.merge(src, dst)
            if src == self.main_key:            # kendi adın yanlış okunmuş bir yazımdı: asıl kişi sensin
                self.main_key = dst
            if dst == self.main_key:
                self._uncredit(dst)             # kendine tahmini coin yazılmaz
            self._pn.update(votes={}, last={}, t=0.0)       # paneldeki oylar eski anahtarı gösteriyor olabilir
            self._dirty()
            self.log("bilgi", "'%s' → '%s' olarak birleştirildi" % (src_disp, dst_disp))
            return True

    def set_grade(self, ts, who, label, level):
        """Bir dropun + seviyesini işaretler (oyun mesajında seviye yazmaz; işaretlenmeyen drop eşyanın varsayılan
        seviyesinde sayılır: çoğu eşyada +1, takılarda +0). Drop, 'Ad (+N)' etiketine taşınır (varsayılan seviye:
        ekisiz 'Ad'); fiyatı itemdb.price(etiket)'tir. Dönüş: yeni etiket.
        ts / who / label: akıştaki dropun zamanı, kişisi ve o anki etiketi."""
        with self.lock:
            level = int(level)
            if not 0 <= level <= MAX_GRADE:
                raise ValueError("+ seviyesi 0 ile %d arasında olmalı" % MAX_GRADE)
            base, _old = self.itemdb.resolve(label)
            if base not in self.itemdb.items:
                raise ValueError("Önce eşyayı listeye ekle: %s" % label)
            new = grade_label(base, level, self.itemdb.base_grade(base))
            idx = next((i for i in range(len(self.drop_log) - 1, -1, -1)
                        if abs(self.drop_log[i][0] - float(ts)) < 1e-3 and self.drop_log[i][2] == label
                        and self._disp(self.drop_log[i][1]) == who), None)
            if idx is None:
                raise ValueError("Bu drop bulunamadı (liste yenilenmiş olabilir); yeniden dene.")
            if new == label:
                return new
            nk = self.drop_log[idx][1]
            if self.items.get(nk, {}).get(("v", label), 0) <= 0:      # (aynı görünen adı taşıyan başka anahtar)
                nk = next((k for k in self.items if self.items[k].get(("v", label), 0) > 0 and self._disp(k) == who), None)
            if nk is None:
                raise ValueError("Bu drop sayımda bulunamadı.")
            ctr = self.items[nk]
            ctr[("v", label)] -= 1
            if ctr[("v", label)] <= 0:
                del ctr[("v", label)]
            ctr[("v", new)] += 1
            self.drop_log[idx] = (self.drop_log[idx][0], self.drop_log[idx][1], new)
            self._dirty()
            return new

    GOLD_RECHECK = 20.0              # değişmeyen altın alanı en geç bu kadar sn'de bir yeniden okunur
    GOLD_OCR_JUMP = 50000            # okuyucu hazırken okuyamadığı görüntüde Tesseract'ın bundan büyük sıçraması bekletilir
    GOLD_OCR_WAIT = 60.0             # ... aynı değer bu kadar sn boyunca okunmaya devam ederse kabul edilir
    GOLD_RETRY = 2.0                 # okunamayan alan (örtülü / envanter kapalı) bu kadar sn sonra yeniden denenir
    GOLD_SEEN_GAP = 10.0             # altın bu kadar sn'dir görülmüyorsa aradaki değişim sağlamaya katılmaz
    GOLD_RETRY_MAX = 60.0            # art arda okunamayan alan en seyrek bu aralıkla denenir

    def _gold_wait(self):
        """Tesseract'la art arda okunamayan / doğrulanamayan altın alanı bir sonraki denemeden önce ne kadar bekletilir:
        ilk başarısızlıkta beklenmez (ilk değer ikinci bakışta doğrulanır), sonra 2, 4, 8 ... en çok GOLD_RETRY_MAX sn."""
        n = self._gold_fail
        return 0.0 if n <= 1 else min(self.GOLD_RETRY_MAX, self.GOLD_RETRY * (2 ** (n - 2)))

    def process_gold(self, frame):
        """Envanterdeki altını okur: net bakiye değişimi = şimdi - başlangıç (harcamalar dahil).

        4.19: alanın görüntüsü son okumadan beri DEĞİŞMEDİYSE Tesseract çağrılmaz. 4.18'e kadar altın ~2 sn'de bir, her
        seferinde üç Tesseract süreciyle (~270 ms) okunuyordu: saatte 8-10 dakikalık işlemci süresi ve OCR yükünün en
        büyük kalemi; oysa altın yalnızca coin toplanınca değişir. Artık alan sık denetlenir (çalışma zamanı her iki turda
        bir çağırır) ama yalnızca değişince okunur: hem yük azalır hem her coin toplama ayrı ayrı görülür (coin sağlaması).

        4.20: alana HER tur bakılır ve altın ÖNCE rakam okuyucudan (şablonlar, ~2 ms) okunur; okuyucu hazır değilse ya da
        bu görüntüden emin değilse Tesseract okur ve okuyucu ondan öğrenir (bkz. digits.Shadow). Gerçek oturumda (ölçek
        1.0, altın 86x.xxx) Tesseract baştaki 8'leri düşürüyordu: 129 okumanın 12'si yanlıştı ve aynı görüntü hep aynı
        yanlışı verdiği için 'iki kez aynı okunmalı' kuralı da tutmuyordu; 'Altın net' bir an çöküyor, sağlamada sahte
        harcama birikiyordu.
        Okuyucu hazırken bir görüntüyü OKUYAMIYORSA alan olağan dışıdır (üstü örtülü, yarım çizilmiş): o anda
        Tesseract'ın okuduğu, son değerden UZAK değer (GOLD_OCR_JUMP) hemen kabul edilmez. Okuyucu yeniden okuyunca
        onun değeri geçer; okuyucu GOLD_OCR_WAIT boyunca hiç okuyamaz ve Tesseract aynı değeri okumayı sürdürürse
        (gerçekten yeni bir yazı biçimi) Tesseract'ın değeri kabul edilir ve okuyucu ondan öğrenir.

        5.0: envanter penceresi AÇIK DEĞİLSE alana hiç bakılmaz (orada oyun dünyası vardır). 4.22'ye kadar yalnızca
        'envanter bu oturumda görüldüyse ve şimdi görünmüyorsa' atlanıyordu, 'görünüyor' kararı da koyu sahnede
        yanılıyordu: kapalı envanterde her tur üç Tesseract süreci başlatılıyordu (bkz. detectors.InventoryReader).
        Açıkken okunamayan / değeri doğrulanamayan alan da giderek SEYREK denenir (2 sn, 4, 8 ... en çok 60 sn):
        4.22'de yeniden deneme aralığı 2 sn'ydi; turun kendisi 2 sn'yi aşınca (zayıf bilgisayar) her tur deneniyordu.
        Tesseract'a düşen okuma, mesaj kutusu dışındaki okumaların ortak payına tabidir (bkz. _ocr_gate)."""
        if not self.on("gold_enabled"):
            return
        if self.inv.get("checked") and not self.inv.get("visible"):
            return
        now = time.time()
        try:
            sig = (digits.ink_map(frame, inner=True) > 0.5).tobytes()    # (kesitin ucundaki komşu çerçeve imzaya girmez)
        except Exception:
            sig = None
        if sig is not None and sig == self._gold_sig and self._gold_ok and now - self._gold_read_t < self.GOLD_RECHECK:
            with self.lock:
                self._recon_seen(now)
            return
        if (self._gold_sig is None or now < self._gold_hold) and now - self._gold_read_t < self.GOLD_RETRY:
            return        # az önce okunamadı (alan örtülü / envanter kapalı) ya da alan titriyor: eski sıklıkla yetin
        d = self.digits
        # 4.20: önce şablonlar (denetim okuması Tesseract'tır: payı doluysa o seferlik atlanır)
        v = d.read_gold(frame, lambda fr: self._ocr_call("gold", core.read_gold, fr)) if d is not None else None
        tpl = v is not None
        if not tpl:
            if now - self._gold_ocr_at < self._gold_wait():
                return        # Tesseract art arda okuyamadı: seyrek denenir (şablon her bakışta yeniden denenir: ~2 ms)
            if not self._ocr_gate("gold", now):
                return                                        # Tesseract payı dolu: bir sonraki turda yeniden bakılır
            self._gold_ocr_at = now
            m = self._ocr_mark()
            try:
                v = core.read_gold(frame)
            finally:
                self._ocr_done("gold", m)
        self._gold_read_t = now
        if v is None:
            self._gold_sig = None
            self._gold_fail += 1
            return
        with self.lock:
            last = self.gold["now"]
            prev = self._gold_cand
            # tek okumaya güvenme: ilk değer ve büyük sıçramalar iki kez üst üste aynı okunmalı
            ok = (self._gold_cand is not None and abs(v - self._gold_cand) <= max(2000, self._gold_cand // 200)) \
                or (last is not None and abs(v - last) <= 300000)
            if tpl:
                self._gold_hold, self._gold_ocr_t = 0.0, None  # şablon okuyor: seyreltmeye / bekletmeye gerek yok
            elif ok and d is not None and d.primary and d.trusted("gold") \
                    and (last is None or abs(v - last) > self.GOLD_OCR_JUMP):
                if self._gold_ocr_t is None or abs(v - self._gold_ocr_v) > max(2000, self._gold_ocr_v // 200):
                    self._gold_ocr_t = now                    # yeni aday: beklemeye başla
                self._gold_ocr_v = v
                if now - self._gold_ocr_t < self.GOLD_OCR_WAIT:
                    ok = False
                    self._gold_hold = now + 30.0              # (bu arada alan seyrek denenir: her bakış üç Tesseract süreci)
                else:
                    self._gold_ocr_t = None
            elif ok:
                self._gold_ocr_t = None
            self._gold_cand = v
            if ok and not tpl and v == last and self._gold_ok and sig != self._gold_sig:
                # Görüntü değişti ama değer aynı: alan titriyor (parazit, üstünden geçen imleç). Her bakışta üç Tesseract
                # süreci başlatmak 4.18'den DAHA ağır olurdu; bir süre eski sıklığa (GOLD_RETRY) dönülür.
                self._gold_hold = now + 30.0
            self._gold_sig, self._gold_ok = sig, bool(ok)
            # 5.0: Tesseract'ın okuduğu, doğrulanmayan ve bir önceki okumayla da TUTMAYAN değer 'başarısız' sayılır (alanda
            # sayı yok, her bakışta başka bir şey okunuyor). İlk değer bir sonraki bakışta doğrulanır, uzak ama tutarlı
            # değer GOLD_OCR_WAIT boyunca bekletilir: bunlar başarısızlık değildir. (bkz. _gold_wait)
            if tpl or ok:
                self._gold_fail = 0
            elif prev is None or abs(v - prev) > max(2000, prev // 200):
                self._gold_fail += 1
            if not ok:
                return
            if self.gold["start"] is None:
                self.gold["start"] = v
            self._recon_seen(now, last, v)
            self.gold["now"], self.gold["t"] = v, now
            self.version += 1
        if d is not None and not tpl:
            d.gold(frame, v)                                  # Tesseract okudu: karşılaştır ve öğren

    # ------------------------------------------------------------ coin sağlaması (4.19: gözlem)
    # Topladığın her coin cüzdanını aynı tutarda artırır. Mesaj kutusundan sayılan coin ile cüzdandaki artış bu yüzden
    # birbirinin sağlamasıdır: tutar yanlış okunduysa ya da satır hiç okunamadıysa ikisi tutmaz. 4.19'da bu yalnızca
    # ÖLÇÜLÜR ve gösterilir (sayım değişmez): NPC satışı / harcama gibi coin olmayan değişimlerin gerçek oyunda nasıl
    # ayrıştığını görmek için ham kayıt da tutulur (Raporlar/saglama/<oturum>.csv: zaman, tür, değer).
    RECON_COIN_GAP = 20.0            # cüzdandaki artışın 'coin' sayılması için bu kadar sn içinde bir toplama (satır / artış) olmalı

    def _recon_row(self, kind, value, now):
        """Ham kayıt satırı: c = sayılan coin satırı · g = altının yeni değeri · i = envanterdeki dolu slot ·
        p = duraklatma (1) / devam (0). Klasör bağlı değilse (testler) tutulmaz."""
        if self.recon_dir:
            self._recon_buf.append("%.2f,%s,%d" % (now, kind, int(value)))

    def _recon_coin(self, amount, now):
        """Bir coin satırı sayıldı (kilit altında). Sağlamaya, altın bir SONRAKİ kez görülünce katılır (bkz. _recon_seen):
        böylece envanter kapanınca sayılan satırlar, karşılığı görülemeyeceği için sağlamaya girmez."""
        self._recon_row("c", amount, now)
        self._recon_pend += int(amount)

    def _recon_seen(self, now, last=None, v=None):
        """Altın alanı görüldü (kilit altında): okundu (last -> v) ya da görüntüsü değişmemişti (v yok). İki görülme
        arasındaki sayılan coin ile cüzdandaki değişim sağlamaya birlikte katılır; arada altın uzun süre görünmediyse
        (envanter kapalıydı, duraklatılmıştı) o aralıkta ne olduğu bilinmez: ikisi de katılmaz."""
        seen, self._gold_seen = self._gold_seen, now
        pend, self._recon_pend = self._recon_pend, 0
        changed = v is not None and last is not None and v != last
        if changed:
            self._recon_row("g", v, now)
        if now - seen <= self.GOLD_SEEN_GAP:
            r = self.recon
            r["counted"] += pend
            d = (v - last) if changed else 0
            if d < 0:
                r["spent"] += -d
            elif d > 0:
                # Coin'e benzeyen artış: yakın zamanda coin toplanıyor VE tutar birkaç toplamanın toplamını aşmıyor
                # (iki bakış arasında birkaç kutu birden toplanmış olabilir: o aralıkta sayılan coin de ölçüdür).
                # 4.21 (artık bu artışlar sayıma eklenebiliyor; satırı kaçan toplama 'diğer' sayılıp kaybolmasın):
                #  * 'yakın zamanda coin toplanıyor' yalnızca okunan satıra bakmaz: coin'e benzeyen bir önceki ARTIŞ da sayılır
                #    (satırlar art arda kaçıyorsa bağlam kopmasın);
                #  * son coin satırlarında görülmüş bir tutarın AYNISI (742, 760...) ne zaman gelirse gelsin coin'dir:
                #    moblar hep aynı tutarları düşürür (bir oturumda ~20 ayrı tutar); seyrek toplamada ya da uygulama yeniden
                #    açıldıktan sonraki ilk toplamada satır kaçarsa da tamamlanır.
                # (Süreyi uzatmak / 'toplama büyüklüğündeki her artış' demek denendi ve alınmadı: farm bittikten bir iki
                # dakika sonra yapılan küçük bir satış coin sayılırdı.)
                amounts = [a for _t, a in self.coin_log]
                recent = [a for t, a in self.coin_log if now - t <= 300] or amounts[-10:]
                ctx = max(self.coin_log[-1][0] if self.coin_log else 0.0, self._recon_ctx)     # son toplamanın (satır / artış) anı
                farming = now - ctx <= self.RECON_COIN_GAP
                if (farming and recent and d <= max(3000, 4 * max(recent), 2 * pend)) or d in amounts:
                    r["wallet"] += d
                    r["n"] += 1
                    self._recon_ctx = now
                else:
                    r["other"] += d
        elif seen > 0:
            self._recon_gap(now, seen, pend, self.gold["now"] if last is None else last, self.gold["now"] if v is None else v)
        self._recon_mark(now)

    GAP_MIN = 60.0                   # bundan kısa süren kapanmalar (onay kutusu, kısa bir pencere) ayrıca bildirilmez

    def _recon_gap(self, now, seen, pend, last, v):
        """Altın uzun bir aradan sonra yeniden görüldü (kilit altında): envanter KAPALIYDI. O sürede cüzdandaki değişim
        ile satırlardan sayılan coin karşılaştırılır ve bildirilir; sayıma DOKUNULMAZ (arada satış ya da harcama yapılmış
        olabilir: hangisi olduğu bilinemez). AFK farmda Genie, Transformation Scroll basınca envanteri kapatır; pencere
        kapalıyken coin ve drop mesaj kutusundan sayılmaya devam eder, bu karşılaştırma o sayımın sağlamasıdır.
        (Duraklatma da aradır ama orada satır sayılmaz: pause() 'en son görülme'yi sıfırlar, buraya gelinmez.)"""
        dur = now - seen
        if dur < self.GAP_MIN or last is None or v is None:
            return
        d = int(v) - int(last)
        g = self.recon_gaps
        g["n"] += 1
        g["sec"] += dur
        g["wallet"] += d
        g["counted"] += int(pend)
        diff = d - int(pend)
        recent = [a for _t, a in self.coin_log][-20:]
        big = diff > max(3000, 4 * max(recent) if recent else 0, 0.05 * max(d, 0))
        closed, self._gap_closed = self._gap_closed, False     # arada envanter kapalı görüldü mü (yoksa alan örtülüydü)
        msg = "%s: o sürede cüzdan %s%s, satırlardan sayılan coin %s" % (
            ("Envanter yeniden açıldı (%s kapalıydı)" if closed else "Altın yeniden okundu (%s okunamadı)") % core.fmt_dur(dur),
            "+" if d >= 0 else "−", core.fmt_int(abs(d)), core.fmt_int(pend))
        if big:
            msg += (" · fark +%s: arada satış yapmadıysan bu kadar coin'in satırı okunamadı (drop satırları da kaçmış "
                    "olabilir)" % core.fmt_int(diff))
        self.log("envanter", msg, "warn" if big else "info")
        self._dirty()

    RECON_SETTLE = 3.0               # fark bu kadar sn değişmeden kalınca 'gösterilen fark' olur

    def _recon_mark(self, now):
        """Arayüzde gösterilen fark, ancak birkaç saniye DEĞİŞMEDEN kalan farktır (kilit altında). Altın bazen coin
        satırından bir kare önce ya da sonra değişir: o kısa sürede fark bir toplama kadar oynar, sonra kapanır;
        gösterge her toplamada yanıp sönmesin."""
        d = self.recon["wallet"] - self.recon["counted"]
        if d != self._recon_last[0]:
            self._recon_last = (d, now)
        elif now - self._recon_last[1] >= self.RECON_SETTLE:
            self._recon_shown = d

    RECON_ADD_AFTER = 20.0           # oturmuş fark bu kadar sn artmış kalırsa (satırı gelmezse) tutar coin'e eklenir
    RECON_LATE = 180.0               # eklenen tutarın satırı bu kadar sn içinde gelirse ekleme geri alınır
    RECON_WARN_N, RECON_WARN_WIN = 3, 300.0      # bu kadar sn içinde bu kadar ekleme: 'coin satırları okunamıyor' uyarısı

    def _recon_fix(self, now, force=False):
        """4.21 — sağlama sayımı DÜZELTİR (kilit altında; her turda check_timers çağırır; 'recon_fix' ayarı).

        Cüzdan, görünürken, coin'in gerçeğidir: her toplama onu satırdaki tutar kadar artırır. Mesaj kutusu satırı
        okunamazsa (bölge satırı kesiyor, kutunun üstü örtülü, hizalama kaçtı) coin eksik sayılır; 1.12.2026'daki oturumda
        bölge hatası yüzünden 25 dakikada 217.000 coin'in 83.000'i böyle kaçtı ve ancak ekrana bakınca fark edildi.

        Kural (o oturumun ve iki temiz oturumun ham kayıtlarıyla benzetildi: bozuk dönemde satırlar 134.176 + eklenen
        84.420 = cüzdandaki 217.118 artışa %1 içinde; temiz 2.750 ve 699 satırlık oturumlarda hiç ekleme yok):
          * fark = coin'e benzeyen cüzdan artışı − sayılan satırlar (4.19'dan beri ölçülüyor). OTURMUŞ fark = RECON_SETTLE
            sn'dir değişmeyen fark (satır ile altın bir iki kare arayla işlenir: o oynama adım sayılmaz).
          * Oturmuş fark ARTARSA (+x): cüzdan arttı, satırı yok / eksik -> ADAY. RECON_ADD_AFTER içinde fark geri inmezse
            (satır geç sayılmadıysa) x coin'e EKLENİR. Okuyucu o sırada en alttaki satırı bekletiyorsa (yazısı kesik,
            bir sonraki satırla okunacak) beklenir.
          * Oturmuş fark AZALIRSA (−x): önce bekleyen adaylardan düşülür; sonra, son RECON_LATE içinde eklenmiş AYNI tutar
            varsa o ekleme GERİ ALINIR (satırı geç geldi: çift sayım olmaz); kalanı 'fazla' (over) diye yazılır ve
            sayımdan DÜŞÜLMEZ: satır okunmuştur; cüzdandaki artışı aynı anda yapılan bir harcama gizlemiş olabilir.
          * 'Fazla' yazılmış bir tutarın AYNISI sonradan artış olarak gelirse (cüzdan bilgisi geç geldi) ikisi kapanır.
        Sık ekleme, mesaj kutusunun okunamadığını gösterir: coin tamamlanır ama DROP satırları da kaçıyordur; RECON_WARN_WIN
        içinde RECON_WARN_N ekleme olursa uyarılır ('alarm_read' açıksa uyarı olarak)."""
        if not self.on("recon_fix", True):
            return
        r = self.recon
        d, since = self._recon_last
        if d != self._recon_base and (force or now - since >= self.RECON_SETTLE):
            step, self._recon_base = d - self._recon_base, d
            if step > 0:
                for e in self._recon_wrote:
                    if e[1] == step:                          # cüzdan bilgisi geç geldi: 'fazla' yazılan aynı tutar kapanır
                        r["over"] -= step
                        e[1] = step = 0
                        break
                if step:
                    self._recon_open.append([since, step])
            else:
                x = -step
                for e in sorted(self._recon_open, key=lambda e: (e[1] != x, -e[0])):     # bekleyen adaylar (aynı tutar önce)
                    if not x:
                        break
                    y = min(e[1], x)
                    e[1] -= y
                    x -= y
                if x:
                    for e in self._recon_done:                # eklenmiş AYNI tutar: satırı geç geldi, ekleme geri alınır
                        if e["x"] == x:
                            self._recon_apply(-x, now, e)
                            e["x"] = x = 0
                            break
                if x:
                    r["over"] += x
                    self._recon_wrote.append([now, x])
            self._recon_open = [e for e in self._recon_open if e[1] > 0]
            self._recon_done = [e for e in self._recon_done if e["x"] > 0]
            self._recon_wrote = [e for e in self._recon_wrote if e[1] > 0]
        hold = bool(getattr(self.log_reader, "held_now", False))
        added = 0
        for e in list(self._recon_open):
            if force or (now - e[0] >= self.RECON_ADD_AFTER and not hold):
                self._recon_open.remove(e)
                self._recon_done.append(self._recon_apply(e[1], now))
                self._recon_adds.append(now)
                added += 1
        self._recon_done = [e for e in self._recon_done if now - e["t"] <= self.RECON_LATE]
        self._recon_wrote = [e for e in self._recon_wrote if now - e[0] <= self.RECON_LATE]
        self._recon_adds = [t for t in self._recon_adds if now - t <= self.RECON_WARN_WIN]
        if added and not force and len(self._recon_adds) >= self.RECON_WARN_N and now - self._recon_warn_t > 2 * self.RECON_WARN_WIN:
            self._recon_warn_t = now
            self._alarm("okuma", "COİN SATIRLARI OKUNAMIYOR: son %d dakikada %d toplamanın satırı mesaj kutusundan okunamadı. Coin "
                                 "cüzdandaki artıştan tamamlanıyor ama DROP satırları da kaçıyor olabilir: Kurulum'da mesaj kutusu "
                                 "bölgesini denetle (kutunun üstü örtülü mü, bölge son satırı kesiyor mu)"
                        % (int(self.RECON_WARN_WIN // 60), len(self._recon_adds)), self.on("alarm_read"))

    def _recon_apply(self, x, now, entry=None):
        """Sağlamadan coin ekler (x > 0; dönüş: geri alma kaydı) ya da 'entry' ile verilen eklemeyi geri alır (x < 0).
        Satırı okunan bir coin'in girdiği her yere girer: toplam, saatlik, 10 dakikalık dilim, parti tahmini, kesilen mob.
        coin_lines DEĞİŞMEZ (satır okunmadı). (kilit altında)"""
        r = self.recon
        if x > 0:
            entry = {"t": now, "x": x, "h": int((now - self.started) // 3600), "b": int((now - self.started) // 600),
                     "party": self._coin_for_party(x)}
            self.recon_log.append((now, x))
            sign = 1
        else:
            sign = -1
            for name, k, amt in entry["party"]:               # parti tahmini: eklenen neyse o geri alınır
                ctr = getattr(self, name)
                if ctr.get(k, 0) >= amt:
                    ctr[k] -= amt
                    if not ctr[k]:
                        del ctr[k]
            for i in range(len(self.recon_log) - 1, -1, -1):
                if self.recon_log[i][1] == -x:
                    del self.recon_log[i]
                    break
        self.hourly_coin[entry["h"]] += x
        self.hourly_mobs[entry["h"]] += sign
        self.coin_b[entry["b"]] += x
        self.coins += x
        r["fix"] += x
        r["fix_n"] += sign
        self._dirty()
        return entry

    def _recon_flush(self, now, force=False):
        """Ham kaydı ara ara dosyaya ekler (30 sn'de bir; oturum bitince hemen)."""
        if not self._recon_buf or not self.recon_dir or (not force and now - self._recon_t < 30.0):
            return
        self._recon_t = now
        rows, self._recon_buf = self._recon_buf, []
        try:
            if self._recon_file is None:
                os.makedirs(self.recon_dir, exist_ok=True)
                old = sorted(f for f in os.listdir(self.recon_dir) if f.endswith(".csv"))
                self._recon_file = os.path.join(self.recon_dir, time.strftime("%Y%m%d_%H%M%S", time.localtime(self.started)) + ".csv")
                for f in old[:max(0, len(old) - 11)]:
                    if os.path.join(self.recon_dir, f) != self._recon_file:
                        os.remove(os.path.join(self.recon_dir, f))
            new = not os.path.exists(self._recon_file)
            with open(self._recon_file, "a", encoding="utf-8") as f:
                if new:
                    f.write("zaman,tur,deger\n")
                f.write("\n".join(rows) + "\n")
                f.flush()
                try:
                    os.fsync(f.fileno())                      # (elektrik kesintisinde eklenen satırlar boş kalmasın)
                except OSError:
                    pass
        except Exception:
            self.recon_dir = None                             # yazılamıyor: bir daha denenmez

    def recon_summary(self, now=None):
        """Sağlamanın özeti: {"wallet", "counted", "diff", "shown", "other", "spent", "n", "on", "fix", "fix_n", "over",
        "left", "fixing"}.
        diff: şu anki fark · shown: birkaç saniyedir değişmeyen fark · on: altın şu an izleniyor · fix / fix_n: sağlamadan
        eklenen coin ve kaç kez · left: DÜZELTİLMEMİŞ kalan fark (shown − fix: + ise eklenmeyi bekliyor ya da düzeltme
        kapalı, − ise satırı sayılıp cüzdanda karşılığı görülmeyen coin) · fixing: düzeltme açık mı ('recon_fix')."""
        now = now or time.time()
        with self.lock:
            self._recon_mark(now)
            r = dict(self.recon)
            r["diff"] = r["wallet"] - r["counted"]
            r["shown"] = r["diff"] if self.ended else self._recon_shown
            r["left"] = r["shown"] - r["fix"]
            r["fixing"] = bool(self.on("recon_fix", True))
            r["on"] = bool(self.gold["now"] is not None and now - self._gold_seen <= self.GOLD_SEEN_GAP and not self.paused)
            return r

    def _digits_line(self, raw, text, blue):
        """Mesaj kutusundan Tesseract'la okunan her satır: rakam okuyucu aynı satırı kendisi de okur (karşılaştırır, öğrenir)."""
        sh = self.digits
        if sh is not None:
            sh.line(raw, core.parse_line(text), color=self.log_reader.coin_color())

    def _digits_pre(self, raw, blue):
        """Mesaj kutusunda yeni bir satır, Tesseract'a gitmeden ÖNCE (4.20): coin satırıysa ve rakam okuyucu tutarı
        şablonlardan kesin okuyorsa satırın metnini döner; o satır için Tesseract çağrılmaz. Değilse None: satır eskisi
        gibi Tesseract'la okunur. (Coin satırı mavidir; mavi olmayan satırlara bakılmaz.)
        5.0: okuyucu renk kipindeyken rakamlar yazının RENGİNDEN ayrılır (bkz. digits.ink_color): karartılmamış kutunun
        arkasındaki sahne tutarın okunmasını bozmaz."""
        sh = self.digits
        if sh is None or not blue:
            return None
        return sh.coin_text(raw, self._digits_teacher, color=self.log_reader.coin_color())

    def _line_kind(self, text):
        """Satır belleği için: takipçi bu satırı kullanıyor mu? 'coin' (tutarı her seferinde başka: ezberlenmez) ·
        'useful' (drop, 'Picked up <eşya>', 'Using ...', Genie, envanter dolu yazısı) · 'noise' (hiçbir yerde kullanılmaz)."""
        p = core.parse_line(text, self.names.score)
        if p:
            return "coin" if p[0] in ("coin", "coin_bad") else "useful"
        if detectors.parse_use(text) or detectors.parse_genie(text):
            return "useful"
        low = (text or "").lower()
        if any(core.fuzzy_find(low, kw, 0.85) for kw in self._inv_keywords()):
            return "useful"
        return "noise"

    MEM_KEEP = 40                    # gölgede saklanan yanılgı örneği sayısı

    def _mem_issue(self, kind, cls, m, guess, text):
        """Gölge kipte satır belleği yanıldı: 'diff' (bellekteki metin Tesseract'ın okuduğundan farklı) ya da 'skip' (yok
        sayacaktı ama satır işe yarıyordu). Satırın maskesi ve iki metin Raporlar/satir_golge altına yazılır."""
        if not self.mem_dir or self._mem_n >= self.MEM_KEEP:
            return
        try:
            os.makedirs(self.mem_dir, exist_ok=True)
            self._mem_n += 1
            name = "%s_%s_%03d" % (datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), kind, self._mem_n)
            self._png(os.path.join(self.mem_dir, name + ".png"), (m.astype(np.uint8) * 255))
            with open(os.path.join(self.mem_dir, "farklar.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": round(time.time(), 2), "tur": kind, "renk": int(cls), "bellek": guess, "okunan": text,
                                    "dosya": name + ".png"}, ensure_ascii=False) + "\n")
        except Exception:
            self.mem_dir = None

    @staticmethod
    def _digits_teacher(raw):
        """Denetim okuması: satırı Tesseract'la okur (bkz. digits.Shadow.coin_text). Dönüş: core.parse_line sonucu."""
        texts = core.ocr_lines([core.prep_for_ocr(raw, 4)])
        return core.parse_line(((texts[0] if texts else "") or "").strip())

    PARTY_GRACE = 120.0              # parti paneli bu kadar süre görünmezse partiden çıkılmış sayılır

    def party_known(self, now=None):
        """Partide miyiz? Panel şu an en az 2 kişi gösteriyor ya da kısa süre önce gösteriyordu (panel bir an
        okunamadıysa / üstü örtüldüyse partiden çıkmış sayılmayalım).
        Referans parti sayısı partide olduğumuzu GÖSTERMEZ: yalnızca 'parti azaldı' uyarısının ölçüsüdür. (4.17'ye kadar
        elle girilen sayı yüzünden solo oynarken de 'partide' sayılıyorduk: kendi aldığın eşyalar hiç sayılmıyor,
        olmayan üyelere tahmini coin yazılıyordu. 5.1'de elle giriş ve eski yöntem, Party War Board, kaldırıldı.)"""
        if (self.party_now or 0) >= 2:
            return True
        return bool(self._party_seen) and (now or time.time()) - self._party_seen < self.PARTY_GRACE

    def party_size(self):
        """Şu anki parti kişi sayısı (sen dahil); partide değilsek 1. Panel bir an okunamadıysa son görülen sayı."""
        if (self.party_now or 0) >= 2:
            return self.party_now
        if not self.party_known():
            return 1
        return max(1, self._party_last or self.ref or 1)

    def on(self, key, default=True):
        return bool(self.cfg.get(key, default))

    def _dirty(self):
        """Eşya/coin/olay/ad verisi değişti: arayüz sürümünü ilerletir ve snapshot()'ın ağır önbelleğini geçersiz kılar.
        (Can barı, envanter, altın gibi sık değişen hafif alanlar yalnızca self.version'ı artırır.)"""
        self.version += 1
        self._hv += 1

    def log(self, kind, text, level="info"):
        with self.lock:
            self.events.append([datetime.datetime.now().strftime("%H:%M:%S"), kind, text, level, None])
            self._dirty()
            if (level == "alarm" and self.on("shots_enabled")) or (level == "valuable" and self.on("shots_valuable")):
                self.shot_requests.append(len(self.events) - 1)
        self.emit(kind, text, level)

    def _alarm(self, kind, text, enabled):
        self.log(kind, text, "alarm" if enabled else "info")

    # ------------------------------------------------- ekran görüntüleri
    def take_shot_requests(self):
        with self.lock:
            r, self.shot_requests = self.shot_requests, []
            return r

    def save_shot(self, idx, frame):
        """Olayın anındaki oyun görüntüsünü kaydeder (cv2.imencode: Türkçe yollarda da çalışır)."""
        try:
            with self.lock:
                kind = self.events[idx][1]
            os.makedirs(SHOT_DIR, exist_ok=True)
            name = "%s_%s.jpg" % (datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), SHOT_SLUG.get(kind, "olay"))
            path = os.path.join(SHOT_DIR, name)
            n = 1
            while os.path.exists(path):
                n += 1
                path = os.path.join(SHOT_DIR, name.replace(".jpg", "_%d.jpg" % n))
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if ok:
                with open(path, "wb") as f:
                    f.write(buf.tobytes())
                with self.lock:
                    self.events[idx][4] = path
                    self._dirty()
                return path
        except Exception:
            pass
        return None

    # -------------------------------------------------- okunan satırlar
    # ---------------------------------------------------- mesaj kutusu
    def process_log(self, frame):
        # masraf takibi sarı 'Using ...' satırlarını da okur: açıkken mavi olmayan satırlar da okunur
        want_all = self.on("inv_enabled") or self.on("cost_enabled", False)
        only_blue = self.on("only_blue")
        if "log" in self._reader_reset:                       # bölge Kurulum'dan değişti (bkz. regions_changed)
            self._reader_reset.discard("log")
            self.log_reader.reset(grid=True)
        lines = self.log_reader.read(frame, lambda blue: blue or want_all or not only_blue)
        st = self.log_reader.stats
        self.dbg.update(rows=st["rows"], blue=st["blue"], ocr=st["ocr"], last=st["last"], align_fail=st["align_fail"],
                        giveup=st["giveup"])
        now = time.time()
        self._read_health(st["giveup"], now)
        self._cut_health(st.get("cut", 0), now)
        with self.lock:
            for blue, text in lines:
                if blue or not only_blue:
                    self.handle_line(text)
                self._check_inventory(text, now)
                if not blue:
                    self._check_use(text)
                g = detectors.parse_genie(text)
                if g:
                    self._genie(g[0], g[1], now)
            self._flush_pending(now)

    READ_N = 3                       # bu kadar vazgeçme ...
    READ_WIN = 180.0                 # ... şu kadar saniye içinde olursa 'mesaj kutusu izlenemiyor'
    READ_OK = 180.0                  # son vazgeçmeden bu kadar saniye sonra 'yeniden izlenebiliyor'
    READ_OK_FAST = 45.0              # okuma yeniden YÜRÜYORSA (kutu kayıyor ve hizalanıyor) bu kadar saniye yeter
    READ_OK_SCROLL = 8               # 'yürüyor' sayılması için son vazgeçmeden beri hizalanan kayma sayısı
    READ_REC_SCROLL = 2              # 'düzeliyor' göstergesi için gereken kayma sayısı (bkz. read_recovering)
    READ_SLOW_N = 4                  # bir saatte bu kadar vazgeçme: uyarı eşiğine varmayan SEYREK ama süren kayıp ...
    READ_SLOW_WIN = 3600.0           # ... saatte en çok bir kez haber verilir

    def _read_health(self, giveups, now):
        """Mesaj kutusu İZLENEBİLİYOR MU? (4.17)

        Okuyucu, kutuyu bir önceki kareyle art arda hizalayamazsa vazgeçer: görünen satırları okunmuş sayar; o sırada
        gelen drop / coin satırları KAYBOLUR. Tek tük vazgeçme olağandır (7,5 saatlik sağlıklı bir oturumda 8). Sık
        oluyorsa kutu izlenemiyordur: kutu çok küçüktür (bölgenin yarısını kaplayan 8 satırlık kutuda 22 dakikada 134
        vazgeçme, kaçan bir değerli drop), üstü bir pencereyle örtülüdür ya da elle kaydırılıyordur.
        4.16'ya kadar bu yalnızca alt satırdaki sayaçta ve rapor notunda görünüyordu; artık bir UYARIDIR ('alarm_read':
        ses + şerit + Telegram; telefon araması yapılmaz) ve sorun bitince 'yeniden izlenebiliyor' diye bildirilir.

        4.22 — iki değişiklik (gerçek oturum, 2.12.2026):
          * Uyarı, kutunun üstündeki pencere kapatıldıktan sonra 3 dakika daha duruyor, takılmış gibi görünüyordu (kural:
            son vazgeçmeden READ_OK saniye sonra). Okuma yeniden yürüyorsa — son vazgeçmeden beri kutu en az
            READ_OK_SCROLL kez kaydı, her seferinde hizalandı ve tek bir hizalama hatası olmadı — READ_OK_FAST saniye
            yeter. Kutu hâlâ örtülüyse ya da akış durduysa kayma olmaz: eski kural (READ_OK) geçerlidir.
          * Uyarı eşiğine (3 dakikada 3) varmayan seyrek kayıp sessiz kalıyordu: aynı oturumda uyarı bir kez geldi, sonra
            saatte ~6 vazgeçme (her biri görünen yeni satırları, drop dahil, kaçırır) hiç bildirilmedi. Bir saat içinde
            READ_SLOW_N vazgeçme olursa saatte en çok bir kez 'uyarı' düzeyinde olay yazılır (ses / arama yok)."""
        new = giveups - self._giveup_n
        self._giveup_n = giveups
        q, hq = self._giveups, self._giveups_h
        with self.lock:                                       # (hq'yu arayüz de okur: read_slow, snapshot içinden)
            for _ in range(max(0, new)):
                q.append(now)
                hq.append(now)
            while q and now - q[0] > self.READ_WIN:
                q.popleft()
            while hq and now - hq[0] > self.READ_SLOW_WIN:
                hq.popleft()
        rd = self.read
        st = self.log_reader.stats
        if new > 0:
            rd["last"] = now
            rd["scroll0"], rd["fail0"] = st.get("scroll", 0), st.get("align_fail", 0)
        if not self.state["read"]:
            if len(q) >= self.READ_N:
                with self.lock:
                    self.state["read"] = True
                    rd["since"] = q[0]
                    self._slow_t = now                        # (asıl uyarı geldi: 'seyrek kayıp' notu ayrıca yazılmaz)
                    self._alarm("okuma", "MESAJ KUTUSU İZLENEMİYOR: drop ve coin satırları kaçıyor (kutu küçük ya da üstü "
                                         "örtülü olabilir)", self.on("alarm_read"))
            elif len(hq) >= self.READ_SLOW_N and now - self._slow_t >= self.READ_SLOW_WIN:
                self._slow_t = now
                # ('warn': Olaylar'da 'Dikkat' olarak görünür; ses, Telegram ve arama yok — bkz. engine._drain)
                self.log("okuma", "Mesaj kutusunda son bir saatte %d kez satır kaçmış olabilir (okuyucu kutuyu bir önceki "
                                  "kareyle eşleştiremedi; o an görünen yeni satırlar sayılmadı). Kutunun üstü açık mı, "
                                  "bölge kutuya oturuyor mu? Kurulum → Otomatik bul ile denetle. Sürerse nedeni "
                                  "Raporlar\\teshis_hizalama klasöründeki kayıtlardan görülür." % len(hq),
                         "warn" if self.on("alarm_read") else "info")
        else:
            quiet = now - rd["last"]
            if quiet >= self.READ_OK or (quiet >= self.READ_OK_FAST and self._read_flowing(self.READ_OK_SCROLL)):
                with self.lock:
                    self.state["read"] = False
                    d = max(0.0, rd["last"] - rd["since"])
                    rd["bad_sec"] += d
                    q.clear()
                    self.log("okuma", "Mesaj kutusu yeniden izlenebiliyor (yaklaşık %s izlenemedi; o sürede gelen satırlar "
                                      "kaçmış olabilir)" % core.fmt_dur(max(1, d)))

    def _read_flowing(self, n):
        """Son vazgeçmeden beri okuma yürüyor mu: kutu en az n kez kaydı ve hizalandı, hiç hizalama hatası olmadı."""
        rd, st = self.read, self.log_reader.stats
        return st.get("scroll", 0) - rd.get("scroll0", 0) >= n and st.get("align_fail", 0) == rd.get("fail0", -1)

    def read_recovering(self, now=None):
        """'Mesaj kutusu izlenemiyor' uyarısı sürerken okuma yeniden başladı mı (arayüz 'düzeliyor' diye gösterir; uyarı
        READ_OK_FAST saniye sonra kendiliğinden kalkar)."""
        now = now or time.time()
        return bool(self.state.get("read")) and now - self.read["last"] >= 5.0 and self._read_flowing(self.READ_REC_SCROLL)

    def read_slow(self, now=None):
        """Son bir saatteki vazgeçme sayısı (READ_SLOW_N'den azsa 0): seyrek ama süren kayıp göstergesi."""
        now = now or time.time()
        with self.lock:
            n = sum(1 for t in self._giveups_h if now - t <= self.READ_SLOW_WIN)
        return n if n >= self.READ_SLOW_N else 0

    def regions_changed(self, names):
        """Bölgesi Kurulum'dan değiştirilen okuyucuların satır hafızası eski kesite göredir: bir sonraki okumada
        sıfırlanır (işçinin iş parçacığında; bkz. process_log / process_chat). 4.21'e kadar takip sürerken kaydedilen
        bölge okuyucuya haber verilmeden değişiyordu: okuyucu yeni kesiti eskisiyle hizalayamayıp vazgeçiyor, o an gelen
        satırlar kaçabiliyordu (bölgeyi izleme kendi değişikliklerinde okuyucuyu zaten sıfırlar: runtime.Worker._follow)."""
        with self.lock:
            self._reader_reset |= set(names) & {"log", "chat"}

    CUT_WARN = 240                   # en alttaki satır bu kadar karede kesik görünürse (saniyede 4 turda ~1 dk) haber verilir

    def _cut_health(self, cut, now):
        """Bölgenin alt kenarı EN ALTTAKİ satırı kesiyor mu? (4.19.2)

        En yeni satır hep en alttadır; bölge onu ortasından keserse yarım okunur. Gerçek bir oturumda (ölçek 1.0, bölge
        11 piksel yukarıda bulunmuştu) coin ve drop satırlarının yarısı böyle kayboldu. Artık okuyucu böyle bir satırı
        yukarı kayana kadar bekletir (kaybetmez; bkz. LineReader._held) ve bölge izleme kenarı kendiliğinden aşağı alır
        (autodetect.fit_log_bottom). İkisi de sorunu çözemiyorsa (otomatik izleme kapalı, kutunun altı tanınamadı)
        satırlar hep bir sonraki satır gelince sayılır: oturumda bir kez haber verilir."""
        new = cut - self._cut_n
        self._cut_n = cut
        if new > 0:
            self._cut_run += new
            self._cut_t = now
        elif now - self._cut_t > 60.0:
            self._cut_run = 0
        if self._cut_run >= self.CUT_WARN and not self._cut_warned:
            self._cut_warned = True
            self.log("okuma", "Mesaj kutusunun en alt satırı bölgenin alt kenarında kesiliyor: satırlar ancak bir sonraki "
                              "satır gelince sayılabiliyor. Kurulum'da mesaj kutusu bölgesinin alt kenarını birkaç piksel "
                              "aşağı al.")

    def read_bad_seconds(self):
        """Mesaj kutusunun bu oturumda izlenemediği toplam süre (süren sorun dahil)."""
        rd = self.read
        return rd["bad_sec"] + (max(0.0, rd["last"] - rd["since"]) if self.state.get("read") else 0.0)

    def _cost(self, prices):
        """Oturumun masrafı (core.costs) + parti tahmini.
        Oyun diğer üyelerin ne harcadığını göstermez. Parti kazancı gösterilirken yalnızca benim masrafım düşülürse
        parti neti olduğundan iyi görünür; bu yüzden coin tahminindeki gibi HER ÜYENİN BENİM KADAR masraf yaptığı
        varsayılır: parti masrafı = benim masrafım × üye sayısı. Üye sayısı, coin tahminindeki ortalamadır (coin
        toplandığı anda partide olan üyeler; üye girip çıktıkça değişir); coin tahmini kapalıysa şimdiki üye sayısı.
        5.1: 'masraf yapmıyor' diye işaretlenen üyeler (self.cost_free; ör. yalnızca drop'a ortak olan ikinci karakter)
        üye sayısına katılmaz: ortalamada onların payı, şimdiki sayıda kendileri düşülür. İşaret oturumla birlikte
        saklanır (oturuma devam edilince korunur); yeni oturumda herkes yeniden masraflı sayılır.
        5.1: 'ikinci karakterim' işaretli üyenin masrafı SENİN masrafındır (o da masraf yapıyorsa): benim masrafım =
        tek karakterin masrafı × (1 + masraf yapan ikinci karakterlerin payı). Kalemler ("rows") tek karakter içindir.
        Dönen sözlüğe şunlar eklenir (solo ise hiçbiri yok):
          "members": [{"name", "free", "here", "alt"}] — Masraf penceresindeki üye listesi;
          "chars":   {"k", "names"} — masrafı sana yazılan karakter sayısı (sen dahil) ve o ikinci karakterler (k > 1 ise);
          "party":   {"k": masraf yapan üye sayısı (sen dahil), "tl", "coin", "cash_tl", "members", "free": [masraf
                     yapmıyor sayılan adlar], "unnamed": adı okunamayan üye payı var mı} — 'cost_party' açıksa."""
        co = core.costs(self.cfg, self.active_seconds(), self.hammers, self.uses, prices, self.itemdb.use_kinds())
        if not co.get("on") or not self.party_known():
            return co
        mine = self._mine()
        alts = self._own() - mine
        free = set(k for k in self.cost_free if k not in mine)
        est = sum(self.coin_est.values())
        here = set(m.get("key") for m in self.party_hp)
        weighted = self.coins > 0 and est > 0
        base = dict(co)                                       # tek karakterin masrafı
        scale = lambda k: {"tl": base["tl"] * k, "cash_tl": base["cash_tl"] * k,
                           "coin": int(base["coin"] * k) if base.get("coin") is not None else None}
        members = self._cost_members(free, alts)
        if members:
            co["members"] = members
        paid_alts = alts - free
        if paid_alts:
            km = 1.0 + (sum(v for key, v in self.coin_est.items() if key in paid_alts) / float(self.coins) if weighted
                        else float(len(paid_alts & here)))
            if km > 1.0:
                co.update(scale(km))
                co["chars"] = {"k": round(km, 2), "names": [m["name"] for m in members if m["alt"] and not m["free"]]}
        if not self.on("cost_party", True):
            return co
        if weighted:
            paid = sum(v for key, v in self.coin_est.items() if key not in free)
            k = 1.0 + paid / float(self.coins)
        else:
            k = float(max(1, self.party_size() - len(free & here)))
        if k > 1.0 or any(m["free"] for m in members):
            co["party"] = dict(scale(k), k=round(k, 2), members=members, free=[m["name"] for m in members if m["free"]],
                               unnamed=self.coin_est.get("", 0) > 0)
        return co

    def _cost_members(self, free, alts=()):
        """Masraf penceresindeki üye listesi: bu oturumda partide görülen, adı okunmuş diğer üyeler (kilit altında).
        [{"name", "free": masraf yapmıyor sayılıyor mu, "here": şu an partide mi, "alt": ikinci karakterin mi}] — önce
        paneldekiler (panel sırasıyla), sonra ayrılanlar (ada göre). Kendi karakterin ve adı okunamayanların ortak
        payı listede yoktur."""
        mine = self._mine()
        ok = lambda k: k is not None and k != "" and k != UNREAD and k not in mine
        here = []
        for m in self.party_hp:
            if ok(m.get("key")) and m["key"] not in here:
                here.append(m["key"])
        gone = set(k for k in list(self.coin_est) + list(free) + list(alts) if ok(k) and k not in here)
        gone = sorted(gone, key=lambda k: self._disp(k).lower())
        return [{"name": self._disp(k), "free": k in free, "here": k in here, "alt": k in alts} for k in here + gone]

    def set_cost_free(self, disp, free):
        """'disp' adlı parti üyesini bu oturum için 'masraf yapmıyor' sayar (free) ya da yeniden masraflı sayar.
        Parti masrafı tahmini (bkz. _cost) o üyeyi saymaz; benim masrafım ve coin / eşya sayımı değişmez.
        Kendi karakterin ve adı okunamayan üyeler işaretlenemez. Dönüş: işaret değişti mi."""
        with self.lock:
            key = self.names.find(str(disp or ""))
            if key is None or key == UNREAD or key in self._mine():
                return False
            if bool(free) == (key in self.cost_free):
                return False
            if free:
                self.cost_free.add(key)
            else:
                self.cost_free.discard(key)
            self._dirty()
            return True

    def _check_use(self, text):
        """'Using Magic Hammer' ve 'Using <iksir>' satırları: masraf sayaçları (kilit altında çağrılır).
        Beceriler de 'Using ...' diye yazılır; yalnızca Magic Hammer ve Eşyalar'da 'can potu / mana potu' işaretli
        eşyalar sayılır."""
        if not self.on("cost_enabled", False):
            return
        rest = detectors.parse_use(text)
        if not rest:
            return
        if core._ratio(core._ds(rest), "magichammer") >= 0.8:
            self.hammers += 1
            self._dirty()
            return
        c = self.useb.match_vocab(rest)
        if c:
            self.uses[c] += 1
            self._dirty()

    def _add_item(self, nk, ik, seen=None):
        """Bir dropu sayar (kilit altında). seen: satırın GÖRÜLDÜĞÜ an (solo oyunda 'Picked up X' satırı; drop
        PICKUP_WINDOW sonra sayılır) — yalnızca envanterdeki yeni slotla eşleştirmek içindir (bkz. _grade_match)."""
        self.items[nk][ik] += 1
        self._dirty()
        is_me = nk in self._own()                    # (ikinci karakterinin dropu da 'senin')
        who = self._disp(nk)
        label = self.itemsb.display(ik)
        t = time.time()
        junk = ik[0] == "v" and self.itemdb.junk(label)
        if nk in (MAIN, self.main_key):             # (5.2) bu bilgisayardaki karakterin çantasına giren HER eşya
            self._grade_own(seen or t, t, nk, ik, label, skip=junk or ik[0] != "v")
        if junk:
            return None                             # değersiz: listede ve olaylarda görünmez
        self.drop_log.append((t, nk, label))
        self.emit("drop", "%s: %s" % (who, label), "info")
        if is_me and self.state["inv"] and self._inv_src == "msg" and time.time() - self._inv_t > 20:
            self.state["inv"] = False
            self._inv_cool = time.time() + 60
            self.log("envanter", "Envanter: yeniden eşya alınabiliyor")
        if ik[0] == "v" and self.itemdb.valuable(label) and self.on("valuable_enabled") \
                and (self.cfg.get("valuable_scope") != "me" or is_me):
            self.log("degerli", "DEĞERLİ DROP: %s → %s" % (who, label), "valuable")
        return t

    NEW_NAME_MIN = 2                 # listede olmayan bir ad kaç kez görülünce yeni kişi sayılır

    def _owner(self, raw):
        """'<ad> got <eşya>' satırındaki adın sahibi: (kişi anahtarı, aday anahtarı | None). Kilit altında çağrılır.

        Partide drop satırları yalnızca parti üyelerinden gelir. Ad bilinen bir üyeye bağlanamıyorsa:
          * Parti panelindeki herkes tanınıyorsa (adı bilinmeyen üye yok) bu ad yeni biri OLAMAZ, bozuk okunmuştur:
            belirgin biçimde en yakın üyeye yazılır; o da yoksa 'Okunamayan ad' satırında toplanır.
          * Panelde adı bilinmeyen üye varsa (ya da panel okunamıyorsa) ad ADAYDIR: drop 'Okunamayan ad'da bekler,
            aynı ad ikinci kez görülünce (ya da paneldeki bilinmeyen üyenin adına benziyorsa hemen) kişi açılır ve
            bekleyen dropları ona taşınır.
        4.12'ye kadar bağlanamayan her ad anında yeni kişi oluyordu: okuma bozulduğu bir oturumda 4 kişilik parti
        41 'kişi' görünmüştü."""
        if not self.party_known():
            return self.names.resolve(raw), None
        strict = any(not m.get("known") for m in self.party_hp)
        nk = self.names.resolve(raw, party_only=True, strict=strict, create=False)
        if nk is not None:
            self.names.confirm(nk, raw)         # panelden öğrenilmiş üye: yazımı artık drop satırındaki addır
            return nk, None
        nm = core._clean_name(raw)
        if len(nm) < 3:
            return None, None
        sc = self.names.party.scores(nm)
        # 4.17: bilinen bir üyenin adının 2+ harf uzunu / kısası ('PressDreasen' <-> 'PressDreas') bozuk okuma değil,
        # BAŞKA bir kişidir: en yakın üyeye yazılmaz, aday olur (ikinci görülüşte kişi açılır, bekleyen dropu ona geçer).
        twin = bool(sc) and sc[0][0] >= 0.8 and self.names._other(nm, sc[0][1])
        sc = [(r, k) for r, k in sc if not self.names._other(nm, k)]
        if not twin and self.party_hp and not strict and len(self.party_hp) >= max(2, self.party_now or 0):
            # eşikler gerçek bir oturumdaki bozuk okumalardan: 'achh' (shh) 0,57 bağlanır; 'UsingThrust' 0,52 bağlanmaz
            if sc and sc[0][0] >= 0.55 and sc[0][0] - (sc[1][0] if len(sc) > 1 else 0.0) >= 0.12:
                return ("p", sc[0][1]), None
            return UNREAD, None
        sc = self._cand.scores(nm)
        # (aday adlar da aynı kuralla kümelenir: 'PressDreas' ile 'PressDreasen' tek aday olarak birleşmez)
        key = self._cand.add(nm, next((k for r, k in sc if r >= 0.8 and not core.other_person(self._cand, nm, k)), None))
        # paneldeki adı henüz oturmamış üyenin okunuşlarından birine benziyorsa beklemeden kişi açılır
        in_panel = any(not m.get("known") and m.get("hint") and core._ratio(core._nk(m["hint"]), core._nk(nm)) >= 0.8
                       for m in self.party_hp)
        if not in_panel and sum(self._cand.spell[key].values()) < self.NEW_NAME_MIN:
            return UNREAD, key
        disp = self._cand.display(key)
        pk = ("p", self.names.party.add(disp))
        for sp, c in self._cand.spell.pop(key).items():
            if sp != disp:
                self.names.party.spell[pk[1]][sp] += c
        held = self._cand_items.pop(key, None)
        ts = set(self._cand_ts.pop(key, ()))
        if held:
            for ik, c in held.items():
                c = min(c, self.items[UNREAD].get(ik, 0))
                if c > 0:
                    self.items[UNREAD][ik] -= c
                    self.items[pk][ik] += c
            self.items[UNREAD] = +self.items[UNREAD]
            if not self.items[UNREAD]:
                del self.items[UNREAD]
            self.drop_log = collections.deque(((t, pk if (w == UNREAD and t in ts) else w, l) for t, w, l in self.drop_log),
                                              maxlen=self.drop_log.maxlen)
        self._dirty()
        return pk, None

    def handle_line(self, text):
        with self.lock:
            p = core.parse_line(text, self.names.score)
            if not p:
                return
            kind = p[0]
            pick, self._last_pick = self._last_pick, None       # bir önceki (çözülen) satır 'Picked up <eşya>' idiyse
            if kind == "coin":
                h = int((time.time() - self.started) // 3600)
                self.hourly_coin[h] += p[1]
                self.hourly_mobs[h] += 1
                self.coin_b[int((time.time() - self.started) // 600)] += p[1]
                self._coin_for_party(p[1])
                self.coin_log.append((time.time(), p[1]))
                self.coins += p[1]
                self.coin_lines += 1
                self._recon_coin(p[1], time.time())
                self._dirty()
            elif kind == "coin_bad":                # miktarı okunamadı: coin sayılamaz ama kesilen mob yine sayılır
                self.hourly_mobs[int((time.time() - self.started) // 3600)] += 1
                self.coin_bad += 1
                self._dirty()
            elif kind == "pickup":
                ik = self.itemsb.resolve(p[1])
                if ik:
                    now = time.time()
                    self._last_pick = (now, ik)
                    self._grade_pick(now, ik)
                    for i, (t, gk) in enumerate(self.recent_got):   # 'got' satırı önce gelmiş: zaten sayıldı
                        if gk == ik and now - t <= self.PICKUP_WINDOW:
                            del self.recent_got[i]
                            return
                    self.pending.append((now, ik))
            elif kind == "item":
                ik = self.itemsb.resolve(p[2])
                if ik is None:
                    return
                nk, cand = self._owner(p[1])
                if nk is None:
                    return
                t = self._add_item(nk, ik)
                # Oyun, eşyayı alana 'Picked up X' ve HEMEN ARDINDAN '<adı> got X' yazar (gerçek kayıtlarda hep bu sıra):
                # 'Picked up'ın hemen ardındaki 'got' satırının adı sensin.
                if pick and pick[1] == ik and time.time() - pick[0] <= self.PAIR_GAP:
                    self._paired(nk)
                if cand is not None:                    # aday ad: kişi açılırsa bu drop ona taşınacak
                    self._cand_items[cand][ik] += 1
                    if t is not None:
                        self._cand_ts[cand].append(t)
                for i, (_t, pk) in enumerate(self.pending):     # aynı eşyanın 'Picked up' satırı
                    if pk == ik:
                        del self.pending[i]
                        break
                else:
                    self.recent_got.append((time.time(), ik))

    def _coin_for_party(self, amount):
        """Oyun, parti üyelerinin topladığı coin'i göstermez. Parti kazancını daha yakın tahmin etmek için diğer
        üyelere benim topladığım kadar coin yazılır (tahmini). Tutar, coin toplandığı anda partide olan üyelere
        eklenir; sonradan katılan üye öncesini almaz. (kilit altında çağrılır)
        Dönüş: yapılan eklemelerin dökümü [(sayaç adı, anahtar, tutar)] (sağlama bir eklemeyi geri alırken kullanır)."""
        out = []
        if not self.on("party_coin_est", True) or not self.party_known():
            return out
        n_other = max(0, self.party_size() - 1)                        # panel seni de gösterir: diğerleri = toplam - 1
        if not n_other:
            return out
        # Tahmin, ŞU AN paneldeki üyelere yazılır (üye girip çıktıkça değişir). Panelde sen de varsın; hangi satırın sen
        # olduğu bilinmiyorsa (adın henüz okunmadı / panelde bulunamadı) adı bilinenlere kişi kişi YAZILMAZ: yoksa kendi
        # karakterin de 'diğer üye' sayılıp coin'in iki kez sayılırdı (4.17: Ayarlar'daki ad eski kalınca parti toplamı
        # bir kişi fazla çıkıyordu). O durumda tutar 'adı bilinmeyenler' payına gider, sonra diğerlerine bölüştürülür.
        keys = [m.get("key") for m in self.party_hp]
        named = [k for k in keys if k is not None and k != self.main_key]
        me_known = self.main_key is not None and (self.main_key in keys or (len(named) == n_other and keys.count(None) == 1))
        named = named[:n_other] if me_known else []
        for k in named:
            self.coin_est[k] += amount
            out.append(("coin_est", k, amount))
        if n_other > len(named):
            self.coin_est[""] += amount * (n_other - len(named))
            out.append(("coin_est", "", amount * (n_other - len(named))))
        h, b = int((time.time() - self.started) // 3600), int((time.time() - self.started) // 600)
        self.hourly_coin_est[h] += amount * n_other
        self.est_b[b] += amount * n_other
        out += [("hourly_coin_est", h, amount * n_other), ("est_b", b, amount * n_other)]
        return out

    def _flush_pending(self, now):
        """'Picked up X' satırının ardından '<ad> got X' gelmediyse (partisiz oyun) eşyayı sana yazar."""
        while self.pending and now - self.pending[0][0] > self.PICKUP_WINDOW:
            _t, ik = self.pending.popleft()
            # partide her eşya '<kişi> got X' satırıyla sayılır; eşleşmeyen 'Picked up' satırını bana yazmak
            # hem çift saymaya hem yanlış kişiye yazmaya yol açıyordu. Sadece solo oyunda sayılır.
            if not self.party_known():
                self._add_item(self.main_key or MAIN, ik, seen=_t)

    # --------------------------------------------------- envanter dolu
    def _inv_keywords(self):
        return [k.strip().lower() for k in re.split(r"[|\n]", self.cfg.get("inv_keywords") or "") if len(k.strip()) >= 4]

    def _check_inventory(self, text, now):
        """'Envanter dolu' yazısı (mesaj kutusu satırı / ekran ortası). 'inv_msg' ayarı kapalıyken de, envanter penceresi
        AÇIK DEĞİLSE bakılır (5.0): pencere kapalıyken slotlar sayılamaz, doluluğun tek işareti bu yazıdır."""
        if not self.on("inv_enabled") or not text or not (self.on("inv_msg", False) or not self.inv.get("visible")):
            return
        low = text.lower()
        for kw in self._inv_keywords():
            if core.fuzzy_find(low, kw, 0.85):
                if not self.state["inv"] and now >= self._inv_cool:
                    self.state["inv"] = True
                    self._inv_src = "msg"
                    self._inv_t = now
                    self.log("envanter", "ENVANTER DOLU: \"%s\"" % text.strip()[:70], "alarm")
                return

    def process_inventory(self, frame):
        """Envanter penceresi açık mı; açıksa dolu slotları sayar ve 'boş slot <= ayar' olunca uyarır.
        5.0: 'açık mı' kararı ızgaranın ayraç çizgilerinden verilir (bkz. detectors.InventoryReader.lattice) ve altın
        okumasının da ölçüsüdür (process_gold): 'inv_enabled' kapalıyken de, altın okunuyorsa, yalnızca bu karar için
        çağrılır (slot sayılmaz, uyarı verilmez)."""
        count = self.on("inv_enabled")
        if not count and not self.on("gold_enabled"):
            return
        cols, rows = int(self.cfg.get("inv_cols", 7)), int(self.cfg.get("inv_rows", 4))
        if (self.inv_reader.cols, self.inv_reader.rows) != (cols, rows):
            self.inv_reader = detectors.InventoryReader(cols, rows)
        r = self.inv_reader.read(frame)
        now = time.time()
        lim = int(self.cfg.get("inv_free", 0))
        shown = lambda: (self.inv["visible"], self.inv["used"], self.inv["total"], self.inv["seen"],
                         round(self.inv["eta"] / 60.0) if self.inv.get("eta") else None,
                         tuple(self.inv.get("cells") or ()), tuple(self.inv.get("lv") or ()))
        with self.lock:
            before = shown()
            self.inv.update(checked=True, grid=r.get("lattice"))
            if not r["visible"]:
                self.inv["visible"] = False
                self._inv_cells = None                        # (yeniden açılınca dolu görünen slotlar 'yeni doldu' sayılmaz)
                self._inv_since = None
                self._gap_closed = True                       # (bkz. _recon_gap: altın bu yüzden görülemiyor)
                self._inv_full_n = 0
                self._inv_hidden_since = self._inv_hidden_since or now
                # (bu oturumda hiç açık görülmediyse biraz daha beklenir: takip, envanter açılmadan başlatılmış olabilir)
                if count and not self._inv_hidden_logged and now - self._inv_hidden_since > (30 if self.inv["seen"] else 90):
                    self._inv_hidden_logged = True
                    self.log("envanter", "Envanter penceresi kapalı: altın, sağlama ve doluluk izlenemiyor; coin ve drop sayımı "
                                         "mesaj kutusundan sürüyor (Genie, Transformation Scroll basınca envanteri kapatır)")
                if shown() != before:
                    self.version += 1
                return
            if not count:                                     # yalnızca 'açık mı' soruldu
                if not self.inv["visible"]:
                    self.inv["visible"] = True
                    self.version += 1
                self._inv_hidden_since, self._inv_hidden_logged = None, False
                return
            if self._inv_hidden_logged:
                self.log("envanter", "Envanter penceresi yeniden açıldı")
            self._inv_hidden_since, self._inv_hidden_logged = None, False
            if r["used"] != self.inv["used"] or not self.inv["visible"]:
                self._recon_row("i", r["used"], now)          # (satış / takas: dolu slot azalırken altın artar)
            # cells: hangi slot dolu (Canlı sayfasındaki çizim envanterin GERÇEK düzenini gösterir; 5.1'e kadar yalnızca
            # sayı biliniyor, dolu slotlar baştan sıralanmış gibi çiziliyordu)
            self.inv.update(visible=True, used=r["used"], total=r["total"], seen=True, cells=[bool(c) for c in r.get("cells") or []],
                            cols=self.inv_reader.cols)
            if self.on("inv_grade", True):
                self._grade_scan(frame, r.get("cells") or [], now)
            else:
                self.inv.pop("lv", None)
            free = r["total"] - r["used"]
            self._inv_hist.append((now, r["used"]))
            eta = self._inv_eta(now, free)
            self.inv["eta"] = eta
            warn = int(self.cfg.get("inv_warn_min", 10) or 0)
            if warn and eta is not None and eta <= warn * 60 and free > lim and not self._inv_warned:
                self._inv_warned = True
                self.log("envanter", "Envanter yaklaşık %d dk sonra dolacak (%d boş slot kaldı)" % (max(1, round(eta / 60.0)), free),
                         "notice")
            elif eta is None or eta > warn * 120:
                self._inv_warned = False
            if free <= lim:
                self._inv_full_n += 1
                if self._inv_full_n >= 3 and not self.state["inv"]:     # ~6 sn üst üste dolu
                    self.state["inv"] = True
                    self._inv_src = "slot"
                    msg = ("ENVANTER DOLU (%d/%d)" % (r["used"], r["total"]) if free <= 0
                           else "Envanterde %d boş slot kaldı (%d/%d)" % (free, r["used"], r["total"]))
                    self.log("envanter", msg, "alarm")
            else:
                self._inv_full_n = 0
                if self.state["inv"] and self._inv_src == "slot":
                    self.state["inv"] = False
                    self.log("envanter", "Envanterde yer açıldı (%d boş slot)" % free)
            if shown() != before:
                self.version += 1

    # ------------------------------------------------------------ + seviyesini envanterden okuma (5.2)
    # Oyun, drop satırında eşyanın + seviyesini yazmaz ('KafamDuman got Composite Bow'); seviye yalnızca envanterde,
    # slotun sol üst köşesinde görünür ('+4'). 5.1'e kadar her drop eşyanın VARSAYILAN seviyesinde sayılıyor, gerçeği
    # ancak akışta elle işaretlenebiliyordu. Artık: BENİM drop satırım sayıldığında, o sırada envanterde TEK bir slot
    # yeni dolduysa, o slotun etiketi okunur ve dropa işlenir.
    # Ölçüm (10.12.2026, 40 dakikalık oturum, uygulamanın kendi kayıtları): 27 ekipman dropunun 26'sında 1,3 sn içinde
    # tam bir slot doldu; drop satırı olmadan dolan slot ve tek bakışta iki slot birden dolması hiç görülmedi;
    # istiflenen eşyalar (44 Apples of Moradon) slot açmadı. Kayıtta (testler/veri/seviye_kayit_1) varsayılan seviyede
    # sayılan Composite Bow'un slotunda '+4' yazıyordu.
    # Emin olunmayan her durumda HİÇBİR ŞEY yapılmaz (varsayılan seviye kalır; elle işaretleme yerindedir):
    # pencereye birden çok drop ya da birden çok yeni slot düştüyse, etiket okunamadıysa, envanter kapalıysa.
    # Yalnızca bu bilgisayardaki karakterin dropları: başka üyenin (ikinci karakterin dahil) envanteri görünmez.
    # Bağımsız gözden geçirme (11.12.2026) şu açıkları buldu; hepsi 'yanlış dropa seviye yazma' yönündeydi:
    #  - değersiz / listede olmayan dropum kayda girmiyordu: onun slotu, aynı anda düşen başka dropuma yazılabiliyordu.
    #    Artık çantaya giren HER eşya pencerede yer tutar (skip kaydı): '<ben> got X' satırları ve 'Picked up X'
    #    satırları (oyun bunu yalnızca eşyayı alana yazar; ad okunamasa / 'got' satırı kaçsa bile kesindir).
    #  - eşya taşınıp boşalan yere iki bakış arasında yeni drop girince hiçbir slot 'boş' görülmüyordu: artık DOLU KALAN
    #    slotun etiketinin değişmesi de 'çanta karıştırıldı' sayılır.
    #  - bakışlar 3-6 sn aralıklıyken (yavaş bilgisayar) slotun asıl satırı pencerenin dışında kalabiliyordu: pencere
    #    artık bir önceki bakışa kadar geriye uzanır.
    GRADE_GAP = 6.0                  # iki envanter bakışı arası bundan uzunsa 'yeni doldu' denmez (pencere kapalıydı)
    GRADE_EMPTY = 2                  # slot en az bu kadar bakıştır BOŞ görüldüyse dolması 'yeni eşya'dır (titreme değil)
    GRADE_STACK = 3                  # bir eşya bu kadar kez etiketli slot açmadan düştüyse 'istiflenen eşya'dır (seviyesi olmaz)
    # slot dolarken bu kadar sn içinde çanta karıştırıldıysa (bir slot boşaldı / dolu slotun etiketi değişti) eşya
    # taşınmıştır, drop değildir. İki bakış aralığını (2 x 2,0 sn) kapsamalıdır: olaylar bakış anlarıyla ölçülür.
    GRADE_MOVE = 4.5
    GRADE_BEFORE, GRADE_AFTER = 2.0, 3.0      # slot, drop satırından en çok bu kadar sn ÖNCE / SONRA dolmuş görülür
    # Karar, slot dolduktan bu kadar sn sonra verilir: o pencereye düşecek her satır gelmiş ve SAYILMIŞ olmalıdır. Solo oyunda
    # drop, 'Picked up X' satırından PICKUP_WINDOW (4 sn) sonra sayılır; satır slottan GRADE_BEFORE (2 sn) sonra da görülebilir.
    GRADE_SETTLE = 7.0
    GRADE_KEEP = 20.0                # bekleyen kayıtlar bu kadar sn saklanır

    def _grade_on(self):
        return self.on("inv_grade", True) and self.on("inv_enabled")

    def _grade_pick(self, now, ik):
        """'Picked up X' satırı: BU bilgisayardaki karakterin çantasına bir eşya girdi (kilit altında). Kayıt pencerede
        yer tutar ama kendisine seviye yazılmaz (skip); aynı eşyanın bana yazılan dropu gelince onunla birleşir
        (bkz. _grade_own). Böylece adı okunamayan / başkasına yazılan / hiç okunamayan 'got' satırının eşyası da
        hesaba katılır; tek başına oyunda görüntü kesilip drop geç sayılırsa slot başka dropa yazılmaz."""
        if not self._grade_on():
            return
        for d in self._grade_drops:                          # '<ben> got X' önce gelmiş: kayıt zaten var
            if d["ik"] == ik and not d["pick"] and not d.get("picked") and 0 <= now - d["t"] <= self.PICKUP_WINDOW:
                d["picked"] = True
                return
        self._grade_drops.append({"t": now, "ts": None, "nk": None, "label": self.itemsb.display(ik), "ik": ik,
                                  "done": False, "skip": True, "pick": True})

    def _grade_own(self, seen, ts, nk, ik, label, skip):
        """Bana yazılan bir drop (kilit altında). seen: satırın görüldüğü an · ts: dropun sayıldığı an (drop_log'daki)
        · skip: değersiz / listede olmayan eşya (slotu onundur, seviye yazılmaz)."""
        if not self._grade_on():
            return
        best = None
        for d in self._grade_drops:                          # aynı eşyanın 'Picked up' kaydı varsa onunla birleşir
            if d["pick"] and d["ts"] is None and d["ik"] == ik and abs(seen - d["t"]) <= self.PICKUP_WINDOW + 1.0 \
                    and (best is None or abs(seen - d["t"]) < abs(seen - best["t"])):
                best = d
        if best is not None:
            best.update(ts=ts, nk=nk, label=label, skip=skip)
            return
        self._grade_drops.append({"t": seen, "ts": ts, "nk": nk, "label": label, "ik": ik, "done": False, "skip": skip,
                                  "pick": False})

    def _grade_scan(self, frame, cells, now):
        """Envantere her bakışta: dolu slotların köşesindeki '+N' etiketlerini okur (çizim için inv["lv"]), yeni dolan
        slotları ve çantanın karıştırıldığı anları kaydeder (kilit altında; bkz. detectors.read_grade). Yeni slotun
        etiketi ilk bakışta okunamadıysa bir sonraki bakışta bir kez daha denenir.
        'Yeni doldu' = slot en az GRADE_EMPTY bakıştır boştu, şimdi dolu. Tek bakışlık boş görünme (üstünden imleç /
        ipucu kutusu geçti, pencere yeniden çizildi) dolu bir slotu 'yeni eşya' yapmaz: yoksa o sırada düşen, slot
        açmayan bir dropa (istiflenen eşya) eski bir eşyanın seviyesi yazılabilirdi."""
        prev, self._inv_cells = self._inv_cells, (now, list(cells))
        cols, rows = self.inv_reader.cols, self.inv_reader.rows
        if len(cells) != cols * rows or frame is None:
            return
        # (okuma hızı 1 kare/sn iken bakışlar 6 sn aralıklıdır: sınır ona göre genişler, yoksa her bakış 'taze' sayılırdı)
        lim = max(self.GRADE_GAP, 1.5 * 6.0 / max(1, int(self.cfg.get("fps", 3) or 3)))
        fresh = prev is None or len(prev[1]) != len(cells) or len(self._inv_empty) != len(cells) or now - prev[0] > lim
        if fresh:
            self._inv_empty = [0] * len(cells)                # (pencere yeni açıldı: boşluk sayımı baştan)
            self._inv_since = None
        elif self._inv_since is None:
            self._inv_since = now
        self._inv_last = now
        empty, self._inv_empty = self._inv_empty, [0 if c else n + 1 for c, n in zip(cells, self._inv_empty)]
        H, W = frame.shape[:2]
        cw, ch = W / float(cols), H / float(rows)
        reads = []
        for i in range(len(cells)):
            if cells[i]:
                r, c = divmod(i, cols)
                reads.append(detectors.read_grade(frame[int(r * ch):int((r + 1) * ch), int(c * cw):int((c + 1) * cw)]))
            else:
                reads.append((None, "yok"))
        plv = None if fresh else self.inv.get("lv")           # bir önceki bakıştaki etiketler
        self.inv["lv"] = [v for v, _s in reads]
        wait = set()                                          # etiketi yeniden okunan yeni slotlar (değişmesi olağan)
        for f in self._grade_fills:
            if not f["done"]:
                wait.add(f["slot"])
                if not fresh:
                    f["seen"] = now                           # envantere son KESİNTİSİZ bakış (bkz. _grade_match)
            if f["lv"] is None and not f["again"] and not f["done"] and f["slot"] < len(cells) and cells[f["slot"]]:
                f["again"] = True
                f["lv"], f["st"] = reads[f["slot"]]
        if not fresh:
            n = len(cells)
            # çanta karıştırıldı: bir slot boşaldı ya da DOLU KALAN bir slotun etiketi değişti (içindeki eşya değişti:
            # eşya taşındı, boşalan yere iki bakış arasında yenisi girdi). Bu anlara yakın dolan slot drop sayılmaz.
            if any(prev[1][i] and not cells[i] for i in range(n)) or (
                    plv is not None and len(plv) == n
                    and any(prev[1][i] and cells[i] and (i not in wait or plv[i] is not None) and plv[i] != reads[i][0]
                            for i in range(n))):
                self._inv_gone.append(now)
            new = [i for i in range(n) if cells[i] and not prev[1][i] and empty[i] >= self.GRADE_EMPTY]
            for i in new:
                self._grade_fills.append({"t": now, "t0": prev[0], "slot": i, "lv": reads[i][0], "st": reads[i][1],
                                          "again": False, "n": len(new), "done": False, "seen": now})
        self._grade_match(now)

    def _grade_stack(self, label):
        """Bu eşya istiflenen (slot açmadan düşen: iksir, malzeme, meyve) bir eşya mı? Bu oturumda en az GRADE_STACK kez,
        envanter görünürken, etiketli bir slot açmadan düştüyse öyledir; etiketli slotla her bire bir eşleşme eşiği
        GRADE_STACK kadar yükseltir (tek bir rastlantı öğrenmeyi kalıcı durdurmasın). Pazarda + eki olmayan eşyalar
        ve iksirler baştan bilinir (bkz. _grade_fixed)."""
        return self._grade_fixed(label) or self._grade_none[label] >= self.GRADE_STACK * (self._grade_lab[label] + 1)

    def _grade_fixed(self, label):
        """Eşya listesine göre + seviyesi TAŞIMAYAN eşya: pazarda + eki yok ('ng') ya da iksir ('use')."""
        v = self.itemdb.items.get(self.itemdb.resolve(label)[0]) or {}
        return bool(v.get("ng") or v.get("use"))

    def _grade_match(self, now):
        """Yeni dolan slot ile çantama giren eşyanın satırını eşleştirir; yalnızca BİRE BİR eşleşmede seviyeyi işler
        (kilit altında; envantere her bakışta ve her turda check_timers'tan çağrılır). Sayaçlar (grade_stats):
        okundu = seviye işlendi · ayni = okunan seviye varsayılanla aynı · etiketsiz = slotta '+N' yok ·
        taninmadi = etiket okunamadı · belirsiz = pencerede birden çok eşya / slot · dropsuz = satırı olmadan dolan slot
        · tasindi = o sırada çanta karıştırıldı · seviyesiz = pazarda + seviyesi olmayan eşya · sayilmayan = slot
        değersiz / listede olmayan / bana yazılmamış bir eşyanın · supheli = eşya daha önce slot açmadan düşmüştü.
        Canlı deneme (11.12.2026): 14 dakikada 8 ekipman dropunun 8'i eşleşti; dokuzuncusu, pencereye aynı anda bir
        'Apples of Moradon' satırı düştüğü için belirsiz kaldı. Bu yüzden istiflenen eşyalar ÖĞRENİLİR (bkz.
        _grade_stack): pencerede birden çok eşya varsa onlar aday sayılmaz."""
        st = self.grade_stats
        if not self._grade_on():                              # ayar kapatıldı: bekleyen hiçbir şey işlenmez
            self._grade_fills, self._grade_drops = [], []
            return
        # Slot, bir önceki bakıştan bu yana herhangi bir anda dolmuş olabilir: pencere geriye en az o kadar uzanır.
        gap = lambda f: f["t"] - f.get("t0", f["t"])
        win = lambda d, f: -max(self.GRADE_AFTER, gap(f) + 0.5) <= d["t"] - f["t"] <= self.GRADE_BEFORE
        for f in self._grade_fills:
            if f["done"] or now - f["t"] < self.GRADE_SETTLE:
                continue
            f["done"] = True
            if any(abs(g - f["t"]) <= max(self.GRADE_MOVE, 2 * gap(f) + 0.5) for g in self._inv_gone):
                st["tasindi"] += 1
                for d in self._grade_drops:                   # o sıradaki satırlar 'slot açmadan düştü' diye öğrenilmez
                    if win(d, f):
                        d["moved"] = True
                continue
            ds = [d for d in self._grade_drops if not d["done"] and win(d, f)]
            if len(ds) > 1:
                real = [d for d in ds if not self._grade_stack(d["label"])]
                # ('+0' etiketi, pazarda + eki görünmediği için seviyesiz sayılan ama aslında seviyeli bir eşyanın (takı)
                # olabilir: o zaman etiket elenen eşyanındır; kalan tek adaya yazılmaz, pencere belirsiz kalır)
                if len(real) == 1 and not (f["lv"] == 0 and any(self._grade_fixed(d["label"]) for d in ds if d is not real[0])):
                    ds = real
            if not ds:
                st["dropsuz"] += 1                            # eşya satın alındı / depodan alındı / başkası verdi
                continue
            if any(d["t"] > f.get("seen", f["t"]) for d in ds):
                # Satır, envantere son kesintisiz bakıştan SONRA geldi (envanter kapandı / takip duraklatıldı / kare
                # gelmedi): o eşyanın kendi slotu görülemedi. Bu slot başka bir eşyanın olabilir (ör. az önce VIP çantadan
                # alınan +8): seviye yazılmaz; satırlar 'slot açmadan düştü' diye de öğrenilmez.
                st["belirsiz"] += 1
                for d in ds:
                    d["moved"] = True
                continue
            others = [g for g in self._grade_fills if g is not f and any(win(d, g) for d in ds)]
            if len(ds) > 1 or others or f["n"] != 1:
                st["belirsiz"] += 1
                for d in ds:
                    d["done"] = True
                for g in others:
                    g["done"] = True
                for d in self._grade_drops:                   # iptal edilen slotların penceresindeki öteki satırlar: slotları
                    if not d["done"] and any(win(d, g) for g in others):     # vardı, eşleştirilemedi -> 'slot açmadan
                        d["moved"] = True                     # düştü' diye öğrenilmez
                continue
            d = ds[0]
            if f["lv"] is None and f["st"] == "yok":          # etiketsiz slot açtı (istiflenen eşyanın ilki)
                d["done"] = True
                self._grade_none[d["label"]] += 1
                st["etiketsiz"] += 1
                continue
            if self._grade_stack(d["label"]):                 # istiflenen eşyanın yanında etiketli slot doldu: drop değil
                st["seviyesiz" if self._grade_fixed(d["label"]) else "dropsuz"] += 1
                continue
            d["done"] = True
            lb = d["label"]
            # Bu eşya, etiketli slotla eşleştiğinden DAHA ÇOK kez slot açmadan düştüyse (istiflenen eşya olabilir; bu slot
            # başka bir eşyanın olabilir) eşleşme şüphelidir: yazılmaz, yalnızca kaydedilir. Kanıt dengelenince (bir
            # sonraki bire bir eşleşme) ekipman olduğu anlaşılır.
            doubt = self._grade_none[lb] > self._grade_lab[lb] + self._grade_sus[lb]
            if doubt:
                self._grade_sus[lb] += 1
            if d["skip"]:                                     # slot bu eşyanın; ama değersiz / listede yok / bana yazılmadı
                if not doubt:
                    self._grade_lab[lb] += 1
                st["sayilmayan"] += 1
                continue
            if doubt:
                st["supheli"] += 1
                continue
            self._grade_lab[lb] += 1
            if f["lv"] is None:
                st["taninmadi"] += 1
                continue
            if (self.itemdb.items.get(self.itemdb.resolve(d["label"])[0]) or {}).get("ng"):
                st["seviyesiz"] += 1
                continue
            try:
                new = self.set_grade(d["ts"], self._disp(d["nk"]), d["label"], f["lv"])
            except ValueError:                                # eşya listede yok / drop bu arada elle değiştirildi
                st["islenemedi"] += 1
                continue
            if new != d["label"]:
                st["okundu"] += 1
                self.grade_new.append(self.itemdb.resolve(new))
            else:
                st["ayni"] += 1
        keep = []
        for d in self._grade_drops:
            if now - d["t"] <= self.GRADE_KEEP:
                keep.append(d)
            elif not d["done"] and not d.get("moved") and self._inv_since is not None \
                    and self._inv_since <= d["t"] - self.GRADE_BEFORE \
                    and self._inv_last >= d["t"] + self.GRADE_AFTER \
                    and not any(abs(g - d["t"]) <= self.GRADE_MOVE + self.GRADE_AFTER for g in self._inv_gone):
                # envanter görünürken slot açmadan düştü. Çanta karıştırılırken düşen eşya sayılmaz: az önce boşalan
                # slota giren ekipman da 'yeni doldu' görünmez.
                self._grade_none[d["label"]] += 1
        self._grade_drops = keep
        self._grade_fills = [f for f in self._grade_fills if now - f["t"] <= self.GRADE_KEEP]
        self._inv_gone = [g for g in self._inv_gone if now - g <= 2 * self.GRADE_KEEP]

    def _inv_eta(self, now, free):
        """Envanterin dolmasına kalan süre (sn) — son 30 dakikadaki net slot artışına göre; artmıyorsa None.
        (Satış ve istiflenen eşyalar yüzünden slot sayısı her dropta artmaz; bu yüzden gerçek doluluk izlenir.)"""
        h = [(t, u) for t, u in self._inv_hist if now - t <= 1800]
        if len(h) < 20 or h[-1][0] - h[0][0] < 300 or free <= 0:
            return None
        k = max(3, len(h) // 10)
        u0 = sorted(u for _t, u in h[:k])[k // 2]             # uçlarda ortanca: tek karelik yanlış okuma etkilemesin
        u1 = sorted(u for _t, u in h[-k:])[k // 2]
        dt = h[-1][0] - h[0][0]
        if u1 - u0 < 2:
            return None
        return free / ((u1 - u0) / float(dt))

    # ------------------------------------------------------------ Genie
    def process_chat(self, frame):
        if "chat" in self._reader_reset:                      # bölge Kurulum'dan değişti (bkz. regions_changed)
            self._reader_reset.discard("chat")
            self.chat_reader.reset(grid=True)
        if not self._ocr_gate("chat"):
            return False                                      # Tesseract payı dolu: sohbet bir sonraki turda (5.0)
        m = self._ocr_mark()
        try:
            lines = self.chat_reader.read(frame, lambda blue: True)
        finally:
            self._ocr_done("chat", m)
        self.dbg["chat"] = self.chat_reader.stats["ocr"]
        now = time.time()
        with self.lock:
            for _b, text in lines:
                g = detectors.parse_genie(text)
                if g:
                    self._genie(g[0], g[1], now)

    def _genie(self, kind, raw_name, now):
        nk = self.names.resolve(raw_name)
        if nk is None:
            return
        is_me = nk == self.main_key
        if not is_me and not (self.cfg.get("genie_party") and nk[0] == "p"):
            return
        who = self._disp(nk)
        g = self.genie.setdefault(nk, {"stopped": None, "running": None, "alarmed": False})
        if kind == "stop":
            if g["running"] is not False:
                g.update(stopped=now, running=False, alarmed=False)
                self.log("genie", "%s Genie'yi durdurdu" % who)
        else:
            was = g["alarmed"]
            g.update(stopped=None, running=True, alarmed=False)
            self.log("genie", "%s Genie'yi %sbaşlattı" % (who, "yeniden " if was else ""))
        self.state["genie"] = any(x["alarmed"] for x in self.genie.values())
        self.version += 1

    def check_timers(self, now=None):
        now = now or time.time()
        self._recon_flush(now)
        if self.digits is not None:
            self.digits.flush()
        if self.log_reader.memory is not None:
            self.log_reader.memory.flush()
        mins = int(self.cfg.get("genie_minutes", 5) or 5)
        with self.lock:
            if not self.ended:
                self._recon_fix(now)
                self._grade_match(now)                        # (5.2) envanter kapansa da bekleyen eşleşmeler karara bağlanır
            for nk, g in self.genie.items():
                if g["stopped"] and not g["alarmed"] and now - g["stopped"] >= mins * 60:
                    g["alarmed"] = True
                    self._alarm("genie", "%s: Genie %d dakikadır kapalı" % (self._disp(nk), mins), self.on("genie_enabled"))
            self.state["genie"] = any(x["alarmed"] for x in self.genie.values())

    # --------------------------------------------------- parti can barları
    def process_party_hp(self, frame):
        """Parti paneli: üyelerin can barları; kişi sayısı ve adlar da buradan okunur (4.3'ten beri; eski yöntem, Party
        War Board, 5.1'de kaldırıldı). Can uyarıları yalnızca 'hp_enabled' açıkken verilir; barlar her zaman gösterilir."""
        slots = self.hp.analyze(frame, 8)
        now = time.time()
        raw_names = None
        if self._names_due(slots, now, frame):
            if self._ocr_gate("names", now):
                m = self._ocr_mark()
                try:
                    raw_names = self.hp.read_names(frame, slots, variant=self._pn["variant"])
                finally:
                    self._ocr_done("names", m)
                # bu okumanın yazı imzaları: adlar oturunca, imza değişmedikçe yeniden okunmaz (bkz. _names_due)
                self._pn.update(sig=self.hp.name_sigs(frame, slots), read_t=now, reads=self._pn["reads"] + 1)
            else:                                             # Tesseract payı dolu: adlar bir sonraki çağrıda okunur
                self._pn["t"] = 0.0
                self._pn["variant"] ^= 1
        thr = int(self.cfg.get("hp_threshold", 30))
        secs = float(self.cfg.get("hp_seconds", 3))
        alarms = self.on("hp_enabled")
        with self.lock:
            self.dbg["party"] = len(slots)
            self._party_count(len(slots), now)
            members, seen = [], set()
            chosen = self._party_names(slots, raw_names)
            for s in slots:
                key, who, hint = chosen.get(s["slot"], (None, "Üye %d" % (s["slot"] + 1), None))
                known = key is not None
                pct = int(round(s["pct"]))
                watched = alarms
                # key: kişi anahtarı (adı bilinmiyorsa None) · me: bu satır sensin · hint: adı oturmamış üyenin en sık okunuşu
                members.append({"name": who, "pct": pct, "watched": watched, "low": who in self._hp_alarmed,
                                "known": known, "key": key, "me": known and key == self.main_key, "hint": hint})
                seen.add(who)
                if not watched:
                    self._hp_low.pop(who, None)
                    self._hp_alarmed.discard(who)
                    continue
                if pct < thr:
                    since = self._hp_low.setdefault(who, now)
                    if now - since >= secs and who not in self._hp_alarmed:
                        self._hp_alarmed.add(who)
                        msg = "%s: can barı boş (ölmüş olabilir)" % who if pct <= 1 else "%s canı %%%d (eşik %%%d)" % (who, pct, thr)
                        self.log("can", msg, "alarm")
                elif pct >= thr + 5:
                    self._hp_low.pop(who, None)
                    if who in self._hp_alarmed:
                        self._hp_alarmed.discard(who)
                        self.log("can", "%s canı düzeldi (%%%d)" % (who, pct))
            for who in list(self._hp_low):
                if who not in seen:
                    self._hp_low.pop(who, None)
                    self._hp_alarmed.discard(who)
            if [m["name"] for m in members] != [m["name"] for m in self.party_hp] \
                    or [m["pct"] for m in members] != [m["pct"] for m in self.party_hp]:
                self.version += 1
            self.party_hp = members
            self.state["hp"] = bool(self._hp_alarmed)
            self._me_check(members, now)
            self._sync_alts()                    # kayıtlı ikinci karakterin panelde göründüyse bu oturumda da tanınır

    ME_MISSING_SEC = 90              # kendi adın bu kadar süre panelde bulunamazsa (ve ekrandan okunamadıysa) haber verilir

    def _me_check(self, members, now):
        """Partideyken panel seni de gösterir. Bütün üyelerin adı biliniyor ama hiçbiri 'sen' değilse karakter adın
        yanlıştır (drop satırlarından yanlış çıkarılmış ve sol üstteki ad da okunamıyor): bir kez haber verilir.
        (kilit altında)"""
        lost = (len(members) >= 2 and self.main_key is not None and self.main_src != "ekran"
                and all(m["known"] for m in members) and not any(m["me"] for m in members))
        if not lost:
            self._me_missing = None
            return
        self._me_missing = self._me_missing or now
        if now - self._me_missing >= self.ME_MISSING_SEC and not self._me_warned:
            self._me_warned = True
            self.log("bilgi", "Karakter adın (%s) parti panelinde görünmüyor ve sol üstteki ad okunamadı. Parti: %s. "
                              "Kurulum'da 'karakter adı' bölgesini yenile ('Otomatik bul'); "
                              "o zamana kadar diğer üyelerin tahmini coin'i adsız pay olarak tutulur."
                     % (self.main_display(), ", ".join(m["name"] for m in members)))

    # --------------------------------------------------- parti paneli adları (oylama)
    NAMES_FORCE = 120.0              # adların yazısı değişmese de en geç bu kadar saniyede bir yeniden okunur

    def _names_due(self, slots, now, frame=None):
        """Parti adları şimdi (yeniden) okunsun mu? Adlar belirsizken 2,5 sn'de bir, oturunca 15 sn'de bir BAKILIR.
        Kişi sayısı değişince oylar sıfırlanır (biri çıkınca alttakiler yukarı kayar).
        5.0: adlar oturmuşsa ve hepsinin yazı imzası (bkz. detectors.PartyHP.name_sigs) son okumadakiyle aynıysa
        Tesseract çağrılmaz. Slottaki üye değişirse (biri çıkıp yerine başkası girdi, sen başka karakterle girdin) imza
        değişir ve adlar hemen okunur. (4.22: oturmuş adlar da 15 saniyede bir yeniden okunuyordu.)"""
        pn = self._pn
        if not slots:
            return False
        if len(slots) != pn["n"]:
            pn.update(n=len(slots), votes={}, last={}, t=0.0, sig=None)
        ch = [self._slot_choice(s["slot"]) for s in slots]
        settled = all(c[2] for c in ch)
        if now - pn["t"] < (15.0 if settled else 2.5):
            return False
        # (adı hâlâ çözülememiş üye varsa okumalar sürer: farklı karelerden gelen okumalar oylamayı ilerletir)
        if settled and all(c[0] is not None or c[1] is not None for c in ch) and pn["sig"] is not None                 and now - pn["read_t"] < self.NAMES_FORCE:
            if self.hp.name_sigs(frame, slots, pn["sig"]) == pn["sig"]:
                pn["t"] = now
                pn["same"] += 1
                return False
        pn["t"] = now
        pn["variant"] ^= 1
        return True

    def _slot_choice(self, slot):
        """Bir slotun oyları: (bilinen üye anahtarı ya da None, tutarlı ham okuma ya da None, karar oturdu mu,
        en sık okunuş ya da None)."""
        v = self._pn["votes"].get(slot)
        if not v:
            return None, None, False, None
        # Kişi SON 6 okumadan seçilir: slottaki üye, kişi sayısı değişmeden değişebilir (biri çıkıp yerine başkası girdi;
        # sen başka karakterle girdin). 4.17'de 12 okumanın tamamı oylanıyordu: eski üyenin oyları tükenene kadar
        # (okumalar oturmuşken 15 sn'de bir: dakikalarca) slot eski adı gösteriyordu.
        recent = list(v)[-6:]
        keys = collections.Counter(k for k, _r in recent if k)
        key = None
        if keys:
            top = keys.most_common(2)
            if (len(top) == 1 or top[0][1] > top[1][1]) and (top[0][1] >= 2 or len(recent) <= 2):
                key = top[0][0]
        raws = collections.Counter(r for _k, r in recent if r)
        hint = raws.most_common(1)[0][0] if raws else None
        raw = None
        if raws and not key:
            r1, c1 = raws.most_common(1)[0]
            if c1 >= 3 and len(r1) >= 4:
                raw = r1                        # bilinmeyen üye: son okumalarda aynı yazı en az 3 kez geçtiyse adı odur
        # oturdu: kişi en az 2 oyla seçili VE son okuma da onu gösteriyor (göstermiyorsa üye değişmiş olabilir: sık oku)
        return key, raw, bool(key and keys[key] >= 2 and v[-1][0] == key) or (not key and len(v) >= 8), hint

    def _party_names(self, slots, raw_names):
        """Okumaları oylara işler ve her slotun kişisini seçer: {slot: (kişi anahtarı | None, görünen ad, ipucu)}.
        Bilinen bir üyeye benzeyen okuma o üyeye oy verir. Hiçbir üyeye benzemeyen ama AYNI yazımla en az 3 kez okunan
        ad YENİ ÜYEDİR ve deftere eklenir (4.18): parti, Ayarlar'a tek tek ad yazmadan kendiliğinden tanınır. Böyle
        öğrenilen adın yazımı kesin değildir (bkz. NameBook.soft): paneldeki çoğunluk okumasını izler, üyenin ilk
        dropunda mesaj kutusundaki yazıma geçer. Bir kişi yalnızca bir slotta olabilir. (kilit altında)"""
        pn = self._pn
        if raw_names is not None:
            for s in slots:
                raw = raw_names.get(s["slot"])
                key = self.names.match(raw)[0] if raw else None
                if key is None and raw:
                    key = self._panel_alias(s["slot"], raw)   # o slottaki kesin üyenin bozuk okunuşu mu
                pn["votes"].setdefault(s["slot"], collections.deque(maxlen=12)).append((key, raw))
        out, used = {}, set()
        strength = lambda s: -sum(1 for k, _r in pn["votes"].get(s["slot"], ()) if k)
        for s in sorted(slots, key=strength):
            slot = s["slot"]
            key, raw, _ok, hint = self._slot_choice(slot)
            prev = pn["last"].get(slot)
            if not key and raw:                 # son okumalar tutarlı biçimde BAŞKA (bilinmeyen) bir adı gösteriyor
                key = self._panel_member(slot, raw, prev, used)
            elif not key and prev and any(k == prev for k, _r in list(pn["votes"].get(slot, ()))[-6:]):
                key = prev                      # son okumalarda oylar eşit / kararsız: son kararı koru
            if key and key not in used:
                if key != prev:
                    self._panel_arrival(slot, key, prev)
                pn["last"][slot] = key
                used.add(key)
                self._panel_spelling(slot, key)
                out[slot] = (key, self._disp(key), None)
            else:
                out[slot] = (None, "Üye %d" % (slot + 1), hint)
        self._panel_ghosts(out)
        return out

    def _panel_member(self, slot, raw, prev, used):
        """Panelde tutarlı okunan bilinmeyen adı üye olarak deftere ekler; kişi anahtarını döndürür. (kilit altında)
        Slotun önceki kişisi de panelden öğrenilmişse ve adı hiçbir drop satırında doğrulanmadıysa (hâlâ 'soft'), o ad
        bu adın bozuk okunuşuydu: eskisi yenisine katılır (tahmini coin'i ve zayıf benzerlikle ona yazılmış dropları
        taşınır), listede hayalet kişi kalmaz.
        Slotun önceki kişisi KESİNLEŞMİŞ bir üyeyse yeni ad onun bozuk okunuşu olabilir: kimin yerine geldiği not edilir
        (bkz. _panel_arrival), o üye slota geri dönerse yeni ad ona katılır (bkz. _panel_ghosts)."""
        key = self.names.add_panel(raw)
        if key is None:
            return None
        v = self._pn["votes"][slot]
        self._pn["votes"][slot] = collections.deque(((key if r == raw else k, r) for k, r in v), maxlen=v.maxlen)
        now = time.time()
        if prev and prev != key and prev not in used and prev[0] == "p" and prev[1] in self.names.soft \
                and prev != self.main_key:
            self._move_person(prev, key)
            self.names.merge(prev, key)
            b = (self._pn.get("born") or {}).pop(prev, None)    # bozuk okuma başka bir bozuk okumaya döndü: kökeni aynı
            if b and key not in self._mine() and not self.items.get(key):
                self._pn["born"].setdefault(key, [b[0], slot, b[2], now, self._pn["n"]])
        self._dirty()
        return key

    def _panel_arrival(self, slot, key, prev):
        """Bir slota YENİ biri oturdu: panelde ilk kez görülen ya da o slottaki üyenin yerini alan ad. Gerçek bir üye mi,
        yoksa o slottaki üyenin bozuk okunuşu mu olduğu sonradan anlaşılır (bkz. _panel_ghosts); kimin yerine geldiği not
        edilir: [yerini aldığı üye ya da None, slot, geliş, son görülme, o andaki kişi sayısı]. (kilit altında)
        Bozuk okuma iki yoldan 'üye' olur: aynı bozuk yazım üst üste okununca yeni kişi açılır ('Navabtytvater'), ya da
        bozuk okuma Ayarlar'daki 'bilinen adlar'dan birine eşlenir (partide olmayan 'PressNaughtyThief'). İkisi de
        burada kaydedilir. Kendi karakterin ve bu oturumda dropu olan üyeler şüpheli değildir: kaydedilmez."""
        born = self._pn.setdefault("born", {})
        if key in born or key in self._mine() or self.items.get(key):
            return
        b = born.get(prev) if prev else None            # yerini aldığı ad da şüpheliyse köken onunkidir
        now = time.time()
        born[key] = [b[0] if b else prev, slot, now, now, self._pn["n"]]

    ALIAS_MIN = 0.8                  # panel okuması slotun kesin üyesine en az bu kadar benziyorsa onun bozuk okunuşudur
    GHOST_LIFE = 600.0               # panelden öğrenilmiş ad bu süreden uzun partide kaldıysa gerçek üyedir (katılmaz)

    def _panel_alias(self, slot, raw):
        """Bilinen hiçbir üyeye bağlanamayan panel okuması, o SLOTTAKİ kesinleşmiş üyenin bozuk okunuşu mu? Öyleyse o
        üyenin anahtarı, değilse None. (kilit altında)

        Panel yazısı oyun dünyasının üstünde durur; adın sonuna simge / çerçeve parçası 'harf' diye eklenebilir
        ('SilentBoss' -> 'SilentBosslh'). 4.17'nin ikiz ad kuralı (2+ harf uzun ad başka kişidir: 'PressDreas' /
        'PressDreasen') böyle okumayı o üyeye bağlamaz; aynı bozuk yazım üç kez okununca da 4.18 onu YENİ ÜYE sayıyordu:
        listede hayalet kişiler oluşuyor, tahmini coin onlara yazılıyordu. İkiz adlar aynı anda partideyken herkes
        KENDİ slotunda kendi adıyla okunur; slot değişmeden gelen çok benzer bir yazım ise o slottaki üyenin kendisidir.
        Daha önce hayalet olduğu anlaşılmış bir yazım (bkz. _panel_ghosts) doğrudan asıl üyeye bağlanır."""
        d = core._nk(core._clean_name(raw))
        if len(d) < 4:
            return None
        k = (self._pn.get("alias") or {}).get(d)
        if k is not None and k[1] in self.names.party.spell:
            return k
        prev = self._pn["last"].get(slot)
        if not prev or prev[0] != "p" or prev[1] in self.names.soft or prev[1] not in self.names.party.spell:
            return None
        return prev if core._ratio(d, core._nk(self.names.display(prev))) >= self.ALIAS_MIN else None

    def _panel_ghosts(self, out):
        """Panelde yanlış okunup 'üye' sayılmış adları asıl üyeye geri katar. (kilit altında)

        Bir slotta tutarlı ama bilinmeyen bir yazım okunursa ('NaughtyHunter' -> 'Navabtytvater') ya da okuma partide
        olmayan bilinen bir ada eşlenirse ('PressNaughtyThief') bunun gerçek bir üye mi yoksa bozuk okuma mı olduğu o
        an bilinemez: ad slota oturur ve tahmini coin alır. Sonra KİŞİ SAYISI DEĞİŞMEDEN aynı slotta, bu oturumda drop
        satırında doğrulanmış bir üye okunursa (slotun asıl üyesi geri döndü) ve o ad hiç doğrulanmadıysa (hiçbir drop
        satırında geçmedi, kısa süre göründü) bozuk okumaydı: tahmini coin'i o üyeye taşınır; panelden öğrenilmiş ad
        defterden silinir ve aynı yazım bir daha kişi açmaz (Ayarlar'daki bilinen ad defterde kalır).
        Kişi sayısı değiştiyse üye gerçekten ayrılmıştır: dokunulmaz. Slotta henüz doğrulanmamış biri varsa beklenir.
        4.18 - 4.19.1'de böyle adlar raporda birkaç bin coin'lik 'üyeler' olarak kalıyordu."""
        born = self._pn.get("born")
        if not born:
            return
        now, n = time.time(), self._pn["n"]
        at = {k: slot for slot, (k, _d, _h) in out.items() if k}
        mine = self._mine()
        for s, (a, slot, t0, t1, n0) in list(born.items()):
            if self.items.get(s) or s in mine or t1 - t0 > self.GHOST_LIFE:
                del born[s]                                   # drop satırında doğrulandı / uzun süredir partide: gerçek kişi
                continue
            if s in at:
                born[s][1], born[s][3], born[s][4] = at[s], now, n      # hâlâ panelde
                continue
            if n != n0 or now - t1 > self.GHOST_LIFE:
                del born[s]                                   # kişi sayısı değişti (gerçekten ayrıldı) / çoktandır yok
                continue
            x = out.get(slot, (None,))[0]
            if x is None or x[0] != "p" or x[1] in self.names.soft or (a is not None and x != a):
                continue                                      # slot okunamıyor ya da başka şüpheli ad var: beklenir
            if not (self.items.get(x) or x == self.main_key):
                continue                                      # slottaki üye henüz drop satırında doğrulanmadı: beklenir
            del born[s]
            soft = s[0] == "p" and s[1] in self.names.soft
            alias = core._nk(self.names.display(s))
            self._move_person(s, x)
            if soft and self.names.drop(s):
                self._pn.setdefault("alias", {})[alias] = x
            for sl, v in list(self._pn["votes"].items()):
                self._pn["votes"][sl] = collections.deque(((x if k == s else k, r) for k, r in v), maxlen=v.maxlen)
            if x == self.main_key:
                self._uncredit(x)                             # kendine tahmini coin yazılmaz
            self._dirty()

    def _panel_spelling(self, slot, key):
        """Panelden öğrenilmiş (henüz drop satırında görülmemiş) üyenin yazımı paneldeki çoğunluk okumasını izler:
        ilk tutarlı okuma bozuksa ('SemGG') doğrusu çoğunluğa geçince ('SamGG') ad düzelir. (kilit altında)"""
        if key[0] != "p" or key[1] not in self.names.soft:
            return
        raws = collections.Counter(r for k, r in self._pn["votes"].get(slot, ()) if r and k == key)
        if not raws:
            return
        r1, c1 = raws.most_common(1)[0]
        cur = self.names.display(key)
        if r1 != cur and c1 >= 3 and len(r1) >= 4 and c1 > raws.get(cur, 0):
            self.names.respell(key, r1)
            self._dirty()

    # --------------------------------------------------- kendi can / mana
    def process_self(self, frame):
        """Sol üstteki kendi can/mana barların (her tur, sadece piksel). Can 0 görülürse ölüm diyalogunun
        yazısı okunmadan 'öldü' uyarısı verilir; can eşiğin altında kalırsa 'canın düşük' uyarısı."""
        slots = self.selfbars.analyze(frame, 1)
        now = time.time()
        nums = None
        thr = int(self.cfg.get("self_hp_threshold", 20))
        low_px = False
        if slots:
            px = float(slots[0]["pct"]) if slots[0]["bar"] else 0.0
            low_px = 1.0 <= px < thr and self.on("self_hp_enabled", True) and not self._self_alarmed
            # 'şimdi/en çok' yazısı: gösterim içindir; bar 'düşük' diyorsa uyarıdan önce yazıyla doğrulanır. 5.0'da sırayla:
            #   1) yazının pikselleri son okunan yazıyla aynıysa değer de aynıdır: hiçbir şey okunmaz
            #   2) rakam okuyucu (şekilleri öğrendiyse): Tesseract'sız, en çok saniyede bir (bar 'düşük' diyorsa hemen)
            #   3) Tesseract (okuyucu hazır değil / emin değil): 4.22'deki gibi 4 saniyede bir ve paya tabi; bar 'düşük'
            #      diyorsa beklemez (uyarıdan önceki doğrulama ertelenemez). Okuyucu bu okumadan öğrenir.
            # (4.22: değişsin değişmesin 4 saniyede bir Tesseract; bar düşükken her turda.)
            grey = self.selfbars.number_image(frame)
            sig = (grey.shape, (grey >= 160).tobytes()) if grey is not None else None
            d = self.digits
            if sig is not None and sig == self._me_sig and self._me_nums is not None:
                nums = self._me_nums
                self.me_num["ayni"] += 1
            else:
                if d is not None and grey is not None and (low_px or now - self._me_tpl_t >= 1.0):
                    self._me_tpl_t = now
                    nums = d.read_hp(grey, lambda g: self._ocr_call("self", self.selfbars.numbers, frame))
                    self.me_num["sablon"] += nums is not None
                if nums is None and now - self._me_num_t >= (0.0 if low_px else 4.0) and (low_px or self._ocr_gate("self", now)):
                    self._me_num_t = now
                    m = self._ocr_mark()
                    try:
                        nums = self.selfbars.numbers(frame)
                    finally:
                        self._ocr_done("self", m)
                    self.me_num["tesseract"] += 1
                    if nums and d is not None and grey is not None:
                        d.hp(grey, nums)
                if nums:
                    self._me_sig, self._me_nums = sig, nums
        with self.lock:
            if not slots:
                if self.me["seen"] and now - self.me["t"] > 5:
                    self.me["seen"] = False
                    self.version += 1
                self._hp0 = 0
                return
            s = slots[0]
            hp = float(s["pct"]) if s["bar"] else 0.0
            if nums:
                self.me.update(cur=nums[0], max=nums[1], num_t=now)
            elif now - self.me.get("num_t", 0) > 12:
                self.me.update(cur=None, max=None)
            if low_px and nums and nums[1] and nums[0] * 100.0 / nums[1] >= thr + 5:
                hp = nums[0] * 100.0 / nums[1]     # bar düşük gösteriyor ama yazı öyle demiyor (etki altında bar şaşabiliyor)
            new = (int(round(hp)), int(round(s.get("mp") or 0)))
            if new != (self.me["hp"], self.me["mp"]) or not self.me["seen"]:
                self.version += 1
            self.me.update(seen=True, hp=new[0], mp=new[1], t=now)
            self._hp0 = self._hp0 + 1 if hp < 1.0 else 0
            if self._hp0 >= 2:
                self._flag("dead", "hp", True, "KARAKTER ÖLDÜ", "alarm_dead")
            elif hp >= 3.0:
                self._flag("dead", "hp", False, "KARAKTER ÖLDÜ", "alarm_dead")
            if self.on("self_hp_enabled", True) and 1.0 <= hp < thr and not self.state["dead"]:
                self._self_low = self._self_low or now
                if now - self._self_low >= float(self.cfg.get("hp_seconds", 3)) and not self._self_alarmed:
                    self._self_alarmed = True
                    self.state["selfhp"] = True
                    self.log("can", "CANIN DÜŞÜK: %%%d (eşik %%%d)" % (hp, thr), "alarm")
            elif hp >= thr + 5 or hp < 1.0 or not self.on("self_hp_enabled", True):
                self._self_low = None
                if self._self_alarmed:
                    self._self_alarmed = False
                    self.state["selfhp"] = False
                    if hp >= thr + 5:
                        self.log("can", "Canın düzeldi (%%%d)" % hp)

    # ------------------------------------------------------------ parti
    def _party_count(self, n, now):
        """Okunan kişi sayısını işler: şimdiki sayı, referans sayı ve 'parti azaldı' uyarısı (kilit altında).
        Pencereler zamana göredir (okuma sıklığı kaynağa göre değişir): tek karelik eksik okuma sayıyı düşürmez."""
        self.party_hist.append((now, n))
        while self.party_hist and now - self.party_hist[0][0] > 30:
            self.party_hist.popleft()
        last = lambda sec: [v for t, v in self.party_hist if now - t <= sec]
        cur_now = max(last(3.0))
        if cur_now != self.party_now:
            self.version += 1
        self.party_now = cur_now
        if cur_now >= 2:
            self._party_seen, self._party_last = now, cur_now
        if len(self.party_hist) < 4 or now - self.party_hist[0][0] < 4.0:
            return
        if not self.ref:
            if max(last(6.0)) >= 2:                       # partide en az 2 kişi olur; 1 = okuma hatası
                self.ref = max(last(6.0))
                self.log("parti", "Referans parti sayısı: %d" % self.ref)
            return
        if min(last(5.0)) > self.ref and min(last(5.0)) >= 2:
            self.ref = min(last(5.0))
            self.log("parti", "Partiye katılım: yeni referans %d" % self.ref)
        cur = max(last(6.0))                              # ~6 sn boyunca hep düşükse gerçekten azalmıştır
        if cur < self.ref:
            if not self.state["party_low"]:
                self.state["party_low"] = True
                self._low_since = now
                if cur == 0:
                    msg = "Parti görünmüyor (parti dağıldı ya da parti paneli kapandı)"
                else:
                    msg = "Parti %d → %d kişi (azaldı)" % (self.ref, cur)
                self._alarm("parti", msg, self.on("alarm_party"))
            elif now - self._low_since > 120:
                self.state["party_low"] = False
                if cur >= 2:
                    self.log("parti", "Parti %d kişiyle devam ediyor, yeni referans %d" % (cur, cur))
                    self.ref = cur
                else:
                    self.log("parti", "Partisiz (solo) devam ediliyor")
                    self.ref = 0
                    self._party_seen = 0.0
                    self.party_hp, self._hp_low, self._hp_alarmed = [], {}, set()
                    self.state["hp"] = False
        elif self.state["party_low"]:
            self.state["party_low"] = False
            self.log("parti", "Parti sayısı normale döndü (%d)" % cur)

    def _flag(self, key, src, on, msg, opt):
        """Bir durumun (ör. ölüm) birden çok kaynağı olabilir: ekrandaki yazı ve can barı. Herhangi biri 'var'
        diyorsa durum sürer; uyarı ilk kaynakta bir kez verilir, hepsi 'yok' deyince biter. (kilit altında)"""
        srcs = self._flags.setdefault(key, set())
        was = bool(srcs)
        (srcs.add if on else srcs.discard)(src)
        if srcs and not was:
            self.state[key] = True
            self._alarm(key, msg, self.on(opt))
        elif was and not srcs:
            self.state[key] = False
            self.log(key, msg.split(" (")[0] + " durumu sona erdi")

    # ------------------------------------------------------- ölüm / dc
    # 5.0 — ekran ortası yalnızca oyunun onay penceresi görünürken okunur (bkz. detectors.dialog_frame). Pencere
    # görünmüyorken de ALERT_IDLE saniyede bir okunur: çerçevenin tanınmadığı bir düzen (çok büyük arayüz ölçeği, elle
    # daraltılmış bölge) olursa bağlantı kopması yine yakalanır, yalnızca en çok bu kadar gecikir. Böyle bir okuma
    # pencereyi bulursa (çerçeve tanınmadığı hâlde yazı okundu) kapıya o çalışmada bir daha güvenilmez: eskisi gibi her
    # seferinde okunur. Yazı bir kez görüldükten sonra durum bitene kadar her seferinde okunur ('bitti' kararını
    # yalnızca okuma verir).
    ALERT_IDLE = 20.0

    def process_alert(self, frame):
        """Ekran ortasındaki yazı: bağlantı koptu / öldün. Dönüş False: Tesseract payı dolu olduğu için bu tur okunmadı
        (işçi bir sonraki turda yeniden çağırır; bkz. _ocr_gate)."""
        now = time.time()
        a = self._alert
        try:
            box = detectors.dialog_frame(frame, self.cfg.get("ui_scale"))[0]
        except Exception:
            box = True                                        # (ölçülemedi: eskisi gibi oku)
        active = bool(self._pos["dc"] or self._pos["dead"]
                      or any("dialog" in self._flags.get(k, ()) for k in ("dc", "dead")))
        if not (box or active or a["off"] or now - a["t"] >= self.ALERT_IDLE):
            a["skip"] += 1
            return None
        if not self._ocr_gate("alert"):
            return False
        m = self._ocr_mark()
        try:
            txt = core.ocr_text(core.prep_for_ocr(frame, 2), psm=6)
        finally:
            self._ocr_done("alert", m)
        dc, dead = core.alert_flags(txt)
        now = time.time()
        a["t"] = now
        a["ocr"] += 1
        a["box"] += bool(box)
        if (dc or dead) and not box:
            a["miss"] += 1
            a["off"] = True
        with self.lock:
            self._check_inventory(txt, now)
            for key, val, msg, opt in (("dc", dc, "BAĞLANTI KOPTU (disconnect)", "alarm_dc"),
                                       ("dead", dead, "KARAKTER ÖLDÜ", "alarm_dead")):
                if val:
                    self._pos[key] += 1
                    self._neg[key] = 0
                    if self._pos[key] >= 2:
                        self._flag(key, "dialog", True, msg, opt)
                else:
                    self._neg[key] += 1
                    self._pos[key] = 0
                    if self._neg[key] >= 3:               # tek karelik okuma hatası durumu sıfırlamasın
                        self._flag(key, "dialog", False, msg, opt)

    def set_frozen(self, frozen, why=""):
        """Oyun yeni görüntü üretmiyor / yanıt vermiyor (pencere açık kaldığı için 'oyun kapandı' uyarısı gelmez)."""
        with self.lock:
            if frozen and not self.state["frozen"]:
                self.state["frozen"] = True
                self._alarm("donma", "OYUN DONDU (%s)" % why, self.on("alarm_freeze"))
            elif not frozen and self.state["frozen"]:
                self.state["frozen"] = False
                self.log("donma", "Oyun yeniden görüntü üretiyor")

    def set_game_lost(self, lost):
        with self.lock:
            if lost and not self.state["game"]:
                self.state["game"] = True
                self._alarm("oyun", "OYUN PENCERESİ KAPANDI (oyun kapanmış ya da çökmüş olabilir)", self.on("alarm_game"))
            elif not lost and self.state["game"]:
                self.state["game"] = False
                self.log("oyun", "Oyun penceresi yeniden bulundu")
            if lost:
                self.log_reader.reset()
                self.chat_reader.reset()
                self.party_hist.clear()

    # ------------------------------------------------- kendi karakterin (4.18)
    # 'Sen' kimsin? Coin yalnızca senin için sayılır, diğer üyelere senin kadar coin TAHMİN edilir; bu yüzden karakterin
    # yanlış bilinirse hem senin dropların 'başka üye' görünür hem coin'in iki kez sayılır.
    # 4.17'ye kadar Ayarlar'a bir karakter adı yazılmışsa ekrandaki ad HİÇ okunmuyordu: başka hesabınla oynayıp ayarı
    # değiştirmeyi unutunca oturum, partide bile olmayan eski karakterin adına tutuluyordu.
    # Artık kaynak sırası: (1) ekranın sol üstündeki ad satırı — düzenli okunur, oylanır, doğrulanınca kesindir;
    # (2) 'Picked up X' satırının hemen yanındaki '<ad> got X' satırı — o ad sensin (ekrandan okunamıyorsa);
    # (5.0'a kadar üçüncü bir kaynak da vardı: Ayarlar'da elle yazılan ad. Eski kalınca yanlış sayıma yol açıyordu; 5.1'de kaldırıldı.)
    HUD_NEED = 2                     # aynı ad en az bu kadar okumada görülünce doğrulanır
    HUD_FAST, HUD_SLOW = 1.0, 15.0   # okuma aralığı (sn): ad oturana / değişene kadar sık, sonra seyrek
    # 5.0: ad oturduktan sonra satıra yine HUD_SLOW'da bir BAKILIR ama yazının imzası (bkz. core.text_sig) son okumadakiyle
    # aynıysa Tesseract çağrılmaz; imza değişince (başka karakter, seviye atlama) hemen okunur. İmza aynı kalsa da en geç
    # HUD_FORCE saniyede bir yeniden okunur. (4.22: 15 saniyede bir, her seferinde iki Tesseract çağrısı.)
    HUD_FORCE = 300.0
    PAIR_MIN, PAIR_SHARE = 3, 0.8    # eşleşme kanıtı: en az bu kadar eşleşme ve eşleşmelerin bu oranı aynı adda
    PAIR_GAP = 3.0                   # 'Picked up' ile ardındaki 'got' satırı arasında en çok bu kadar saniye

    def hud_due(self, now=None):
        """Ad satırı şimdi okunsun mu? (işçi her turda sorar; OCR yalnızca gerektiğinde çalışır)"""
        h = self._hud
        return (now or time.time()) - h["t"] >= (self.HUD_FAST if h["fast"] else self.HUD_SLOW)

    def read_main_name(self, frame):
        """Sol üstteki ad satırını okur ve oylar; ad doğrulanınca (ya da değişince) karakteri belirler.
        Dönüş False: okuma bitmedi ('zamanı geldi' kalır; bir sonraki turda yeniden): Tesseract payı doluydu ya da iki
        hazırlığın yalnızca ilki okundu. Dönüş None: okundu ya da okumaya gerek yoktu (yazı aynı)."""
        h = self._hud
        now = time.time()
        if not h["fast"] and h["sig"] is not None and h["half"] is None and now - h["read_t"] < self.HUD_FORCE:
            try:
                same = core.text_sig(frame, h["sig"][0]) == h["sig"]
            except Exception:
                same = False
            if same:                                         # satırdaki yazı, adın oturduğu okumadakiyle aynı
                with self.lock:
                    h["t"] = now
                    h["same"] += 1
                return None
        if not self._ocr_gate("hud"):
            return False
        # İki hazırlık art arda iki turda okunur (her turda en çok bir Tesseract çağrısı): ilki saklanır ve 'zamanı
        # geldi' kalır; ikincisi okununca ikisi birlikte, 4.22'deki gibi oylanır.
        first = h["half"]
        m = self._ocr_mark()
        try:
            got = core.read_hud_all(frame, 0 if first is None else 1)     # OCR (kilit dışında)
        finally:
            self._ocr_done("hud", m)
        if first is None and len(got) == 1:
            h["half"] = (got[0],)
            return False
        h["half"] = None
        names = list(first or ()) + list(got)
        try:
            sig = core.text_sig(frame)
        except Exception:
            sig = None
        with self.lock:
            h["t"] = h["read_t"] = time.time()
            h["reads"] += 1
            h["sig"] = None
            toks = [self._hud_token(n) for n in names if n]
            if not toks:                                     # okunamadı: ad henüz bilinmiyorsa yarım dakika sık dene
                h["fast"] = self.main_src != "ekran" and h["reads"] < 30
                return
            tok = next((t for t in toks if t[0][0] == "p"), toks[0])      # bilinen bir üyeye uyan okuma önce
            h["votes"].append(tok[0])
            h["raw"][tok[0]] = tok[1]
            c = collections.Counter(h["votes"]).most_common(2)
            cur = self.main_key if self.main_src == "ekran" else None
            if c[0][1] >= self.HUD_NEED and (len(c) == 1 or c[0][1] > c[1][1]):
                key = c[0][0] if c[0][0][0] == "p" else self.names.add_main(h["raw"][c[0][0]])
                if key is not None:
                    self._set_main(key, "ekran")
                    cur = key
                    if c[0][0] != key:                       # (yeni açılan kişi: oylar artık onun anahtarını göstersin)
                        h["votes"] = collections.deque((key if v == c[0][0] else v for v in h["votes"]), maxlen=h["votes"].maxlen)
            h["fast"] = cur is None or self._hud_token(tok[1])[0] != cur
            if not h["fast"]:                                # ad oturdu ve bu okuma da onu gösteriyor: imzası saklanır
                h["sig"] = sig

    def _hud_token(self, raw):
        """Ad satırından okunan ad -> (oy anahtarı, okunan yazım). Bilinen bir üyenin adıysa (neredeyse birebir) o
        üyenin anahtarı; değilse ('h', sadeleştirilmiş ad). Deftere bir şey eklenmez."""
        k = self.names._near(core._clean_name(raw), 0.85)
        return (("p", k) if k is not None else ("h", core._nk(raw))), raw

    def _paired(self, nk):
        """'Picked up X'in hemen ardından '<ad> got X' geldi: o ad sensin (oyun 'Picked up'ı yalnızca alana yazar).
        Karakter ekrandan doğrulanmamışsa eşleşmeler karakteri belirler / düzeltir. (kilit altında)"""
        if nk is None or nk[0] != "p":
            return
        self.pair[nk] += 1
        if self.main_src == "ekran":
            return
        top, n = self.pair.most_common(1)[0]
        if top != self.main_key and n >= self.PAIR_MIN and n >= self.PAIR_SHARE * sum(self.pair.values()):
            self._set_main(top, "drop")

    def _uncredit(self, key):
        """'key' kişisine yazılmış tahmini coin'i geri alır (o kişinin sen olduğu anlaşıldı). Zaman dilimlerindeki
        tahmini coin de aynı oranda azaltılır (dilimler kişi kişi tutulmaz; kişi oturum boyunca partideyse oran tamdır).
        Dönüş: geri alınan tutar. (kilit altında)"""
        amt = self.coin_est.pop(key, 0)
        total = amt + sum(self.coin_est.values())
        if amt > 0 and total > 0:
            f = 1.0 - amt / float(total)
            for ctr in (self.est_b, self.hourly_coin_est):
                for b in list(ctr):
                    ctr[b] = int(round(ctr[b] * f))
        return amt

    def _set_main(self, key, src, quiet=False):
        """Kendi karakterini belirler / değiştirir. src: "ekran" | "drop" | "ayar". (kilit altında)
          * İlk kez belirleniyorsa: adı bilinmezken 'Karakter'e yazılanlar bu kişiye geçer.
          * Önceki ad TAHMİNDİ (ayar / drop) ve yanlış çıktı: yeni kişiye 'diğer üye' diye yazılmış tahmini coin geri
            alınır; eski kişi gerçekten partideyse o tutar ona yazılır (asıl tahmin onun hakkıydı).
          * Önceki ad da EKRANDAN doğrulanmıştı: oturum sürerken karakter değiştirdin; ikisi de 'sen' sayılır."""
        old, old_src = self.main_key, self.main_src
        if key is None:
            return
        if key == old:
            if src == "ekran" and old_src != "ekran":
                self.main_src = "ekran"
                if key not in self.mains:
                    self.mains.append(key)
                self._dirty()
            return
        old_disp = self.main_display()
        self.main_key, self.main_src = key, src
        self._move_person(MAIN, key)
        swapped = old is not None and old_src == "ekran" and src == "ekran"
        if not swapped:
            self.mains = [k for k in self.mains if k != old]
        if not swapped and old is not None and any(m.get("key") == old for m in self.party_hp):
            amt = self.coin_est.pop(key, 0)                  # eski 'ben' gerçekten partide: tahmin onun hakkıydı
            if amt:
                self.coin_est[old] += amt
        else:
            self._uncredit(key)
        if src == "ekran" and key not in self.mains:
            self.mains.append(key)
        self._me_missing, self._me_warned = None, False
        self._dirty()
        if quiet:
            return
        new = self.main_display()
        if old is None:
            self.log("bilgi", "Karakter: %s" % new)
        elif swapped:
            self.log("bilgi", "Karakter değişti: %s → %s (oturum aynı; ikisinin kazancı da senin sayılır)" % (old_disp, new))
        else:
            how = {"ekran": "sol üstten okundu", "drop": "drop satırlarından anlaşıldı", "ayar": "Ayarlar'dan"}[src]
            was = {"ayar": "Ayarlar'daki ad", "drop": "önceki tahmin"}.get(old_src, "önceki ad")
            self.log("bilgi", "Karakterin %s (%s); %s %s idi%s" % (
                new, how, was, old_disp, ": coin ve dropların artık doğru karaktere yazılıyor" if src != "ayar" else ""))

    def main_display(self):
        with self.lock:
            return self.names.display(self.main_key) if self.main_key else "Karakter"

    # ------------------------------------------------- eşya listesi
    def update_itemdb(self, db):
        """Eşyalar sekmesindeki değişiklikleri takip sürerken uygular; tanınmayan sayımları yeni adlara taşır."""
        with self.lock:
            self.itemdb = db
            self.itemsb.set_vocab(db.vocab())
            self.useb.set_vocab(db.use_vocab())
            renamed = {}
            for ctr in self.items.values():
                for ik in [k for k in ctr if k[0] == "u"]:
                    old = self.itemsb.display(ik)
                    c = self.itemsb.match_vocab(old)
                    if c:
                        ctr[("v", c)] += ctr.pop(ik)
                        renamed[old] = c
            if renamed:
                # zaman akışı ve saatlik kazanç da yeni adı (ve fiyatını) kullansın
                self.drop_log = collections.deque(((t, w, renamed.get(l, l)) for t, w, l in self.drop_log),
                                                  maxlen=self.drop_log.maxlen)
            self._dirty()

    def rename_item(self, old, new):
        """Listedeki bir eşyanın ADI değişti (takip sürerken): bu oturumdaki sayımı, + seviyesi işaretli dropları
        ('Eski (+7)' -> 'Yeni (+7)') ve zaman akışını yeni ada taşır. (4.16'ya kadar taşınmıyordu: eski adla kalan
        sayım listede karşılık bulamadığı için değeri 0 görünüyordu.)"""
        if not old or not new or old == new:
            return

        def conv(label):
            if label == old:
                return new
            base, lv = split_grade(label)
            return "%s (+%d)" % (new, lv) if lv is not None and base == old else label

        def key(ik):
            return ("v", conv(ik[1])) if ik[0] == "v" else ik

        with self.lock:
            for ctrs in (self.items, self._cand_items):
                for ctr in ctrs.values():
                    for ik in [k for k in ctr if key(k) != k]:
                        ctr[key(ik)] += ctr.pop(ik)
            self.drop_log = collections.deque(((t, w, conv(l)) for t, w, l in self.drop_log), maxlen=self.drop_log.maxlen)
            self.pending = collections.deque((t, key(ik)) for t, ik in self.pending)
            self.recent_got = collections.deque(((t, key(ik)) for t, ik in self.recent_got), maxlen=self.recent_got.maxlen)
            if old in self.uses:
                self.uses[new] += self.uses.pop(old)
            self._dirty()

    def finish(self):
        with self.lock:
            if self.paused:
                self.resume()
            self.ended = time.time()
            self._flush_pending(float("inf"))
            self._recon_fix(self.ended, force=True)          # bekleyen adaylar: satırı artık gelemez, eklenir
            self._recon_flush(self.ended, force=True)
        if self.digits is not None:
            self.digits.flush(force=True)
        if self.log_reader.memory is not None:
            self.log_reader.memory.flush(force=True)

    def active_alarms(self):
        """Şu an süren ve açık olan uyarılar (arayüz ve durum dosyası için)."""
        m = [("dc", "alarm_dc", "Bağlantı koptu"), ("dead", "alarm_dead", "Karakter öldü"),
             ("party_low", "alarm_party", "Parti azaldı"), ("game", "alarm_game", "Oyun penceresi kapalı"),
             ("genie", "genie_enabled", "Genie kapalı"), ("inv", "inv_enabled", "Envanter dolu"),
             ("hp", "hp_enabled", "Parti üyesinin canı düşük"), ("frozen", "alarm_freeze", "Oyun dondu"),
             ("selfhp", "self_hp_enabled", "Canın düşük"), ("read", "alarm_read", "Mesaj kutusu izlenemiyor")]
        with self.lock:
            return [txt for k, opt, txt in m if self.state.get(k) and self.on(opt)]

    @property
    def mobs(self):
        """Kesilen mob sayısı. Her mobun kutusundan bir coin satırı gelir ('Picked up N Coins'); miktarı okunamayan
        coin satırı da, satırı okunamayıp coin'i sağlamadan eklenen toplama da (4.21) bir mobdur."""
        return self.coin_lines + self.coin_bad + self.recon.get("fix_n", 0)

    def snapshot(self):
        """Arayüz/rapor için kilit altında alınmış kopya.

        Arayüz bunu ~0,7 sn'de bir çağırır (mini pencere açıksa iki katı). Ağır kısım (bütün drop geçmişini birkaç
        kez dolaşan eşya/değer/saatlik hesapları) yalnızca eşya, coin, olay ya da ad verisi değişince (self._hv),
        10 dakikalık dilim ilerleyince, eşya listesi değişince ya da oturum bitince yeniden hesaplanır; aradaki çağrılar hazır sonucu kullanır. Uzun oturumda (binlerce
        drop) bu, okuma iş parçacığının aynı kilidi bekleyerek geçirdiği süreyi ortadan kaldırır.
        Dönen sözlüğün üst düzeyi her çağrıda yenidir; içindeki listeler/sözlükler paylaşılır: DEĞİŞTİRME."""
        with self.lock:
            now = time.time()
            key = (self._hv, int(((self.ended or now) - self.started) // 600), self.ended, id(self.itemdb))
            if self._snap_key != key:
                self._snap_heavy = self._snapshot_heavy()
                self._snap_key = key
            s = dict(self._snap_heavy)
            cut = now - 1800
            d30 = 0
            for d in reversed(self.drop_log):                 # yalnızca son 30 dakikaya bakılır
                if d[0] < cut:
                    break
                if not self.itemdb.junk(d[2]):
                    d30 += 1
            me = self.genie.get(self.main_key)
            s.update({
                "version": self.version,
                "cost": self._cost(s["prices"]),
                "gb_coin": int(self.cfg.get("gb_coin") or 0),
                "state": dict(self.state), "active": self.active_alarms(), "dbg": dict(self.dbg),
                "gaps": self.log_reader.gaps, "read_bad_sec": int(self.read_bad_seconds()),
                # 4.22: uyarı sürerken okuma yeniden başladı mı · son bir saatteki vazgeçme (eşiğin altındaysa 0)
                "read_rec": self.read_recovering(now), "read_slow": self.read_slow(now),
                "ended": self.ended, "spot": self.cfg.get("spot", ""),
                "paused": self.paused, "active_sec": self.active_seconds(), "drops_30": d30,
                "me": dict(self.me), "inv": dict(self.inv), "solo": not self.party_known(),
                "party_now": self.party_now, "ref": self.ref,
                "party_hp": [{k: m.get(k) for k in ("name", "pct", "watched", "low", "known", "me")} for m in self.party_hp],
                "genie": {self._disp(k): dict(v) for k, v in self.genie.items()}, "my_genie": dict(me) if me else None,
                "gold_start": self.gold["start"], "gold_now": self.gold["now"],
                "gold_net": (self.gold["now"] - self.gold["start"]) if self.gold["start"] is not None else None,
                "recon": self.recon_summary(now),
                "recon_gaps": dict(self.recon_gaps),         # envanterin kapalı kaldığı aralıklar (5.0; bkz. _recon_gap)
                "recon_feed": list(self.recon_log),          # (an, tutar): sağlamadan eklenen coin (canlı akış)
                "digits": self.digits.summary() if self.digits is not None else None,
            })
            return s

    def _snapshot_heavy(self):
        """snapshot()'ın yalnızca değişiklikte yeniden hesaplanan kısmı (kilit altında çağrılır)."""
        with self.lock:
            main = self.main_display()
            items = collections.OrderedDict()
            unknown = set()
            junk = 0
            junk_me = collections.Counter()                  # 5.3: kendi karakterinin değersiz eşyaları (toplama eşiği: çantayı doldurur)
            for nk, ctr in self.items.items():
                d = items.setdefault(self._disp(nk), collections.Counter())
                for ik, c in ctr.items():
                    label = self.itemsb.display(ik)
                    if ik[0] == "v" and self.itemdb.junk(label):
                        junk += c
                        if self._disp(nk) == main:
                            junk_me[label] += c
                        continue
                    d[label] += c
                    if ik[0] == "u":
                        unknown.add(label)
            prices = self.itemdb.price_table()
            track = {n for n, v in self.itemdb.items.items() if v.get("track")}        # kazanç dışı eşyalar
            for label in {i for c in items.values() for i in c}:        # + seviyesi işaretli droplar ('Ad (+N)')
                if label not in self.itemdb.items and label not in unknown:
                    p = self.itemdb.price(label)                        # seviye fiyatı tanımlı değilse +1 fiyatı
                    if p:
                        prices.setdefault(label, p)
                    if self.itemdb.track(label):
                        track.add(label)
            items = collections.OrderedDict((n, c) for n, c in items.items() if c or n == main)
            coin_est = self._est_by_name(items, main)
            for n in coin_est:
                items.setdefault(n, collections.Counter())      # dropu olmayan üye de satır alsın
            # 'sen': şimdiki karakterin + bu oturumda ekrandan doğrulanmış önceki karakterlerin (karakter değiştirdiysen)
            mine = [main] + [n for n in (self._disp(k) for k in self.mains) if n != main]
            # 5.1: 'ikinci karakterim' işaretli parti üyeleri: dropları ve tahmini coin payı da 'senin' (bkz. _own)
            alt_names = []
            for k in sorted(self._own() - self._mine(), key=repr):
                n = self._disp(k)
                if n not in mine and n not in alt_names:
                    alt_names.append(n)
            mine += alt_names
            est_alt = sum(coin_est.get(n, 0) for n in alt_names)
            value = {n: sum(c * prices.get(i, 0) for i, c in ctr.items() if i not in track) for n, ctr in items.items()}
            track_value = {n: v for n, v in ((n, sum(c * prices.get(i, 0) for i, c in ctr.items() if i in track))
                                             for n, ctr in items.items()) if v}
            value[main] = value.get(main, 0) + self.coins
            for n, c in coin_est.items():
                value[n] = value.get(n, 0) + c
            seen_labels = {i for ctr in items.values() for i in ctr}
            flow = self._flow(prices, track, est_alt / float(sum(coin_est.values())) if est_alt else 0.0)
            return {
                "main": main, "mine": mine, "main_src": self.main_src, "coins": self.coins,
                "alts": alt_names, "coins_me": self.coins + est_alt,      # ikinci karakterlerin · coin'in + onların payı
                "coin_lines": self.coin_lines, "coin_bad": self.coin_bad, "mobs": self.mobs,
                "uses": dict(self.uses), "hammers": self.hammers,
                "items": items, "unknown": unknown, "prices": prices,
                "track": sorted(track & seen_labels), "track_value": track_value,
                "coin_est": dict(coin_est), "coins_party": self.coins + sum(coin_est.values()),
                "hourly_split": flow["hourly_split"], "trend": flow["trend"],
                "coin_feed": list(self.coin_log)[-40:],
                "value": value, "value_total": sum(value.values()), "value_me": sum(value.get(n, 0) for n in mine),
                "events": [list(e) for e in self.events],
                "started": self.started, "junk_hidden": junk, "junk_me": dict(junk_me),
                "drops": flow["drops"][-800:],
                # oturumun bütün değerli dropları (akışta 'sadece değerli' görünümü için; son 800'e sığmayabilir)
                "drops_valuable": flow["valuable"][-200:],
                "hourly": flow["hourly"],
            }

    def _est_by_name(self, items, main):
        """Diğer üyelerin tahmini coin'i, görünen ada göre: {ad: tutar}. Adı bilinmeyen üyelerin payı ŞU AN paneldeki
        diğer üyelere eşit bölünür (panel okunmuyorsa listede görünen diğer kişilere); kimse yoksa 'Diğer üyeler'
        satırında görünür. (kilit altında)"""
        est = collections.Counter()
        for k, v in self.coin_est.items():
            if k and k != self.main_key and v:
                est[self._disp(k)] += v
        est.pop(main, None)
        pool = self.coin_est.get("", 0)
        if pool:
            others = [self._disp(m["key"]) for m in self.party_hp if m.get("key") and not m.get("me")] \
                or [n for n in items if n not in (main, UNREAD_NAME)] or list(est)
            others = [n for n in others if n != main]
            if others:
                for n in others:
                    est[n] += pool // len(others)
            else:
                est["Diğer üyeler"] += pool
        return est

    def _flow(self, prices, track, alt_share=0.0):
        """Zaman akışından TEK GEÇİŞTE: akış satırları, değerli droplar, saatlik ve 10 dakikalık kazanç dilimleri.
          "drops":        [(zaman, görünen ad, eşya)] — değersizler hariç
          "valuable":     aynı biçimde yalnızca değerli droplar
          "hourly":       saat saat coin + eşya değeri (kazanç dışı eşyalar hariç)
          "hourly_split": {"me": [[coin, eşya], ...], "party": [[coin (tahmini dahil), eşya], ...]}
          "trend":        {"me": [...], "party": [...]} — 10 dakikalık dilimler (Canlı'daki kazanç eğilimi çizgisi)
        4.17'ye kadar bunların her biri akışı ayrı ayrı dolaşıyor, her satır için eşya listesine yeniden soruyordu (uzun
        oturumda her coin satırından sonra yüz binlerce sorgu; okuma iş parçacığı o sırada kilidi bekler). Eşyanın
        özellikleri ve kişinin görünen adı geçiş boyunca bir kez sorulur. (kilit altında)"""
        end = self.ended or time.time()
        nh = int((end - self.started) // 3600) + 1
        nb = min(2000, int((end - self.started) // 600) + 1)
        # ('ben' çizgileri: ikinci karakterlerinin tahmini coin'i, toplam tahmindeki payı (alt_share) oranında katılır)
        me_h = [[int(self.hourly_coin.get(i, 0) + self.hourly_coin_est.get(i, 0) * alt_share), 0] for i in range(nh)]
        pa_h = [[int(self.hourly_coin.get(i, 0) + self.hourly_coin_est.get(i, 0)), 0] for i in range(nh)]
        me_b = [int(self.coin_b.get(i, 0) + self.est_b.get(i, 0) * alt_share) for i in range(nb)]
        pa_b = [int(self.coin_b.get(i, 0) + self.est_b.get(i, 0)) for i in range(nb)]
        mine = self._own()
        info, names, drops, valuable = {}, {}, [], []
        for t, nk, label in self.drop_log:
            f = info.get(label)
            if f is None:                                    # (değersiz mi, kazanca katılan değeri, değerli mi)
                f = info[label] = (self.itemdb.junk(label), 0 if label in track else prices.get(label, 0),
                                   self.itemdb.valuable(label))
            if f[0]:
                continue
            who = names.get(nk)
            if who is None:
                who = names[nk] = self._disp(nk)
            d = (t, who, label)
            drops.append(d)
            if f[2]:
                valuable.append(d)
            v = f[1]
            if not v:
                continue
            i, j, me = int((t - self.started) // 3600), int((t - self.started) // 600), nk in mine
            if 0 <= i < nh:
                pa_h[i][1] += v
                if me:
                    me_h[i][1] += v
            if 0 <= j < nb:
                pa_b[j] += v
                if me:
                    me_b[j] += v
        return {"drops": drops, "valuable": valuable,
                "hourly": [int(self.hourly_coin.get(i, 0)) + pa_h[i][1] for i in range(nh)],
                "hourly_split": {"me": me_h, "party": pa_h}, "trend": {"me": me_b, "party": pa_b}}

    def hours_detail(self):
        """Geçmiş/Analiz için: oturumun her saati -> coin ve kişi bazında eşya adetleri (değersizler hariç)."""
        with self.lock:
            n = int(((self.ended or time.time()) - self.started) // 3600) + 1
            hours = [{"coin": int(self.hourly_coin.get(i, 0)), "mobs": int(self.hourly_mobs.get(i, 0)), "items": {}}
                     for i in range(n)]
            names, junk = {}, {}
            for t, nk, label in self.drop_log:
                i = int((t - self.started) // 3600)
                if label not in junk:
                    junk[label] = self.itemdb.junk(label)
                if 0 <= i < n and not junk[label]:
                    if nk not in names:
                        names[nk] = self._disp(nk)
                    d = hours[i]["items"].setdefault(names[nk], {})
                    d[label] = d.get(label, 0) + 1
            return hours

    def status_dict(self, running=True):
        """durum.json: dışarıdan (ör. Claude) okunabilen canlı durum."""
        s = self.snapshot()
        now = time.time()
        return {
            "surum": core.VERSION, "yapi": core.BUILD, "guncelleme": datetime.datetime.now().isoformat(timespec="seconds"),
            "kok_sertifika": sertifika.info(),         # (5.2.1) https doğrulaması: Windows deposu + paketten eklenen kök sayısı
            "zaman": int(now), "calisiyor": running, "duraklatildi": s["paused"], "spot": s["spot"],
            "kaynak": s["dbg"].get("source"), "yakalama": s["dbg"].get("capture", ""),
            "uyari": s["dbg"].get("warn") or "",
            "oyun_kare_hizi": s["dbg"].get("fps_game", {}),
            "log_okuma": {k: self.log_reader.stats.get(k) for k in ("rows", "pitch", "align_fail", "giveup", "partial", "held",
                                                                    "cut", "late", "veto", "skipped", "ocr", "tpl", "scroll",
                                                                    "regrid")},
            # 4.22 (teşhis): işçinin turları — yavaş tur sayısı, en uzun tur ve o turda en uzun süren iş; son bir saatte
            # mesaj kutusunda kaç kez hizalamadan vazgeçildi (bkz. Tracker.note_tick, _read_health)
            "tur": self.tick_summary(),
            # 5.0 (teşhis): Tesseract'ın başlatılma sayısı ve süresi; mesaj kutusu dışındaki okumaların payı ve ertelenenler
            "tesseract": self.ocr_summary(now),
            "vazgecme_son_saat": sum(1 for t in list(self._giveups_h) if now - t <= self.READ_SLOW_WIN),
            "bolge_log": list((self.cfg.get("regions") or {}).get("log") or []),
            "arayuz_olcegi": self.cfg.get("ui_scale"), "goruntu_boyutu": list(self.cfg.get("regions_size") or []),
            "coin_satiri": self.coin_lines, "kesilen_mob": s["mobs"],
            "baslangic": datetime.datetime.fromtimestamp(s["started"]).isoformat(timespec="seconds"),
            "sure_sn": s["active_sec"],
            "aktif_uyarilar": s["active"],
            "ben": {"can": s["me"].get("hp"), "mana": s["me"].get("mp"), "can_sayi": s["me"].get("cur"),
                    "can_en_cok": s["me"].get("max")},
            "saatlik": {k: {"coin": int(v["coin_h"]), "toplam": int(v["total_h"])} for k, v in core.rates(s).items()},
            "durum": {"oyun_dondu": s["state"].get("frozen", False), "can_cok_dusuk": s["state"].get("selfhp", False),
                      "baglanti_koptu": s["state"]["dc"], "oldu": s["state"]["dead"],
                      "parti_azaldi": s["state"]["party_low"], "oyun_kapali": s["state"]["game"],
                      "genie_kapali": s["state"]["genie"], "envanter_dolu": s["state"]["inv"],
                      "can_dusuk": s["state"]["hp"]},
            "karakter": s["main"],
            # (5.0: kafes = ızgaranın tutan ayraç çizgileri [dikey, yatay]; açık envanterde [6, 3] · gorulmus = bu oturumda
            # açık görüldü · kapali_* = envanterin kapalı kaldığı aralıklar: kaç kez, toplam dakika, o sürelerde cüzdandaki
            # değişim ve satırlardan sayılan coin)
            "seviye": dict(self.grade_stats),            # 5.2: + seviyesini envanterden okuma sayaçları (bkz. _grade_match)
            "envanter": {"dolu": s["inv"]["used"], "toplam": s["inv"]["total"], "gorunur": s["inv"]["visible"],
                         "dolmasina_dk": round(s["inv"]["eta"] / 60.0) if s["inv"].get("eta") else None,
                         "kafes": s["inv"].get("grid"), "gorulmus": bool(s["inv"].get("seen")),
                         "kapali_sayi": s["recon_gaps"]["n"], "kapali_dk": int(round(s["recon_gaps"]["sec"] / 60.0)),
                         "kapali_cuzdan": s["recon_gaps"]["wallet"], "kapali_sayilan": s["recon_gaps"]["counted"]},
            "parti": {"solo": s["solo"], "sayi": s["party_now"], "referans": s["ref"],
                      "canlar": [{"ad": m["name"], "can": m["pct"]} for m in s["party_hp"]]},
            "genie": {k: ("acik" if v["running"] else "kapali" if v["running"] is False else "?") for k, v in s["genie"].items()},
            "coin": s["coins"], "tahmini_kazanc": s["value_me"], "parti_tahmini_kazanc": s["value_total"],
            "altin": {"baslangic": s["gold_start"], "simdi": s["gold_now"], "net": s["gold_net"]},
            # 4.19 (gözlem): coin sağlaması ve rakam okuyucunun Tesseract'la uyumu (bkz. recon_summary, digits.Shadow)
            "saglama": {"cuzdan_artisi": s["recon"]["wallet"], "sayilan_coin": s["recon"]["counted"], "fark": s["recon"]["diff"],
                        "gosterilen_fark": s["recon"]["shown"],
                        "diger_artis": s["recon"]["other"], "harcama": s["recon"]["spent"], "artis_sayisi": s["recon"]["n"],
                        "izleniyor": s["recon"]["on"],
                        # 4.21: sağlamadan eklenen coin · kaç kez · satırı sayılıp cüzdanda görülmeyen · düzeltilmemiş kalan fark
                        "eklenen": s["recon"]["fix"], "ekleme_sayisi": s["recon"]["fix_n"], "fazla": s["recon"]["over"],
                        "kalan_fark": s["recon"]["left"], "duzeltme": s["recon"]["fixing"]},
            "rakam_okuyucu": s.get("digits"),
            # 5.0: satır belleği (bkz. linemem): hit = bellekten tanınan · skip = okunmadan geçilen · miss = Tesseract'ın
            # okuduğu yeni satır · gölgede same / diff / skip_ok / skip_bad = belleğin yanıtının Tesseract'la uyumu
            "satir_bellegi": self.log_reader.memory.summary() if self.log_reader.memory is not None else None,
            "okuyucu_kipi": {k: self.log_reader.stats.get(k) for k in ("color", "legacy", "extra", "mem", "mem_skip", "cached")},
            "droplar": {n: dict(c) for n, c in s["items"].items()},
            "son_olaylar": [{"saat": e[0], "tur": e[1], "metin": e[2], "seviye": e[3]} for e in s["events"][-15:]],
        }


def write_status(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


# ------------------------------------------------------------- tek seferlik test
def diagnose(frame, regions, cfg=None):
    """'Test Et' düğmesi: her bölgeyi bir kez okur ve ne gördüğünü döndürür."""
    cfg = cfg or {}
    H, W = frame.shape[:2]
    out = collections.OrderedDict()
    nb = core.NameBook()
    for k in core.REGION_NAMES:
        box = core.clamp_box(regions.get(k), W, H)
        if box is None:
            out[k] = {"crop": None, "lines": ["Bölge oyun görüntüsünün dışında ya da çok küçük. 'Bölgeleri Ayarla' ile yeniden çiz."]}
            continue
        x0, y0, x1, y1 = box
        crop = np.ascontiguousarray(frame[y0:y1, x0:x1])
        lines = []
        if k == "hud":
            nm = core.read_hud(crop)
            lines.append("Okunan ad: %s" % nm if nm else "Karakter adı okunamadı (kutu 'Lv70 Ad' satırını içermeli).")
        elif k in ("log", "chat"):
            fr = crop[:, :max(40, crop.shape[1] - 38)] if k == "log" else crop
            mask = core.text_mask(fr)
            runs, prof = core.segment_runs(mask)
            pitch = core.pitch_estimate(runs, prof)             # takipteki okuyucuyla aynı satırlar (ızgaradan)
            ph = core.line_phase(runs, pitch) if pitch else None
            rows = [(a, b) for _k, a, b, _t in core.grid_rows(prof, pitch, ph)] if ph is not None else core.segment_rows(mask)
            if k == "log":
                sel = [(a, b) for a, b in rows if core.row_is_blue(fr[a:b], mask[a:b])]
                lines.append("%d satır, %d mavi (drop/coin) satır" % (len(rows), len(sel)))
            else:
                sel = rows
                lines.append("%d satır" % len(rows))
            for a, b in sel[-8:]:
                t = core.ocr_text(core.prep_for_ocr(fr[max(0, a - 2):b + 2], 4), psm=7).strip()
                g = detectors.parse_genie(t)
                p = core.parse_line(t) if k == "log" else None
                if g:
                    desc = "Genie %s: %s" % ("durdu" if g[0] == "stop" else "başladı", g[1])
                elif not p:
                    desc = "—"
                elif p[0] == "coin":
                    desc = "coin +%d" % p[1]
                elif p[0] == "item":
                    desc = "%s → %s" % (p[1], p[2])
                elif p[0] == "pickup":
                    desc = "kendi aldığın: %s" % p[1]
                else:
                    desc = "coin (miktar okunamadı)"
                lines.append("  %s   [%s]" % (t, desc))
            if not rows:
                lines.append("Hiç yazı satırı bulunamadı (kutu doğru yerde mi?).")
        elif k == "inventory":
            r = detectors.InventoryReader(int(cfg.get("inv_cols", 7)), int(cfg.get("inv_rows", 4))).read(crop)
            if not r["visible"]:
                lines.append("Envanter görünmüyor (oyunda envanteri aç; kutu sadece slot ızgarasını kapsamalı).")
            else:
                lines.append("Dolu slot: %d / %d  (boş: %d)" % (r["used"], r["total"], r["total"] - r["used"]))
                c = int(cfg.get("inv_cols", 7))
                g = "".join("■" if x else "□" for x in r["cells"])
                lines += ["   " + " ".join(g[i:i + c]) for i in range(0, len(g), c)]
        elif k == "self":
            sb = detectors.SelfBars()
            s = sb.analyze(crop, 1)
            if not s:
                lines.append("Can/mana barları bulunamadı (kutu, karakter adının altındaki iki barı kapsamalı).")
            else:
                nums = sb.numbers(crop)
                lines.append("Can %%%d%s · Mana %%%d" % (round(s[0]["pct"]), " (%d / %d)" % nums if nums else "", round(s[0].get("mp") or 0)))
        elif k == "gold":
            v = core.read_gold(crop)
            lines.append("Altın: %s" % (core.fmt_int(v) if v is not None else "okunamadı (kutu sadece altın rakamını kapsamalı, envanter açık olmalı)"))
        elif k == "party_hp":
            ph = detectors.PartyHP()
            slots = ph.analyze(crop)
            names = ph.read_names(crop, slots, force=True)
            names2 = ph.read_names(crop, slots, force=True, variant=1) if slots else {}
            if not slots:
                lines.append("Parti üyesi görünmüyor (solo oynuyorsan normal; partideysen kutu parti panelini kapsamalı).")
            else:
                lines.append("Parti: %d üye" % len(slots))
            for s in slots:
                raw, raw2 = names.get(s["slot"]), names2.get(s["slot"])
                key = nb.match(raw)[0] or nb.match(raw2)[0]
                who = nb.display(key) if key else (raw or raw2 or "Üye %d" % (s["slot"] + 1))
                lines.append("  %-14s %%%d%s" % (who, round(s["pct"]), "" if key else "   (bilinen üyelerle eşleşmedi)"))
        else:
            dc, dead = core.alert_flags(core.ocr_text(core.prep_for_ocr(crop, 2), psm=6))
            lines.append("Disconnect yazısı: %s · Ölüm yazısı: %s" % ("VAR" if dc else "yok", "VAR" if dead else "yok"))
        out[k] = {"crop": crop, "lines": lines}
    return out
