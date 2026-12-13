# -*- coding: utf-8 -*-
"""Derlenen KO_Takip.exe'nin açılış sınaması (derlemeden SONRA, yayından önce elle çalıştırılır):

    python testler/exe_sinama.py

Exe'yi tepside başlatır, yerel sunucudan sürümü ve arayüz dosyalarını denetler, mini pencereyi açıp kapatır, sonra
uygulamayı düzgün kapatır. Takip BAŞLATILMAZ. Gerçek exe'yi gerçek ayarlarla açtığı için 'test_' ile başlamaz:
testler/calistir.py bunu ÇALIŞTIRMAZ. Uygulama o sırada açık OLMAMALIDIR."""
import os, re, sys, json, time, ctypes, subprocess, urllib.request

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = re.search(r'^VERSION = "([^"]+)"', open(os.path.join(APP, "core.py"), encoding="utf-8").read(), re.M).group(1)
LOCK = os.path.join(APP, "ko_takip.kilit")
fails = []


def check(name, ok, extra=""):
    print(("  TAMAM  " if ok else "  HATA   ") + name + (" · " + str(extra) if extra else ""))
    if not ok:
        fails.append(name)


def call(info, path=None, action=None, raw=False):
    base = "http://127.0.0.1:%d" % info["port"]
    head = {"X-KT": info["token"], "Content-Type": "application/json"}
    if action is not None:
        rq = urllib.request.Request(base + "/api/do", data=json.dumps(action).encode("utf-8"), headers=head)
    else:
        rq = urllib.request.Request(base + path, headers=head)
    with urllib.request.urlopen(rq, timeout=8) as r:
        data = r.read().decode("utf-8")
    return data if raw else json.loads(data)


def find_window(title):
    u = ctypes.windll.user32
    out = []
    PROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(h, _):
        buf = ctypes.create_unicode_buffer(80)
        u.GetWindowTextW(h, buf, 80)
        if buf.value == title:
            out.append((h, bool(u.IsWindowVisible(h))))
        return True
    u.EnumWindows(PROC(cb), 0)
    return out


if os.path.exists(LOCK):
    print("Kilit dosyası duruyor: uygulama açık olabilir; sınama yapılmadı.")
    sys.exit(2)
diag_size = os.path.getsize(os.path.join(APP, "arayuz_teshis.txt")) if os.path.exists(os.path.join(APP, "arayuz_teshis.txt")) else 0
err_before = os.path.exists(os.path.join(APP, "hata_kaydi.txt")) and os.path.getsize(os.path.join(APP, "hata_kaydi.txt"))
p = subprocess.Popen([os.path.join(APP, "KO_Takip.exe"), "--tepside"], cwd=APP, creationflags=0x00000008)
info = None
for _ in range(120):
    time.sleep(0.5)
    try:
        info = json.load(open(LOCK, encoding="utf-8"))
        call(info, "/api/state?w=sinama")
        break
    except Exception:
        info = None
