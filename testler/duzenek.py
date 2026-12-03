# -*- coding: utf-8 -*-
"""KO Takip — arayüz sınama düzeneği. Oyun, Telegram, tepsi, pencere YOK; kullanıcının dosyalarına DOKUNMAZ.

Kaynak koddaki motoru + yerel sunucuyu geçici bir veri klasörüyle açar ve takipçiye örnek log satırları besler; arayüz
tarayıcıda açılıp gözle denetlenir. Çalışan gerçek uygulamayla çakışmaz: kilit dosyası yazmaz, Telegram'a bağlanmaz,
ayrı bir kapı kullanır. Ayarlar ve eşya listesi kişisel dosyalardan KOPYALANIR (gizli alanlar boşaltılarak); asılları
yalnızca okunur. Pazar Fiyat API'si TAKLİT edilir (gerçek istek atılmaz).

Kullanım:  python testler/duzenek.py [--bos] [--elle 2200] [--anahtarsiz] [--satirlar] [--durgun]   (adres stdout'a yazılır)
Ortam:     KT_PORT / KT_TOKEN  sabit kapı ve anahtar (tarayıcıda aynı adresi yeniden açabilmek için)
           KT_KARAKTER=ayar    Ayarlar'da eski karakter adı yazılı, oyunda başka karakter: ad 12 sn sonra ekrandan okunur
           KT_OKUMA=sorun|duzeliyor|seyrek|bitti   'mesaj kutusu izlenemiyor' uyarısı (duzeliyor / seyrek: 4.22)
           KT_DEVAM=yarim|bitmis|durdu   'oturuma devam' kartı
           KT_OCR=indiriliyor|hata|yok   'yazı okuma bileşeni' kartı (5.0; takip çalışmıyorken görünür: KT_DEVAM=durdu ile)
Durdurmak için süreci sonlandır (KT_PORT'u dinleyen python süreci)."""
import os, sys, json, time, shutil, tempfile, threading, random, urllib.parse

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
sys.dont_write_bytecode = True
TMP = os.path.join(tempfile.gettempdir(), "ko_takip_sinama")
shutil.rmtree(TMP, ignore_errors=True)
os.makedirs(os.path.join(TMP, "Raporlar"), exist_ok=True)

import core, tracker, itemdb, market
import runtime as kt

# ---- kişisel dosyalar yerine geçici kopyalar (gizli alanlar boşaltılır)
cfg = core.load_config(os.path.join(SRC, "ko_takip.json"))
cfg.update(tg_enabled=False, tg_token="", tg_chat="", tray_enabled=False, update_check=False, status_file=False,
           market_auto=False, autostart=False, shots_enabled=False, shots_valuable=False,
           market_api_key="" if "--anahtarsiz" in sys.argv else "SINAMA-ANAHTARI", market_url="https://test.theai.com.tr")
cfg.update(cost_enabled=True, mini_start=False, kucuk_start=False, call_enabled=False,
           gb_manual=sys.argv[sys.argv.index("--elle") + 1] if "--elle" in sys.argv else "")
cfg.update(ub_api_id="", ub_api_hash="", ub_phone="", call_user="@ornek", call_method="userbot", _calls=[])
cfg.update(alarm_sound=False)                    # düzenek sessiz çalışır (kullanıcı o sırada oyunda olabilir)
KARAKTER = os.environ.get("KT_KARAKTER", "ekran")
cfg.update(main_name="PressNova" if KARAKTER == "ayar" else "", party_members="")
for name in ("CFG_PATH", "ITEMS_PATH", "HISTORY_PATH", "STATUS_PATH", "ERR_LOG", "CAPTURE_DIAG_PATH"):
    setattr(kt, name, os.path.join(TMP, os.path.basename(getattr(kt, name))))
