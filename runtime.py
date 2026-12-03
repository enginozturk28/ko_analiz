# -*- coding: utf-8 -*-
"""KO Takip — çalışma zamanı: iki arayüzün (yeni: engine.py · klasik: ko_takip.py) ortak kullandığı parçalar.

  * dosya yolları (ayarlar, eşyalar, geçmiş, raporlar: uygulamanın yanında) ve hata kaydı
  * oyundan tek kare alma (kurulum / başlangıç denetimi) ve ayar kaydı
  * bölgeleri ayarlara işleme (taşınan pencere, arayüz ölçeği, oyun görüntüsünün boyutu)
  * İŞÇİ: oyun görüntüsünü alıp bölgeleri takipçiye (tracker.Tracker) işleten arka plan iş parçacığı

4.17'ye kadar bunlar klasik arayüzün modülündeydi (ko_takip.py): yeni arayüz, işçiyi kullanmak için 2.800 satırlık
tkinter arayüzünü de içe aktarıyordu. Pencere açan hiçbir şey burada değildir."""
import os, sys, time, threading, datetime, traceback

import numpy as np

import core
import capture
import tracker
import autodetect

FROZEN = getattr(sys, "frozen", False)
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
CFG_PATH = os.path.join(APP_DIR, "ko_takip.json")
REPORT_DIR = os.path.join(APP_DIR, "Raporlar")
SHOT_DIR = os.path.join(REPORT_DIR, "Goruntuler")
ERR_LOG = os.path.join(APP_DIR, "hata_kaydi.txt")
ITEMS_PATH = os.path.join(APP_DIR, "esyalar.json")
HISTORY_PATH = os.path.join(APP_DIR, "gecmis.json")
STATUS_PATH = os.path.join(APP_DIR, "durum.json")
CAPTURE_DIAG_PATH = os.path.join(APP_DIR, "yakalama_teshis.txt")


def log_error(where, tb):
    """Hataları dosyaya yazar (konsol olmadığı için hatalar başka türlü görünmez)."""
    try:
        if os.path.exists(ERR_LOG) and os.path.getsize(ERR_LOG) > 512 * 1024:
            os.replace(ERR_LOG, ERR_LOG + ".eski")
        with open(ERR_LOG, "a", encoding="utf-8") as f:
            f.write("[%s] %s\n%s\n" % (datetime.datetime.now().strftime("%d.%m.%Y %H:%M:%S"), where, tb))
    except Exception:
        pass


try:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)   # ekran ölçeklendirmesinde gerçek piksel koordinatları
except Exception:
    pass


def grab_game(cfg, diag=False):
    """Tek kare: (kare, uyarı, kaynak, pencere_bulundu_mu[, teşhis]). Ana iş parçacığında kullanılır."""
    with capture.Capturer(cfg.get("capture"), cfg.get("game_process"), cfg.get("game_title")) as cap:
        if capture.to_client_space(cfg, cap):
            save_cfg_file(cfg)
        fr, warn = cap.grab(wait=2.0)
        res = ((None if fr is None else fr.copy()), warn, cap.source, cap.hwnd is not None)
        if diag:
            rep = cap.report()
            write_capture_diag(rep)
            return res + (rep,)
        return res


def write_capture_diag(text):
    """Yakalama teşhisi: hangi pencere bulundu, hangi yöntem çalıştı (Claude da okuyabilir)."""
    try:
        with open(CAPTURE_DIAG_PATH, "w", encoding="utf-8") as f:
            f.write("KO Takip v%s · %s\n%s\n" % (core.VERSION, datetime.datetime.now().strftime("%d.%m.%Y %H:%M:%S"), text))
    except Exception:
        pass


def save_cfg_file(cfg):
    try:
        core.save_config(CFG_PATH, cfg)
    except Exception:
        log_error("ayar kaydı", traceback.format_exc())


