# -*- coding: utf-8 -*-
"""KO Takip — başlatıcı (exe'nin ve Kur_ve_Baslat.bat'ın açtığı dosya).

Varsayılan: yeni arayüz (motor + yerel sunucu + uygulama penceresi).
  --klasik            eski (tkinter) arayüzle aç; Ayarlar'da 'Arayüz: klasik' seçiliyse de böyle açılır
  --tepside           pencere açmadan tepside başla (Windows'la başlatma)
  --baslat            açılınca takibi başlat (güncelleme takip sürerken yapıldıysa)
  --guncellendi / --guncelleme-basarisiz   güncelleme betiği ekler
Yeni arayüz herhangi bir nedenle başlatılamazsa klasik arayüze düşülür."""
import os, sys, json, time, traceback, urllib.request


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
    try:
        updater.cleanup(kt.APP_DIR)
    except Exception:
        pass
    eng = engine.Engine()
    srv = webserver.Server(eng)
    sh = shell.Shell(srv)
    eng.shell = sh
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
        sh.open("main")
        if eng.cfg.get("mini_start"):
            sh.open("mini")
    if "--baslat" in args:
        time.sleep(2.5)
        eng.start()
    if os.environ.get("KT_PRINT_URL"):                 # geliştirme: adresi konsola yaz
        print(srv.url(), flush=True)
    # Pencere kapatılınca uygulama tepside sürer. Tepsi yoksa (kapalı/çalışmıyor) pencere kapanınca uygulama da kapanır:
    # yoksa arka planda görünmez bir süreç kalırdı.
    opened = time.time()
    try:
        while not eng.quit_ev.wait(2.0):
            if eng.tray is None and not hidden and time.time() - opened > 40 and not eng.window_open("main") \
                    and not eng.window_open("mini"):
                eng.quit()
    finally:
        srv.stop()
        try:
            os.remove(lock_path)
        except OSError:
            pass
    os._exit(0)                                        # rapor/ayarlar kaydedildi; arka plan iş parçacıkları süreci tutmasın


def main():
    args = sys.argv[1:]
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