kt.APP_DIR = TMP
kt.REPORT_DIR = os.path.join(TMP, "Raporlar")
kt.SHOT_DIR = os.path.join(TMP, "Raporlar", "Goruntuler")
if os.environ.get("KT_SHOTS") == "gercek":      # rapor görüntülerini denemek için: gerçek klasör yalnızca OKUNUR
    kt.SHOT_DIR = os.path.join(SRC, "Raporlar", "Goruntuler")
core.save_config(kt.CFG_PATH, cfg)
for f in ("esyalar.json", "gecmis.json"):
    if os.path.exists(os.path.join(SRC, f)):
        shutil.copy(os.path.join(SRC, f), os.path.join(TMP, f))
kt.set_autostart = lambda on: True

import engine, webserver
engine.DIAG_PATH = os.path.join(TMP, "arayuz_teshis.txt")

# ---- Pazar Fiyat API taklidi: her eşyanın ilk sorusunda yarısı 'sırada' (202 / STALE+refreshing) döner
_seen = {}


def fake_market_get(url, key, timeout=25):
    time.sleep(0.15)
    if "/api/v1/market" not in url:
        return 200, {}, json.dumps({"servers": [{"value": "CARNAC", "label": "CARNAC (tüm kanallar)"}]})
    if key != "SINAMA-ANAHTARI":
        return 401, {}, json.dumps({"detail": "Geçerli bir X-API-Key başlığı gerekli."})
    item = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["item"][0]
    n = _seen[item] = _seen.get(item, 0) + 1
    rnd = random.Random(item)
    base = rnd.randint(8, 400) * 100000
    assert "(+" not in item and "match=contains" in url, url       # servise temel ad, 'içeren' eşleşmeyle sorulur
    row = lambda nm, p, i: {"item_id": 1, "item_name": nm, "item_price": int(p), "quantity": 1, "user_name": "satici%s" % i, "server_name": "CARNAC4"}
    if "Scroll" in item or "Stone" in item:                        # pazarda + eki olmayan eşyalar
        rows = [row(item, base * (1 + 0.04 * i), i) for i in range(rnd.randint(1, 7))]
    elif "Ring" in item:                                           # takı: +0'ın adında ek yok; (+1) pahalı ve tek satıcı
        rows = [row(item, base * (1 + 0.02 * i), i) for i in range(7)] + [row("%s (+1)" % item, base * 3.6, "u")] * 2
    else:                                                          # dereceli eşya: (+1), (+5), (+7) ilanları
        rows = [row("%s (+1)" % item, base * (1 + 0.04 * i), i) for i in range(rnd.randint(1, 7))]
        rows += [row("%s (+5)" % item, base * 6 * (1 + 0.05 * i), "b%d" % i) for i in range(3)]
        rows += [row("%s (+7)" % item, base * 30 * (1 + 0.05 * i), "c%d" % i) for i in range(2)]
    mode = rnd.choice(["hazir", "hazir", "sirada", "eski-tazeleniyor", "bayat"]) if n == 1 else ("bayat" if rnd.random() < 0 else "hazir")
    cache = {"status": "HIT", "refreshing": False, "retry_after_seconds": None, "refresh_error": None}
    if mode == "sirada":
        return 202, {"Retry-After": "6"}, json.dumps({"cache": dict(cache, status="MISS", refreshing=True, retry_after_seconds=6), "summary": {}, "items": []})
    if mode == "eski-tazeleniyor":
        cache.update(status="STALE", refreshing=True, retry_after_seconds=8)
    if mode == "bayat":
        cache.update(status="STALE", refresh_error="E-TIMEOUT")
    return 200, {}, json.dumps({"cache": cache, "summary": {"price_updated_at": "2026-11-28T21:00:00Z"}, "items": rows})


market._get = fake_market_get

eng = engine.Engine()
eng.itemdb.set("Water of favors", 5200, user=True); eng.itemdb.set_use("Water of favors", "hp")       # örnek iksirler (masraf)
eng.itemdb.set_use(eng.itemdb.set("Potion of Soul", 3000, track=True, user=True), "mp")
srv = webserver.Server(eng, port=int(os.environ.get("KT_PORT", "0")))
srv.token = os.environ.get("KT_TOKEN", srv.token)


