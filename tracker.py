# -*- coding: utf-8 -*-
"""Takipçi: tüm algılamaları birleştirir. İşçi iş parçacığı yazar, arayüz snapshot() ile okur
(ikisi de self.lock altında). Ayarlar self.cfg'den CANLI okunur: Ayarlar sekmesindeki aç/kapa
değişiklikleri takip sürerken hemen etki eder."""
import os, re, json, time, datetime, threading, collections

import numpy as np
import cv2

import core
import detectors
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
        self.log_reader = detectors.LineReader(crop_right=38)
        self.log_reader.on_giveup = self._save_giveup
        self._giveup_t = 0.0
        self.chat_reader = detectors.LineReader(crop_right=0)
        self.hp = detectors.PartyHP()
        self.inv_reader = detectors.InventoryReader()
        self.selfbars = detectors.SelfBars()
        self.reset()
        self._rec_n = 0
        self._rec_dir = None
        # 4.2: teşhis kaydı varsayılan KAPALI (Ayarlar > Sistem). Önceden kapatılamıyordu: her oturumun ilk
        # 5 dakikasında 900 PNG (~80 MB) yeniden yazılıyordu.
        if self.on("debug_record", False):
            self.log_reader.recorder = self._record_log

    REC_MAX = 900                    # ~5 dk (3 kare/sn)
    GIVEUP_KEEP = 20                 # hizalama teşhisi: saklanan olay sayısı (olay başına iki küçük PNG)

    def _save_giveup(self, before, now_frame):
        """Teşhis: mesaj kutusu bir önceki kareyle hizalanamayıp vazgeçildiğinde (o sırada gelen satırlar kaçmış olabilir)
        kutunun son hizalanan karesi ile şimdiki karesi saklanır: Raporlar/teshis_hizalama. Dakikada en çok bir olay,
        en çok GIVEUP_KEEP olay tutulur (eskiler silinir); böylece 'neden hizalanamadı' sonradan görülebilir."""
        t = time.time()
        if t - self._giveup_t < 60:
            return
        self._giveup_t = t
        d = os.path.join(core.APP_DIR, "Raporlar", "teshis_hizalama")
        os.makedirs(d, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        if before is not None:
            cv2.imwrite(os.path.join(d, stamp + "_once.png"), before)
        cv2.imwrite(os.path.join(d, stamp + "_simdi.png"), now_frame)
        files = sorted(f for f in os.listdir(d) if f.endswith(".png"))
        for f in files[:max(0, len(files) - 2 * self.GIVEUP_KEEP)]:
            os.remove(os.path.join(d, f))

    def _record_log(self, frame, dec):
        """Teşhis: log kutusunun kayıpsız karesi + okuyucunun kararı (Raporlar/teshis_log). Oturum başında sıfırlanır."""
        if self._rec_n >= self.REC_MAX:
            self.log_reader.recorder = None
            return
        try:
            if self._rec_dir is None:
                self._rec_dir = os.path.join(core.APP_DIR, "Raporlar", "teshis_log")
                os.makedirs(self._rec_dir, exist_ok=True)
                for f in os.listdir(self._rec_dir):
                    try:
                        os.remove(os.path.join(self._rec_dir, f))
                    except OSError:
                        pass
            self._rec_n += 1
            cv2.imwrite(os.path.join(self._rec_dir, "%05d.png" % self._rec_n), frame)
            dec = dict(dec, n=self._rec_n, t=round(time.time(), 2), coins=self.coins, gold=self.gold.get("now"))
            with open(os.path.join(self._rec_dir, "karar.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(dec, ensure_ascii=False) + "\n")
        except Exception:
            self.log_reader.recorder = None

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
            name = (self.cfg.get("main_name") or "").strip()
            self.main_fixed = bool(name)
            self.main_key = self.names.add_main(name, fixed=True) if name else None
            self.party_hist = collections.deque(maxlen=128)     # (zaman, okunan kişi sayısı)
            self.ref = int(self.cfg.get("ref_party", 0) or 0)
            self.ref_auto = self.ref == 0
            self.party_now = None
            self._low_since = None
            self.state = {"dc": False, "dead": False, "party_low": False, "game": False,
                          "genie": False, "inv": False, "hp": False, "frozen": False, "selfhp": False, "read": False}
            # mesaj kutusu izlenebiliyor mu (bkz. _read_health): son vazgeçmelerin zamanları, sorunun başı / son
            # vazgeçme, biten sorun dönemlerinin toplam süresi
            self._giveups = collections.deque()
            self._giveup_n = self.log_reader.stats["giveup"]
            self.read = {"since": 0.0, "last": 0.0, "bad_sec": 0.0}
            self._flags = {}                 # durum -> onu 'var' sayan kaynaklar (ölüm: "dialog" yazısı, "hp" can 0)
            self._pos = {"dc": 0, "dead": 0}
            self._neg = {"dc": 0, "dead": 0}
            self.genie = collections.OrderedDict()   # görünen ad -> {"stopped", "running", "alarmed"}
            self._inv_t = 0.0
            self._inv_cool = 0.0
            self.party_hp = []
            self._hp_low = {}
            self._hp_alarmed = set()
            # parti paneli adları: okuma zamanı, slot başına oylar, son karar (oylar eşitlenince ad gidip gelmesin)
            self._pn = {"t": 0.0, "n": 0, "votes": {}, "last": {}, "variant": 0}
            self.inv = {"visible": False, "used": 0, "total": 0, "seen": False, "eta": None}
            self._inv_hist = collections.deque(maxlen=1500)    # (zaman, dolu slot) — dolma tahmini için
            self._inv_warned = False
            self.me = {"seen": False, "hp": None, "mp": None, "cur": None, "max": None, "t": 0.0}   # kendi can/mana
            self._hp0 = 0
            self._me_num_t = 0.0
            self._self_low = None
            self._self_alarmed = False
            self.coin_log = collections.deque(maxlen=80)       # (zaman, tutar): son coin satırları (canlı akış için)
            self.coin_est = collections.Counter()              # diğer parti üyelerine yazılan tahmini coin (ad -> tutar)
            self.hourly_coin_est = collections.Counter()
            self._inv_src = ""
            self._inv_full_n = 0
            self._inv_hidden_since = None
            self._inv_hidden_logged = False
            self.gold = {"start": None, "now": None, "t": None}
            self.drop_log = collections.deque(maxlen=30000)     # (zaman, kim, eşya)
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
            self._manual_str = None
            self._apply_manual()
            self.paused = False
            self.paused_total = 0.0
            self._pause_t = None
            self.started = time.time()
            self.ended = None
            self.version = 0
            self.dbg = {"ticks": 0, "ms": 0, "rows": 0, "blue": 0, "ocr": 0, "last": "",
                        "align_fail": 0, "giveup": 0, "board": -1, "stage": "-", "errors": 0, "warn": "", "source": "-",
                        "chat": 0}

    # ------------------------------------------------- oturuma devam (4.17)
    STATE_V = 1
    # Oturumun SONUÇLARI: sayaçlar, akış, olaylar, süre. Anlık durumlar (can barı, envanter, süren uyarılar, okuyucunun
    # hafızası) kaydedilmez: uygulama kapalıyken oyun değişmiştir; devam edince yeniden okunur.
    _STATE_KEYS = ("coins", "coin_lines", "coin_bad", "events", "main_key", "main_fixed", "ref", "ref_auto", "coin_log",
                   "coin_est", "hourly_coin_est", "hourly_coin", "hourly_mobs", "coin_b", "est_b", "gold", "drop_log",
                   "uses", "hammers", "paused_total", "started")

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
            d["cand_items"] = {k: dict(c) for k, c in self._cand_items.items() if c}
            d["cand_ts"] = {k: list(v) for k, v in self._cand_ts.items() if v}
            d["names"] = {"party": cl(self.names.party), "other": cl(self.names.other), "manual": list(self.names.manual)}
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
        d = st["data"]

        def put(c, s):
            c.spell = collections.OrderedDict((k, collections.Counter(v)) for k, v in s["spell"])
            c.fixed = dict(s["fixed"])

        with self.lock:
            for k in self._STATE_KEYS:
                if k not in d:
                    continue
                cur, v = getattr(self, k), d[k]
                if isinstance(cur, collections.deque):
                    v = collections.deque((tuple(e) for e in v), maxlen=cur.maxlen)
                elif isinstance(cur, collections.Counter):
                    v = collections.Counter(v)
                elif k == "events":
                    v = [list(e) for e in v]
                elif k == "main_key":
                    v = tuple(v) if v is not None else None
                setattr(self, k, v)
            self.items = collections.defaultdict(collections.Counter)
            for nk, c in (d.get("items") or {}).items():
                self.items[nk] = collections.Counter(c)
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
                self.names.manual = list(nm.get("manual") or [])
            self.names.other.spell.setdefault(UNREAD[1], collections.Counter())
            self.names.other.fixed[UNREAD[1]] = UNREAD_NAME
            if d.get("unk"):
                put(self.itemsb.unk, d["unk"])
            if d.get("cand"):
                put(self._cand, d["cand"])
            self.read["bad_sec"] = float(d.get("read_bad") or 0.0)
            self.log_reader.gaps = int(d.get("gaps") or 0)
            base = st.get("pause_t") if st.get("paused") and st.get("pause_t") else st.get("saved") or now
            gap = max(0.0, now - base)
            self.paused_total += gap
            self.paused, self._pause_t, self.ended = False, None, None
            self._snap_key = None
            self._dirty()
            self.update_itemdb(self.itemdb)                  # liste bu arada değiştiyse tanınmayan sayımlar yeni adlara
            if note:
                self.log("devam", "Oturuma kaldığı yerden devam ediliyor (%s ara verildi; bu süre duraklatma sayıldı)"
                         % ("%d dk" % round(gap / 60.0) if gap >= 90 else "%d sn" % gap))
            return gap

    def pause(self):
        with self.lock:
            if not self.paused:
                self.paused, self._pause_t = True, time.time()
                self.log("bilgi", "Takip duraklatıldı")

    def resume(self):
        with self.lock:
            if self.paused:
                d = time.time() - (self._pause_t or time.time())
                self.paused_total += d
                self.paused, self._pause_t = False, None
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
                self.log("bilgi", "Takip devam ediyor")

    def active_seconds(self, now=None):
        now = now or self.ended or time.time()
        p = self.paused_total + ((now - self._pause_t) if self.paused and self._pause_t else 0)
        return max(0, int(now - self.started - p))

    def _apply_manual(self):
        """Ayarlardaki 'Parti üyeleri' değiştiyse isim defterine işle."""
        v = (self.cfg.get("party_members") or "").strip()
        if v != self._manual_str:
            self._manual_str = v
            self.names.set_manual([x.strip() for x in v.split(",") if x.strip()])
            if hasattr(self, "version"):        # (ilk kurulumda sayaçlar henüz yok)
                self._dirty()                   # kişi adlarının görünen yazımı değişmiş olabilir

    def merge_names(self, src_disp, dst_disp):
        """Drop listesinde 'Bu kişi aslında X': src'nin tüm droplarını dst'ye taşır ve yazımını öğrenir."""
        with self.lock:
            src = self.names.find(src_disp)
            dst = self.main_key if dst_disp == self.main_display() and self.main_key else self.names.find(dst_disp)
            if src is None or dst is None or src == dst or dst == UNREAD:
                return False
            if src in self.items:
                self.items[dst].update(self.items.pop(src))
            if src == UNREAD:                   # 'Okunamayan ad' bir yazım değildir: öğrenilmez; bekleyen adaylar da kapanır
                self._cand = core.Clusters(core._nk)
                self._cand_items.clear()
                self._cand_ts.clear()
            else:
                self.names.merge(src, dst)
            # maxlen korunur (önceden 5000'e düşüyor, uzun oturumda eski droplar saatlik grafikten siliniyordu)
            self.drop_log = collections.deque(((t, dst_disp if w == src_disp else w, l) for t, w, l in self.drop_log),
                                              maxlen=self.drop_log.maxlen)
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
                        if abs(self.drop_log[i][0] - float(ts)) < 1e-3 and self.drop_log[i][1] == who and self.drop_log[i][2] == label), None)
            if idx is None:
                raise ValueError("Bu drop bulunamadı (liste yenilenmiş olabilir); yeniden dene.")
            if new == label:
                return new
            main = self.main_display()
            nk = next((k for k in self.items if self.items[k].get(("v", label), 0) > 0
                       and (main if k in (MAIN, self.main_key) else self.names.display(k)) == who), None)
            if nk is None:
                raise ValueError("Bu drop sayımda bulunamadı.")
            ctr = self.items[nk]
            ctr[("v", label)] -= 1
            if ctr[("v", label)] <= 0:
                del ctr[("v", label)]
            ctr[("v", new)] += 1
            self.drop_log[idx] = (self.drop_log[idx][0], who, new)
            self._dirty()
            return new

    def process_gold(self, frame):
        """Envanterdeki altını okur: net bakiye değişimi = şimdi - başlangıç (harcamalar dahil)."""
        if not self.on("gold_enabled") or (self.on("inv_enabled") and self.inv.get("seen") and not self.inv.get("visible")):
            return
        v = core.read_gold(frame)
        if v is None:
            return
        with self.lock:
            last = self.gold["now"]
            # tek okumaya güvenme: ilk değer ve büyük sıçramalar iki kez üst üste aynı okunmalı
            ok = (self._gold_cand is not None and abs(v - self._gold_cand) <= max(2000, self._gold_cand // 200)) \
                or (last is not None and abs(v - last) <= 300000)
            self._gold_cand = v
            if not ok:
                return
            if self.gold["start"] is None:
                self.gold["start"] = v
            self.gold["now"], self.gold["t"] = v, time.time()
            self.version += 1

    def party_known(self):
        """Partide miyiz? (Party War Board en az 2 kişi gösteriyor ya da referans >= 2)"""
        return (self.party_now or 0) >= 2 or self.ref >= 2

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
    def _save_lines(self, src, texts):
        if not texts or not self.on("save_lines", False):
            return
        try:
            d = os.path.join(core.APP_DIR, "Raporlar")
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, "okunan_satirlar_%s.txt" % datetime.date.today().strftime("%Y%m%d"))
            now = datetime.datetime.now().strftime("%H:%M:%S")
            with open(p, "a", encoding="utf-8") as f:
                for t in texts:
                    f.write("[%s] %-6s %s\n" % (now, src, t))
        except OSError:
            pass

    # ---------------------------------------------------- mesaj kutusu
    def process_log(self, frame):
        # masraf takibi sarı 'Using ...' satırlarını da okur: açıkken mavi olmayan satırlar da okunur
        want_all = self.on("inv_enabled") or self.on("save_lines", False) or self.on("cost_enabled", False)
        only_blue = self.on("only_blue")
        lines = self.log_reader.read(frame, lambda blue: blue or want_all or not only_blue)
        st = self.log_reader.stats
        self.dbg.update(rows=st["rows"], blue=st["blue"], ocr=st["ocr"], last=st["last"], align_fail=st["align_fail"],
                        giveup=st["giveup"])
        self._save_lines("log", [t for _b, t in lines])
        now = time.time()
        self._read_health(st["giveup"], now)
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

    def _read_health(self, giveups, now):
        """Mesaj kutusu İZLENEBİLİYOR MU? (4.17)

        Okuyucu, kutuyu bir önceki kareyle art arda hizalayamazsa vazgeçer: görünen satırları okunmuş sayar; o sırada
        gelen drop / coin satırları KAYBOLUR. Tek tük vazgeçme olağandır (7,5 saatlik sağlıklı bir oturumda 8). Sık
        oluyorsa kutu izlenemiyordur: kutu çok küçüktür (bölgenin yarısını kaplayan 8 satırlık kutuda 22 dakikada 134
        vazgeçme, kaçan bir değerli drop), üstü bir pencereyle örtülüdür ya da elle kaydırılıyordur.
        4.16'ya kadar bu yalnızca alt satırdaki sayaçta ve rapor notunda görünüyordu; artık bir UYARIDIR ('alarm_read':
        ses + şerit + Telegram; telefon araması yapılmaz) ve sorun bitince 'yeniden izlenebiliyor' diye bildirilir."""
        new = giveups - self._giveup_n
        self._giveup_n = giveups
        q = self._giveups
        for _ in range(max(0, new)):
            q.append(now)
        while q and now - q[0] > self.READ_WIN:
            q.popleft()
        rd = self.read
        if new > 0:
            rd["last"] = now
        if not self.state["read"]:
            if len(q) >= self.READ_N:
                with self.lock:
                    self.state["read"] = True
                    rd["since"] = q[0]
                    self._alarm("okuma", "MESAJ KUTUSU İZLENEMİYOR: drop ve coin satırları kaçıyor (kutu küçük ya da üstü "
                                         "örtülü olabilir)", self.on("alarm_read"))
        elif now - rd["last"] >= self.READ_OK:
            with self.lock:
                self.state["read"] = False
                d = max(0.0, rd["last"] - rd["since"])
                rd["bad_sec"] += d
                q.clear()
                self.log("okuma", "Mesaj kutusu yeniden izlenebiliyor (yaklaşık %s izlenemedi; o sürede gelen satırlar "
                                  "kaçmış olabilir)" % ("%d dk" % round(d / 60.0) if d >= 90 else "%d sn" % max(1, d)))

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
        Dönen sözlüğe "party": {"k": üye sayısı, "tl", "coin", "cash_tl"} eklenir (solo ise ya da ayar kapalıysa yok)."""
        co = core.costs(self.cfg, self.active_seconds(), self.hammers, self.uses, prices, self.itemdb.use_kinds())
        if not co.get("on") or not self.on("cost_party", True) or not self.party_known():
            return co
        est = sum(self.coin_est.values())
        k = 1.0 + est / float(self.coins) if self.coins > 0 and est > 0 else float(max(1, self.party_now or self.ref or 1))
        if k > 1.0:
            co["party"] = {"k": round(k, 2), "tl": co["tl"] * k, "cash_tl": co["cash_tl"] * k,
                           "coin": int(co["coin"] * k) if co.get("coin") is not None else None}
        return co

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

    def _add_item(self, nk, ik):
        self.items[nk][ik] += 1
        self._dirty()
        is_me = nk in (MAIN, self.main_key)
        who = self.main_display() if is_me else self.names.display(nk)
        label = self.itemsb.display(ik)
        if ik[0] == "v" and self.itemdb.junk(label):
            return None                             # değersiz: listede ve olaylarda görünmez
        t = time.time()
        self.drop_log.append((t, who, label))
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
            return nk, None
        nm = core._clean_name(raw)
        if len(nm) < 3:
            return None, None
        sc = self.names.party.scores(nm)
        # 4.17: bilinen bir üyenin adının 2+ harf uzunu / kısası ('PressDreasen' <-> 'PressDreas') bozuk okuma değil,
        # BAŞKA bir kişidir: en yakın üyeye yazılmaz, aday olur (ikinci görülüşte kişi açılır, bekleyen dropu ona geçer).
        twin = bool(sc) and sc[0][0] >= 0.8 and core.other_person(self.names.party, nm, sc[0][1])
        sc = [(r, k) for r, k in sc if not core.other_person(self.names.party, nm, k)]
        if not twin and self.party_hp and not strict and len(self.party_hp) >= max(2, self.party_now or 0):
            # eşikler gerçek bir oturumdaki bozuk okumalardan: 'achh' (shh) 0,57 bağlanır; 'UsingThrust' 0,52 bağlanmaz
            if sc and sc[0][0] >= 0.55 and sc[0][0] - (sc[1][0] if len(sc) > 1 else 0.0) >= 0.12:
                return ("p", sc[0][1]), None
            return UNREAD, None
        sc = self._cand.scores(nm)
        # (aday adlar da aynı kuralla kümelenir: 'PressDreas' ile 'PressDreasen' tek aday olarak birleşmez)
        key = self._cand.add(nm, next((k for r, k in sc if r >= 0.8 and not core.other_person(self._cand, nm, k)), None))
        in_panel = any(not m.get("known") and core._ratio(core._nk(m["name"]), core._nk(nm)) >= 0.8 for m in self.party_hp)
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
            self.drop_log = collections.deque(((t, disp if (w == UNREAD_NAME and t in ts) else w, l) for t, w, l in self.drop_log),
                                              maxlen=self.drop_log.maxlen)
        self._dirty()
        return pk, None

    def handle_line(self, text):
        with self.lock:
            p = core.parse_line(text, self.names.score)
            if not p:
                return
            kind = p[0]
            if kind == "coin":
                h = int((time.time() - self.started) // 3600)
                self.hourly_coin[h] += p[1]
                self.hourly_mobs[h] += 1
                self.coin_b[int((time.time() - self.started) // 600)] += p[1]
                self._coin_for_party(p[1])
                self.coin_log.append((time.time(), p[1]))
                self.coins += p[1]
                self.coin_lines += 1
                self._dirty()
            elif kind == "coin_bad":                # miktarı okunamadı: coin sayılamaz ama kesilen mob yine sayılır
                self.hourly_mobs[int((time.time() - self.started) // 3600)] += 1
                self.coin_bad += 1
                self._dirty()
            elif kind == "pickup":
                ik = self.itemsb.resolve(p[1])
                if ik:
                    now = time.time()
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
        eklenir; sonradan katılan üye öncesini almaz. (kilit altında çağrılır)"""
        if not self.on("party_coin_est", True) or not self.party_known():
            return
        main = self.main_display()
        n_other = max(0, (self.party_now or self.ref or 1) - 1)
        names = [m["name"] for m in self.party_hp if m["name"] != main and m.get("known")]
        h = int((time.time() - self.started) // 3600)
        b = int((time.time() - self.started) // 600)
        if names and len(names) >= n_other:
            for nm in names:
                self.coin_est[nm] += amount
            self.hourly_coin_est[h] += amount * len(names)
            self.est_b[b] += amount * len(names)
        elif n_other:
            self.coin_est[""] += amount * n_other          # adları bilinmiyor: pay olarak tutulur, sonra bölüştürülür
            self.hourly_coin_est[h] += amount * n_other
            self.est_b[b] += amount * n_other

    def _flush_pending(self, now):
        """'Picked up X' satırının ardından '<ad> got X' gelmediyse (partisiz oyun) eşyayı sana yazar."""
        while self.pending and now - self.pending[0][0] > self.PICKUP_WINDOW:
            _t, ik = self.pending.popleft()
            # partide her eşya '<kişi> got X' satırıyla sayılır; eşleşmeyen 'Picked up' satırını bana yazmak
            # hem çift saymaya hem yanlış kişiye yazmaya yol açıyordu. Sadece solo oyunda sayılır.
            if not self.party_known():
                self._add_item(self.main_key or MAIN, ik)

    # --------------------------------------------------- envanter dolu
    def _inv_keywords(self):
        return [k.strip().lower() for k in re.split(r"[|\n]", self.cfg.get("inv_keywords") or "") if len(k.strip()) >= 4]

    def _check_inventory(self, text, now):
        if not self.on("inv_enabled") or not self.on("inv_msg", False) or not text:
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
        """Envanter penceresindeki dolu slotları sayar; 'boş slot <= ayar' olunca uyarır."""
        if not self.on("inv_enabled"):
            return
        cols, rows = int(self.cfg.get("inv_cols", 7)), int(self.cfg.get("inv_rows", 4))
        if (self.inv_reader.cols, self.inv_reader.rows) != (cols, rows):
            self.inv_reader = detectors.InventoryReader(cols, rows)
        r = self.inv_reader.read(frame)
        now = time.time()
        lim = int(self.cfg.get("inv_free", 0))
        shown = lambda: (self.inv["visible"], self.inv["used"], self.inv["total"], self.inv["seen"],
                         round(self.inv["eta"] / 60.0) if self.inv.get("eta") else None)
        with self.lock:
            before = shown()
            if not r["visible"]:
                self.inv["visible"] = False
                self._inv_full_n = 0
                self._inv_hidden_since = self._inv_hidden_since or now
                if self.inv["seen"] and not self._inv_hidden_logged and now - self._inv_hidden_since > 30:
                    self._inv_hidden_logged = True
                    self.log("envanter", "Envanter penceresi görünmüyor — envanter takibi yapılamıyor (oyunda envanteri aç)")
                if shown() != before:
                    self.version += 1
                return
            if self._inv_hidden_logged:
                self.log("envanter", "Envanter penceresi yeniden görünüyor")
            self._inv_hidden_since, self._inv_hidden_logged = None, False
            self.inv.update(visible=True, used=r["used"], total=r["total"], seen=True)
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
        lines = self.chat_reader.read(frame, lambda blue: True)
        self.dbg["chat"] = self.chat_reader.stats["ocr"]
        self._save_lines("sohbet", [t for _b, t in lines])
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
        who = self.main_display() if is_me else self.names.display(nk)
        g = self.genie.setdefault(who, {"stopped": None, "running": None, "alarmed": False})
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
        mins = int(self.cfg.get("genie_minutes", 5) or 5)
        with self.lock:
            for who, g in self.genie.items():
                if g["stopped"] and not g["alarmed"] and now - g["stopped"] >= mins * 60:
                    g["alarmed"] = True
                    self._alarm("genie", "%s: Genie %d dakikadır kapalı" % (who, mins), self.on("genie_enabled"))
            self.state["genie"] = any(x["alarmed"] for x in self.genie.values())

    # --------------------------------------------------- parti can barları
    def _hp_watch(self, who):
        only = [x.strip() for x in (self.cfg.get("hp_members") or "").split(",") if x.strip()]
        return not only or any(core._ratio(core._ds(who), core._ds(o)) >= 0.8 for o in only)

    def process_party_hp(self, frame):
        """Parti paneli: üyelerin can barları. 4.3: kişi sayısı da buradan okunur (party_source = "panel"),
        Party War Board'a gerek kalmaz. Can uyarıları yalnızca 'hp_enabled' açıkken verilir; barlar her zaman
        gösterilir."""
        panel = self.cfg.get("party_source", "panel") == "panel"
        if not panel and (not self.on("hp_enabled") or not self.party_known()):
            with self.lock:
                self.party_hp, self._hp_low, self._hp_alarmed = [], {}, set()
                self.state["hp"] = False
            return
        max_slots = 8 if panel else max(2, min(8, max(self.party_now or 0, self.ref)))
        slots = self.hp.analyze(frame, max_slots)
        now = time.time()
        raw_names = self.hp.read_names(frame, slots, variant=self._pn["variant"]) if self._names_due(slots, now) else None
        thr = int(self.cfg.get("hp_threshold", 30))
        secs = float(self.cfg.get("hp_seconds", 3))
        alarms = self.on("hp_enabled")
        with self.lock:
            if panel:
                self._apply_manual()
                self.dbg["board"] = len(slots)
                self._party_count(len(slots), now)
            members, seen = [], set()
            chosen = self._party_names(slots, raw_names)
            for s in slots:
                who, known = chosen.get(s["slot"], ("Üye %d" % (s["slot"] + 1), False))
                if not panel and not s.get("bar", True) and not known:
                    continue                    # boş bar + partide olmayan ad: oyun dünyası, sayma
                pct = int(round(s["pct"]))
                watched = alarms and self._hp_watch(who)
                members.append({"name": who, "pct": pct, "watched": watched, "low": who in self._hp_alarmed,
                                "known": known})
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

    # --------------------------------------------------- parti paneli adları (oylama)
    def _names_due(self, slots, now):
        """Parti adları şimdi (yeniden) okunsun mu? Adlar belirsizken 2,5 sn'de bir, oturunca 15 sn'de bir okunur.
        Kişi sayısı değişince oylar sıfırlanır (biri çıkınca alttakiler yukarı kayar)."""
        pn = self._pn
        if not slots:
            return False
        if len(slots) != pn["n"]:
            pn.update(n=len(slots), votes={}, last={}, t=0.0)
        settled = all(self._slot_choice(s["slot"])[2] for s in slots)
        if now - pn["t"] < (15.0 if settled else 2.5):
            return False
        pn["t"] = now
        pn["variant"] ^= 1
        return True

    def _slot_choice(self, slot):
        """Bir slotun oyları: (bilinen üye anahtarı ya da None, tutarlı ham okuma ya da None, karar oturdu mu)."""
        v = self._pn["votes"].get(slot)
        if not v:
            return None, None, False
        keys = collections.Counter(k for k, _r in v if k)
        key = None
        if keys:
            top = keys.most_common(2)
            if (len(top) == 1 or top[0][1] > top[1][1]) and (top[0][1] >= 2 or len(v) <= 2):
                key = top[0][0]
        raw = None
        raws = collections.Counter(r for _k, r in v if r)
        if raws and not key:
            r1, c1 = raws.most_common(1)[0]
            if c1 >= 3 and len(r1) >= 4:
                raw = r1                        # listede olmayan üye: aynı yazı en az 3 kez okunduysa göster
        return key, raw, bool(key and keys[key] >= 2) or len(v) >= 8

    def _party_names(self, slots, raw_names):
        """Okumaları oylara işler ve her slot için gösterilecek adı seçer: {slot: (ad, bilinen_üye_mi)}.
        Panel okuması isim defterine KİŞİ EKLEMEZ; yalnızca bilinen üyelerle (Ayarlar'daki parti üyeleri, kendi
        adın, drop satırlarında geçen adlar) eşleştirilir. Bir kişi yalnızca bir slotta olabilir. (kilit altında)"""
        pn = self._pn
        if raw_names is not None:
            for s in slots:
                raw = raw_names.get(s["slot"])
                key = self.names.match(raw)[0] if raw else None
                pn["votes"].setdefault(s["slot"], collections.deque(maxlen=12)).append((key, raw))
        out, used = {}, set()
        strength = lambda s: -sum(1 for k, _r in pn["votes"].get(s["slot"], ()) if k)
        for s in sorted(slots, key=strength):
            key, raw, _ok = self._slot_choice(s["slot"])
            prev = pn["last"].get(s["slot"])
            if not key and prev and any(k == prev for k, _r in pn["votes"].get(s["slot"], ())):
                key = prev                      # oylar eşit: son kararı koru
            if key:
                pn["last"][s["slot"]] = key
            if key and key not in used:
                used.add(key)
                out[s["slot"]] = (self.main_display() if key == self.main_key else self.names.display(key), True)
            elif raw and not key:
                out[s["slot"]] = (raw, False)
        return out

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
            # 'şimdi/en çok' yazısı: gösterim için seyrek okunur; bar 'düşük' diyorsa uyarıdan önce yazıyla doğrulanır
            if now - self._me_num_t >= (0.0 if low_px else 4.0):
                self._me_num_t = now
                nums = self.selfbars.numbers(frame)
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
    def process_board(self, frame):
        """Party War Board (eski yöntem; party_source = "board" iken)."""
        n, idx = core.read_board(frame)
        now = time.time()
        with self.lock:
            self._apply_manual()
            if idx:
                self.names.add_party([idx[k] for k in sorted(idx)])
            self.dbg["board"] = n
            self._party_count(n, now)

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
        if len(self.party_hist) < 4 or now - self.party_hist[0][0] < 4.0:
            return
        if self.ref_auto:
            if not self.ref:
                if max(last(6.0)) >= 2:                   # partide en az 2 kişi olur; 1 = okuma hatası
                    self.ref = max(last(6.0))
                    self.log("parti", "Referans parti sayısı: %d" % self.ref)
                return
            if min(last(5.0)) > self.ref and min(last(5.0)) >= 2:
                self.ref = min(last(5.0))
                self.log("parti", "Partiye katılım: yeni referans %d" % self.ref)
        if not self.ref:
            return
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
            elif self.ref_auto and now - self._low_since > 120:
                self.state["party_low"] = False
                if cur >= 2:
                    self.log("parti", "Parti %d kişiyle devam ediyor, yeni referans %d" % (cur, cur))
                    self.ref = cur
                else:
                    self.log("parti", "Partisiz (solo) devam ediliyor")
                    self.ref = 0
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
    def process_alert(self, frame):
        txt = core.ocr_text(core.prep_for_ocr(frame, 2), psm=6)
        dc, dead = core.alert_flags(txt)
        now = time.time()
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

    def read_main_name(self, frame):
        if self.main_fixed:
            return
        nm = core.read_hud(frame)
        if not nm:
            return
        with self.lock:
            first = self.main_key is None
            self.main_key = self.names.add_main(nm)
            self._dirty()
        if first:
            self.log("bilgi", "Karakter: %s" % self.main_display())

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
        coin satırı da bir mobdur."""
        return self.coin_lines + self.coin_bad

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
            me = self.genie.get(s["main"])
            s.update({
                "version": self.version,
                "cost": self._cost(s["prices"]),
                "gb_coin": int(self.cfg.get("gb_coin") or 0),
                "state": dict(self.state), "active": self.active_alarms(), "dbg": dict(self.dbg),
                "gaps": self.log_reader.gaps, "read_bad_sec": int(self.read_bad_seconds()),
                "ended": self.ended, "spot": self.cfg.get("spot", ""),
                "paused": self.paused, "active_sec": self.active_seconds(), "drops_30": d30,
                "me": dict(self.me), "inv": dict(self.inv), "solo": not self.party_known(),
                "party_now": self.party_now, "ref": self.ref, "party_hp": [dict(m) for m in self.party_hp],
                "genie": {k: dict(v) for k, v in self.genie.items()}, "my_genie": dict(me) if me else None,
                "gold_start": self.gold["start"], "gold_now": self.gold["now"],
                "gold_net": (self.gold["now"] - self.gold["start"]) if self.gold["start"] is not None else None,
            })
            return s

    def _snapshot_heavy(self):
        """snapshot()'ın yalnızca değişiklikte yeniden hesaplanan kısmı (kilit altında çağrılır)."""
        with self.lock:
            main = self.main_display()
            items = collections.OrderedDict()
            unknown = set()
            junk = 0
            for nk, ctr in self.items.items():
                disp = main if nk in (MAIN, self.main_key) else self.names.display(nk)
                d = items.setdefault(disp, collections.Counter())
                for ik, c in ctr.items():
                    label = self.itemsb.display(ik)
                    if ik[0] == "v" and self.itemdb.junk(label):
                        junk += c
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
            # diğer üyelerin tahmini coin'i; adı bilinmeyen pay listede görünen diğer kişilere eşit bölünür
            coin_est = collections.Counter({k: v for k, v in self.coin_est.items() if k and k != main})
            pool = self.coin_est.get("", 0)
            others = [n for n in items if n not in (main, UNREAD_NAME)] or list(coin_est)
            if pool and others:
                for n in others:
                    coin_est[n] += pool // len(others)
            elif pool:
                coin_est["Diğer üyeler"] += pool
            for n in coin_est:
                items.setdefault(n, collections.Counter())      # dropu olmayan üye de satır alsın
            value = {n: sum(c * prices.get(i, 0) for i, c in ctr.items() if i not in track) for n, ctr in items.items()}
            track_value = {n: v for n, v in ((n, sum(c * prices.get(i, 0) for i, c in ctr.items() if i in track))
                                             for n, ctr in items.items()) if v}
            value[main] = value.get(main, 0) + self.coins
            for n, c in coin_est.items():
                value[n] = value.get(n, 0) + c
            seen_labels = {i for ctr in items.values() for i in ctr}
            drops = [d for d in self.drop_log if not self.itemdb.junk(d[2])]
            return {
                "main": main, "coins": self.coins,
                "coin_lines": self.coin_lines, "coin_bad": self.coin_bad, "mobs": self.mobs,
                "uses": dict(self.uses), "hammers": self.hammers,
                "items": items, "unknown": unknown, "prices": prices,
                "track": sorted(track & seen_labels), "track_value": track_value,
                "coin_est": dict(coin_est), "coins_party": self.coins + sum(coin_est.values()),
                "hourly_split": self._hourly_split(prices, track, main), "trend": self._trend(prices, track, main),
                "coin_feed": list(self.coin_log)[-40:],
                "value": value, "value_total": sum(value.values()), "value_me": value.get(main, 0),
                "events": [list(e) for e in self.events],
                "started": self.started, "junk_hidden": junk,
                "drops": drops[-800:],
                # oturumun bütün değerli dropları (akışta 'sadece değerli' görünümü için; son 800'e sığmayabilir)
                "drops_valuable": [d for d in drops if self.itemdb.valuable(d[2])][-200:],
                "hourly": self._hourly(prices),
            }

    def hours_detail(self):
        """Geçmiş/Analiz için: oturumun her saati -> coin ve kişi bazında eşya adetleri (değersizler hariç)."""
        with self.lock:
            n = int(((self.ended or time.time()) - self.started) // 3600) + 1
            hours = [{"coin": int(self.hourly_coin.get(i, 0)), "mobs": int(self.hourly_mobs.get(i, 0)), "items": {}}
                     for i in range(n)]
            for t, who, label in self.drop_log:
                i = int((t - self.started) // 3600)
                if 0 <= i < n and not self.itemdb.junk(label):
                    d = hours[i]["items"].setdefault(who, {})
                    d[label] = d.get(label, 0) + 1
            return hours

    def _hourly(self, prices):
        """Saat saat kazanç: coin + eşya değeri (oturumun başından itibaren; kazanç dışı eşyalar hariç)."""
        h = collections.Counter(self.hourly_coin)
        for t, _w, label in self.drop_log:
            if not self.itemdb.junk(label) and not self.itemdb.track(label):
                h[int((t - self.started) // 3600)] += prices.get(label, 0)
        n = int((time.time() - self.started) // 3600) + 1
        return [h.get(i, 0) for i in range(n)]

    def _hourly_split(self, prices, track, main):
        """Saat saat, coin ve eşya ayrı: {"me": [[coin, eşya], ...], "party": [[coin (tahmini dahil), eşya], ...]}"""
        n = int(((self.ended or time.time()) - self.started) // 3600) + 1
        me = [[int(self.hourly_coin.get(i, 0)), 0] for i in range(n)]
        pa = [[int(self.hourly_coin.get(i, 0) + self.hourly_coin_est.get(i, 0)), 0] for i in range(n)]
        for t, who, label in self.drop_log:
            i = int((t - self.started) // 3600)
            if 0 <= i < n and label not in track and not self.itemdb.junk(label):
                v = prices.get(label, 0)
                pa[i][1] += v
                if who == main:
                    me[i][1] += v
        return {"me": me, "party": pa}

    def _trend(self, prices, track, main):
        """10 dakikalık dilimlerle kazanç (coin + eşya değeri; kazanç dışı ve değersiz eşyalar hariç):
        {"me": [...], "party": [...]} — Canlı sayfasındaki kazanç eğilimi çizgisi bundan çizilir."""
        n = min(2000, int(((self.ended or time.time()) - self.started) // 600) + 1)
        me = [int(self.coin_b.get(i, 0)) for i in range(n)]
        pa = [int(self.coin_b.get(i, 0) + self.est_b.get(i, 0)) for i in range(n)]
        for t, who, label in self.drop_log:
            i = int((t - self.started) // 600)
            if 0 <= i < n and label not in track and not self.itemdb.junk(label):
                v = prices.get(label, 0)
                pa[i] += v
                if who == main:
                    me[i] += v
        return {"me": me, "party": pa}

    def status_dict(self, running=True):
        """durum.json: dışarıdan (ör. Claude) okunabilen canlı durum."""
        s = self.snapshot()
        now = time.time()
        return {
            "surum": core.VERSION, "guncelleme": datetime.datetime.now().isoformat(timespec="seconds"),
            "zaman": int(now), "calisiyor": running, "duraklatildi": s["paused"], "spot": s["spot"],
            "kaynak": s["dbg"].get("source"), "yakalama": s["dbg"].get("capture", ""),
            "uyari": s["dbg"].get("warn") or "",
            "oyun_kare_hizi": s["dbg"].get("fps_game", {}),
            "log_okuma": {k: self.log_reader.stats.get(k) for k in ("rows", "pitch", "align_fail", "giveup", "partial", "held",
                                                                    "late", "veto", "skipped", "ocr")},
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
            "envanter": {"dolu": s["inv"]["used"], "toplam": s["inv"]["total"], "gorunur": s["inv"]["visible"],
                         "dolmasina_dk": round(s["inv"]["eta"] / 60.0) if s["inv"].get("eta") else None},
            "parti": {"solo": s["solo"], "sayi": s["party_now"], "referans": s["ref"],
                      "canlar": [{"ad": m["name"], "can": m["pct"]} for m in s["party_hp"]]},
            "genie": {k: ("acik" if v["running"] else "kapali" if v["running"] is False else "?") for k, v in s["genie"].items()},
            "coin": s["coins"], "tahmini_kazanc": s["value_me"], "parti_tahmini_kazanc": s["value_total"],
            "altin": {"baslangic": s["gold_start"], "simdi": s["gold_now"], "net": s["gold_net"]},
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
        elif k == "board":
            n, idx = core.read_board(crop)
            lines.append("Parti sayısı: %d" % n)
            lines += ["  %d. %s" % (i, core.board_name(idx[i])) for i in sorted(idx)]
            nb.add_party([idx[i] for i in sorted(idx)])
            if n == 0:
                lines.append("Parti tablosu okunamadı (Party War Board açık ve kutunun içinde mi?).")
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
