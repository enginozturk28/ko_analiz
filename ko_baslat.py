# -*- coding: utf-8 -*-
"""KO Takip — başlatıcı (exe'nin ve Kur_ve_Baslat.bat'ın açtığı dosya).

Varsayılan: yeni arayüz (motor + yerel sunucu + uygulama penceresi).
  --klasik            eski (tkinter) arayüzle aç; Ayarlar'da 'Arayüz: klasik' seçiliyse de böyle açılır
  --tepside           pencere açmadan tepside başla (Windows'la başlatma)
  --baslat            açılınca takibi başlat (güncelleme takip sürerken yapıldıysa)
  --guncellendi / --guncelleme-basarisiz   güncelleme betiği ekler
Yeni arayüz herhangi bir nedenle başlatılamazsa klasik arayüze düşülür.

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
            import ko_takip as kt
            kt.log_error("iş parçacığı (%s)" % getattr(args.thread, "name", "?"),
                         "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
        except Exception:
            pass
    threading.excepthook = hook


def _other_instance(lock_path):
    """Uygulama zaten açıksa onun penceresini öne getirir ve True döner (iki kopya aynı oyunu okumasın)."""
    try:
        with open(lock_path, encoding="utf-8") as f:
            info = json.load(f)
        rq = urllib.request.Request("http://127.0.0.1:%d/api/do" % info["port"], data=b'{"a": "show"}',
                                    headers={"X-KT": info["token"], "Content-Type": "application/json"})
        with urllib.request.urlopen(rq, timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def run_new(args):
    import core, updater, engine, webserver, shell
    import ko_takip as kt
    lock_path = os.path.join(kt.APP_DIR, "ko_takip.kilit")
    if _other_instance(lock_path):
        return
    _trim(engine.DIAG_PATH)
    engine.diag("=" * 60)
    engine.diag("AÇILIŞ v%s · %s · Python %s · pid %d · parametre %s · önceki kilit %s" % (
        core.VERSION, "exe" if kt.FROZEN else "kaynak kod", sys.version.split()[0], os.getpid(), args or "-",
        "duruyordu (önceki kopya düzgün kapanmamış)" if os.path.exists(lock_path) else "yok"))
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
    try:
        with open(lock_path, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "port": srv.port, "token": srv.token}, f)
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
            if any(sh.hwnd(n) for n in ("main", "mini")):
                engine.diag("önceki kopyadan kalan pencere kapatılıyor")
                sh.close_all()
                time.sleep(0.6)
        except Exception:
            pass
        ok = sh.open("main")
        engine.diag("pencere açma isteği: %s" % ("gönderildi" if ok else "BAŞARISIZ"))
        if eng.cfg.get("mini_start"):
            sh.open("mini")
    if "--baslat" in args:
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
                    and not eng.window_open("main") and not eng.window_open("mini"):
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


def main():
    args = sys.argv[1:]
    _crash_guard()
    klasik = "--klasik" in args
    if not klasik:
        try:
            import core
            import ko_takip as kt
            klasik = core.load_config(kt.CFG_PATH).get("ui") == "klasik"
        except Exception:
            pass
    if not klasik:
        try:
            run_new(args)
            return
        except Exception:
            try:
                import ko_takip as kt
                kt.log_error("yeni arayüz başlatılamadı, klasik arayüze geçiliyor", traceback.format_exc())
            except Exception:
                pass
    import ko_takip
    ko_takip.main()


if __name__ == "__main__":
    main()
