# -*- coding: utf-8 -*-
"""KO Takip — motor (arayüzden bağımsız uygulama mantığı).

Tarayıcı tabanlı arayüz bu sınıfı HTTP üzerinden kullanır (webserver.py); penceresi yoktur.
Takibi başlatır/durdurur, uyarıları ve sesi yönetir, raporu ve geçmişi kaydeder, zamanlayıcıyı, Telegram'ı,
güncellemeyi ve fiyat listesini yürütür.

İş parçacıkları: işçi (oyunu okur) -> self.q -> motor döngüsü (_loop); HTTP istekleri ayrı iş parçacıklarından
gelir. Paylaşılan durum self.lock altındadır."""
import io, os, re, sys, time, json, queue, base64, pickle, threading, datetime, traceback, collections

import numpy as np
import cv2

import core, capture, tracker, itemdb, updater, autodetect, market, overlay, ko_arama, safeio
import ocrpaket, sertifika, toplama
import ko_telegram as tgmod
import tray as traymod
import runtime as kt           # Worker, grab_game, dosya yolları, hata kaydı (iki arayüzün ortak çalışma zamanı)

UPDATE_EVERY = 6 * 3600
EVENT_MAX = 600
DIAG_PATH = os.path.join(kt.APP_DIR, "arayuz_teshis.txt")
_diag_lock = threading.Lock()


def diag(text):
    """Yeni arayüzün yaşam döngüsü kaydı (arayuz_teshis.txt): açılış, pencere, tepsi, takip başlangıcı, kapanış
    nedeni, arayüz hataları. Sorun olduğunda neyin nerede koptuğu buradan okunur."""
    try:
        with _diag_lock:
            with open(DIAG_PATH, "a", encoding="utf-8") as f:
                f.write("%s  %s\n" % (datetime.datetime.now().strftime("%d.%m %H:%M:%S"), text))
    except Exception:
        pass


def _jpeg(frame, max_w=1600, q=82):
    h, w = frame.shape[:2]
    if w > max_w:
        frame = cv2.resize(frame, (max_w, int(h * float(max_w) / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, q])
    return buf.tobytes() if ok else None


class _PlainUnpickler(pickle.Unpickler):
    """Oturum kaydını okur: yalnızca yalın veri (sözlük, liste, demet, sayı, metin) kabul eder. Dosyada bir sınıf ya da
    işlev adı geçiyorsa yükleme reddedilir (dosya bozulmuş ya da elle değiştirilmiş olsa bile kod çalıştırılamaz)."""

    def find_class(self, module, name):
        raise pickle.UnpicklingError("oturum kaydında beklenmeyen tür: %s.%s" % (module, name))


def _plain(o):
    """Oturum durumunu yalın Python türlerine indirger (numpy sayıları dahil): kayıt, _PlainUnpickler ile okunabilsin."""
    t = type(o)
    if t in (str, int, float, bool) or o is None:
        return o
    if t is tuple:
        return tuple(_plain(x) for x in o)
    if t is list:
        return [_plain(x) for x in o]
    if isinstance(o, dict):
        return {_plain(k): _plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set, frozenset, collections.deque)):
        return [_plain(x) for x in o]
    if isinstance(o, np.generic):
        return o.item()
    return str(o)


