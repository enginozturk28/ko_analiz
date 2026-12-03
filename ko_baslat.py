# -*- coding: utf-8 -*-
"""KO Takip — başlatıcı (exe'nin ve Kur_ve_Baslat.bat'ın açtığı dosya).

Arayüz: motor + yerel sunucu + uygulama penceresi.
  --tepside           pencere açmadan tepside başla (Windows'la başlatma)
  --baslat            açılınca takibi başlat (güncelleme takip sürerken yapıldıysa)
  --guncellendi / --guncelleme-basarisiz   güncelleme betiği ekler
Arayüz başlatılamazsa hata kaydedilir ve bir ileti kutusuyla bildirilir. (5.0'a kadar bu durumda eski tkinter
arayüzüne düşülüyordu; o arayüz kaldırıldı.)

Sorun kayıtları (uygulamanın yanında):
  hata_kaydi.txt      yakalanan Python hataları
  cokme_kaydi.txt     uygulama aniden kapanırsa (yerel kütüphane çökmesi) o andaki iş parçacıkları
  arayuz_teshis.txt   yeni arayüzün yaşam döngüsü: açılış, pencere, tepsi, takip başlangıcı, kapanış nedeni"""
import os, sys, json, time, threading, traceback, urllib.request

HERE = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
_crash_file = None


def _trim(path, limit=300 * 1024, keep=60 * 1024):
    try:
        if os.path.getsize(path) > limit:
            with open(path, "rb") as f:
                f.seek(-keep, 2)
                tail = f.read()
            with open(path, "wb") as f:
                f.write(tail)
    except OSError:
        pass