class FakeWorker(object):
    """Oyun yerine örnek satırlar besleyen işçi."""
    last_frame = None

    def __init__(self):
        self.tracker = tracker.Tracker(eng.cfg, lambda k, t, l="info": eng.q.put((k, t, l)), eng.itemdb.copy())
        self.stop_ev = threading.Event()

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        self.stop_ev.set()

    def join(self, timeout=None):
        pass

    def run(self):
        tr = self.tracker
        names = ["SilentArcher", "NaughtyThief", "SamGG", "SilentBoss", "Degisikherif"]
        pool = [n for n, v in eng.itemdb.items.items() if not v.get("junk")]
        val = [n for n, v in eng.itemdb.items.items() if v.get("valuable")]
        rnd = random.Random(7)
        with tr.lock:
            tr.party_now, tr.ref = 5, 5
            keys = {n: tr.names.add_panel(n) for n in names}       # üyeler panelden tanınmış gibi
            if KARAKTER != "ayar":
                tr._set_main(keys[names[0]], "ekran", quiet=True)  # karakter ekrandan doğrulanmış
            tr.party_hp = [{"name": n, "pct": rnd.randint(55, 100), "watched": False, "low": False, "known": True,
                            "key": keys[n], "me": keys[n] == tr.main_key, "hint": None} for n in names]
            tr.me.update(seen=True, hp=86, mp=64, cur=8420, max=9790, t=time.time(), num_t=time.time() + 1e9)
            tr.inv.update(visible=True, used=17, total=28, seen=True, eta=2400)
            tr.gold.update(start=3703472, now=3703472)
            tr.dbg.update(source="pencere", ticks=1, ms=9, rows=22, blue=9, ocr=4)
            tr.started -= 2 * 3600 + 21 * 60          # 2 sa 21 dk'lık oturum gibi görünsün
        t0 = tr.started
        with tr.lock:
            for i in range(900):
                ts = t0 + i * 9.2
                amt = rnd.randint(1800, 5200)
                tr.hourly_coin[int((ts - tr.started) // 3600)] += amt
                tr.hourly_mobs[int((ts - tr.started) // 3600)] += 1
                tr.coin_b[int((ts - tr.started) // 600)] += amt
                tr.est_b[int((ts - tr.started) // 600)] += amt * 4
                tr.coins += amt
                for _n in names[1:]:                    # diğer üyelerin tahmini coin'i (parti masrafı çarpanı buradan)
                    tr.coin_est[keys[_n]] += amt
                tr.coin_lines += 1
                tr.coin_log.append((ts, amt))
                if rnd.random() < 0.22 and pool:
                    who = rnd.choice(names)
                    it = rnd.choice(val) if val and rnd.random() < 0.035 else rnd.choice(pool)
                    nk = keys[who]
                    tr.items[nk][("v", it)] += 1
                    tr.drop_log.append((ts, nk, it))
            tr.gold["now"] = tr.gold["start"] + tr.coins - 412000
            # coin sağlaması: cüzdandaki coin artışı satırlardan sayılandan fazla (okunamayan birkaç satır); 4.21'den beri
            # fark coin'e EKLENİR: göstergede '+12K eklendi', akışta 'sağlama' etiketli satırlar
            tr.recon.update(wallet=tr.coins - 180000 + 12400, counted=tr.coins - 180000 - 0, other=2100000, spent=412000, n=820,
                            fix=12400, fix_n=17)
            tr._gold_seen = time.time() + 1e9          # 'altın izleniyor' görünsün
            tr._recon_shown = tr.recon["wallet"] - tr.recon["counted"]
            tr._recon_last = (tr._recon_shown, 0.0)
            tr._recon_base = tr._recon_shown           # (bu fark zaten 'eklenmiş' sayılır: yeniden adımlanmasın)
            for k, a in enumerate((742, 760, 628)):
                tr.recon_log.append((time.time() - 95 + 30 * k, a))
            tr.hammers = 9
            tr.uses.update({"Water of favors": 41, "Potion of Soul": 17})
            tr._dirty()
        if "--bos" in sys.argv:
            return
        if KARAKTER == "ayar":                       # 12 sn sonra sol üstteki ad okunur: karakter kendiliğinden düzelir
            def _ekran():
                time.sleep(12.0)
                asil = core.read_hud_all
                core.read_hud_all = lambda fr, which=None: ["Silentarcher", "SilentArcher"]
                try:
                    for _ in range(2):
                        with tr.lock:
                            tr._hud["t"] = 0.0
                        tr.read_main_name(None)
                    with tr.lock:
                        for m in tr.party_hp:
                            m["me"] = m["key"] == tr.main_key
                        tr._dirty()
                finally:
                    core.read_hud_all = asil
            threading.Thread(target=_ekran, daemon=True).start()
        n = 0
        while not self.stop_ev.is_set():
            n += 1
            tr.dbg.update(ticks=n, ms=rnd.randint(6, 14))
            if not tr.paused:
                tr.handle_line("Picked up %s Coins" % format(rnd.randint(1800, 5200), ","))
                if rnd.random() < 0.3 and pool:
                    who = rnd.choice(names)
                    it = rnd.choice(val) if val and rnd.random() < 0.08 else rnd.choice(pool)
                    tr.handle_line("%s got %s" % (who, it))
                with tr.lock:
                    tr.me.update(hp=max(30, min(100, tr.me["hp"] + rnd.randint(-5, 5))), t=time.time())
                    tr.version += 1
            self.stop_ev.wait(float(os.environ.get("KT_STEP", "2.5")))


if "--durgun" not in sys.argv:
    w = FakeWorker()
    eng.worker = w
    eng.started_at = time.time()
    eng.last_autosave = time.time() + 1e9
    w.start()

if os.environ.get("KT_OKUMA"):                  # 'mesaj kutusu izlenemiyor' uyarısını dene: sorun | duzeliyor | seyrek | bitti
    def _okuma():
        time.sleep(3.0)
        tr = w.tracker
        now = time.time()
        if os.environ["KT_OKUMA"] in ("sorun", "duzeliyor"):
            tr._read_health(tr._giveup_n + 3, now)
            tr.read["since"] = now - 260
            if os.environ["KT_OKUMA"] == "duzeliyor":       # 4.22: pencere kapandı, kutu yeniden kayıyor ve hizalanıyor
                tr.read["last"] = now - 12
                tr.read["scroll0"] = tr.log_reader.stats["scroll"] - 5
        elif os.environ["KT_OKUMA"] == "seyrek":            # 4.22: uyarı eşiğine varmayan kayıp (bir saatte 4 vazgeçme)
            for dt in (2900, 2100, 1300, 500):
                tr._giveups_h.append(now - dt)
            tr._read_health(tr._giveup_n, now)
        else:
            tr.read["bad_sec"] = 840.0
            tr.log("okuma", "Mesaj kutusu yeniden izlenebiliyor (yaklaşık 14 dk izlenemedi; o sürede gelen satırlar kaçmış olabilir)")
        tr._dirty()
    threading.Thread(target=_okuma, daemon=True).start()

if os.environ.get("KT_DEVAM"):                  # 'oturuma devam' kartını dene: yarim | bitmis | durdu
    import numpy as np

    class _W(FakeWorker):                       # 'Devam et'e basılınca: gerçek oyun / gerçek işçi YOK, taklit işçi
        def __init__(self, cfg_, q, db):
            FakeWorker.__init__(self)

        def run(self):
            tr, rnd = self.tracker, random.Random(3)
            with tr.lock:
                tr.party_now, tr.ref = 5, 5
                tr.dbg.update(source="pencere", ticks=1, ms=9, rows=16, blue=3, ocr=2)
            while not self.stop_ev.is_set():
                if not tr.paused:
                    tr.handle_line("Picked up %s Coins" % format(rnd.randint(1800, 5200), ","))
                self.stop_ev.wait(2.5)

    kt.Worker = _W
    kt.grab_game = lambda c: (np.zeros((1080, 1920, 3), np.uint8), "", "pencere", True)
    core.tesseract_version = lambda: "sinama"
    time.sleep(2.5)
    tr, mode = w.tracker, os.environ["KT_DEVAM"]
    w.stop()
    if mode == "yarim":                          # uygulama 25 dk önce oturum sürerken kapanmış gibi
        st = engine._plain(tr.dump_state())
        st["saved"] = time.time() - 1500
        eng._resume_write(st, tr.snapshot())
        eng.worker = None
    else:
        eng.stop(how="quit" if mode == "bitmis" else "stop")
        if mode == "bitmis":                     # uygulama yeniden açılmış gibi: 7 dk önce kapatılan oturum
            eng.last_snap = eng.last_report = None
            eng._resume["t"] -= 420

if os.environ.get("KT_OCR"):                    # 'yazı okuma bileşeni' kartını dene (5.0): indiriliyor | hata | yok
    _mod = os.environ["KT_OCR"]
    eng.ocr_ensure = lambda manual=False: False            # düzenek hiçbir şey indirmez ('Yeniden dene' etkisizdir)
    if _mod == "indiriliyor":
        def _ocr():
            pct = 0
            while True:
                pct = (pct + 2) % 101
                eng.ocr.update(state="indiriliyor", busy=True, pct=pct, label="Yazı okuma bileşeni (Tesseract) indiriliyor… "
                               "%.1f MB / 56.9 MB (%%%d)" % (56.9 * pct / 100.0, pct))
                time.sleep(0.7)
        threading.Thread(target=_ocr, daemon=True).start()
    elif _mod == "hata":
        eng.ocr.update(state="hata", busy=False, pct=0, label="Yazı okuma bileşeni (Tesseract) indirilemedi: sunucuya ulaşılamadı "
                       "(zaman aşımı). İnternet bağlantını denetleyip 'Yeniden dene'ye bas; olmuyorsa tesseract.zip dosyasını "
                       "KO_Takip.exe'nin yanına koy.")
    else:
        eng.ocr.update(state="yok", busy=False, pct=0, label="Yazı okuma bileşeni (Tesseract) bulunamadı. KO_Takip.exe'nin yanına "
                       "tesseract.zip dosyasını koy ya da Tesseract'ı kur, sonra 'Yeniden dene'ye bas.")

if "--satirlar" in sys.argv:                 # mini pencerenin satırlarını ve Telegram durumunu yazdır, piyasa güncellemesini dene ve çık
    time.sleep(2.5)
    eng.cfg["overlay_fields"] = ",".join(core.OVERLAY_FIELDS)
    for row in eng.overlay_rows():
        print("   %-9s %-28s %s" % row)
    print(eng._tg_status())
    print("piyasa güncellemesi başlatıldı:", eng.market_update(manual=True), "| değerli eşya:", len(eng.itemdb.market_names()))
    last = ""
    for _ in range(400):
        time.sleep(0.25)
        if eng.mkt["label"] != last:
            last = eng.mkt["label"]
            print("   piyasa>", last)
        if not eng.mkt["busy"]:
            break
    st = [(n, v["m"]) for n, v in eng.itemdb.items.items() if v.get("m")]
    print("   eski fiyat işaretli:", [n for n, m in st if m.get("st")][:6], "| hata:", [(n, m.get("err")) for n, m in st if m.get("err")][:3])
    print("   durum.gb:", eng.state("sinama", 0)["gb"], "| market:", eng.state("sinama", 0)["market"])
    sys.stdout.flush()
    os._exit(0)
print(srv.url(), flush=True)
try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    pass