class Engine(object):
    def __init__(self):
        self.lock = threading.RLock()
        self.cfg = core.load_config(kt.CFG_PATH)
        self.itemdb = tracker.default_itemdb(kt.ITEMS_PATH)
        self.history = itemdb.History(kt.HISTORY_PATH)
        self.q = queue.Queue()
        self.worker = None
        self.started_at = None
        self.last_snap = None            # son (durdurulmuş) oturumun görüntüsü
        self.last_report = None          # (metin, dosya tabanı)
        self.events = collections.deque(maxlen=EVENT_MAX)
        self._ev_id = 0
        self.alarm = None                # {"time", "text", "kind", "acked"}
        self.muted = not self.cfg.get("alarm_sound", True)
        self.last_beep = 0.0
        self.last_autosave = 0.0
        self._hour_sent = 0
        self.mkt = {"t": 0.0, "busy": False, "label": "Henüz sorulmadı.", "tone": "muted"}     # piyasa fiyatları
        self._grade_ask = set()                               # (5.2) seviye fiyatı sorulacak eşyalar (bkz. _grade_prices)
        self.upd = {"info": None, "busy": False, "label": "Henüz denetlenmedi.", "tone": "muted",
                    "last_check": time.time() - UPDATE_EVERY + 6}
        # (5.2.1) https doğrulama bağlamı arka planda kurulur: ilk ağ çağrısı beklemesin, tanı bilgisi hep dolu olsun
        threading.Thread(target=sertifika.context, daemon=True, name="sertifika").start()
        self._nf_run = False                             # süren (devam edilmiş) oturum 'filtresiz' işaretli mi (bkz. _hist_put)
        self._item_retry = None                          # diske yazılamayan son eşya kaydının adı (bkz. item_save)
        self.setup ={"busy": False, "result": None, "test": None, "frame": None, "size": None, "error": ""}
        # OCR bileşeni (Tesseract; 5.0, bkz. ocrpaket): state "ok" = kullanıma hazır · "yok" = bulunamadı ·
        # "indiriliyor" · "hata" = indirilemedi (label nedenini söyler; 'Yeniden dene' ile ocr_ensure yeniden çağrılır)
        self.ocr = {"state": "ok" if core.TESS_INFO["path"] else "yok", "label": "", "busy": False, "pct": 0}
        self.tg_state = {"label": "", "tone": "muted"}
        self.shell = None                # pencere yöneticisi (shell.Shell); başlatıcı atar
        self.quit_ev = threading.Event()
        self.restart_args = None
        self.tray = None
        self.ui_seen = {}                # pencere adı -> son istek zamanı
        self._ui_errors = set()
        self._tick_logged = False
        self.tg = tgmod.Telegram(self.cfg, status_fn=self._tg_status, shot_fn=self._tg_shot,
                                 log_fn=lambda t: self._tg_error(t), action_fn=self._tg_action,
                                 state_fn=lambda: (self.worker is not None, bool(self.worker and self.worker.tracker.paused)))
        self._goal_hit = False
        # telefon araması (ikinci Telegram hesabı ana hesabı arar): son arama zamanı / durumu; "detail" = sonucun ayrıntısı;
        # "pending" = sırada bekleyen arama {"text", "kind", "at", "due", "tries", "sending"}
        self.call = {"t": 0.0, "label": "", "tone": "muted", "detail": "", "pending": None}
        self._call_log = [float(t) for t in (self.cfg.get("_calls") or []) if isinstance(t, (int, float))]
        self.ringer = ko_arama.Ringer(self.cfg, kt.APP_DIR, core.VERSION, log_fn=diag)     # ikinci Telegram hesabı (çaldırma)
        self.ui_touch = 0.0             # arayüze en son ne zaman bakıldı (pencereye geçiş / tıklama): 'gördü' sayılır
        self._ov = {}                    # mini pencere için oyun penceresinin konumu (kısa süreli önbellek)
        self._overlay_last = []          # mini pencerenin son satırları (motor meşgulken bunlar gösterilir)
        self._beat = time.time()         # motor döngüsünün son turu (bkz. _watchdog)
        self.overlay = overlay.Overlay(self.overlay_rows, self.cfg, self._overlay_area, log_fn=diag)
        self._resume, self._resume_t = None, 0.0     # önceki çalışmadan kalan oturum (özet) / son kayıt zamanı
        try:
            self._resume_boot()
        except Exception:
            kt.log_error("oturum kaydı (açılış)", traceback.format_exc())
        self._io_notes()                              # açılışta okunamayan dosya oldu mu (ayarlar, eşyalar, geçmiş, oturum)
        self._setup_tray()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()
        threading.Thread(target=self._watchdog, name="bekci", daemon=True).start()

    # ================================================================== yardımcılar
    IO_NAMES = {"ko_takip.json": "Ayar dosyası", "esyalar.json": "Eşya listesi", "gecmis.json": "Geçmiş",
                "oturum_devam.dat": "Oturum kaydı"}

    def _io_notes(self):
        """Okunamayan (elektrik kesintisinde yarım kalmış, elle bozulmuş) dosyalar için bir kez haber verir: uygulama bir
        önceki sağlam kayıtla açıldıysa kullanıcı bunu bilmeli (bkz. safeio)."""
        try:
            for name, src, bad in safeio.take_notes():
                what = self.IO_NAMES.get(name, name)
                if src == "onceki":
                    msg = "%s okunamadı (elektrik kesintisi ya da bozuk dosya); bir önceki kayıttan yüklendi." % what
                else:
                    msg = "%s okunamadı ve bir önceki kaydı da yok; %s." % (
                        what, "oturuma devam edilemiyor" if name == "oturum_devam.dat" else "varsayılanla açıldı")
                # (kilitli dosya yerinden oynatılmaz; üzerine yazılacak olursa eski içeriği o zaman '.bozuk' olur)
                msg += " Bozuk dosya '%s.bozuk' adıyla saklandı." % name if bad else \
                       " Dosya o an başka bir program tarafından kullanılıyordu."
                diag(msg)
                self.event(msg, "warn")
        except Exception:
            kt.log_error("dosya bildirimi", traceback.format_exc())

    def event(self, text, kind="info", shot=None):
        with self.lock:
            self._ev_id += 1
            self.events.append({"id": self._ev_id, "t": datetime.datetime.now().strftime("%H:%M:%S"), "text": text,
                                "kind": kind, "shot": shot})

    def running(self):
        return self.worker is not None

    def _tr(self):
        w = self.worker
        return w.tracker if w else None

    def save_cfg(self):
        return kt.save_cfg_file(self.cfg) is not False

    # ================================================================== takip
    # ================================================================== oturuma devam (4.17)
    # Takip sürerken oturumun durumu RESUME_EVERY sn'de bir ve takip durduğunda / uygulama kapandığında diske yazılır
    # (oturum_devam.dat; gecmis.json'ın yanında). Böylece:
    #   * uygulama kapatılıp açıldıktan (ör. güncelleme) sonra oturuma KALDIĞI YERDEN devam edilebilir; kapalı kalınan
    #     süre duraklatma sayılır, oturum Geçmiş'te tek kayıt olarak kalır;
    #   * uygulama donar / çöker / zorla kapatılırsa oturum kaybolmaz: açılışta 'devam et' ya da 'raporla ve bitir'.
    # Dosyadaki "ended": None = takip sürerken yazıldı (açılışta bulunursa uygulama beklenmedik kapanmıştır);
    # {"how": "stop" | "quit" | "crash", "t", "hid", "report"} = oturum raporlandı ve Geçmiş'e yazıldı (devam edilirse
    # o Geçmiş kaydı silinir; oturum bitince birleşik hâliyle yeniden yazılır).
    RESUME_EVERY = 60
    RESUME_MAX_AGE = 24 * 3600

    def _resume_path(self):
        return os.path.join(os.path.dirname(kt.HISTORY_PATH), "oturum_devam.dat")

    def _resume_write(self, st, snap, ended=None):
        try:
            # (5.3.1) 'filtresiz' işareti kayıtta taşınır: devam edilen oturum çökse de işaret kaybolmaz
            nf = self._nf_run if self.worker else bool((st.get("engine") or {}).get("nf"))
            st = dict(_plain(st), ended=_plain(ended), engine={"goal_hit": bool(self._goal_hit), "nf": bool(nf)},
                      info={"spot": self.cfg.get("spot", ""), "main": snap["main"], "started": snap["started"],
                            "active_sec": int(snap.get("active_sec") or 0), "coins": int(snap["coins"]),
                            "value_me": int(snap["value_me"]), "value_total": int(snap["value_total"])})
            # Diske ZORLANARAK yazılır ve bir önceki kayıt '.onceki' olarak kalır (bkz. safeio). 4.19'a kadar zorlanmıyordu:
            # 01.12.2026'da elektrik kesilince son kayıt tamamı sıfır bir dosya olarak kaldı ve 21 saatlik oturum kayboldu.
            safeio.write(self._resume_path(), pickle.dumps(st, protocol=4), keep=True)
            self._resume = self._resume_summary(st)
        except Exception:
            kt.log_error("oturum kaydı", traceback.format_exc())

    @staticmethod
    def _resume_parse(raw):
        st = _PlainUnpickler(io.BytesIO(raw)).load()
        if not isinstance(st, dict):
            raise ValueError("oturum kaydı bir sözlük değil")
        return st

    def _resume_read(self):
        """Kayıtlı oturum durumu ya da None (dosya yok / okunamıyor / başka biçim sürümü). Dosya var ama okunamıyorsa
        bir önceki kayıt (en çok RESUME_EVERY sn eski) kullanılır."""
        try:
            st, _src = safeio.load(self._resume_path(), self._resume_parse, binary=True)
        except Exception:
            kt.log_error("oturum kaydı okunamadı", traceback.format_exc())
            return None
        finally:
            self._io_notes()
        if st is None:
            return None
        if not isinstance(st, dict) or st.get("v") not in tracker.Tracker.STATE_OK or not isinstance(st.get("data"), dict):
            diag("oturum kaydı bu sürümle uyumlu değil; yok sayıldı")
            return None
        return st

    @staticmethod
    def _resume_summary(st):
        """Arayüz için özet: {"how": "run" | "stop" | "quit" | "crash", "t": son kayıt / bitiş zamanı, ...}."""
        if not st:
            return None
        e, i = st.get("ended"), st.get("info") or {}
        return {"how": (e or {}).get("how", "run"), "done": bool(e), "t": float((e or {}).get("t") or st.get("saved") or 0),
                "spot": i.get("spot", ""), "main": i.get("main", ""), "dur": int(i.get("active_sec") or 0),
                "coins": int(i.get("coins") or 0), "value": int(i.get("value_me") or 0),
                "value_party": int(i.get("value_total") or 0), "started": i.get("started")}

    def _resume_boot(self):
        """Açılışta: önceki çalışmadan kalan oturum kaydı. Bitirilmemişse (uygulama beklenmedik kapanmış) ve çok eskiyse
        kendiliğinden raporlanır; bitirilmiş ve eskiyse silinir."""
        self._resume = None
        st = self._resume_read()
        if not st:
            return
        age = time.time() - float((st.get("ended") or {}).get("t") or st.get("saved") or 0)
        if not st.get("ended"):
            diag("yarım kalan oturum bulundu: son kayıt %s (%s önce)" % (
                time.strftime("%d.%m %H:%M:%S", time.localtime(st.get("saved") or 0)), core._hms(max(0, age))))
            if age > self.RESUME_MAX_AGE and self._resume_finalize(st):
                self.resume_drop(quiet=True)             # (5.3.1) raporlanamadıysa kayıt SİLİNMEZ: kart görünür kalır
                return
        elif age > self.RESUME_MAX_AGE:
            self.resume_drop(quiet=True)
            return
        self._resume = self._resume_summary(st)

    def _resume_finalize(self, st):
        """Bitirilmemiş (yarım kalan) oturumu son kaydından raporlar ve Geçmiş'e yazar. Dönüş: (rapor metni, anlık görüntü)
        ya da None."""
        try:
            tr = tracker.Tracker(self.cfg, lambda *a, **k: None, self.itemdb.copy())
            tr.load_state(st, now=st.get("saved"), note=False)
            tr.log("devam", "Uygulama oturum sürerken kapandı; oturum son kayıttan (%s) raporlandı"
                   % time.strftime("%H:%M:%S", time.localtime(st.get("saved") or 0)))
            tr.finish()
            tr.ended = st.get("saved") or tr.ended
            snap = tr.snapshot()
            try:
                snap["hours"] = tr.hours_detail()
            except Exception:
                kt.log_error("saatlik veri", traceback.format_exc())
            res = self._save_report(tr)
            spot = (st.get("info") or {}).get("spot") or self.cfg.get("spot", "")
            ses = itemdb.session_from_snapshot(snap, spot, res[1] if res else "")
            kept = list(self.history.sessions)
            try:
                self._hist_put(ses, bool((st.get("engine") or {}).get("nf")))
            except Exception:
                # Geçmiş yazılamadı: oturum bellekte de kalmasın. Kurtarma kaydı silinmeyecek (bkz. çağıranlar); sonradan
                # yeniden raporlanırsa Geçmiş'te iki kez görünmesin, 'raporlanamadı' uyarısı da doğru kalsın.
                self.history.sessions = kept
                raise
            diag("yarım kalan oturum raporlandı (%s)" % core._hms(tr.active_seconds()))
            return res, snap, ses["id"]
        except Exception:
            kt.log_error("yarım kalan oturum", traceback.format_exc())
            return None

    def _resume_aside(self):
        """Raporlanamayan yarım oturumun kaydını kenara kopyalar (silinmesin / üzerine yazılmasın). Dönüş: yol ya da None."""
        src = self._resume_path()
        dst = os.path.join(os.path.dirname(src), "oturum_devam.kurtarma_%s.dat" % time.strftime("%Y%m%d_%H%M%S"))
        try:
            with open(src, "rb") as f:
                raw = f.read()
            safeio.write(dst, raw)
            return dst
        except Exception:
            kt.log_error("oturum kaydını saklama", traceback.format_exc())
            return None

    def resume_info(self):
        with self.lock:
            return dict(self._resume) if self._resume and not self.worker else None

    def resume_drop(self, quiet=False):
        """Kayıtlı oturumdan vazgeçilir ('Gerek yok'). Raporlanmış oturumun raporu ve Geçmiş kaydı yerinde kalır."""
        with self.lock:
            self._resume = None
            safeio.remove(self._resume_path())           # yedeğiyle birlikte: vazgeçilen oturum sonradan geri gelmesin
            return True

    def resume_finish(self):
        """Yarım kalan oturumu raporlar ve bitirir ('Raporla ve bitir'). Dönüş: rapor metni ya da None."""
        with self.lock:
            if self.worker:
                return None
            st = self._resume_read()
            if not st or st.get("ended"):
                return None
            r = self._resume_finalize(st)
            if not r:
                self.event("Yarım kalan oturum raporlanamadı (ayrıntı: hata_kaydi.txt).", "warn")
                return None
            res, snap, hid = r
            self.last_snap, self.last_report = snap, res
            self._resume_write(st, snap, ended={"how": "crash", "t": st.get("saved"), "hid": hid, "report": res[1] if res else ""})
            self.event("Yarım kalan oturum raporlandı. Tahmini kazancın: %s" % core.fmt_coin(snap["value_me"]))
            return res[0] if res else ""

    def start(self, quiet=True, resume=False):
        """Dönüş: (başladı_mı, mesaj). resume: kayıtlı (yarım kalan ya da az önce biten) oturuma kaldığı yerden devam."""
        with self.lock:
            if self.worker:
                return True, "Takip zaten çalışıyor."
            st = self._resume_read()
            if resume and not st:
                self._resume = None
                return self._fail("Devam edilecek oturum bulunamadı.")
            diag("takip başlatılıyor…%s" % (" (oturuma devam)" if resume else ""))
            if self.ocr["busy"]:
                return self._fail("Yazı okuma bileşeni (Tesseract) indiriliyor (%%%d). Bitince takibi başlat." % self.ocr["pct"])
            if not core.tesseract_version():
                if self.ocr_ensure():                     # eksik: indirme başladı (5.0; bkz. ocrpaket)
                    return self._fail("Yazı okuma bileşeni (Tesseract) bu bilgisayarda yok: şimdi indiriliyor (bir kez, ~%d MB). "
                                      "Bitince takibi başlat." % max(1, ocrpaket.PACKAGE["size"] // 1048576))
                return self._fail(self.ocr["label"] or "Tesseract OCR bulunamadı ya da çalışmıyor. Kur_ve_Baslat.bat'ı tekrar çalıştır.")
            self.ocr.update(state="ok", label="")
            diag("tesseract tamam; oyundan kare alınıyor")
            try:
                fr, warn, _src, found = kt.grab_game(self.cfg)
                diag("kare: %s · kaynak %s · pencere %s · uyarı %r" % (
                    None if fr is None else "%dx%d" % (fr.shape[1], fr.shape[0]), _src, found, warn))
            except Exception:
                kt.log_error("başlangıç yakalama", traceback.format_exc())
                fr, warn, found = None, "Görüntü alınamadı", False
            if fr is None:
                return self._fail("%s — oyunu aç (küçültülmüş olmasın) ve tekrar dene." % warn)
            H, W = fr.shape[:2]
            try:
                note = kt.fit_frame_size(self.cfg, fr, found)     # yeni monitör / çözünürlük: bölgeler yeniden bulunur
                if note:
                    diag(note)
                    self.event(note)
            except Exception:
                kt.log_error("bölgeleri yeni boyuta uydurma", traceback.format_exc())
            bad = [core.REGION_NAMES[k] for k in kt.required_regions(self.cfg)
                   if core.clamp_box(self.cfg["regions"].get(k), W, H) is None]
            if bad:
                return self._fail("Şu bölgeler oyun görüntüsünün dışında ya da çok küçük: %s. Kurulum sayfasından "
                                  "'Otomatik bul' ile yeniden bul." % ", ".join(bad))
            self.save_cfg()
            if st and not resume:
                # yeni oturum başlıyor: yarım kalan oturum kaybolmasın (raporlanır); kayıt artık gerekmez
                if not st.get("ended"):
                    r = self._resume_finalize(st)
                    if r:
                        self.event("Yarım kalan önceki oturum raporlandı ve Geçmiş'e yazıldı.")
                    else:
                        # (5.3.1) raporlanamadı: kayıt silinmez; yeni oturum üzerine yazmasın diye kenara alınır
                        kept = self._resume_aside()
                        if not kept:
                            return self._fail("Yarım kalan önceki oturum raporlanamadı ve kaydı saklanamadı; kaybolmasın diye "
                                              "yeni takip başlatılmadı (ayrıntı: hata_kaydi.txt). Önce 'Raporla ve bitir'i dene.")
                        self.event("Yarım kalan önceki oturum raporlanamadı; kaydı silinmedi, uygulama klasöründe '%s' olarak "
                                   "saklandı (ayrıntı: hata_kaydi.txt)." % os.path.basename(kept), "warn")
                self.resume_drop(quiet=True)
            self.alarm = None
            self.last_snap = None
            self.last_report = None
            self._nf_run = False
            self.worker = kt.Worker(self.cfg, self.q, self.itemdb.copy())
            self.started_at = time.time()
            self.last_autosave = time.time()
            self._hour_sent = 0
            self._goal_hit = False
            self._tick_logged = False
            gap = None
            if resume:
                try:
                    gap = self.worker.tracker.load_state(st)
                except Exception:
                    kt.log_error("oturuma devam", traceback.format_exc())
                    self.worker = None
                    return self._fail("Kayıtlı oturum yüklenemedi (ayrıntı: hata_kaydi.txt). 'Takibi başlat' ile yeni oturum açabilirsin.")
                tr = self.worker.tracker
                self._hour_sent = tr.active_seconds() // 3600        # geçmiş saatlerin Telegram özeti yinelenmesin
                self._goal_hit = bool((st.get("engine") or {}).get("goal_hit"))
                hid = (st.get("ended") or {}).get("hid")
                # (5.3) 'filtresiz' işareti devam edilen oturumda kaybolmasın: Geçmiş kaydından ya da (5.3.1) kurtarma
                # kaydından alınır, oturum sürerken kurtarma kaydında taşınır (bkz. _resume_write), bitince geri yazılır
                # Oturum Geçmiş'e yazılmışsa (hid) işaretin kaynağı Geçmiş kaydıdır: kullanıcı o arada işareti kaldırmış
                # olabilir. Yazılmamışsa (çökmeden sonra doğrudan devam) kurtarma kaydındaki işaret kullanılır.
                self._nf_run = bool((self.history.get(hid) or {}).get("nf")) if hid else bool((st.get("engine") or {}).get("nf"))
                if hid:
                    self.history.delete(hid)             # oturum sürüyor: bitince birleşik hâliyle yeniden yazılır
                self._resume_write(tr.dump_state(), tr.snapshot())
            self._resume_t = time.time()
            self.worker.start()
            diag("işçi başlatıldı")
            if resume:
                msg = "Oturuma kaldığı yerden devam ediliyor%s (%s ara verildi)" % (
                    " · " + self.cfg["spot"] if self.cfg.get("spot") else "",
                    core.fmt_dur(gap))
            else:
                msg = "Takip başladı%s (%s)" % (" · " + self.cfg["spot"] if self.cfg.get("spot") else "",
                                               "oyun penceresi bulundu" if found else "oyun penceresi bulunamadı, ekrandan okunacak")
            self.event(msg)
            return True, msg

    def _fail(self, msg):
        diag("takip başlatılamadı: %s" % msg)
        self.event(msg, "warn")
        return False, msg

    def _finish_worker(self):
        w = self.worker
        if not w:
            return None
        w.stop()
        w.join(timeout=10)
        w.tracker.finish()
        self.worker = None
        self.alarm = None
        if self.cfg.get("status_file", True):
            try:
                tracker.write_status(kt.STATUS_PATH, w.tracker.status_dict(False))
            except Exception:
                kt.log_error("durum dosyası", traceback.format_exc())
        return w.tracker

    def stop(self, how="stop"):
        """Takibi durdurur, raporu ve geçmişi kaydeder. Dönüş: rapor metni ya da None.
        how: "stop" (kullanıcı durdurdu) | "quit" (uygulama kapanıyor). Oturumun durumu saklanır: istenirse sonradan
        kaldığı yerden devam edilebilir (bkz. 'oturuma devam')."""
        with self.lock:
            w = self.worker
            st = None
            if w:
                try:
                    st = w.tracker.dump_state()          # (bitirmeden önce: duraklatılmışsa duraklatma anı korunur)
                except Exception:
                    kt.log_error("oturum kaydı", traceback.format_exc())
            tr = self._finish_worker()
            if not tr:
                return None
            diag("takip durduruldu (%s)" % core._hms(tr.active_seconds()))
            snap = tr.snapshot()
            try:
                snap["hours"] = tr.hours_detail()
            except Exception:
                kt.log_error("saatlik veri", traceback.format_exc())
            self.last_snap = snap
            res = self._save_report(tr)
            hid = ""
            try:
                ses = itemdb.session_from_snapshot(snap, self.cfg.get("spot", ""), res[1] if res else "")
                hid = ses["id"]
                self._hist_put(ses, self._nf_run)        # (devam edilmiş oturum: aynı kimlikle iki kayıt olmasın)
            except Exception:
                kt.log_error("geçmiş", traceback.format_exc())
            if st:
                self._resume_write(st, snap, ended={"how": how, "t": time.time(), "hid": hid, "report": res[1] if res else ""})
            self.last_report = res
            self.event("Takip durdu. Tahmini kazancın: %s" % core.fmt_coin(snap["value_me"]))
            if self.tray:
                self.tray.notify("Takip durdu. Tahmini kazancın: %s" % core.fmt_coin(snap["value_me"]))
            return res[0] if res else None

    def toggle_pause(self):
        with self.lock:
            tr = self._tr()
            if not tr:
                return False
            (tr.resume if tr.paused else tr.pause)()
            return tr.paused

    def set_spot(self, name):
        with self.lock:
            name = (name or "").strip()
            spots = [s.strip() for s in str(self.cfg.get("spots", "")).split(",") if s.strip()]
            for s in spots + self.history.spots():          # büyük/küçük harf farkı: listedeki yazımı kullan
                if s.casefold() == name.casefold():
                    name = s
                    break
            if name and name.casefold() not in [s.casefold() for s in spots]:
                self.cfg["spots"] = ", ".join(spots + [name])
            if name != self.cfg.get("spot"):
                self.cfg["spot"] = name
                self.save_cfg()
                if name and self.worker:
                    self.event("Spot: %s" % name)
            return name

    def spots(self):
        out = []
        for s in [x.strip() for x in str(self.cfg.get("spots", "")).split(",")] + self.history.spots():
            if s and s.casefold() not in [o.casefold() for o in out]:
                out.append(s)
        return out

    def _save_report(self, tr):
        try:
            os.makedirs(kt.REPORT_DIR, exist_ok=True)
            base = os.path.join(kt.REPORT_DIR, "rapor_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
            text = core.build_report(tr)
            with open(base + ".txt", "w", encoding="utf-8") as f:
                f.write(text)
            with open(base + ".html", "w", encoding="utf-8") as f:
                f.write(core.build_html(tr, base_dir=kt.REPORT_DIR))
            with open(base + ".csv", "w", encoding="utf-8-sig") as f:
                f.write(core.build_csv(tr))
            return text, base
        except Exception:
            tb = traceback.format_exc()
            kt.log_error("rapor", tb)
            self.event("Rapor kaydedilemedi: %s" % tb.strip().splitlines()[-1], "warn")
            return None

    # ================================================================== uyarı
    def _alarm_condition(self):
        tr = self._tr()
        return bool(tr and not tr.paused and tr.active_alarms())

    def _raise_alarm(self, text, kind):
        cur = self.alarm
        if kind == "valuable" and cur and not cur["acked"] and cur["kind"] == "alarm" and self._alarm_condition():
            self._beep(valuable=True)                    # süren sorun uyarısını değerli drop ezmesin
        else:
            self.alarm = {"time": datetime.datetime.now().strftime("%H:%M:%S"), "text": text, "kind": kind,
                          "acked": False, "t": time.time()}
            self.last_beep = time.time()
            self._beep(valuable=kind == "valuable")
        if self.shell:
            self.shell.flash()
        if self.tray and not self.ui_alive("main"):
            self.tray.notify(text, "KO Takip – " + ("Değerli drop" if kind == "valuable" else "Uyarı"))

    def ack(self):
        with self.lock:
            if self.alarm:
                self.alarm["acked"] = True

    def toggle_mute(self):
        with self.lock:
            self.muted = not self.muted
            self.cfg["alarm_sound"] = not self.muted
            self.save_cfg()
            return self.muted

    def _beep(self, valuable=False):
        if self.muted:
            return
        notes = (880, 1175, 1568, 2093) if valuable else (1200, 900, 1200, 900)

        def run():
            try:
                import winsound
                for f in notes:
                    winsound.Beep(f, 140)
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    # ================================================================== döngü
    def _watchdog(self):
        """Motor döngüsü takılırsa (bir kilitlenme) bütün iş parçacıklarının nerede beklediğini cokme_kaydi.txt'ye yazar.
        Takılan uygulamada arayüz 'yükleniyor'da kalır ve neden dışarıdan görülemez; bu kayıt nedeni gösterir."""
        logged = False
        while not self.quit_ev.wait(10.0):
            late = time.time() - self._beat
            if late < 45:
                logged = False
            elif not logged:
                logged = True
                diag("MOTOR TAKILDI: %d sn'dir döngü ilerlemiyor; iş parçacığı dökümü cokme_kaydi.txt'ye yazılıyor" % late)
                try:
                    import faulthandler
                    with open(os.path.join(kt.APP_DIR, "cokme_kaydi.txt"), "a", encoding="utf-8") as f:
                        f.write("\n--- %s · MOTOR TAKILDI (%d sn): iş parçacıkları ---\n" % (time.strftime("%d.%m.%Y %H:%M:%S"), late))
                        f.flush()
                        faulthandler.dump_traceback(file=f, all_threads=True)
                except Exception:
                    pass

    def _loop(self):
        last1 = 0.0
        while not self.quit_ev.is_set():
            self._beat = time.time()
            try:
                self._drain()
                if time.time() - last1 >= 1.0:
                    last1 = time.time()
                    self._tick1s()
            except Exception:
                kt.log_error("motor", traceback.format_exc())
            self.quit_ev.wait(0.25)

    def _drain(self):
        while True:
            try:
                kind, text, level = self.q.get_nowait()
            except queue.Empty:
                return
            with self.lock:
                if kind == "drop":
                    continue                              # droplar akışta gösterilir (olay listesini doldurmasın)
                if kind == "error":
                    diag("işçi hatası: %s" % text)
                    self.event("HATA: " + text, "warn")
                elif kind == "fatal":
                    diag("işçi durdu (ölümcül): %s" % text)
                    self.event(text, "alarm")
                    self._finish_worker()
                else:
                    # 'notice': Olaylar'da 'Dikkat' + Telegram bilgisi · 'warn' (4.22): yalnızca 'Dikkat' (Telegram yok; ör.
                    # mesaj kutusundaki seyrek kayıp gece boyunca saat başı mesaj atmasın)
                    self.event(text, level if level in ("alarm", "valuable") else ("warn" if level in ("notice", "warn") else "info"),
                               shot=None)
                    if level in ("alarm", "valuable"):
                        self._raise_alarm(text, level)
                        wait = self._maybe_call(kind, text) if level == "alarm" else None
                        self.tg.notify(text + ("\n📞 %d sn içinde “Gördüm”e basmazsan telefonun aranacak." % wait
                                               if wait is not None else ""), level, photo_fn=lambda t=text: self._shot_path_for(t))
                    elif level == "notice":
                        self.tg.notify(text, "notice")

    def _tick1s(self):
        with self.lock:
            tr = self._tr()
            now = time.time()
            if tr:
                if self.cfg.get("market_auto") and not self.mkt["busy"] and \
                        now - self.mkt["t"] >= max(15, int(self.cfg.get("market_minutes", 60) or 60)) * 60:
                    self.market_update()
                if not self._tick_logged and tr.dbg.get("ticks", 0) >= 3:
                    self._tick_logged = True
                    diag("ilk turlar tamam: %d tur · %s ms · kaynak %s" % (tr.dbg.get("ticks", 0), tr.dbg.get("ms"),
                                                                           tr.dbg.get("source")))
                if now - self.last_autosave >= max(1, int(self.cfg.get("autosave_min", 5))) * 60:
                    self.last_autosave = now
                    try:
                        os.makedirs(kt.REPORT_DIR, exist_ok=True)
                        # (diske zorlanır: 01.12.2026'da oturum kaydı elektrik kesintisinde bozulunca oturum bu metinden kurtarıldı)
                        safeio.write(os.path.join(kt.REPORT_DIR, "_otomatik_kayit.txt"), core.build_report(tr))
                    except Exception:
                        kt.log_error("otomatik kayıt", traceback.format_exc())
                if now - self._resume_t >= self.RESUME_EVERY:      # oturuma devam / çökmede kurtarma kaydı
                    self._resume_t = now
                    try:
                        self._resume_write(tr.dump_state(), tr.snapshot())
                    except Exception:
                        kt.log_error("oturum kaydı", traceback.format_exc())
                # süren uyarıda 30 sn'de bir ses
                a = self.alarm
                if a and not a["acked"] and a["kind"] == "alarm" and self._alarm_condition() and now - self.last_beep >= 30:
                    self.last_beep = now
                    self._beep()
                # olayların ekran görüntüsü yolu (kaydedilince) listeye işlenir
                self._link_shots(tr)
                self._grade_prices(tr)                    # (5.2) envanterden okunan + seviyelerinin fiyatı
                # oturum hedefi (bir kez haber verilir)
                goal = int(self.cfg.get("goal") or 0)
                if goal and not self._goal_hit:
                    sc = "party" if self.cfg.get("scope") == "party" else "me"
                    if core.rates(tr.snapshot())[sc]["total"] >= goal:
                        self._goal_hit = True
                        msg = "Oturum hedefine ulaşıldı: %s (%s)" % (core.fmt_coin(goal), core._hms(tr.active_seconds()))
                        self.event(msg, "valuable")
                        self.tg.notify("🎯 " + msg, "notice")
                        if self.tray and not self.ui_alive("main"):
                            self.tray.notify(msg)
                # saatlik Telegram özeti (sessiz)
                h = tr.active_seconds() // 3600
                if h > self._hour_sent:
                    self._hour_sent = h
                    if self.cfg.get("tg_hourly", True) and self.tg.ready():
                        self.tg.send_text("🕐 %d. saat doldu\n%s" % (h, self._tg_status()), silent=True)
                if self.tray:
                    self.tray.set_title("KO Takip — %s · %s" % (core._hms(tr.active_seconds()), "duraklatıldı" if tr.paused
                                                                 else (", ".join(tr.active_alarms()) or "sorun yok")))
            self._call_tick(now)
            if self.cfg.get("update_check", True) and now - self.upd["last_check"] >= UPDATE_EVERY:
                self.upd_check()

    def _grade_prices(self, tr):
        """Envanterden okunan + seviyeleri (bkz. Tracker._grade_match): değerli eşyanın o seviyedeki fiyatı tanımlı
        değilse piyasadan sorulur. Elle işaretlemedeki kuralın aynısıdır (bkz. drop_grade)."""
        with tr.lock:
            new, tr.grade_new = tr.grade_new, []
        ask = set()
        for base, lv in new:
            v = self.itemdb.items.get(base) or {}
            if (v.get("valuable") and not v.get("mx") and not v.get("ng") and lv is not None and lv != self.itemdb.base_grade(base)
                    and str(lv) not in (v.get("ml") or {}) and str(self.cfg.get("market_api_key") or "").strip()):
                self.itemdb.want_level(base, lv)
                ask.add(base)
        if ask:
            self._items_changed()
            self._grade_ask |= ask
        # Piyasa sorgusu sürerken yenisi kabul edilmez (market_update False döner): istek sırada bekler, her saniye
        # (boşken) bir eşya sorulur. Eskiden o anda sorgu sürüyorsa istek kayboluyordu.
        if self._grade_ask and not self.mkt["busy"]:
            base = min(self._grade_ask)
            self._grade_ask.discard(base)
            self.market_update(only=base)

    def _link_shots(self, tr):
        shots = {}
        with tr.lock:
            for e in tr.events[-40:]:
                if len(e) > 4 and e[4]:
                    shots[e[2]] = e[4]
        if shots:
            for ev in list(self.events)[-60:]:
                if not ev.get("shot") and ev["text"] in shots:
                    ev["shot"] = os.path.basename(shots[ev["text"]])

    def _shot_path_for(self, text):
        tr = self._tr()
        if not tr:
            return None
        with tr.lock:
            for e in reversed(tr.events[-30:]):
                if e[2] == text and len(e) > 4 and e[4]:
                    return e[4]
        return None

    # ================================================================== arayüze durum
    def ui_alive(self, name, within=4.0):
        return time.time() - self.ui_seen.get(name, 0) <= within

    def window_open(self, name="main"):
        """Pencere açık mı? Simge durumundaki pencerede tarayıcı sayfayı uyuttuğu için (istekler seyrekleşir) önce
        pencerenin kendisine bakılır; bilinemiyorsa son isteğin zamanına (uyuyan sayfa en az dakikada bir sorar)."""
        ex = self.shell.exists(name) if self.shell else None
        return bool(ex) or self.ui_alive(name, within=150)

    def ui_error(self, text, where=""):
        """Arayüz (sayfa) bir hata yakaladığında buraya bildirir; kayda geçer."""
        key = (str(text)[:200], str(where)[:60])
        if key in self._ui_errors or len(self._ui_errors) > 40:
            return
        self._ui_errors.add(key)
        diag("ARAYÜZ HATASI [%s]: %s" % (key[1], str(text)[:1500]))

    def bench(self, snap):
        """Bu oturumun hızı, aynı spotun geçmiş ortalamasına göre."""
        spot = self.cfg.get("spot", "")
        if not spot or not snap:
            return None
        avg, n = self.history.spot_avg(spot)
        sec = snap.get("active_sec") or 0
        if not n or avg <= 0 or sec < 600:
            return {"avg": int(avg), "n": n, "pct": None} if n else None
        cur = snap["value_me"] * 3600.0 / sec
        return {"avg": int(avg), "n": n, "pct": int(round((cur / avg - 1) * 100))}

    def state(self, window="main", iv=None, ev=0):
        """Arayüzün ~0,7 sn'de bir çektiği durum. Ağır kısımlar (eşya listesi, akış) yalnızca değişince gönderilir."""
        self.ui_seen[window] = time.time()
        with self.lock:
            tr = self._tr()
            s = tr.snapshot() if tr else self.last_snap
            a = self.alarm
            if a and a["kind"] == "valuable" and not a["acked"] and time.time() - a.get("t", 0) > 45:
                a["acked"] = True                        # değerli drop şeridi kendiliğinden kapanır
            out = {
                "v": core.VERSION, "build": core.BUILD, "running": bool(tr), "paused": bool(tr and tr.paused),
                "clock": tr.active_seconds() if tr else (s or {}).get("active_sec", 0),
                "spot": self.cfg.get("spot", ""), "spots": self.spots(), "muted": self.muted,
                "scope": self.cfg.get("scope", "me"), "topmost": bool(self.cfg.get("topmost")),
                "alarm": ({"text": a["text"], "kind": a["kind"], "time": a["time"],
                           "active": a["kind"] == "valuable" or self._alarm_condition(),
                           "call_in": (max(0, int(self.call["pending"]["due"] - time.time()))
                                       if self.call.get("pending") and not self.call["pending"]["sending"] else None)}
                          if a and not a["acked"] else None),
                "upd": {"available": bool(self.upd["info"]), "version": (self.upd["info"] or {}).get("version", ""),
                        "notes": (self.upd["info"] or {}).get("notes", ""), "busy": self.upd["busy"],
                        "label": self.upd["label"], "tone": self.upd["tone"], "can": updater.can_self_update(),
                        "ca": sertifika.info()},        # (5.2.1) güvenilen kök sertifikalar: Windows deposu + paket
                # OCR bileşeni (5.0): hazır değilse arayüz 'Takip çalışmıyor' kartının üstünde durumu gösterir
                "ocr": {"state": self.ocr["state"], "label": self.ocr["label"], "busy": self.ocr["busy"], "pct": self.ocr["pct"]},
                "report": bool(self.last_report), "ended": bool(s and not tr),
                # kaldığı yerden sürdürülebilecek oturum (takip çalışmıyorken): yarım kalmış ya da az önce bitmiş
                "resume": (dict(self._resume) if self._resume and not tr else None),
                "events": [e for e in self.events if e["id"] > ev],
                "tg": dict(self.tg_state), "setup_busy": self.setup["busy"],
                "market": {"label": self.mkt["label"], "tone": self.mkt["tone"], "busy": self.mkt["busy"],
                           "key": bool(str(self.cfg.get("market_api_key") or "").strip())},
                "call": {k: v for k, v in self.call.items() if k != "pending"},
                "ub": self.ringer.status(),
                # GB'nin TL fiyatı (elle girilir): coin tutarlarının TL karşılığı için
                "gb": {"on": bool(core.gb_price(self.cfg)[0]), "buy": core.gb_price(self.cfg)[0], "src": core.gb_price(self.cfg)[1],
                       "manual": str(self.cfg.get("gb_manual") or ""), "coin": int(self.cfg.get("gb_coin") or 0)},
                "feed_filter": self.cfg.get("feed_filter", "all"),
                "drops_sort": self.cfg.get("drops_sort", ""),
                "kucuk": bool(self.shell and self.ui_alive("kucuk")), "mini": self.overlay.visible(),
                "goal": int(self.cfg.get("goal") or 0), "live_detail": bool(self.cfg.get("live_detail")),
            }
            if s:
                st = s["state"]
                d = s["dbg"]
                out["s"] = {
                    "iv": s["version"], "main": s["main"], "coins": s["coins"], "coin_lines": s["coin_lines"],
                    # mine: 'sen' sayılan adlar (şimdiki karakterin + oturumda ekrandan doğrulanmış önceki karakterlerin);
                    # main_src: karakter adı nereden ("ekran" doğrulandı | "drop" | "ayar" | "" henüz bilinmiyor)
                    "mine": s.get("mine") or [s["main"]], "main_src": s.get("main_src", ""),
                    "alts": s.get("alts") or [],             # 'ikinci karakterim' işaretli parti üyeleri (5.1)
                    "coins_party": s.get("coins_party", s["coins"]), "value_me": s["value_me"], "value_total": s["value_total"],
                    "gold_net": s.get("gold_net"), "gold_now": s.get("gold_now"), "rates": core.rates(s),
                    "recon": s.get("recon"),                 # coin sağlaması (4.19, gözlem): bkz. Tracker.recon_summary
                    "track_value": sum((s.get("track_value") or {}).values()),
                    "track_me": sum((s.get("track_value") or {}).get(n, 0) for n in (s.get("mine") or [s["main"]])),
                    "me": {k: s["me"].get(k) for k in ("seen", "hp", "mp", "cur", "max")},
                    "party_now": s["party_now"], "ref": s["ref"], "solo": s["solo"], "party_hp": s["party_hp"],
                    "inv": s["inv"], "state": st, "active": s["active"], "genie": s.get("my_genie"),
                    "genie_on": bool(self.cfg.get("genie_enabled")), "inv_on": bool(self.cfg.get("inv_enabled")),
                    "src": d.get("source"), "warn": d.get("warn") or "", "last": d.get("last") or "",
                    "read_bad": int(s.get("read_bad_sec") or 0),     # mesaj kutusunun izlenemediği toplam süre (sn)
                    # 4.22: uyarı sürerken okuma yeniden başladı mı (arayüz 'düzeliyor' der) · uyarı eşiğine varmayan
                    # seyrek kayıp: son bir saatteki vazgeçme sayısı (eşiğin altındaysa 0)
                    "read_rec": bool(s.get("read_rec")), "read_slow": int(s.get("read_slow") or 0),
                    # hizalanamayan: mesaj kutusunun bir önceki kareyle eşleştirilemediği kare sayısı (çoğu bir sonraki
                    # karede düzelir); vazgeçilen: art arda eşleşmeyince görünen satırların 'okundu' sayıldığı olaylar
                    # (o sırada gelen satırlar kaçmış olabilir; kutunun görüntüsü Raporlar/teshis_hizalama'ya kaydedilir)
                    "dbg": "tur %d · %d ms · log %d satır (%d mavi) · okunan %d · hizalanamayan %d (vazgeçilen %d) · hata %d" % (
                        d["ticks"], d["ms"], d["rows"], d["blue"], d["ocr"], d["align_fail"], d.get("giveup", 0), d["errors"]),
                    "hourly": s.get("hourly_split"), "bench": self.bench(s), "drops30": s.get("drops_30", 0),
                    "est_on": bool(s.get("coin_est")), "mobs": core.mob_stats(s),
                    "started": s["started"], "ended": s.get("ended"), "now": time.time(), "trend": s.get("trend"),
                    "cost": s.get("cost") or {"on": False},
                }
                if iv != s["version"]:
                    out["items"] = self._items(s)
                    out["feed"] = self._feed(s)
                    out["vfeed"] = self._vfeed(s)
            return out

    def _kind(self, label, s):
        return "unknown" if label in s.get("unknown", ()) else self.itemdb.kind(label)

    def _items(self, s):
        """Kişi kişi eşya satırları (arayüzün Drop'lar tablosu ve özetleri bundan hesaplanır)."""
        out = []
        mine = s.get("mine") or [s["main"]]
        for name, total, value, rows in core.report_rows(s):
            rr = []
            for label, val, _unk, v in rows:
                coin = label.startswith("Coin")
                rr.append({"label": label, "n": val, "price": 0 if coin else s["prices"].get(label, 0), "value": v,
                           "kind": "coin" if coin else self._kind(label, s)})
            out.append({"who": name, "me": name in mine, "total": total, "value": value, "rows": rr})
        return out

    def _feed(self, s):
        """Canlı akış: son droplar + son coin satırları, yeniden eskiye."""
        feed = [{"ts": t, "who": who, "item": label, "value": s["prices"].get(label, 0), "kind": self._kind(label, s)}
                for t, who, label in (s.get("drops") or [])[-160:]]
        feed += [{"ts": t, "who": s["main"], "item": "%s coin" % core.fmt_int(n), "value": n, "kind": "coin"}
                 for t, n in s.get("coin_feed") or []]
        # 4.21: satırı okunamayıp cüzdandaki artıştan eklenen coin (akışta 'sağlama' etiketiyle ayrı satırda görünür)
        feed += [{"ts": t, "who": s["main"], "item": "%s coin" % core.fmt_int(n), "value": n, "kind": "coin", "fix": True}
                 for t, n in s.get("recon_feed") or []]
        feed.sort(key=lambda x: -x["ts"])
        for f in feed:
            f["t"] = datetime.datetime.fromtimestamp(f["ts"]).strftime("%H:%M:%S")
        return feed[:200]

    def _vfeed(self, s):
        """Oturumun değerli dropları, yeniden eskiye ('Son droplar' → yalnızca değerli görünümü)."""
        out = [{"ts": t, "who": who, "item": label, "value": s["prices"].get(label, 0), "kind": "valuable",
                "t": datetime.datetime.fromtimestamp(t).strftime("%H:%M:%S")}
               for t, who, label in s.get("drops_valuable") or []]
        out.reverse()
        return out

    # ================================================================== eşyalar
    def items_list(self):
        with self.lock:
            return [dict(name=n, kind=self.itemdb.kind(n), price=v["price"], aliases=v.get("aliases", []),
                         m=v.get("m"), mx=bool(v.get("mx")), use=v.get("use") or "",
                         lv=v.get("lv") or {}, ml=v.get("ml") or {}, ng=bool(v.get("ng")),
                         bg=self.itemdb.base_grade(n), bg_set="bg" in v, np=int(v.get("np") or 0), st=bool(v.get("st")))
                    for n, v in sorted(self.itemdb.items.items(), key=lambda x: x[0].lower())]

    # ================================================================== piyasa fiyatları
    def market_update(self, manual=False, only=None):
        """Değerli eşyaların fiyatını Pazar Fiyat API'sinden (market.py) günceller; arka planda çalışır.
        Servis, tazelenmesi gereken eşyaları sıraya alır: sıradakiler servisin söylediği süre kadar beklenip yeniden
        sorulur; ilerleme Ayarlar / Eşyalar sayfasındaki satırda görünür ('12/27 hazır · 15 fiyat sırada').
        Sorulan 'fiyat'lar: her değerli eşya (+1) ve o eşyanın kullanılan + seviyeleri. only: yalnızca bu eşya
        (bir drop + seviyesiyle işaretlenince o seviyenin fiyatı için)."""
        with self.lock:
            if self.mkt["busy"]:
                return False
            if manual and time.time() - self.mkt["t"] < 10:
                self.mkt.update(label="Az önce soruldu; birkaç saniye sonra yeniden dene.", tone="amber")
                return False
            if not str(self.cfg.get("market_api_key") or "").strip():
                if not only:
                    self.mkt.update(label="API anahtarı girilmemiş: Ayarlar → Fiyatlar → Piyasa fiyatları.", tone="warn")
                return False
            names = self.itemdb.market_names(only)
            if not only:
                self.mkt["t"] = time.time()
            if not names:
                if not only:
                    self.mkt.update(label="Değerli olarak işaretli eşya yok.", tone="muted")
                return False
            self.mkt.update(busy=True, label="Piyasa fiyatları soruluyor… (%d fiyat)" % len(names), tone="muted")
            cfg = dict(self.cfg)
            bgs = self.itemdb.base_grades()              # varsayılan seviyeler (takılar +0); bilinmeyen pazardan öğrenilir

        def progress(p):                                 # market.fetch_many'den (kilitsiz, kısa)
            if p["queued"]:
                self.mkt["label"] = "Piyasa: %d/%d hazır · %d fiyat serviste sırada%s" % (
                    p["done"], p["total"], p["queued"], " (~%d sn sonra yeniden sorulacak)" % p["wait"] if p["wait"] else "")
            else:
                self.mkt["label"] = "Piyasa fiyatları soruluyor… %d/%d" % (p["done"], p["total"])

        def job():
            try:
                res = market.fetch_many(cfg, names, stop=self.quit_ev.is_set, progress=progress, base_grades=bgs)
            except Exception:
                kt.log_error("piyasa fiyatı", traceback.format_exc())
                res = {}
            now = time.time()
            with self.lock:
                self.mkt["busy"] = False
                ok = [n for n in names if res.get(n, {}).get("ok")]
                stale = [n for n in ok if res[n].get("stale")]
                changed = []
                for n in names:
                    if n in res:
                        ch = self.itemdb.set_market(n, res[n], now)
                        if ch:
                            changed.append((n, ch[0], ch[1]))
                if res:
                    self._items_changed()            # kaydet + süren takibe yeni fiyatları ver (değerler yeniden hesaplanır)
                hhmm = datetime.datetime.now().strftime("%H:%M")
                tag = "Piyasa · %s" % only if only else "Piyasa"     # tek eşyalık soru (drop + seviyesiyle işaretlendi)
                if not ok:
                    err = next((r.get("error") for r in res.values() if not r.get("ok")), "yanıt yok")
                    self.mkt.update(label="%s: fiyat alınamadı (%s): %s" % (tag, hhmm, err), tone="warn")
                    if manual:
                        self.event("Piyasa fiyatı alınamadı: %s" % err, "warn")
                    return
                miss = [n for n in names if n not in ok]
                queued = [n for n in miss if res.get(n, {}).get("queued")]
                self.mkt.update(tone="good" if not miss and not stale else "amber", label="%s: %d/%d fiyat güncel (%s)%s%s%s" % (
                    tag, len(ok) - len(stale), len(names), hhmm,
                    (" · %d fiyat eski (servis tazeleyemedi)" % len(stale)) if stale else "",
                    (" · sırada kalan: " + ", ".join(queued[:3])) if queued else "",
                    (" · ilan bulunamayan: " + ", ".join([n for n in miss if n not in queued][:4])) if len(miss) > len(queued) else ""))
                if changed:
                    self.event("Piyasa fiyatı: " + " · ".join(
                        "%s %s → %s" % (n, core.fmt_coin(a) if a else "—", core.fmt_coin(b)) for n, a, b in changed[:6])
                        + (" …" if len(changed) > 6 else ""))
                elif manual:
                    self.event("Piyasa fiyatları soruldu: değişiklik yok (%d fiyat)" % len(ok))
        threading.Thread(target=job, daemon=True).start()
        return True

    WRITE_FAIL = "bu oturumda uygulandı ama dosyaya YAZILAMADI: uygulama kapanınca eski hâline döner (ayrıntı: hata_kaydi.txt). Yeniden kaydetmeyi dene."

    def _items_changed(self, strict=False):
        """Eşya listesini diske yazar ve süren takibe verir. strict: yazılamazsa ValueError (kullanıcının kendi kaydı:
        arayüz 'Kaydedildi' demesin; 5.3.1). Dönüş: yazıldı mı."""
        ok = True
        try:
            self.itemdb.save()
        except Exception:
            ok = False
            kt.log_error("eşya kaydı", traceback.format_exc())
        tr = self._tr()
        if tr:
            tr.update_itemdb(self.itemdb.copy())
        if strict and not ok:
            raise ValueError("Eşya listesi " + self.WRITE_FAIL)
        return ok

    def set_goal(self, v):
        """Oturum hedefi (coin). '20m', '1.5m', '500k' gibi yazılabilir; 0 / boş = hedef yok."""
        with self.lock:
            g = itemdb.parse_price(v) if isinstance(v, str) else int(v or 0)
            self.cfg["goal"] = max(0, min(10 ** 13, int(g)))
            self._goal_hit = False
            self.save_cfg()
            return self.cfg["goal"]

    def set_pref(self, key, value):
        """Arayüzün hatırlanan küçük tercihleri (kapı her açılışta değiştiği için tarayıcı belleği kalıcı değildir)."""
        with self.lock:
            if key not in ("live_detail",):
                raise ValueError("Bilinmeyen tercih: %s" % key)
            self.cfg[key] = bool(value)
            self.save_cfg()
            return self.cfg[key]

    # ================================================================== mini pencere (oyun üstü, saydam)
    def overlay_toggle(self, on=None):
        if on is None:
            on = not self.overlay.want
        (self.overlay.show if on else self.overlay.hide)()
        return bool(on)

    def overlay_rows(self):
        """Mini pencerenin satırları: [(etiket, değer, renk)]. Yalnızca kritik sayılar.
        Mini pencerenin kendi iş parçacığından çağrılır ve motoru BEKLEMEZ: kilit o an alınamıyorsa bir önceki satırlar
        döner (pencerenin iş parçacığı kilitte beklerken Windows mesajlarını işleyemez)."""
        if not self.lock.acquire(timeout=0.25):
            return self._overlay_last
        try:
            self._overlay_last = rows = self._overlay_rows()
            return rows
        finally:
            self.lock.release()

    def _overlay_rows(self):
        with self.lock:
            tr = self._tr()
            s = tr.snapshot() if tr else None
            a = self.alarm
            rows = []
            if a and not a["acked"]:
                if a["kind"] == "valuable":
                    rows.append(("", "◆ " + a["text"].replace("DEĞERLİ DROP: ", "")[:36], "gold"))
                elif self._alarm_condition():
                    rows.append(("", "! " + a["text"][:36], "red"))
            if not s:
                return rows + [("", "KO Takip · takip kapalı", "mut")]
            r = core.rates(s)["party" if self.cfg.get("scope") == "party" else "me"]
            per_gb, buy = int(self.cfg.get("gb_coin") or 0), core.gb_price(self.cfg)[0]
            tl = (lambda c: core.fmt_tl(round(c / float(per_gb) * buy, 2 if abs(c / float(per_gb) * buy) < 100 else 0))) if per_gb and buy else None
            co, mb, inv, me, st = s.get("cost") or {}, core.mob_stats(s), s.get("inv") or {}, s.get("me") or {}, s["state"]
            cc = co.get("party") if self.cfg.get("scope") == "party" and co.get("party") else co   # parti görünümü: tahmini parti masrafı
            want = [f.strip() for f in str(self.cfg.get("overlay_fields") or "").split(",")]
            for f in core.OVERLAY_FIELDS:
                if f not in want:
                    continue
                if f == "sure":
                    rows.append(("süre", core._hms(s["active_sec"]) + ("  duraklatıldı" if s["paused"] else ""),
                                 "amber" if s["paused"] else "fg"))
                elif f == "kazanc":
                    rows.append(("kazanç", core.fmt_short(r["total"]), "gold"))
                elif f == "tl" and tl:
                    rows.append(("TL", "≈ %s ₺" % tl(r["total"]), "cyan"))
                elif f == "saatte" and r["total_h"]:
                    rows.append(("saatte", "~" + core.fmt_short(r["total_h"]), "green"))
                elif f == "saatte_tl" and tl and r["total_h"]:
                    rows.append(("TL/sa", "≈ %s ₺" % tl(r["total_h"]), "cyan"))
                elif f == "coin":
                    rows.append(("coin", core.fmt_short(r["coin"]), "fg"))
                elif f == "mob":
                    rows.append(("mob", core.fmt_int(mb["n"]) + (" · %s/sa" % core.fmt_int(round(mb["per_h"])) if mb["per_h"] else ""), "fg"))
                elif f == "masraf" and co.get("on"):
                    rows.append(("masraf", "≈ %s ₺" % core.fmt_tl(round(cc["tl"], 2)), "amber"))
                elif f == "net" and co.get("on") and cc.get("coin") is not None:
                    rows.append(("net", core.fmt_short(r["total"] - cc["coin"]) + (" · ≈ %s ₺" % tl(r["total"] - cc["coin"]) if tl else ""), "green"))
                elif f == "hedef" and int(self.cfg.get("goal") or 0) > 0:
                    g = int(self.cfg["goal"])
                    rows.append(("hedef", "%%%d · %s" % (min(100, r["total"] * 100 // g), core.fmt_short(g)), "gold" if r["total"] < g else "green"))
                elif f == "envanter" and inv.get("seen") and inv.get("visible"):
                    rows.append(("envanter", "%d/%d" % (inv["used"], inv["total"]), "red" if st.get("inv") else "fg"))
                elif f == "parti" and not s.get("solo") and s.get("party_now") is not None:
                    rows.append(("parti", "%d%s" % (s["party_now"], "/%d" % s["ref"] if s.get("ref") else ""), "red" if st.get("party_low") else "fg"))
                elif f == "can" and me.get("seen") and me.get("hp") is not None:
                    rows.append(("can", "%%%d" % me["hp"], "red" if st.get("dead") or st.get("selfhp") else "fg"))
                elif f == "son" and s.get("drops"):
                    d = s["drops"][-1]
                    rows.append(("son", ("%s → %s" % (d[1], d[2]))[:34], "mut"))
            return rows

    def _overlay_area(self):
        """Mini pencerenin yaslanacağı alan: oyun penceresinin ekrandaki yeri + şimdi gösterilsin mi.
        Dönüş: (x, y, genişlik, yükseklik, göster) ya da None (oyun bulunamadı: ekranın kenarına konur)."""
        c, now = self._ov, time.time()
        if now - c.get("t", 0) > 2.5:
            c["t"] = now
            cap = getattr(self.worker, "cap", None) if self.worker else None
            hw = getattr(cap, "hwnd", None) if cap else None
            if not hw:
                hw, _title = capture.find_game_window(self.cfg.get("game_process"), title=self.cfg.get("game_title"))
            c["hwnd"] = hw if hw and capture.is_window(hw) else None
        hw = c.get("hwnd")
        if not hw:
            return None
        if capture.is_iconic(hw):
            return (0, 0, 0, 0, False)
        rc = capture.client_rect(hw)
        if not rc or rc[2] < 200:
            return None
        show = True
        if self.cfg.get("overlay_game_only", True) and not capture.is_foreground(hw):
            show = self._own_foreground()
        return (rc[0], rc[1], rc[2], rc[3], show)

    @staticmethod
    def _own_foreground():
        """Öndeki pencere KO Takip'in kendi penceresi mi (mini pencereyi açan düğmeye basarken de görünsün)?"""
        try:
            import ctypes
            u = ctypes.windll.user32
            buf = ctypes.create_unicode_buffer(128)
            u.GetWindowTextW(u.GetForegroundWindow(), buf, 128)
            return buf.value.strip().startswith("KO Takip")
        except Exception:
            return True

    def report_summary(self):
        """Durdurulan son oturumun özeti (arayüzdeki 'Oturum özeti' penceresi); çıkarılamazsa None (pencere metni gösterir)."""
        snap = self.last_snap
        try:
            return core.report_summary(snap) if snap else None
        except Exception:
            kt.log_error("rapor özeti", traceback.format_exc())
            return None

    def set_drops_sort(self, v):
        """Drop'lar tablosunun sıralaması (başlığa tıklanınca); hatırlanır."""
        with self.lock:
            self.cfg["drops_sort"] = v if v in core.DROPS_SORT else ""
            self.save_cfg()
            return self.cfg["drops_sort"]

    def set_feed_filter(self, v):
        with self.lock:
            self.cfg["feed_filter"] = v if v in ("all", "items", "valuable") else "all"
            self.save_cfg()
            return self.cfg["feed_filter"]

    def set_gb_manual(self, v):
        """GB fiyatı (TL): coin tutarlarının TL karşılığı bununla hesaplanır (elle girilir)."""
        with self.lock:
            s = str(v or "").strip()
            p = core.parse_dec(s, -1.0) if s else 0.0
            if p < 0 or p >= 1e7:
                raise ValueError("Fiyatı sayı olarak yaz (ör. 380 ya da 380,50); boş = elle fiyat yok.")
            self.cfg["gb_manual"] = core.fmt_tl(round(p, 2)) if p else ""
            self.save_cfg()
            self.event("GB fiyatı (elle): %s" % (self.cfg["gb_manual"] + " TL" if p else "kaldırıldı"))
            return self.cfg["gb_manual"]

    # ================================================================== telefon araması (ikinci Telegram hesabı)
    def _call_cfg(self, key, default):
        try:
            return int(self.cfg.get(key, default))
        except (TypeError, ValueError):
            return default

    def _call_wait(self, now=None):
        """Uygulamanın kendi istek sınırlarına göre bir sonraki arama isteğine kadar beklenecek süre (sn); 0 = şimdi olur.
        Servis ücretsiz hat için sayı yayınlamıyor (hat doluyken 'FLOOD' deyip aramayı atlıyor). Servisi yormamak ve
        engellenmemek için istekler arasında en az call_gap sn bırakılır; saatlik ve günlük istek sayısı sınırlanır."""
        now = now or time.time()
        log = self._call_log = [t for t in self._call_log if now - t < 86400]
        gap, per_h, per_d = self._call_cfg("call_gap", 60), self._call_cfg("call_per_hour", 6), self._call_cfg("call_per_day", 30)
        w = 0.0
        if log:
            w = max(w, log[-1] + gap - now)
        hour = [t for t in log if now - t < 3600]
        if len(hour) >= per_h:
            w = max(w, hour[len(hour) - per_h] + 3600 - now)
        if len(log) >= per_d:
            w = max(w, log[len(log) - per_d] + 86400 - now)
        return max(0.0, w)

    def _maybe_call(self, kind, text):
        """Seçili kritik uyarıda aramayı SIRAYA alır. Dönüş: kaç sn sonra aranacağı (aranmayacaksa None).
        Arama hemen yapılmaz: call_delay sn beklenir. Bu sürede uyarı onaylanırsa ('Tamam, gördüm' / Telegram'da
        'Gördüm'), uygulama penceresine bakılırsa ya da uyarı sona ererse arama iptal edilir (boşuna aranmazsın)."""
        if not (self.cfg.get("call_enabled") and (self.cfg.get("call_user") or "").strip()):
            return None
        if kind not in [k.strip() for k in str(self.cfg.get("call_events") or "").split(",")]:
            return None
        now = time.time()
        p = self.call.get("pending")
        if p:                                    # sırada zaten bir arama var: metni yenile, süreyi uzatma
            p["text"] = text
            return max(0, int(p["due"] - now))
        delay = max(0, self._call_cfg("call_delay", 45))
        self.call["pending"] = {"text": text, "kind": kind, "at": now, "due": now + delay, "tries": 0, "sending": False}
        self.call.update(tone="amber", detail="", label="Arama sırada: %d sn sonra aranacaksın (uyarıyı görürsen iptal olur)." % delay)
        return delay

    def _call_tick(self, now):
        """Sıradaki aramayı yürütür (saniyede bir; motor kilidi altında çağrılır)."""
        p = self.call.get("pending")
        if not p:
            return
        if p["sending"]:
            # telefon çalarken uyarı görüldüyse zil hemen susturulur
            if self.alarm is None or self.alarm.get("acked") or self.ui_touch > p["at"]:
                self.ringer.hangup()
            return
        a, why = self.alarm, ""
        if a is None:
            why = "uyarı kalktı"
        elif a.get("acked"):
            why = "uyarıyı onayladın"
        elif self.ui_touch > p["at"]:
            why = "uygulamaya baktın"
        elif not self._alarm_condition():
            why = "uyarı sona erdi"
        if why:
            self.call["pending"] = None
            self.call.update(tone="muted", label="Arama iptal edildi (%s): %s." % (datetime.datetime.now().strftime("%H:%M:%S"), why))
            self.event("Telefon araması iptal edildi: %s" % why)
            return
        if now < p["due"]:
            return
        wait = self._call_wait(now)
        if wait > 0:                             # kendi sınırımız dolu: istek GÖNDERİLMEZ, arama sırada bekler
            self.call.update(tone="amber", label="Arama sırada: istek sınırı nedeniyle ~%s sonra aranacaksın." % core.fmt_dur(wait))
            return
        self._call_send(p)

    def _call_send(self, p):
        """Arama isteğini gönderir (p: sıradaki arama; None = deneme araması). Kilit altında çağrılır."""
        user = (self.cfg.get("call_user") or "").strip()
        now = time.time()
        self._call_log.append(now)
        self.cfg["_calls"] = [int(t) for t in self._call_log][-200:]
        self.save_cfg()
        if p:
            p["sending"] = True
            p["tries"] += 1
        retries = max(0, self._call_cfg("call_retries", 4))
        self.call.update(t=now, tone="amber", detail="", label="Aranıyor… (%s%s)" % (
            datetime.datetime.now().strftime("%H:%M:%S"), " · deneme %d/%d" % (p["tries"], retries + 1) if p and p["tries"] > 1 else ""))
        ring_sec = self._call_cfg("call_ring_sec", 35)

        def job():
            state, msg, full = self.ringer.ring(user, ring_sec)      # ikinci Telegram hesabı ana hesabı arar (yalnızca zil)
            hhmm = datetime.datetime.now().strftime("%H:%M:%S")
            with self.lock:
                # 'missed' = çaldı ama yanıt yok; 'busy' = geçici sorun (hat dolu, çevrimdışı): ikisi de yeniden denenir
                if state in ("busy", "missed") and p and self.call.get("pending") is p and p["tries"] <= retries:
                    back = (60, 120, 180, 300)[min(p["tries"] - 1, 3)]
                    p["due"], p["sending"] = time.time() + back, False
                    self.call.update(tone="amber", detail=full, label="%s (%s): %s %d sn sonra yeniden aranacaksın (deneme %d/%d)." % (
                        "Açılmadı" if state == "missed" else "Aranamadı", hhmm, msg, back, p["tries"], retries + 1))
                    self.event("Telefon araması: %s Yeniden aranacak." % msg, "info" if state == "missed" else "warn")
                    return
                if p and self.call.get("pending") is p:
                    self.call["pending"] = None
                if state == "cancel":                    # çalarken uyarıyı gördün: zil susturuldu
                    self.call.update(tone="muted", detail=full, label="Arama durduruldu (%s): %s" % (hhmm, msg))
                    self.event("Telefon araması durduruldu: %s" % msg)
                    return
                if state in ("ok", "missed"):
                    self.call.update(tone="good" if state == "ok" or not p else "amber", detail=full,
                                     label="Arandın (%s): %s" % (hhmm, msg))
                    if state == "ok" and p:
                        self.ack()                       # aramayı açtın ya da reddettin: uyarıyı gördün
                else:
                    self.call.update(tone="warn", detail=full, label="Aranamadı (%s): %s%s" % (
                        hhmm, msg, " Biraz sonra yeniden dene." if state == "busy" else ""))
                self.event("Telefon araması: %s%s" % (self.call["label"], " — ayrıntı: " + full[:500] if full else ""),
                           "info" if state in ("ok", "missed") else "warn")
        threading.Thread(target=job, daemon=True).start()

    def ub(self, what, value=None):
        """İkinci Telegram hesabı işlemleri (Ayarlar → Telefon araması): giriş kodu iste, kodu / şifreyi gönder,
        durumu denetle, oturumu kapat. Kod ve şifre yalnızca Telegram'a iletilir; hiçbir kayda yazılmaz."""
        r = self.ringer
        if what == "login":
            st = r.login_start()
        elif what == "code":
            st = r.login_code(value)
        elif what == "pass":
            st = r.login_password(value)
        elif what == "check":
            st = r.check()
        elif what == "logout":
            st = r.logout()
        else:
            raise ValueError("Bilinmeyen işlem.")
        if what in ("code", "pass", "logout") and st.get("state") in ("bagli", "yok"):
            self.event("İkinci Telegram hesabı: %s" % st.get("label"))
        return st

    def call_now(self):
        """'Deneme araması yap' düğmesi: sıraya girmeden bir kez arar (uygulamanın istek sınırlarına uyar)."""
        if not (self.cfg.get("call_user") or "").strip():
            raise ValueError("Önce aranacak hesabı (ana hesabının @kullanıcı adı ya da +90… numarası) yaz ve ayarları kaydet.")
        with self.lock:
            wait = self._call_wait()
            if wait > 0:
                raise ValueError("İstek sınırı: bir sonraki arama isteği %s sonra gönderilebilir." % core.fmt_dur(wait))
            self._call_send(None)

    def drop_grade(self, ts, who, item, level):
        """Akıştaki bir dropun + seviyesini işaretler (varsayılan +1). Dönüş: {"label", "price", "defined", "asking"}.
        defined: o seviyenin fiyatı tanımlı mı (değilse +1 fiyatı sayılır); asking: fiyatı piyasadan soruluyor mu."""
        with self.lock:
            tr = self._tr()
            if not tr:
                raise ValueError("+ seviyesi takip sürerken işaretlenir.")
            label = tr.set_grade(ts, who, str(item or ""), level)
            base, lv = self.itemdb.resolve(label)
            v = self.itemdb.items.get(base) or {}
            bg = self.itemdb.base_grade(base)            # eşyanın varsayılan seviyesi (ekisiz etiket)
            shown = label if lv is not None else "%s (+%d)" % (base, bg)
            defined = lv is None or self.itemdb.level_price(label) is not None
            ask = bool(v.get("valuable") and not v.get("mx") and not v.get("ng") and lv is not None and lv != bg
                       and str(lv) not in (v.get("ml") or {}) and str(self.cfg.get("market_api_key") or "").strip())
            if ask:
                self.itemdb.want_level(base, lv)         # bu seviyenin fiyatı da piyasadan sorulsun
                self._items_changed()
            if label != item:
                self.event("+ seviyesi işaretlendi: %s · %s → %s" % (who, item, shown))
            out = {"label": label, "shown": shown, "price": self.itemdb.price(label), "defined": bool(defined), "asking": ask}
        if ask:
            out["asking"] = self.market_update(only=base)
        return out

    def item_save(self, name, price, kind, old=None, alias_of=None, alias=None, mx=None, use=None, lv=None, bg=None, tag=None):
        """Eşya ekle/düzenle. alias_of verilirse 'alias' yazımı o eşyaya bağlanır (yanlış okunmuş ad).
        mx: True ise bu eşyanın fiyatı piyasadan güncellenmez (elle girilen fiyat kalır).
        lv: + seviyesi fiyatları {seviye: fiyat metni} (boş fiyat = tanımsız; None = dokunma).
        bg: varsayılan + seviyesi, 0 (takılar) ya da 1 (None = dokunma; pazardan öğrenilen / önceki değer kalır).
        tag: oyundaki fiyat etiketi (NPC satış fiyatı; değerli eşyada toplama eşiği için; boş / 0 = bilinmiyor; None = dokunma)."""
        with self.lock:
            if alias_of:
                if alias_of not in self.itemdb.items:
                    raise ValueError("Eşya bulunamadı: %s" % alias_of)
                self.itemdb.add_alias(alias_of, alias)
                self._items_changed()
                self.event("'%s' artık '%s' olarak sayılacak" % (alias, alias_of))
                return alias_of
            name = (name or "").strip()
            if not name:
                raise ValueError("Eşya adını yaz.")
            p = itemdb.parse_price(price) if isinstance(price, str) else int(price or 0)
            # (5.3) etiket ve seviye fiyatları da ÖNCE ayrıştırılır: anlaşılmayan bir sayı, eşya yarı değişmişken hata vermesin
            tag_n = None if tag is None else (itemdb.parse_price(tag) if isinstance(tag, str) else int(tag or 0))
            lv_n = ({k: (itemdb.parse_price(q) if isinstance(q, str) else int(q or 0)) for k, q in lv.items() if str(k).isdigit()}
                    if isinstance(lv, dict) else None)
            if kind not in itemdb.KINDS:
                kind = "normal"
            old = old if old in self.itemdb.items else None
            name = re.sub(r"\s+", " ", name).strip()
            # (_item_retry: az önce diske yazılamayan kayıt; 'yeniden kaydet' aynı adla gelir ve çakışma sayılmaz)
            if name in self.itemdb.items and name != old and name != self._item_retry:
                # (5.3.1) başka bir kaydın adı: üzerine yazılırsa o eşyanın fiyatı, + seviye fiyatları ve etiketi silinirdi
                raise ValueError("'%s' zaten listede: bu adla kaydedilirse o eşyanın fiyatları silinirdi. Farklı bir ad yaz; "
                                 "okunan ad o eşyanın yanlış yazımıysa alttaki 'listedeki bir eşyanın yanlış okunuşu' "
                                 "alanından o eşyayı seç." % name)
            name = self.itemdb.set(name, p, kind == "valuable", old_name=old, junk=kind == "junk", track=kind == "track",
                                   user=True)
            if old and old != name:
                # Ad BAŞKA bir eşyanın adına çevrildiyse ('…Scroll(HP)' -> '…Scroll(INT)') eski adın okunuş biçimleri
                # yeni eşyaya bağlı kalmasın: yoksa oyundaki HP satırları da INT sayılır. Yazım düzeltmesinde
                # ('Priest Hackr' -> 'Priest Hacker') ve elle bağlanmış bozuk okunuşlarda takma adlar korunur.
                v = self.itemdb.items[name]
                v["aliases"] = [a for a in v["aliases"] if core.same_item(a, name) or not core.same_item(a, old)]
                tr = self._tr()
                if tr:
                    tr.rename_item(old, name)            # bu oturumun sayımı da yeni ada geçsin
            if alias and alias != name:
                self.itemdb.add_alias(name, alias)       # okunan (yanlış) yazım da bu eşyaya bağlansın
            if mx is not None:
                if mx:
                    self.itemdb.items[name]["mx"] = 1
                else:
                    self.itemdb.items[name].pop("mx", None)
            if tag is not None:                          # 5.3: oyundaki fiyat etiketi (NPC satış fiyatı; toplama eşiği için)
                if tag_n > 0:
                    self.itemdb.items[name]["np"] = tag_n
                else:
                    self.itemdb.items[name].pop("np", None)
            if use is not None:
                self.itemdb.set_use(name, use)           # "hp" / "mp" = can / mana potu (masraf); başka değer = yok
            if bg in (0, 1):
                self.itemdb.set_base_grade(name, bg)
            if lv_n is not None:
                self.itemdb.set_levels(name, lv_n)
            self._item_retry = name
            self._items_changed(strict=True)
            self._item_retry = None
            return name

    def item_stack(self, name, on):
        """5.3: eşya istiflenir (her düşüşte yeni slot açmaz): toplama eşiği hesabında çantayı tür başına 1 slot doldurur."""
        with self.lock:
            v = self.itemdb.items.get(self.itemdb.resolve(str(name or ""))[0])
            if v is None:
                raise ValueError("Eşya listede yok: önce Eşyalar'a ekle.")
            if on:
                v["st"] = 1
            else:
                v.pop("st", None)
            self._items_changed(strict=True)
            return bool(on)

    def item_delete(self, name):
        with self.lock:
            self.itemdb.delete(name)
            self._items_changed(strict=True)

    def item_kind(self, label, kind):
        with self.lock:
            self.itemdb.set_kind(label, kind)
            self._items_changed()
            self.event("'%s' %s olarak işaretlendi" % (label, itemdb.KIND_LABELS.get(kind, kind).lower()))

    def merge_names(self, src, dst):
        with self.lock:
            tr = self._tr()
            if not tr:
                raise ValueError("Birleştirme takip sürerken yapılabilir.")
            return bool(tr.merge_names(src, dst))        # (oturum için geçerlidir; üyeler her oturumda panelden tanınır)

    def set_alt(self, name, on):
        """Bir parti üyesini 'ikinci karakterim' sayar / işareti kaldırır (Drop'lar → kişi; bkz. Tracker.set_alt). Ad
        ayarlara ('my_chars') da yazılır: sonraki oturumlarda partide görülünce kendiliğinden tanınır.
        Dönüş: işaret değişti mi."""
        with self.lock:
            tr = self._tr()
            if not tr:
                raise ValueError("İkinci karakter takip sürerken işaretlenir.")
            name = str(name or "").strip()
            ok = tr.set_alt(name, bool(on))
            if ok:
                key = core._nk(name)
                cur = [x.strip() for x in str(self.cfg.get("my_chars") or "").split(",") if x.strip() and core._nk(x) != key]
                self.cfg["my_chars"] = ", ".join(cur + [name] if on else cur)
                self.save_cfg()
                self.event("%s ikinci karakterin olarak işaretlendi: dropları ve coin payı senin kazancına yazılıyor" % name if on
                           else "%s artık ikinci karakterin sayılmıyor" % name)
            return ok

    def cost_member(self, name, free):
        """Parti masrafı tahmininde bir üyeyi bu oturum için 'masraf yapmıyor' sayar / yeniden masraflı sayar
        (Canlı → Masraf penceresi; bkz. Tracker.set_cost_free). Dönüş: işaret değişti mi."""
        with self.lock:
            tr = self._tr()
            if not tr:
                raise ValueError("Üyenin masrafı takip sürerken işaretlenir.")
            name = str(name or "").strip()
            ok = tr.set_cost_free(name, bool(free))
            if ok:
                self.event("Parti masrafı: %s %s" % (name, "masraf yapmıyor sayılıyor" if free else "yeniden masraflı sayılıyor"))
            return ok

    # ================================================================== geçmiş
    def history_list(self):
        with self.lock:
            ses = []
            for s in reversed(self.history.sessions):
                dur = max(1, s.get("duration", 1))
                val = s.get("value_main", s.get("value_total", 0))
                c = s.get("counts", {})
                ses.append({"id": s["id"], "start": s["start"], "spot": s.get("spot") or "", "duration": dur, "nf": bool(s.get("nf")),
                            "coins": s.get("coins", 0), "value": val, "value_party": s.get("value_total", val),
                            "rate": int(val * 3600.0 / dur), "coin_rate": int(s.get("coins", 0) * 3600.0 / dur),
                            "gold_net": s.get("gold_net"), "people": len(s.get("items") or {}),
                            "mobs": s.get("mobs") or 0, "mob_rate": int((s.get("mobs") or 0) * 3600.0 / dur),
                            "cost_tl": s.get("cost_tl") or 0,
                            "dead": c.get("dead", 0), "dc": c.get("dc", 0), "valuable": c.get("degerli", 0),
                            "has_report": bool(s.get("report") and os.path.exists(s["report"] + ".html"))})
            spots = [{"spot": k, "n": a["n"], "sec": a["sec"], "rate": int(a["value"] * 3600.0 / max(1, a["sec"])),
                      "coin_rate": int(a["coins"] * 3600.0 / max(1, a["sec"])), "dead": a["dead"],
                      "short": a["sec"] < 600,           # (5.3.1) az veri: 'En iyi spot' seçilmez (Canlı ortalamasıyla aynı eşik)
                      "mob_rate": int(a.get("mobs", 0) * 3600.0 / a["mob_sec"]) if a.get("mob_sec") else 0,
                      # 5.1: düşme oranı (Geçmiş'te spota tıklayınca): toplam mob ve en çok düşen 20 eşya [ad, adet]
                      "mobs": int(a.get("mobs", 0)), "drops": [[l, n] for l, n, _p in core.drop_rates(a.get("drops"), 0, 20)]}
                     for k, a in self.history.by_spot().items()]
            spots.sort(key=lambda x: -x["rate"])
            return {"sessions": ses, "spots": spots}

    def _hist_put(self, ses, nf=False):
        """Oturumu Geçmiş'e yazar (aynı kimlikli eski kayıt yerine; tek disk yazımı). 'Filtresiz' işareti korunur: eski
        kayıtta varsa ya da nf verilmişse (devam edilen oturumun işareti; bkz. _nf_run). Kilit altında çağrılır."""
        if nf or (self.history.get(ses["id"]) or {}).get("nf"):
            ses["nf"] = True
        self.history.put(ses)

    def history_rename(self, sid, spot):
        """Geçmiş'teki oturumun spot adı. Yalnızca büyük / küçük harfi farklı bir ad varsa o yazım kullanılır (bkz.
        set_spot): aynı spot Geçmiş'te ikiye bölünmesin (5.3.1)."""
        with self.lock:
            spot = (spot or "").strip()
            cur = (self.history.get(sid) or {}).get("spot") or ""
            known = [s.strip() for s in str(self.cfg.get("spots", "")).split(",") if s.strip()] + self.history.spots()
            for s in known:
                if s.casefold() == spot.casefold() and s != cur:
                    spot = s
                    break
            self.history.rename(sid, spot)
            return spot

    def history_flag(self, sid, nf):
        with self.lock:
            return self.history.flag(sid, bool(nf))

    def loot_suggest(self, spot):
        """5.3: bu spot için toplama fiyat eşiği önerisi (bkz. toplama.py): yalnızca 'filtresiz farm' işaretli oturumlar."""
        with self.lock:
            key = spot or ""                             # (Geçmiş'teki spot kartıyla aynı anahtar: bkz. History.by_spot)
            ses = [s for s in self.history.sessions if s.get("nf") and (s.get("spot") or "(adsız)") == key]
            c = self.cfg
            r = toplama.suggest(ses, self.itemdb, c.get("loot_bag", 45), c.get("loot_trip_min", 4), c.get("loot_sleep_h", 2),
                                c.get("loot_sleep_n", 16))
            r["spot"] = spot or ""
            r["all"] = sum(1 for s in self.history.sessions if (s.get("spot") or "(adsız)") == key)
            return r

    def history_delete(self, ids):
        with self.lock:
            for i in ids:
                self.history.delete(i)
            self.event("Geçmişten %d oturum silindi" % len(ids))

    def report_path(self, sid=None):
        """Bir oturumun html raporu (sid yoksa son rapor)."""
        with self.lock:
            if sid:
                s = self.history.get(sid)
                base = s.get("report") if s else None
            else:
                base = self.last_report[1] if self.last_report else None
        p = (base or "") + ".html"
        return p if base and os.path.exists(p) else None

    # ================================================================== ayarlar
    INT_KEYS = ("genie_minutes", "hp_threshold", "hp_seconds", "fps", "inv_free", "inv_cols",
                "inv_rows", "self_hp_threshold", "freeze_sec", "inv_warn_min", "autosave_min", "market_minutes",
                "gb_coin", "loot_bag", "loot_trip_min", "loot_sleep_h", "loot_sleep_n")

    def config(self):
        with self.lock:
            c = {k: v for k, v in self.cfg.items()}
            c["_app_dir"] = kt.APP_DIR
            c["_frozen"] = kt.FROZEN
            return c

    def save_config(self, new):
        """Arayüzden gelen ayarları doğrulayıp kaydeder; çalışan takip aynı sözlüğü kullandığı için hemen geçerlidir."""
        with self.lock:
            c = dict(self.cfg)
            for k, v in (new or {}).items():
                if k.startswith("_") or k == "regions" or k not in core.DEFAULT_CONFIG:
                    continue
                d = core.DEFAULT_CONFIG[k]
                if isinstance(d, bool):
                    c[k] = bool(v)
                elif isinstance(d, int):
                    try:
                        c[k] = int(str(v).strip() or 0)
                    except ValueError:
                        raise ValueError("'%s' alanına sadece rakam yaz." % k)
                else:
                    c[k] = str(v).strip()
            core.normalize_config(c)
            old_auto = self.cfg.get("autostart")
            if any(self.cfg.get(k) != c.get(k) for k in ("market_api_key", "market_url", "market_server")):
                self.mkt["t"] = 0.0              # yeni anahtar / sunucu: "az önce soruldu" beklemesi uygulanmasın
            self.cfg.update(c)
            self.muted = not self.cfg.get("alarm_sound", True)
            saved = self.save_cfg()
            if bool(old_auto) != bool(self.cfg["autostart"]) and not kt.set_autostart(self.cfg["autostart"]):
                self.event("Windows açılışında başlatma ayarlanamadı (ayrıntı: hata_kaydi.txt).", "warn")
            self._setup_tray()
            if self.shell:
                self.shell.set_topmost("main", bool(self.cfg.get("topmost")))
            if saved is False:                           # (5.3.1) arayüz 'Kaydedildi' demesin
                raise ValueError("Ayarlar " + self.WRITE_FAIL)
            return self.config()

    def list_windows(self):
        try:
            ws = [w for w in capture.list_windows() if w["title"].strip() and (w["w"] * w["h"] > 40000 or w["iconic"])]
        except Exception:
            ws = []
        ws.sort(key=lambda w: (w["proc"] != (self.cfg.get("game_process") or "").lower(), "knight" not in w["title"].lower()))
        return [w["title"] for w in ws]

    # ================================================================== kurulum (bölgeler)
    def _grab(self):
        """Kurulum/test için bir kare: takip sürüyorsa işçinin son karesi, yoksa oyundan taze kare."""
        w = self.worker
        fr = getattr(w, "last_frame", None) if w else None
        if fr is not None:
            return fr.copy(), ""
        try:
            fr, warn, _src, _found = kt.grab_game(self.cfg)
        except Exception as e:
            return None, str(e)
        return fr, warn or ("" if fr is not None else "Görüntü alınamadı")

    def setup_scan(self, detect=True):
        """Oyundan kare alır; detect ise bölgeleri kendiliğinden bulur. Sonuç self.setup'ta (arka planda çalışır)."""
        with self.lock:
            if self.setup["busy"]:
                return
            self.setup.update(busy=True, error="")

        def job():
            try:
                fr, warn = self._grab()
                if fr is None:
                    self.setup.update(busy=False, error="%s — oyunu aç (küçültülmüş olmasın)." % warn)
                    return
                res = None
                if detect:
                    res = autodetect.detect(fr, int(self.cfg.get("inv_cols", 7)), int(self.cfg.get("inv_rows", 4)))
                self.setup.update(frame=fr, size=[fr.shape[1], fr.shape[0]], result=res, test=None)
            except Exception:
                kt.log_error("kurulum", traceback.format_exc())
                self.setup.update(error="Bölgeler aranırken hata oluştu (ayrıntı: hata_kaydi.txt).")
            self.setup["busy"] = False
        threading.Thread(target=job, daemon=True).start()

    def setup_info(self):
        with self.lock:
            st = self.setup
            names = collections.OrderedDict(core.REGION_NAMES)
            return {"busy": st["busy"], "error": st["error"], "size": st["size"], "has_frame": st["frame"] is not None,
                    "regions": self.cfg["regions"], "found": (st["result"] or {}).get("regions"),
                    "info": (st["result"] or {}).get("info"), "names": names, "test": st["test"],
                    "running": bool(self.worker)}

    def setup_frame_jpeg(self):
        fr = self.setup["frame"]
        return _jpeg(fr, max_w=1920, q=80) if fr is not None else None

    def save_regions(self, regions):
        with self.lock:
            old = dict(self.cfg["regions"])
            cur = dict(old)
            for k, b in (regions or {}).items():
                if k in core.REGION_NAMES and core._valid_box(b):
                    cur[k] = [int(round(v)) for v in b]
            self.cfg["regions"] = cur
            if self.worker:                              # takip sürüyor: bölgesi değişen okuyucu satır hafızasını sıfırlasın
                self.worker.tracker.regions_changed([k for k in ("log", "chat") if cur.get(k) != old.get(k)])
            if self.setup.get("size"):                   # bölgeler bu boyuttaki görüntüye göre (bkz. kt.fit_frame_size)
                self.cfg["regions_size"] = [int(v) for v in self.setup["size"]]
            sc = (self.setup.get("result") or {}).get("scale")
            if sc:                                       # bölgeler bu arayüz ölçeğinde bulundu (bkz. autodetect.Follower)
                self.cfg["ui_scale"] = float(sc)
            if self.save_cfg() is False:
                raise ValueError("Bölgeler " + self.WRITE_FAIL)
            self.event("Bölgeler kaydedildi")
            return cur

    def setup_test(self, regions=None):
        """'Test et': her bölgeyi bir kez okur. regions verilirse (kaydedilmemiş kutular) onlarla dener."""
        with self.lock:
            if self.setup["busy"]:
                return
            self.setup.update(busy=True, error="")
        cfg = dict(self.cfg)
        regs = dict(self.cfg["regions"])
        for k, b in (regions or {}).items():
            if core._valid_box(b):
                regs[k] = [int(round(v)) for v in b]

        def job():
            try:
                fr = self.setup["frame"]
                if fr is None:
                    fr, warn = self._grab()
                    if fr is None:
                        self.setup.update(busy=False, error=warn)
                        return
                    self.setup.update(frame=fr, size=[fr.shape[1], fr.shape[0]])
                out = []
                for k, r in tracker.diagnose(fr, regs, cfg).items():
                    img = None
                    if r["crop"] is not None:
                        j = _jpeg(r["crop"], max_w=520, q=80)
                        img = "data:image/jpeg;base64," + base64.b64encode(j).decode("ascii") if j else None
                    out.append({"key": k, "name": core.REGION_NAMES.get(k, k), "lines": r["lines"], "img": img})
                self.setup["test"] = out
            except Exception:
                kt.log_error("test", traceback.format_exc())
                self.setup["error"] = "Test başarısız (ayrıntı: hata_kaydi.txt)."
            self.setup["busy"] = False
        threading.Thread(target=job, daemon=True).start()

    # ================================================================== telegram
    def _tg_error(self, text):
        self.tg_state.update(label="⚠ " + text, tone="warn")
        self.event(text, "warn")

    def _tg_shot(self):
        w = self.worker
        fr = getattr(w, "last_frame", None) if w else None
        return _jpeg(fr) if fr is not None else None

    def _tg_status(self):
        tr = self._tr()
        if not tr:
            return "KO Takip açık, takip ÇALIŞMIYOR."
        s = tr.snapshot()
        st = s["state"]
        r = core.rates(s)
        L = ["KO Takip · %s%s" % (core._hms(s.get("active_sec", 0)), " · DURAKLATILDI" if s.get("paused") else "")]
        if self.cfg.get("spot"):
            L.append("Spot: %s" % self.cfg["spot"])
        L.append("Bağlantı: %s" % ("OYUN KAPALI" if st.get("game") else "OYUN DONDU ❌" if st.get("frozen")
                                   else "KOPTU ❌" if st["dc"] else "bağlı ✅"))
        me = s.get("me") or {}
        hp = " · can %%%d" % me["hp"] if me.get("seen") and me.get("hp") is not None else ""
        L.append("Karakter: %s%s%s" % (s["main"], " — ÖLDÜ ❌" if st["dead"] else " ✅", "" if st["dead"] else hp))
        if s.get("solo"):
            L.append("Parti: solo")
        elif s["party_now"] is not None:
            L.append("Parti: %d%s kişi%s" % (s["party_now"], "/%d" % s["ref"] if s["ref"] else "", " ⚠" if st["party_low"] else ""))
        inv = s.get("inv") or {}
        if inv.get("visible") and inv.get("seen"):
            eta = " · ~%d dk sonra dolar" % round(inv["eta"] / 60.0) if inv.get("eta") else ""
            L.append("Envanter: %d / %d dolu%s%s" % (inv["used"], inv["total"], eta, " ⚠" if st.get("inv") else ""))
        elif self.cfg.get("inv_enabled") and inv.get("checked"):       # (5.0) oyun envanteri kapatmış: sayım sürer, altın izlenemez
            L.append("Envanter: pencere kapalı (altın ve doluluk izlenemiyor)%s" % (" ⚠" if st.get("inv") else ""))
        net = s.get("gold_net")
        L.append("Coin: %s%s" % (core.fmt_coin(s["coins"]), " · altın net %s%s" % ("+" if net >= 0 else "−", core.fmt_coin(abs(net)))
                                  if net is not None else ""))
        mb = core.mob_stats(s)
        if mb["n"]:
            L.append("Kesilen mob: %s%s" % (core.fmt_int(mb["n"]), " (saatte ~%s)" % core.fmt_int(round(mb["per_h"])) if mb["per_h"] else ""))
        gbp, _src = core.gb_price(self.cfg)
        per_gb = int(self.cfg.get("gb_coin") or 0)
        co = s.get("cost") or {}
        if gbp and per_gb:
            L.append("TL karşılığı: ≈ %s ₺" % core.fmt_tl(round(r["me"]["total"] / float(per_gb) * gbp, 2)))
        if co.get("on") and co.get("rows"):
            net = ""
            if co.get("coin") is not None and gbp and per_gb:
                net = " · net ≈ %s ₺" % core.fmt_tl(round((r["me"]["total"] - co["coin"]) / float(per_gb) * gbp, 2))
            L.append("Masraf: ≈ %s ₺%s" % (core.fmt_tl(round(co["tl"], 2)), net))
        L.append("Kazancın: %s" % core.fmt_coin(r["me"]["total"]))
        if r["me"]["total_h"]:
            L.append("Saatlik: ~%s (sadece coin ~%s)" % (core.fmt_coin(r["me"]["total_h"]), core.fmt_coin(r["me"]["coin_h"])))
        if not s.get("solo"):
            L.append("Parti toplamı: %s%s" % (core.fmt_coin(r["party"]["total"]), " (coin tahmini dahil)" if s.get("coin_est") else ""))
            pc = co.get("party") if co.get("on") else None
            if pc:
                pnet = ""
                if pc.get("coin") is not None and gbp and per_gb:
                    pnet = " · net ≈ %s ₺" % core.fmt_tl(round((r["party"]["total"] - pc["coin"]) / float(per_gb) * gbp, 2))
                L.append("Parti masrafı (tahmini, ×%s): ≈ %s ₺%s" % (("%.1f" % pc["k"]).replace(".", ","), core.fmt_tl(round(pc["tl"], 2)), pnet))
        b = self.bench(s)
        if b and b.get("pct") is not None:
            L.append("Spot ortalamasına göre: %s%%%d (ort. ~%s/sa, %d oturum)" % ("+" if b["pct"] >= 0 else "−", abs(b["pct"]),
                                                                                 core.fmt_coin(b["avg"]), b["n"]))
        if s["active"]:
            L.append("AKTİF UYARI: " + ", ".join(s["active"]))
        return "\n".join(L)

    def _tg_action(self, act):
        """Telegram komutları (Telegram iş parçacığından çağrılır; motor kilidiyle güvenli)."""
        if act == "baslat":
            ok, msg = self.start()
            return msg if ok else "Takip başlatılamadı: %s" % msg
        if act == "durdur":
            text = self.stop()
            return "Takip durduruldu.\n\n%s" % text[:3500] if text else "Takip zaten çalışmıyor."
        if act == "duraklat":
            if not self.worker:
                return "Takip çalışmıyor."
            return "Duraklatıldı." if self.toggle_pause() else "Devam ediyor."
        if act == "rapor":
            tr = self._tr()
            return core.build_report(tr)[:3500] if tr else "Takip çalışmıyor."
        if act == "degerli":                             # bu oturumun değerli dropları
            tr = self._tr()
            s = tr.snapshot() if tr else self.last_snap
            if not s:
                return "Takip çalışmıyor."
            dv = s.get("drops_valuable") or []
            if not dv:
                return "Bu oturumda henüz değerli drop yok."
            tot = sum(s["prices"].get(l, 0) for _t, _w, l in dv)
            return "💎 Değerli droplar (%d adet · %s)\n" % (len(dv), core.fmt_coin(tot)) + "\n".join(
                "%s  %s → %s%s" % (datetime.datetime.fromtimestamp(t).strftime("%H:%M"), w, l,
                                   "  (%s)" % core.fmt_coin(s["prices"][l]) if s["prices"].get(l) else "")
                for t, w, l in dv[-25:])
        if act == "sustur":                              # 'Gördüm' düğmesi: süren uyarıyı onayla (ses kesilir)
            self.ack()
            return "Tamam, uyarı onaylandı."
        if act == "guncelle":
            if not updater.can_self_update():
                return "Güncelleme yalnızca KO_Takip.exe ile çalışırken yapılabilir."
            if self.upd["info"]:
                self.upd_install()
                return "v%s indiriliyor; uygulama yeniden açılacak." % self.upd["info"]["version"]
            self.upd_check(manual=True)
            return "Denetleniyor… yeni sürüm varsa birazdan haber veririm; sonra /guncelle yaz."
        return None

    def tg_connect(self, token):
        token = (token or "").strip()
        if not token:
            raise ValueError("Önce @BotFather'dan aldığın token'ı yapıştır.")
        self.tg_state.update(label="Bağlanıyor… Telegram'da botuna /start yaz (60 sn bekleniyor)", tone="amber")

        def job():
            try:
                name = tgmod.bot_name(token)
                self.tg_state.update(label="Bot bulundu: @%s — şimdi Telegram'da bu bota /start yaz…" % name, tone="amber")
                r = tgmod.find_chat(token, wait=60)
            except Exception as e:
                self.tg_state.update(label="⚠ Bağlanamadı: %s" % (tgmod.err_text(e) if sertifika.is_cert_error(e) else e), tone="warn")
                return
            if not r:
                self.tg_state.update(label="⚠ 60 sn içinde /start mesajı gelmedi. Tekrar dene.", tone="warn")
                return
            chat, who = r
            with self.lock:
                self.cfg.update(tg_token=token, tg_chat=chat, tg_enabled=True)
                self.save_cfg()
            self.tg_state.update(label="✓ Bağlandı: %s (sohbet %s). Test mesajı gönderildi." % (who, chat), tone="good")
            self.tg.send_menu("✅ KO Takip bağlandı. Uyarılar buraya gelecek.\n\n" + tgmod.HELP)
        threading.Thread(target=job, daemon=True).start()

    def tg_test(self):
        if not (self.cfg.get("tg_token") and self.cfg.get("tg_chat")):
            raise ValueError("Önce 'Bağlan' ile botu bağla.")
        self.tg.send_text("🔔 KO Takip test mesajı · %s" % datetime.datetime.now().strftime("%H:%M:%S"))
        self.tg_state.update(label="Test mesajı gönderildi; Telegram'a bak.", tone="good")

    # ================================================================== güncelleme + fiyat listesi
    def upd_check(self, manual=False):
        u = self.upd
        u["last_check"] = time.time()
        if u["busy"]:
            return
        u["busy"] = True
        if manual:
            u.update(label="Denetleniyor…", tone="amber")
        cfg = dict(self.cfg)

        def job():
            res = updater.check(cfg, core.VERSION)
            now = datetime.datetime.now().strftime("%H:%M")
            with self.lock:
                u["busy"] = False
                if not res.get("ok"):
                    u.update(label="Güncelleme denetlenemedi (%s): %s" % (now, res.get("error", "?")),
                             tone="warn" if manual else "muted")
                    return
                if res["available"]:
                    first = not u["info"] or u["info"]["version"] != res["version"]
                    u["info"] = res
                    size = " · %s" % updater.fmt_size(res["size"]) if res.get("size") else ""
                    u.update(label="Yeni sürüm hazır: v%s%s" % (res["version"], size), tone="gold")
                    if first:
                        self.event("Yeni sürüm var: v%s (kurulu: v%s)" % (res["version"], core.VERSION), "valuable")
                else:
                    u["info"] = None
                    u.update(label="Güncel: v%s (son denetim %s)" % (core.VERSION, now), tone="good")
            self._prices(res)
            if res["available"] and not manual and self.cfg.get("update_auto") and not self.worker and updater.can_self_update():
                self.upd_install()
        threading.Thread(target=job, daemon=True).start()

    def _prices(self, res):
        """Depodaki varsayılan fiyat listesi değiştiyse kişisel listeye katar (kullanıcının düzenledikleri korunur)."""
        p = res.get("prices")
        if not (p and p.get("sha256") and self.cfg.get("prices_auto", True)) or p["sha256"] == self.cfg.get("prices_merged"):
            return
        try:
            data = updater.fetch_json(res, p.get("file") or "esyalar.varsayilan.json", p["sha256"])
        except Exception as e:
            self.event("Fiyat listesi alınamadı: %s" % e, "warn")
            return
        with self.lock:
            added, updated = self.itemdb.merge_defaults(data)
            self.cfg["prices_merged"] = p["sha256"]
            self.save_cfg()
            if added or updated:
                self._items_changed()
                self.event("Fiyat listesi güncellendi: %d yeni eşya, %d fiyat/tür (kendi düzenlediklerin korundu)" % (added, updated))

    # ================================================================== OCR bileşeni (5.0)
    def ocr_ensure(self, manual=False):
        """Tesseract yoksa OCR bileşenini arka planda indirir, doğrular ve kurar (bkz. ocrpaket.download). Açılışta ve
        'Takibi başlat' / 'Yeniden dene' ile çağrılır. Dönüş: indirme başladı mı (ya da sürüyor mu).
        Tesseract zaten varsa (exe'nin içinde geldi, daha önce açılmış, bilgisayarda kurulu) hiçbir şey yapılmaz."""
        o = self.ocr
        if o["busy"]:
            return True
        if core.TESS_INFO["path"] and not manual:
            o.update(state="ok", label="")
            return False
        if manual and core.tesseract_setup() and core.tesseract_version():      # (elle konan paket / sonradan kurulan Tesseract)
            o.update(state="ok", label="")
            self.event("Yazı okuma bileşeni (Tesseract) bulundu. Takibi başlatabilirsin.")
            return False
        if not ocrpaket.can_download():
            o.update(state="yok", label="Yazı okuma bileşeni (Tesseract) bulunamadı. KO_Takip.exe'nin yanına %s dosyasını "
                                         "koy ya da Tesseract'ı kur, sonra 'Yeniden dene'ye bas." % ocrpaket.NAME)
            return False
        mb = max(1, ocrpaket.PACKAGE["size"] // 1048576)
        o.update(state="indiriliyor", busy=True, pct=0, label="Yazı okuma bileşeni (Tesseract) indiriliyor… (bir kez, ~%d MB)" % mb)
        diag("OCR bileşeni indiriliyor: %s" % ocrpaket.PACKAGE["url"])

        def prog(got, total):
            o["pct"] = int(got * 100 // total) if total else 0
            o["label"] = "Yazı okuma bileşeni (Tesseract) indiriliyor… %s / %s (%%%d)" % (
                updater.fmt_size(got), updater.fmt_size(total), o["pct"])

        def job():
            try:
                ocrpaket.download("tesseract.exe" if os.name == "nt" else "tesseract", progress=prog,
                                  cancel=self.quit_ev.is_set)
                if not (core.tesseract_setup() and core.tesseract_version()):
                    raise ocrpaket.PackageError("indirilen bileşen çalıştırılamadı")
                o.update(state="ok", busy=False, pct=100, label="")
                diag("OCR bileşeni hazır: %s" % core.TESS_INFO["path"])
                self.event("Yazı okuma bileşeni (Tesseract) indirildi ve kuruldu. Takibi başlatabilirsin.")
            except Exception as e:
                if not isinstance(e, ocrpaket.PackageError):
                    kt.log_error("OCR bileşeni", traceback.format_exc())
                msg = str(e) or e.__class__.__name__
                diag("OCR bileşeni indirilemedi: %s" % msg)
                o.update(state="hata", busy=False, label="Yazı okuma bileşeni (Tesseract) indirilemedi: %s. İnternet bağlantını "
                         "denetleyip 'Yeniden dene'ye bas; olmuyorsa %s dosyasını KO_Takip.exe'nin yanına koy." % (msg, ocrpaket.NAME))
                if not self.quit_ev.is_set():
                    self.event("Yazı okuma bileşeni indirilemedi: %s" % msg, "warn")
        threading.Thread(target=job, daemon=True).start()
        return True

    def upd_install(self):
        u = self.upd
        info = u["info"]
        if not info:
            self.upd_check(manual=True)
            return
        if u["busy"]:
            return
        if not updater.can_self_update():
            u.update(label="Yeni sürüm: v%s. Uygulama kaynak koddan çalışıyor; kendini güncelleme KO_Takip.exe ile yapılır."
                     % info["version"], tone="warn")
            return
        u["busy"] = True
        u.update(label="v%s indiriliyor…" % info["version"], tone="amber")

        def prog(got, total):
            u["label"] = "v%s indiriliyor… %s%s" % (info["version"], updater.fmt_size(got),
                                                   " / %s (%%%d)" % (updater.fmt_size(total), got * 100 // total) if total else "")

        def job():
            try:
                path = updater.download(info, kt.APP_DIR, progress=prog)
                args = ["--baslat"] if self.worker else []
                if not self.window_open("main"):
                    args.append("--tepside")
                if self.worker:
                    self.stop()                           # raporu kaydet, geçmişe ekle
                updater.launch_swap(path, args)
            except Exception as e:
                kt.log_error("güncelleme", traceback.format_exc())
                u["busy"] = False
                u.update(label="Güncelleme başarısız: %s" % (str(e) or e.__class__.__name__), tone="warn")
                self.event("Güncelleme başarısız: %s" % e, "warn")
                return
            self.quit(why="güncelleme kuruluyor")
        threading.Thread(target=job, daemon=True).start()

    # ================================================================== tepsi / kapanış
    def _setup_tray(self):
        want = bool(self.cfg.get("tray_enabled", True))
        if want and not self.tray:
            t = traymod.Tray(lambda: self.shell and self.shell.show("main"), lambda: self.start(), lambda: self.stop(),
                             lambda: self.quit(why="tepsi menüsü: Çıkış"), lambda: self.worker is not None,
                             lambda: self.toggle_pause(),
                             lambda: bool(self.worker and self.worker.tracker.paused),
                             on_small=lambda: self.shell and self.shell.toggle("kucuk"),
                             on_mini=lambda: self.overlay_toggle(), mini_on=lambda: self.overlay.visible())
            self.tray = t if t.ok else None
            diag("tepsi simgesi: %s" % ("tamam" if self.tray else "OLUŞTURULAMADI (pystray yok ya da hata)"))
        elif not want and self.tray:
            self.tray.stop()
            self.tray = None

    def quit(self, save=True, why=""):
        """Uygulamayı kapatır (takip sürüyorsa rapor kaydedilir)."""
        diag("KAPANIŞ istendi: %s | çağıran: %s" % (why or "-", " < ".join(
            "%s:%d" % (os.path.basename(f.filename), f.lineno) for f in reversed(traceback.extract_stack(limit=5)[:-1]))))
        try:
            if self.worker:
                self.stop(how="quit") if save else self._finish_worker()
        except Exception:
            kt.log_error("kapanış", traceback.format_exc())
        if self.tray:
            self.tray.stop()
            self.tray = None
        self.tg.stop()
        self.overlay.stop()
        try:
            self.ringer.close()                          # ikinci hesap: süren arama kesilir, bağlantı kapanır
        except Exception:
            pass
        if self.shell:
            self.shell.close_all()                       # eski pencere açık kalıp 'bağlantı yok' göstermesin
        self.quit_ev.set()