def _crash_guard():
    """Ani kapanmaların izini bırakır: yerel (C) çökmeler cokme_kaydi.txt'ye, yakalanmayan Python hataları
    hata_kaydi.txt'ye yazılır. Penceresiz çalışırken (pythonw / exe) bunlar başka hiçbir yerde görünmez."""
    global _crash_file
    try:
        import faulthandler
        path = os.path.join(HERE, "cokme_kaydi.txt")
        _trim(path)
        _crash_file = open(path, "a", encoding="utf-8")
        _crash_file.write("\n=== %s · KO Takip açıldı (pid %d) — aşağısı boşsa çökme olmadı ===\n"
                          % (time.strftime("%d.%m.%Y %H:%M:%S"), os.getpid()))
        _crash_file.flush()
        faulthandler.enable(file=_crash_file, all_threads=True)
    except Exception:
        pass

    def hook(args):
        try:
            import runtime as kt
            kt.log_error("iş parçacığı (%s)" % getattr(args.thread, "name", "?"),
                         "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
        except Exception:
            pass
    threading.excepthook = hook


def _build_stamp():
    """Bu kopyanın kimliği: exe ise dosyanın boyutu + tarihi, kaynak koddan çalışıyorsa en yeni .py'nin tarihi."""
    try:
        if getattr(sys, "frozen", False):
            st = os.stat(sys.executable)
            return "exe-%d-%d" % (st.st_size, int(st.st_mtime))
        return "kaynak-%d" % int(max(os.path.getmtime(os.path.join(HERE, f)) for f in os.listdir(HERE) if f.endswith(".py")))
    except OSError:
        return "?"


def _call(info, action=None, timeout=3):
    """Çalışan kopyaya yerel istek: action yoksa durumunu sorar, varsa komut gönderir."""
    base = "http://127.0.0.1:%d" % info["port"]
    head = {"X-KT": info["token"], "Content-Type": "application/json"}
    if action is None:
        rq = urllib.request.Request(base + "/api/state?w=baslatici", headers=head)
    else:
        rq = urllib.request.Request(base + "/api/do", data=json.dumps({"a": action}).encode("utf-8"), headers=head)
    with urllib.request.urlopen(rq, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _ask(text):
    """Evet/Hayır sorusu (pencere henüz yokken): Windows ileti kutusu. KT_TAKEOVER=evet|hayir ile test edilir."""
    ans = os.environ.get("KT_TAKEOVER")
    if ans:
        return ans == "evet"
    try:
        import ctypes
        return ctypes.windll.user32.MessageBoxW(None, text, "KO Takip", 0x4 | 0x20 | 0x10000 | 0x40000) == 6
    except Exception:
        return False


def _other_instance(lock_path, build, version):
    """Uygulama zaten açık mı? Dönüş: None (değil) | "goster" (açık kopya öne getirildi; bu kopya çıkmalı) |
    "devral" / "devral+baslat" (açık olan ESKİ bir sürümdü: kapatıldı, bu kopya devam eder).

    Aynı kopya ikinci kez açılırsa yalnızca penceresi öne gelir. Açık olan FARKLI bir sürümse (ör. yeni exe'yi
    çalıştırdın ama eskisi tepside duruyor) eskisinin penceresini göstermek yanıltıcıdır: yeni sürümü açtığını
    sanırsın ama eskisi çalışmaya devam eder. Bu durumda eski kopya kapatılır; takip yapıyorsa önce sorulur."""
    try:
        with open(lock_path, encoding="utf-8") as f:
            info = json.load(f)
        st = _call(info)
    except Exception:
        return None
    try:
        if info.get("build") == build:
            _call(info, "show")
            return "goster"
        running = bool(st.get("running"))
        if running and not _ask(
                "KO Takip'in başka bir sürümü (v%s) şu an takip yapıyor.\n\n"
                "Takibi durdurup raporunu kaydedeyim ve bu sürümle (v%s) devam edeyim mi?\n\n"
                "Evet: eski kopya kapanır, takip bu sürümle yeniden başlar.\n"
                "Hayır: eski kopya çalışmaya devam eder." % (st.get("v", "?"), version)):
            _call(info, "show")
            return "goster"
        try:
            _call(info, "quit", timeout=5)
        except Exception:
            pass
        for _ in range(80):                      # eski kopya raporu kaydedip kapanana kadar bekle (en çok 40 sn)
            time.sleep(0.5)
            try:
                _call(info, timeout=1)
            except Exception:
                time.sleep(0.8)
                return "devral+baslat" if running else "devral"
        _call(info, "show")                      # kapanmadı: karışıklık olmasın, eskisi kalsın
        return "goster"
    except Exception:
        return None


def run_new(args):
    import core, updater, engine, webserver, shell
    import runtime as kt
    lock_path = os.path.join(kt.APP_DIR, "ko_takip.kilit")
    build = _build_stamp()
    other = _other_instance(lock_path, build, core.VERSION)
    if other == "goster":
        return
    _trim(engine.DIAG_PATH)
    engine.diag("=" * 60)
    engine.diag("AÇILIŞ v%s · %s · Python %s · pid %d · parametre %s · önceki kilit %s" % (
        core.VERSION, "exe" if kt.FROZEN else "kaynak kod", sys.version.split()[0], os.getpid(), args or "-",
        "duruyordu (önceki kopya düzgün kapanmamış)" if os.path.exists(lock_path) else "yok"))
    if other:
        engine.diag("açık olan eski sürüm kapatıldı, bu kopya devralıyor (%s) · kimlik %s" % (other, build))
    try:
        updater.cleanup(kt.APP_DIR)
    except Exception:
        pass
    eng = engine.Engine()
    srv = webserver.Server(eng)
    sh = shell.Shell(srv)
    eng.shell = sh
    engine.diag("sunucu 127.0.0.1:%d · tarayıcı: %s" % (srv.port, sh.browser or "bulunamadı (varsayılan tarayıcı kullanılacak)"))
    engine.diag("tesseract: %s %s" % (core.TESS_INFO["path"] or "BULUNAMADI", core.TESS_INFO["note"]))
    if not core.TESS_INFO["path"]:                     # 5.0: OCR bileşeni exe'nin içinde gelmediyse bir kez indirilir
        eng.ocr_ensure()
    try:
        with open(lock_path, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "port": srv.port, "token": srv.token, "build": build}, f)
    except OSError:
        pass
    if "--guncellendi" in args:
        eng.event("Güncelleme tamamlandı: KO Takip v%s" % core.VERSION, "valuable")
    if "--guncelleme-basarisiz" in args:
        eng.event("Güncelleme uygulanamadı; eski sürümle devam ediliyor (Ayarlar → Güncelleme'den yeniden dene)", "warn")
    hidden = "--tepside" in args and eng.tray is not None
    if os.environ.get("KT_NO_WINDOW"):                 # geliştirme/test: pencere açma
        hidden = True
    if not hidden:
        # Önceki kopyadan kalmış pencere varsa kapat: eski pencere artık hiçbir şeye bağlı değildir ve
        # 'bağlantı yok' yazısıyla ekranda kalıp yenisiyle karıştırılır.
        try:
            if any(sh.hwnd(n) for n in ("main", "kucuk", "KO Takip mini")):
                engine.diag("önceki kopyadan kalan pencere kapatılıyor")
                sh.close_all()
                time.sleep(0.6)
        except Exception:
            pass
        ok = sh.open("main")
        engine.diag("pencere açma isteği: %s" % ("gönderildi" if ok else "BAŞARISIZ"))
        if eng.cfg.get("kucuk_start"):
            sh.open("kucuk")
    if eng.cfg.get("mini_start"):                      # oyun üstü saydam gösterge (pencere gizli başlasa da açılır)
        eng.overlay_toggle(True)
    if "--baslat" in args or other == "devral+baslat":      # güncellemeden / eski kopyayı devralmadan önce takip sürüyordu
        time.sleep(2.5)
        eng.start()
    if os.environ.get("KT_PRINT_URL"):                 # geliştirme: adresi konsola yaz
        print(srv.url(), flush=True)

    # Pencere kapatılınca uygulama tepside sürer. Tepsi simgesi yoksa (kapalı / oluşturulamadı), pencere de
    # kapalıysa ve takip ÇALIŞMIYORSA uygulama kapanır; yoksa arka planda görünmez bir süreç kalırdı.
    # Takip sürerken asla kendiliğinden kapanmaz (pencereyi yeniden açmak için uygulamayı bir daha çalıştır).
    opened, checked = time.time(), False
    try:
        while not eng.quit_ev.wait(2.0):
            now = time.time()
            if not checked and not hidden and now - opened > 8:
                checked = True
                try:
                    engine.diag("pencere denetimi: bulundu=%s · sayfa bağlandı=%s · tarayıcı pencereleri: %s" % (
                        sh.exists("main"), eng.ui_alive("main", within=8), "; ".join(sh.titles()) or "-"))
                except Exception:
                    engine.diag("pencere denetimi yapılamadı: %s" % traceback.format_exc().strip().splitlines()[-1])
            if eng.tray is None and not hidden and eng.worker is None and now - opened > 90 \
                    and not eng.window_open("main") and not eng.window_open("kucuk"):
                eng.quit(why="tepsi simgesi yok, pencere kapalı, takip çalışmıyor")
    finally:
        engine.diag("kapanıyor (sunucu durduruluyor)")
        srv.stop()
        try:
            os.remove(lock_path)
        except OSError:
            pass
        engine.diag("KAPANDI (düzgün)")
    os._exit(0)                                        # rapor/ayarlar kaydedildi; arka plan iş parçacıkları süreci tutmasın


def _fatal(text):
    """Uygulama hiç açılamadı: kullanıcıya görünür bir ileti (pencere yokken hata sessiz kalmasın).
    KT_NO_WINDOW ile (sınamalar) ileti kutusu açılmaz."""
    if os.environ.get("KT_NO_WINDOW"):
        return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "KO Takip başlatılamadı:\n\n%s\n\nAyrıntı: hata_kaydi.txt" % text, "KO Takip", 0x10)
    except Exception:
        pass


def main():
    args = sys.argv[1:]
    _crash_guard()
    try:
        run_new(args)
    except Exception:
        tb = traceback.format_exc()
        try:
            import runtime as kt
            kt.log_error("arayüz başlatılamadı", tb)
        except Exception:
            pass
        _fatal(tb.strip().splitlines()[-1])
        sys.exit(1)


if __name__ == "__main__":
    main()