check("exe açıldı ve yerel sunucu yanıt veriyor", info is not None)
if info:
    try:
        st = call(info, "/api/state?w=sinama")
        check("sürüm %s" % VERSION, st.get("v") == VERSION, st.get("v"))
        ub = st.get("ub") or {}
        check("ikinci hesap modülü exe'nin içinde çalışıyor (Telethon + sqlite3)", ub.get("have") is True and ub.get("state") in ("yok", "oturum"),
              "%s · %s" % (ub.get("state"), ub.get("label")))
        check("yeni durum alanları (goal, mini, kucuk, feed_filter, gb, market.key)",
              all(k in st for k in ("goal", "mini", "kucuk", "feed_filter", "call")) and all(k in st.get("gb", {}) for k in ("on", "src", "manual", "coin"))
              and "servers" not in st.get("gb", {}) and all(k in st.get("market", {}) for k in ("label", "busy", "key")),
              "gb: %s · piyasa anahtarı %s" % (sorted(st.get("gb", {})), "girilmiş" if (st.get("market") or {}).get("key") else "yok"))
        check("takip çalışmıyor (başlatılmadı)", st.get("running") is False)
        js = call(info, "/app.js", raw=True)
        css = call(info, "/app.css", raw=True)
        html = call(info, "/", raw=True)
        check("yeni arayüz dosyaları exe'nin içinde", "renderSmall" in js and "costDialog" in js and "calllim" in js and "function seen" in js and "function ubStep" in js and "ublogin" in js and ".setside" in css and "b-kucuk" in html)
        check("4.16 arayüzü: Pazar Fiyat API ayarları var, EnUcuzGB sunucu penceresi yok",
              "market_api_key" in js and "Pazar Fiyat API" in js and "gbnow" not in js and "gb_server" not in js and ".srvs" not in css)
        check("4.16 arayüzü: rapor uygulamanın içinde açılıyor (yeni pencere yok)",
              "function reportView" in js and "window.open" not in js and 'target="_blank"' not in js and ".dlg.full" in css)
        check("4.16 arayüzü: + seviyesi (drop işaretleme, seviye fiyatları)",
              "function dropDialog" in js and "drop_grade" in js and 'id="i-lv"' in js and ".grseg" in css and ".lvg" in css)
        check("4.17 arayüzü: 'mesaj kutusu izlenemiyor' uyarısı (durum satırı + ayar)",
              "alarm_read" in js and "Mesaj kutusu izlenemiyor" in js and "read_bad" in js)
        check("4.17 arayüzü: oturuma devam kartı ve durumdaki 'resume' alanı", "function resumeCard" in js and "resume_finish" in js and "resume" in st,
              "bekleyen oturum: %s" % (st.get("resume") and st["resume"].get("how")))
        its = call(info, "/api/items")
        check("eşya kayıtlarında + seviyesi alanları var", bool(its) and all(k in its[0] for k in ("lv", "ml", "ng", "bg", "bg_set"))
              and 'id="i-bg"' in js, "varsayılanı +0 olan eşya: %s" % ([i["name"] for i in its if i.get("bg") == 0] or "yok (pazardan öğrenilecek)"))
        try:                                                 # takip çalışmıyorken işaretleme: anlaşılır hata dönmeli
            r = call(info, action={"a": "drop_grade", "ts": 1.0, "who": "x", "item": "y", "lv": 2})
        except Exception as ex:
            r = {"error": repr(ex)}
        check("drop işaretleme komutu exe'de var (takip yokken uyarır)", "takip sürerken" in str(r.get("error", "")), str(r)[:120])
        cfg = call(info, "/api/config")
        check("yeni ayarlar yüklendi", all(k in cfg for k in ("goal", "kucuk_start", "overlay_pos", "feed_filter", "cost_enabled", "overlay_fields", "gb_manual", "call_enabled", "call_delay", "call_per_hour",
                                                         "call_ring_sec", "ub_api_id", "ub_api_hash", "ub_phone", "market_api_key", "market_url", "market_server",
                                                         "alarm_read")))
        check("EnUcuzGB ayarları kalktı; piyasa adresi yeni servis", not any(k in cfg for k in ("gb_api_key", "gb_enabled", "gb_server", "gb_game", "gb_source", "gb_minutes", "_gb"))
              and cfg.get("market_url") == "https://test.theai.com.tr", cfg.get("market_url"))
        check("4.17: güncelleme adresi GitHub (eski adres kayıtlıysa çevrildi)", cfg.get("update_repo") == "https://github.com/enginozturk28/ko_analiz",
              cfg.get("update_repo"))
        check("5.1 arayüzü: karakter kendiliğinden bulunur (durum şeridinde ad); 'Karakter adı' / 'Bilinen adlar' ayarları yok",
              "const isMe" in js and "main_src" in js and "Karakter adı (isteğe bağlı)" not in js and "Bilinen adlar (isteğe bağlı)" not in js
              and not any(k in cfg for k in ("main_name", "party_members", "party_source", "ref_party", "sched_start", "call_method")),
              [k for k in ("main_name", "party_members", "party_source", "ref_party", "sched_start", "call_method") if k in cfg])
        check("5.1 arayüzü: ikinci karakterim, masraf yapan üyeler ve düşme oranı exe'de var", "Bu benim ikinci karakterim" in js
              and "Masraf yapan üyeler" in js and "dropRates" in js and "my_chars" in cfg)
        check("5.2: + seviyesini envanterden okuma exe'de var (ayar ve arayüz)", cfg.get("inv_grade") is True and "inv_grade" in js)
        check("5.2: envanter çizimi gerçek düzeni kullanır (arayüzde inv.cells)", "inv.cells" in js)
        check("5.2.1: '+ okuma' açık, 'Envanteri izle' kapalıysa Ayarlar bunu söyler (SET_DEP)", "SET_DEP" in js and "kapalı olduğu için şu an çalışmıyor" in js)
        try:
            loot = call(info, "/api/loot?spot=__sinama_yok__")
        except Exception as e:
            loot = {"hata": str(e)}
        check("5.3: toplama eşiği önerisi exe'de var (hesap modülü, ayarlar ve arayüz)", loot.get("ok") is False and "why" in loot
              and cfg.get("loot_bag") and "lootDialog" in js and "hist_flag" in js, loot)
        try:
            idx = call(info, "/", raw=True)
            idx = idx.decode("utf-8", "replace") if isinstance(idx, bytes) else str(idx)
        except Exception as e:
            idx = "hata: %s" % e
        check("5.4: yeni düzen exe'de var (sol menü, oturum çubuğu, alt sekmeler, ayar taslağı)", 'id="side"' in idx and 'id="subtabs"' in idx
              and 'id="ses-btns"' in idx and "const NAV" in js and "PAGES.toplama" in js and "cfgdiscard" in js and "skipped_sleep" in js, idx[:120])
        check("5.2: Drop'lar sıralaması ve oturum özeti exe'de var", cfg.get("drops_sort") in ("", "label+", "label-", "n+", "n-", "price+", "price-", "value+", "value-") and "dsort" in js and "repSummary" in js,
              repr(cfg.get("drops_sort")))              # (değer kullanıcının son seçimidir: '' olması beklenmez)
        for komut in ({"a": "alt", "name": "x", "on": True}, {"a": "cost_member", "name": "x", "free": True}):
            try:
                r = call(info, action=komut)
            except Exception as ex:
                r = {"error": repr(ex)}
            check("5.1 komutu exe'de var (takip yokken uyarır): %s" % komut["a"], "takip sürerken" in str(r.get("error", "")), str(r)[:120])
        check("4.18: bölgelerin kaydedildiği görüntü boyutu ayarı var", "regions_size" in cfg, cfg.get("regions_size"))
        check("4.19 arayüzü: coin sağlaması satırı (gözlem)", "Coin sağlaması" in js and "x.recon" in js)
        check("4.19: rakam okuyucu ayarı var ve açık", cfg.get("digit_shadow") is True, cfg.get("digit_shadow"))
        check("4.20: rakam okuyucu asıl kipte (altını ve coin tutarını o okur)", cfg.get("digit_primary") is True, cfg.get("digit_primary"))
        check("4.21: sağlama sayımı düzeltir (ayar açık; arayüzde anahtar, 'sağlama' etiketi ve '5 kez' yazımı)",
              cfg.get("recon_fix") is True and "'recon_fix'" in js and "tag fix" in js and "' kez'" in js, cfg.get("recon_fix"))
        check("4.22 arayüzü: okuma uyarısı düzelirken 'düzeliyor', seyrek kayıpta 'son 1 saatte N kez okunamadı'",
              "read_rec" in js and "read_slow" in js and "Mesaj kutusu düzeliyor" in js and "kez okunamadı" in js)
        upd = st.get("upd") or {}
        ca = upd.get("ca") or {}
        for _ in range(20):                                  # bağlam arka planda kurulur: en çok ~4 sn bekle
            if ca.get("not") != "henüz kurulmadı":
                break
            time.sleep(0.2)
            ca = (call(info, "/api/state?w=sinama").get("upd") or {}).get("ca") or {}
        check("5.2.1: kök sertifika listesi exe'nin içinde ve yüklendi (Windows deposu + paket)",
              ca.get("depo", 0) + ca.get("paket", 0) >= 100 and ca.get("not") == "", ca)
        print("  --- güncelleme durumu: %s" % (upd.get("label") or "(henüz denetlenmedi)"))
        if not str(cfg.get("ub_api_id") or "").strip():          # API bilgisi yokken: Telegram'a BAĞLANMADAN hata dönmeli
            r = call(info, action={"a": "ub_check"})
            check("ikinci hesap işlemleri yanıt veriyor (bilgi yokken bağlanmadan uyarır)", "api_id" in str(r.get("error", "")), str(r)[:120])
            r = call(info, action={"a": "ub_code", "v": "00000"})
            check("giriş başlatılmadan kod kabul edilmiyor", "Giriş yap" in str(r.get("error", "")), str(r)[:120])
        # 4.13: mesaj kutusu, oyundan alınan gerçek (kayıpsız) bir karede yeni satır ızgarasıyla bir kez okunur
        # (Kurulum > Test Et'in yaptığı iş; takip başlatılmaz). Oyun kapalıysa bu adım atlanır.
        call(info, action={"a": "test"})
        su = {}
        for _ in range(40):
            time.sleep(0.5)
            su = call(info, "/api/setup")
            if not su.get("busy"):
                break
        log = next((t for t in (su.get("test") or []) if t.get("key") == "log"), None)
        if log:
            print("  --- mesaj kutusu (Test Et):")
            for ln in log["lines"][:14]:
                print("      " + str(ln)[:110])
            check("exe mesaj kutusunu okuyabiliyor (Test Et)", len(log["lines"]) >= 1 and "satır" in str(log["lines"][0]), str(log["lines"][0])[:80])
        else:
            print("  (Test Et atlandı: %s)" % (su.get("error") or "oyun karesi alınamadı"))
        # 4.15: otomatik bulma, oyundan alınan gerçek karede bir kez çalıştırılır (Kurulum > Otomatik bul'un yaptığı iş).
        # Sonuç KAYDEDİLMEZ; yalnızca ne bulduğu yazdırılır. Oyun kapalıysa atlanır.
        if log:
            call(info, action={"a": "scan", "detect": True})
            for _ in range(60):
                time.sleep(0.5)
                su = call(info, "/api/setup")
                if not su.get("busy"):
                    break
            found, inf = su.get("found") or {}, su.get("info") or {}
            print("  --- otomatik bulma (kaydedilmedi):")
            for k in ("self", "hud", "party_hp", "inventory", "gold", "log", "chat"):
                print("      %-10s %-26s %s · %s" % (k, found.get(k), (inf.get(k) or {}).get("how"), (inf.get(k) or {}).get("detail")))
            print("      kayıtlı bölgeler: log %s · inventory %s · gold %s" % tuple((su.get("regions") or {}).get(k) for k in ("log", "inventory", "gold")))
            check("exe otomatik bulmayı çalıştırabiliyor", bool(found.get("self")) and bool(found.get("log")), su.get("error") or "")
        items = call(info, "/api/items")
        hist = call(info, "/api/history")
        check("eşya listesi ve geçmiş okunuyor", len(items) > 0 and "sessions" in hist and "use" in items[0], "%d eşya, %d oturum" % (len(items), len(hist["sessions"])))
        r = call(info, action={"a": "mini"})
        time.sleep(3.0)
        st = call(info, "/api/state?w=sinama")
        w = find_window("KO Takip mini")
        check("mini pencere (oyun üstü) açıldı", r.get("mini") is True and st.get("mini") is True and len(w) >= 1, "pencere: %s" % (w and ("görünür" if w[0][1] else "gizli (oyun önde değil)")))
        # 4.16 kilitlenme düzeltmesi: mini pencere AÇIKKEN pencere başlıkları okunur (uyarı anındaki 'görev çubuğunda
        # yanıp sön' yolunun kullandığı çağrı; artık pencereye mesaj göndermeyen InternalGetWindowText). Hemen dönmeli.
        t0 = time.time()
        ws = call(info, action={"a": "windows"}).get("windows") or []
        check("mini pencere açıkken pencere başlıkları okunuyor (kilitlenmeden)", len(ws) >= 1 and time.time() - t0 < 3.0,
              "%d pencere, %.2f sn" % (len(ws), time.time() - t0))
        st = call(info, "/api/state?w=sinama")
        check("motor yanıt veriyor (durum okunuyor)", st.get("v") == VERSION)
        call(info, action={"a": "mini"})
        time.sleep(1.0)
        check("mini pencere kapatıldı", call(info, "/api/state?w=sinama").get("mini") is False)
        try:
            call(info, action={"a": "quit"})
        except Exception:
            pass
    except Exception as e:
        check("sınama adımları", False, repr(e))
        try:
            call(info, action={"a": "quit"})
        except Exception:
            pass