def set_autostart(enabled):
    """Windows açılışında (tepside) başlatma: Başlangıç klasörüne küçük bir .cmd koyar/kaldırır."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return False
    path = os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup", "KO_Takip.cmd")
    try:
        if not enabled:
            if os.path.exists(path):
                os.remove(path)
            return True
        if FROZEN:
            cmd = 'start "" "%s" --tepside' % sys.executable
        else:
            d = os.path.dirname(sys.executable)
            pyw = os.path.join(d, "pythonw.exe")
            entry = os.path.join(APP_DIR, "ko_baslat.py")
            cmd = 'start "" "%s" "%s" --tepside' % (pyw if os.path.exists(pyw) else sys.executable,
                                                    entry if os.path.exists(entry) else os.path.abspath(__file__))
        with open(path, "w", encoding="mbcs" if os.name == "nt" else "utf-8") as f:
            f.write('@echo off\r\ncd /d "%s"\r\n%s\r\n' % (APP_DIR, cmd))
        return True
    except Exception:
        log_error("otomatik başlatma", traceback.format_exc())
        return False


def apply_regions(cfg, ch):
    """autodetect.Follower / autodetect.refit'in bulduğu değişiklikleri ayarlara işler ve kaydeder.
    ch: {bölge adı: kutu, ["ui_scale": ölçek], ["size": [W, H]], ["moved": [eski yerinden taşınan adlar]]}
    Dönüş: (olay metni, seviye "info" | "warn", değişen bölge adları)."""
    ch = dict(ch)
    scale, size, moved = ch.pop("ui_scale", None), ch.pop("size", None), ch.pop("moved", None) or []
    if scale:
        cfg["ui_scale"] = float(scale)
    if size:
        cfg["regions_size"] = [int(size[0]), int(size[1])]
    regions = dict(cfg["regions"])
    regions.update(ch)
    cfg["regions"] = regions
    save_cfg_file(cfg)
    label = lambda ks: ", ".join(core.REGION_NAMES.get(k, k) for k in ks if k != "gold")
    names = label(k for k in ch if k not in moved)
    if size:
        msg = "Oyun görüntüsünün boyutu değişmiş (%d × %d): bölgeler yeniden bulundu%s" % (size[0], size[1], ": " + names if names else "")
        if moved:
            msg += " · şimdilik eski yerinden taşınan: %s (oyunda açılınca yeri kesinleşir)" % label(moved)
        return msg, "info", set(ch)
    if scale:
        return ("Oyunun arayüz ölçeği değişmiş (×%s): %s" % (
            ("%.2f" % scale).replace(".", ","), "bölgeler yeniden bulundu: " + names if names else
            "bölgeler yeniden bulunamadı — Kurulum'dan 'Otomatik bul' ile yenile"), "info" if names else "warn", set(ch))
    return "Yeni konumda bulundu, bölge güncellendi: %s" % names, "info", set(ch)


def fit_frame_size(cfg, frame, window=True):
    """Takip başlarken: oyun görüntüsünün boyutu bölgelerin kaydedildiği boyuttan farklıysa (yeni monitör, çözünürlük ya
    da pencere boyutu) bölgeleri yeni görüntüde yeniden bulur. Dönüş: olay metni ya da None (değişiklik yok).
    Kayıtlı boyut yoksa (4.17 ve öncesinin ayar dosyası) bölgeler şimdiki boyutta çizilmiş sayılır.
    window: kare oyun penceresinden alındı mı. Pencere bulunamayıp tüm ekran okunuyorsa hiçbir şey yapılmaz (ekranın
    boyutu oyunun boyutu değildir; bölgeler yanlış bir görüntüye göre yeniden yazılmasın)."""
    if not window:
        return None
    H, W = frame.shape[:2]
    size = cfg.get("regions_size")
    if autodetect.size_ok(size) and list(size) != [W, H]:
        ch = autodetect.refit(frame, cfg)
        return apply_regions(cfg, ch)[0] if ch else None     # (arayüz tanınamadıysa dokunulmaz; takipte yeniden denenir)
    if not autodetect.size_ok(size):
        cfg["regions_size"] = [W, H]
    return None


def required_regions(cfg):
    """Takibin başlayabilmesi için oyun görüntüsünün içinde olması gereken bölgeler."""
    panel = cfg.get("party_source", "panel") == "panel"
    req = ["log", "alert"]              # ('karakter adı' zorunlu değil: okunamazsa ad drop satırlarından / ayardan bulunur)
    req.append("party_hp" if panel else "board")
    if cfg.get("genie_enabled"):
        req.append("chat")
    if cfg.get("hp_enabled") and "party_hp" not in req:
        req.append("party_hp")
    if cfg.get("inv_enabled"):
        req.append("inventory")
    return req


DIGITS_PATH_NAME = "rakam_sablon.dat"      # öğrenilen rakam şekilleri (kişisel: bu bilgisayarın ekranına özgü)
LINEMEM_PATH_NAME = "satir_bellek.dat"     # satır belleği (5.0; kişisel: bu bilgisayarın yazı tipine özgü; bkz. linemem)


def digits_profile(cfg):
    """Öğrenilen rakam şekillerinin geçerli olduğu görüntü düzeni: oyun görüntüsünün boyutu + arayüz ölçeği. Biri
    değişince şekiller de değişir; eski şekiller kullanılmaz, yenileri öğrenilir."""
    size = list(cfg.get("regions_size") or [])
    try:
        sc = float(cfg.get("ui_scale") or 1.0)
    except (TypeError, ValueError):
        sc = 1.0
    return "%sx%s@%.2f" % ((size + ["?", "?"])[0], (size + ["?", "?"])[1], sc)


def attach_observers(tr, cfg):
    """Rakam okuyucuyu ve coin sağlamasının ham kaydını takipçiye bağlar:
      * rakam okuyucu ('digit_shadow' ayarı): Raporlar/rakam_golge + rakam_sablon.dat. 4.20'den itibaren hazır olduğunda
        altını ve coin tutarını o okur ('digit_primary' ayarı; kapalıysa 4.19'daki gibi yalnızca gölgede çalışır)
      * coin sağlamasının ham kaydı (gözlem; sayımı etkilemez): Raporlar/saglama/<oturum>.csv
    Takipçi bunlar bağlanmadan da çalışır (testler dosya yazmasın diye varsayılan olarak bağlı değildir)."""
    try:
        tr.recon_dir = os.path.join(REPORT_DIR, "saglama")
        if cfg.get("digit_shadow", True):
            import digits
            tr.digits = digits.Shadow(os.path.join(APP_DIR, DIGITS_PATH_NAME), digits_profile(cfg),
                                      os.path.join(REPORT_DIR, "rakam_golge"), primary=bool(cfg.get("digit_primary", True)))
        # 5.0 — satır belleği ('line_memory' ayarı): "acik" (varsayılan) = daha önce görülmüş satır bellekten tanınır, işe
        # yaramadığı öğrenilmiş satır okunmaz · "golge" = yalnızca denetlenir (sayım Tesseract'ındır) · "kapali" = hiç yok
        mode = str(cfg.get("line_memory", "acik") or "acik")
        if mode != "kapali":
            import linemem
            tr.log_reader.memory = linemem.LineMemory(os.path.join(APP_DIR, LINEMEM_PATH_NAME), digits_profile(cfg),
                                                      shadow=mode != "acik")
            tr.mem_dir = os.path.join(REPORT_DIR, "satir_golge")
    except Exception:
        log_error("gözlem araçları", traceback.format_exc())


# ======================================================================= işçi
class Worker(threading.Thread):
    """Oyun görüntüsünü alıp bölgeleri işleyen arka plan iş parçacığı.
    Tek bir karede hata olursa takip durmaz; hata kaydedilir ve devam edilir."""
    LOST_ALARM_SEC = 10
    EAGER_TICKS = 3                  # takibin (kare alınabilen) ilk kaç turunda mesaj kutusunun yeri okumadan önce denetlenir

    def __init__(self, cfg, q, db):
        super().__init__(daemon=True)
        self.cfg, self.q = cfg, q
        self.stop_ev = threading.Event()
        self.tracker = tracker.Tracker(cfg, lambda k, t, l="info": q.put((k, t, l)), db)
        attach_observers(self.tracker, cfg)
        self.errors = 0
        self._consec = 0
        self.last_tick = time.time()
        self.cap = None
        self.last_frame = None
        self.follower = autodetect.Follower()
        self._eager = self.EAGER_TICKS   # mesaj kutusunun yeri için kalan hızlı denetim sayısı (bkz. run)
        self._retry = set()              # Tesseract payı dolu olduğu için bir sonraki tura bırakılan işler (5.0)

    def run(self):
        try:
            cap = capture.Capturer(self.cfg.get("capture"), self.cfg.get("game_process"), self.cfg.get("game_title"))
        except Exception:
            self.q.put(("fatal", "Görüntü yakalama başlatılamadı: " + traceback.format_exc().strip().splitlines()[-1], "alarm"))
            return
        self.cap = cap
        period = 1.0 / max(1, int(self.cfg.get("fps", 3)))
        tick = 0
        tr = self.tracker
        lost_since = None
        hung_since = None
        diag_written = False
        restart_warned = False
        with cap:
            while not self.stop_ev.is_set():
                if tr.paused:                                   # duraklatıldı: hiçbir şey okunmaz
                    tr.dbg.update(stage="duraklatıldı")
                    self.last_tick = time.time()
                    if tick % 10 == 0 and self.cfg.get("status_file", True):
                        try:
                            tracker.write_status(STATUS_PATH, tr.status_dict(True))
                        except Exception:
                            pass
                    tick += 1
                    self.stop_ev.wait(0.5)
                    continue
                t0 = time.time()
                had_err = False
                frame = None
                tr.ocr_tick()                                   # (5.0) Tesseract payı: bu turun başı (bkz. Tracker._ocr_gate)
                # Teşhis (4.22): bu turun işleri ve süreleri. İşler sırayla çalışır; biri uzarsa mesaj kutusuna o süre
                # boyunca bakılamaz (bkz. Tracker.note_tick). Hizalamadan vazgeçildiğinde son turlar diske yazılır.
                marks, tm = [], [t0]

                def mark(name, marks=marks, tm=tm):
                    t = time.time()
                    marks.append((name, int((t - tm[0]) * 1000)))
                    tm[0] = t
                try:
                    frame, warn = cap.grab()
                    mark("yakalama")
                    if cap.restart_needed and not restart_warned:
                        restart_warned = True
                        self.q.put(("oyun", "Oyun yeniden açıldı: pencereden okumaya devam etmek için KO Takip'i kapatıp "
                                            "yeniden aç (tepsi → Çıkış). O zamana kadar ekrandan okunur; oyun görünür kalmalı.",
                                    "alarm"))
                    tr.dbg["source"] = cap.source
                    tr.dbg["capture"] = "WGC: %s · PrintWindow: %s" % (cap.diag["wgc"], cap.diag["printwindow"])
                    tr.dbg["fps_game"] = dict(cap.rates)
                    if not diag_written and (tick >= 10 or frame is not None and tick >= 3):
                        diag_written = True
                        write_capture_diag(cap.report())
                    if cap.window_lost():
                        lost_since = lost_since or time.time()
                        if time.time() - lost_since >= self.LOST_ALARM_SEC:
                            tr.set_game_lost(True)
                    else:
                        lost_since = None
                        tr.set_game_lost(False)
                    # oyun dondu mu: pencere 'yanıt vermiyor' ya da oyun (çizmesi gerektiği hâlde) yeni kare üretmiyor
                    why = ""
                    if cap.hwnd and not capture.is_iconic(cap.hwnd):
                        hung_since = (hung_since or time.time()) if capture.is_hung(cap.hwnd) else None
                        age = cap.frame_age()
                        lim = int(self.cfg.get("freeze_sec", 45) or 45)
                        draws = capture.is_foreground(cap.hwnd) or cap.rates.get("arkada", 0) >= 1.0
                        if hung_since and time.time() - hung_since >= 15:
                            why = "oyun penceresi yanıt vermiyor"
                        elif age is not None and age >= lim and draws:
                            why = "%d sn'dir yeni görüntü yok" % age
                    else:
                        hung_since = None
                    tr.set_frozen(bool(why), why)
                    if frame is None:
                        tr.dbg["warn"] = warn or "Görüntü alınamadı"
                    else:
                        H, W = frame.shape[:2]
                        tr.dbg["warn"] = ""
                        self.last_frame = frame

                        def crop(k):
                            box = self.cfg["regions"].get(k)
                            if k == "hud":                   # eski sürümlerin dar ad kutusu: uzun adlar kesilmesin
                                box = core.widen_hud(box, self.cfg.get("ui_scale"))
                            box = core.clamp_box(box, W, H, min_h=6)
                            if box is None:
                                # (envanter takibi kapalıyken envanter bölgesine yalnızca 'altın alanı görünür mü' diye bakılır)
                                if k not in ("gold", "self", "hud") and not (k == "inventory" and not self.cfg.get("inv_enabled")):
                                    tr.dbg["warn"] = "'%s' bölgesi oyun görüntüsünün dışında" % core.REGION_NAMES.get(k, k)
                                return None
                            x0, y0, x1, y1 = box
                            return np.ascontiguousarray(frame[y0:y1, x0:x1])

                        panel = self.cfg.get("party_source", "panel") == "panel"
                        # 5.0: takibin ilk turlarında mesaj kutusunun yeri okumadan ÖNCE denetlenir (kayıtlı bölge başka
                        # karakterden kalmış olabilir; bkz. autodetect.Follower.step, eager). Okuyucu satır aralığını
                        # ölçmek için zaten ilk beş kareyi bekler: bölge o sürede düzelir, okumaya doğru yerden başlanır.
                        if self._eager > 0:                  # (kare alınabilen ilk turlar sayılır: yakalama geç başlayabilir)
                            self._eager -= 1
                            self._follow(frame, eager=True)
                            mark("izleme")
                        # 5.0: mesaj kutusu HER turun ilk işidir ve hiçbir şeyi beklemez. Öbür işlerin Tesseract'a düşen
                        # okumaları ortak bir paya tabidir (bkz. Tracker._ocr_gate): payı dolan iş o tur okumaz (False
                        # döner) ve bir sonraki turda yeniden çağrılır.
                        retry, self._retry = self._retry, set()
                        jobs = [("log", tr.process_log)]
                        if self.cfg.get("self_enabled", True):
                            jobs.append(("self", tr.process_self))          # kendi can/mana: her tur, sadece piksel
                        if (tick % 2 == 0 or "chat" in retry) and (self.cfg.get("genie_enabled") or self.cfg.get("save_lines")):
                            jobs.append(("chat", tr.process_chat))
                        if tick % 2 == 1 and (panel or (self.cfg.get("hp_enabled") and tr.party_known())):
                            jobs.append(("party_hp", tr.process_party_hp))
                        # envanter: 'pencere açık mı' kararı altın okumasının da ölçüsüdür; envanter takibi kapalıyken de
                        # (altın okunuyorsa ve bölge varsa) bakılır. İlk turlarda hemen: altın, karar verilmeden okunmasın.
                        if (tick % 6 == 3 or tick < 3) and (self.cfg.get("inv_enabled") or (
                                self.cfg.get("gold_enabled") and self.cfg["regions"].get("inventory"))):
                            jobs.append(("inventory", tr.process_inventory))
                        # altın: HER tur bakılır, yalnızca görüntüsü değişince okunur; 4.20'den itibaren önce rakam okuyucudan
                        # (şablonlar, ~2 ms), o emin değilse Tesseract'tan (4.18'e kadar altı turda bir, her seferinde üç
                        # Tesseract çağrısıyla okunuyordu; bkz. Tracker.process_gold)
                        if self.cfg.get("gold_enabled"):
                            jobs.append(("gold", tr.process_gold))
                        if tick % 6 == 0 or "alert" in retry:
                            jobs.append(("alert", tr.process_alert))
                        if (tick % 4 == 0 or "board" in retry) and not panel:      # War Board yalnızca eski yöntemde okunur
                            jobs.append(("board", tr.process_board))
                        if tr.hud_due():                     # sol üstteki ad: oturana kadar sık, sonra seyrek
                            jobs.append(("hud", tr.read_main_name))
                        for name, fn in jobs:
                            if self.stop_ev.is_set():
                                break
                            img = crop(name)
                            if img is None:
                                continue
                            tr.dbg["stage"] = name
                            try:
                                if fn(img) is False:
                                    self._retry.add(name)
                            except Exception:
                                had_err = True
                                self._err(name, traceback.format_exc())
                            mark(name)
                    if frame is not None and tick % 6 == 4:      # (boyut değişimi 'auto_follow' kapalıyken de izlenir)
                        self._follow(frame)
                        mark("izleme")
                    tr.check_timers()
                    for idx in tr.take_shot_requests():          # olay anının ekran görüntüsü
                        if frame is not None:
                            tr.save_shot(idx, frame)
                    if tick % 15 == 0 and self.cfg.get("status_file", True):
                        tracker.write_status(STATUS_PATH, tr.status_dict(True))
                    mark("diger")                                # zamanlayıcılar, olay görüntüsü, durum dosyası
                except Exception:
                    had_err = True
                    self._err("görüntü yakalama", traceback.format_exc())
                    self.stop_ev.wait(1.0)
                self._consec = self._consec + 1 if had_err else 0
                if self._consec >= 200:
                    self.q.put(("fatal", "Takip art arda hata verdiği için durdu (ayrıntı: hata_kaydi.txt)", "alarm"))
                    return
                tick += 1
                dt = time.time() - t0
                tr.dbg.update(stage="bekle", ticks=tick, ms=int(dt * 1000), errors=self.errors)
                tr.note_tick(t0, dt, marks)
                self.last_tick = time.time()
                wait = period - dt if frame is not None else 1.0
                if wait > 0:
                    self.stop_ev.wait(wait)

    def _follow(self, frame, eager=False):
        """Parti paneli / envanter oyunda taşındıysa ya da mesaj kutusunun genişliği değiştiyse bölgeyi yeniden bulur
        ve ayara yazar. eager: takibin ilk turları (mesaj kutusunun köşesi beklemeden ölçülür)."""
        tr = self.tracker
        panel = self.cfg.get("party_source", "panel") == "panel"
        try:
            ch = self.follower.step(frame, self.cfg, tr.dbg.get("board") if panel else None,
                                    tr.inv.get("visible") if self.cfg.get("inv_enabled") else None,
                                    window=bool(self.cap and self.cap.hwnd), eager=eager)
        except Exception:
            self._err("bölge izleme", traceback.format_exc())
            return
        if ch:
            msg, level, changed = apply_regions(self.cfg, ch)
            if "log" in changed:
                tr.log_reader.reset(grid=True)   # kutu değişti: satır hafızası (ölçek değiştiyse satır aralığı da) eskiye göreydi
            if "chat" in changed:
                tr.chat_reader.reset(grid=True)
            tr.log("bilgi", msg, level)

    def _err(self, where, tb):
        self.errors += 1
        log_error(where, tb)
        if self.errors in (1, 5, 20) or self.errors % 100 == 0:
            self.q.put(("error", "%s: %s (toplam %d hata)" % (where, tb.strip().splitlines()[-1], self.errors), "warn"))

    def stop(self):
        self.stop_ev.set()