ok = False
for _ in range(60):
    time.sleep(0.5)
    if p.poll() is not None and not os.path.exists(LOCK):
        ok = True
        break
check("uygulama düzgün kapandı", ok)
try:
    with open(os.path.join(APP, "arayuz_teshis.txt"), encoding="utf-8") as f:
        f.seek(diag_size)
        tail = f.read()
    print("--- arayuz_teshis.txt (bu açılış) ---")
    print(tail.strip())
    check("kayıtta mini pencere / arayüz hatası yok", "hatası" not in tail and "açılamadı" not in tail and "ARAYÜZ HATASI" not in tail)
    check("düzgün kapanış kaydı var", "KAPANDI (düzgün)" in tail)
except OSError as e:
    check("teşhis kaydı okunamadı", False, e)
err_after = os.path.exists(os.path.join(APP, "hata_kaydi.txt")) and os.path.getsize(os.path.join(APP, "hata_kaydi.txt"))
check("hata_kaydi.txt'ye yeni hata yazılmadı", err_after == err_before, "%s -> %s" % (err_before, err_after))
try:
    crash = open(os.path.join(APP, "cokme_kaydi.txt"), encoding="utf-8").read().rsplit("===", 1)[-1].strip()
    check("çökme kaydı boş", not crash, crash[:200])
except OSError:
    pass
print("\nSONUÇ:", "TAMAM" if not fails else "HATA: " + ", ".join(fails))
sys.exit(1 if fails else 0)
