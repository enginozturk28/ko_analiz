# -*- coding: utf-8 -*-
"""'Mesaj kutusu izlenemiyor' uyarısı (4.17). Dosyalara dokunmaz (teşhis karesi kaydı kapatılır).
1) sayaç mantığı sanal saatle; 2) oyundan kaydedilmiş GERÇEK karelerle: sağlıklı dizi uyarı vermez; aynı dizinin üst
yarısı oyun zeminiyle (8 satırlık küçük kutu) ya da beceri penceresiyle (üstü örtülü kutu) kaplanınca uyarı verir."""
import os, sys, glob, time as _time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))
import cv2, numpy as np
import core, tracker, itemdb, detectors

fails = []


def check(name, ok, extra=""):
    print(("  TAMAM  " if ok else "  HATA   ") + name + (" · " + str(extra) if extra else ""))
    if not ok:
        fails.append(name)


class Clock(object):
    """tracker modülünün 'time'ı: sanal saat (diğer işlevler gerçek time modülünden)."""
    def __init__(self):
        self.t = 1.8e9

    def time(self):
        return self.t

    def __getattr__(self, k):
        return getattr(_time, k)


clock = Clock()
tracker.time = clock
KAYIT = tracker.Tracker._save_giveup                            # asıl kayıt işlevi (3. bölüm geçici klasörde dener)
tracker.Tracker._save_giveup = lambda self, a, b: None          # teşhis PNG'si yazma


def make(**over):
    cfg = dict(core.DEFAULT_CONFIG)
    cfg.update(main_name="PressNova", shots_enabled=False, cost_enabled=False, inv_enabled=False)
    cfg.update(over)
    ev = []
    db = itemdb.ItemDB()
    db.set("Iron Impact", 1500000, valuable=True)
    tr = tracker.Tracker(cfg, lambda k, t, l="info": ev.append((k, l, t)), db)
    return tr, ev


print("1) sayaç mantığı")
check("varsayılan ayarda uyarı açık", core.DEFAULT_CONFIG.get("alarm_read") is True)
tr, ev = make()
g = 0
for dt in (0, 1500, 3000, 5000, 9000):                    # seyrek vazgeçmeler: sağlıklı oturum (7,5 saatte 8 gibi)
    clock.t += dt
    g += 1
    tr._read_health(g, clock.t)
check("seyrek vazgeçme uyarı vermez", not tr.state["read"] and not ev and tr.read_bad_seconds() == 0, ev)
clock.t += 600
t0 = clock.t
for i in range(2):                                        # 2 vazgeçme: henüz değil
    clock.t += 10
    g += 1
    tr._read_health(g, clock.t)
check("kısa sürede 2 vazgeçme: henüz uyarı yok", not tr.state["read"] and not ev)
clock.t += 10
g += 1
tr._read_health(g, clock.t)
check("3. vazgeçmede uyarı (alarm düzeyi, tür 'okuma')", tr.state["read"] and len(ev) == 1 and ev[0][0] == "okuma" and ev[0][1] == "alarm"
      and "İZLENEMİYOR" in ev[0][2], ev)
check("süren uyarılar listesinde", "Mesaj kutusu izlenemiyor" in tr.active_alarms(), tr.active_alarms())
for i in range(57):                                       # sorun ~10 dk sürer; uyarı yinelenmez
    clock.t += 10
    g += 1
    tr._read_health(g, clock.t)
check("sorun sürerken uyarı yinelenmez", len(ev) == 1 and tr.state["read"])
check("izlenemeyen süre birikiyor (~10 dk)", 570 <= tr.read_bad_seconds() <= 600, tr.read_bad_seconds())
check("anlık görüntüde süre ve durum var", tr.snapshot()["read_bad_sec"] >= 570 and tr.snapshot()["state"]["read"] is True)
clock.t += 100
tr._read_health(g, clock.t)
check("son vazgeçmeden 100 sn sonra: hâlâ sorun", tr.state["read"])
clock.t += 85
tr._read_health(g, clock.t)
check("180 sn sorunsuz: 'yeniden izlenebiliyor' (bilgi)", not tr.state["read"] and len(ev) == 2 and ev[1][1] == "info"
      and "yeniden izlenebiliyor" in ev[1][2] and "10 dk" in ev[1][2], ev[-1])
check("uyarı listesinden çıktı; toplam süre korunuyor", "Mesaj kutusu izlenemiyor" not in tr.active_alarms()
      and 570 <= tr.read_bad_seconds() <= 600)
s = tr.snapshot()
notes = "\n".join(core.report_notes(s)) if hasattr(core, "report_notes") else ""
rep = core.build_report(s)
txt = rep if isinstance(rep, str) else "\n".join(str(x) for x in rep) if isinstance(rep, (list, tuple)) else str(rep)
check("raporda not ve olaylar var", "İZLENEMEDİ" in txt and "MESAJ KUTUSU İZLENEMİYOR" in txt and "yeniden izlenebiliyor" in txt,
      [l for l in txt.splitlines() if "zlene" in l][:4])
clock.t += 400                                            # ikinci dönem: süreler toplanır
for i in range(4):
    clock.t += 20
    g += 1
    tr._read_health(g, clock.t)
clock.t += 190
tr._read_health(g, clock.t)
check("ikinci sorun dönemi de bildirilir ve süreye eklenir", len(ev) == 4 and ev[2][1] == "alarm" and 620 <= tr.read_bad_seconds() <= 680,
      (len(ev), tr.read_bad_seconds()))

tr, ev = make(alarm_read=False)
g = 0
for i in range(5):
    clock.t += 10
    g += 1
    tr._read_health(g, clock.t)
check("ayar kapalıyken: olay 'bilgi' olarak yazılır, uyarı listesine girmez", tr.state["read"] and ev and ev[0][1] == "info"
      and "Mesaj kutusu izlenemiyor" not in tr.active_alarms(), ev)

print("2) gerçek kareler (okuyucunun kendisiyle; OCR yerine sahte metin)")
core.prep_for_ocr = lambda bgr, scale=3: bgr
core.ocr_lines = lambda imgs: ["x"] * len(imgs)
core.ocr_text = lambda *a, **k: ""
files = sorted(glob.glob(os.path.join(HERE, "veri", "mesaj_kutusu_1", "0*.png")))
# Örtü kareleri yerel test verisindedir (testler/veri/hizalama, depo dışı). 4.18'e kadar uygulamanın KENDİ teşhis
# klasöründen (Raporlar/teshis_hizalama) adıyla okunuyordu: uygulama yalnızca son 20 olayı sakladığı için dosyalar
# zamanla silindi ve bu bölüm sessizce atlanmaya başladı.
D = os.path.join(HERE, "veri", "hizalama")


def _kare(ad):
    p = os.path.join(D, ad)
    return cv2.imread(p) if os.path.exists(p) else None


world = _kare("dar_kutu.png")          # 8 satırlık kutu: üst yarı oyun zemini (29.11.2026 17:57 olayı)
book = _kare("ortulu_kutu.png")        # beceri penceresi kutunun üstünü örtüyor (29.11.2026 18:12 olayı)


def replay(cover, step=0.41, every=1):
    """every: her kaç karede bir kare işlenir (2-3 = kutunun kareden kareye 2-3 kat hızlı kaydığı yoğun an)."""
    tr, ev = make()
    frames = 0
    for f in files[::every]:
        im = cv2.imread(f)
        if cover is not None:
            src, h = cover
            w = min(im.shape[1], src.shape[1])
            if src is world and frames % 2:                # zemin kareden kareye oynar (kamera / efektler)
                im[:h, :w] = src[:h, :w][:, ::-1]
            else:
                im[:h, :w] = src[:h, :w]
            im[:h, w:] = im[:h, w - 1:w]
        clock.t += step
        tr.process_log(im)
        frames += 1
    return tr, ev, frames


if len(files) < 100 or world is None or book is None:
    print("  (gerçek kareler bulunamadı: bu bölüm atlandı)")
else:
    tr, ev, n = replay(None)
    st = tr.log_reader.stats
    check("sağlıklı gerçek dizi (%d kare, 16 satırlık kutu): uyarı yok" % n, not tr.state["read"] and not [e for e in ev if e[0] == "okuma"]
          and tr.read_bad_seconds() == 0, "vazgeçilen %d · hizalanamayan %d" % (st["giveup"], st["align_fail"]))
    print("  --- kutunun görünen kısmı ve kayma hızına göre (vazgeçilen / hizalanamayan / uyarı):")
    res = {}
    for name, cover in (("16 satır (tam kutu)", None), ("8 satır (üstte oyun zemini)", (world, 130)), ("6 satır (beceri penceresi)", (book, 150))):
        for every in (1, 2, 3):
            tr, ev, n = replay(cover, every=every)
            st = tr.log_reader.stats
            al = [e for e in ev if e[0] == "okuma" and e[1] == "alarm"]
            res[(name, every)] = (st["giveup"], bool(al))
            print("      %-30s hız x%d: %3d kare · vazgeçilen %2d · hizalanamayan %3d · uyarı %s" % (
                name, every, n, st["giveup"], st["align_fail"], "VAR" if al else "yok"))
    check("tam kutu, yoğun anda da (x3) izlenebiliyor: uyarı yok", not any(res[("16 satır (tam kutu)", k)][1] for k in (1, 2, 3)))
    check("küçük kutu yoğun anda (x2, x3) izlenemiyor: uyarı verir", res[("8 satır (üstte oyun zemini)", 3)][1] and res[("8 satır (üstte oyun zemini)", 2)][1])
    check("uyarı yalnızca vazgeçme varsa gelir (durağan örtüde okuyucu izleyebiliyorsa uyarı yok)",
          all(al == (g >= 3) or g in (1, 2, 3) for g, al in res.values()), res)

print("3) 4.22: uyarı okuma yeniden yürüyünce çabuk kalkar; seyrek kayıp da bildirilir")


def uyar(tr, g):
    """Üç vazgeçmeyle uyarıyı başlatır; yeni sayaç değerini döndürür."""
    for _ in range(3):
        clock.t += 10
        g += 1
        tr.log_reader.stats["align_fail"] += 4               # (her vazgeçme dört hizalanamayan karedir)
        tr._read_health(g, clock.t)
    return g


tr, ev = make()
g = uyar(tr, 0)
check("uyarı başladı", tr.state["read"] and len(ev) == 1)
check("okuma henüz yürümüyor: 'düzeliyor' denmez", not tr.read_recovering(clock.t) and tr.snapshot()["read_rec"] is False)
clock.t += 20
tr.log_reader.stats["scroll"] += 3                        # pencere kapandı: kutu kayıyor, hizalanıyor
tr._read_health(g, clock.t)
check("20 sn sonra, okuma yürüyor: uyarı sürüyor ama 'düzeliyor' görünür", tr.state["read"] and tr.read_recovering(clock.t)
      and tr.snapshot()["read_rec"] is True)
clock.t += 20
tr.log_reader.stats["scroll"] += 9
tr._read_health(g, clock.t)
check("40 sn: henüz erken (45 sn dolmadı)", tr.state["read"])
clock.t += 6
tr._read_health(g, clock.t)
check("46 sn sorunsuz ve okuma yürüyor: uyarı kalkar (eskiden 180 sn bekliyordu)", not tr.state["read"] and len(ev) == 2
      and "yeniden izlenebiliyor" in ev[1][2] and not tr.read_recovering(clock.t), ev[-1])
g = uyar(tr, g)
clock.t += 60
tr.log_reader.stats["scroll"] += 20
tr.log_reader.stats["align_fail"] += 1                    # arada bir hizalama hatası: sorun tam bitmemiş
tr._read_health(g, clock.t)
check("kutu kayıyor ama arada hizalama hatası var: çabuk kalkmaz, 'düzeliyor' denmez", tr.state["read"] and not tr.read_recovering(clock.t))
clock.t += 125
tr._read_health(g, clock.t)
check("... eski kural geçerli: son vazgeçmeden 180 sn sonra kalkar", not tr.state["read"] and len(ev) == 4, ev[-1])
g = uyar(tr, g)
clock.t += 100                                            # kutu hâlâ örtülü ya da akış durdu: kayma yok
tr._read_health(g, clock.t)
check("kayma yokken (örtülü kutu / duran akış) 100 sn'de kalkmaz", tr.state["read"])
clock.t += 85
tr._read_health(g, clock.t)
check("... 180 sn sonra kalkar", not tr.state["read"])

tr, ev = make()
g = 0
for i in range(3):                                        # 10 dakikada bir vazgeçme: 3 dakikada 3 eşiğine hiç varmaz
    clock.t += 600
    g += 1
    tr._read_health(g, clock.t)
check("saatte 3 vazgeçme: sessiz (tek tük vazgeçme olağandır)", not ev and tr.read_slow(clock.t) == 0 and tr.snapshot()["read_slow"] == 0, ev)
clock.t += 600
g += 1
tr._read_health(g, clock.t)
check("bir saatte 4. vazgeçme: uyarı düzeyinde bir olay yazılır (ses / arama yok), 'izlenemiyor' durumu başlamaz",
      len(ev) == 1 and ev[0][0] == "okuma" and ev[0][1] == "warn" and "son bir saatte 4 kez" in ev[0][2] and "teshis_hizalama" in ev[0][2]
      and not tr.state["read"], ev)
check("arayüz göstergesi: son bir saatte 4 kez", tr.read_slow(clock.t) == 4 and tr.snapshot()["read_slow"] == 4)
for i in range(3):
    clock.t += 300
    g += 1
    tr._read_health(g, clock.t)
check("kayıp sürerken not yinelenmez (saatte en çok bir)", len(ev) == 1 and tr.read_slow(clock.t) >= 4, ev)
clock.t += 3000
for i in range(5):
    clock.t += 500
    g += 1
    tr._read_health(g, clock.t)
check("bir saat sonra hâlâ sürüyorsa yeniden haber verilir", len(ev) == 2 and ev[1][1] == "warn", ev)
clock.t += 4000
tr._read_health(g, clock.t)
check("bir saat vazgeçme olmayınca gösterge söner", tr.read_slow(clock.t) == 0)
tr, ev = make(alarm_read=False)
g = 0
for i in range(4):
    clock.t += 600
    g += 1
    tr._read_health(g, clock.t)
check("uyarı ayarı kapalıyken seyrek kayıp 'bilgi' olarak yazılır", len(ev) == 1 and ev[0][1] == "info", ev)

print("4) 4.22: teşhis — tur süreleri, vazgeçme anının kaydı, Kurulum'dan değişen bölge")
tr, ev = make()
for i in range(3):
    tr.note_tick(clock.t + i * 0.25, 0.2, [("yakalama", 6), ("log", 150), ("gold", 3)])
tr.note_tick(clock.t + 1.0, 2.4, [("yakalama", 5), ("log", 110), ("alert", 2210), ("diger", 2)])
tr.note_tick(clock.t + 3.4, 0.21, [("yakalama", 5), ("log", 190)])
ts = tr.tick_summary()
check("tur özeti: sayı, yavaş tur, en uzun tur ve o turun en uzun işi", ts["sayi"] == 5 and ts["yavas"] == 1 and ts["en_uzun_ms"] == 2400
      and ts["en_uzun_is"] == "alert" and ts["son_yavas"][1:] == [2400, "alert"], ts)
check("son turlar saklanır (an, süre, en uzun iş, onun süresi)", len(tr.ticks) == 5 and tr.ticks[-2][1:] == (2400, "alert", 2210), list(tr.ticks)[-2:])
tr.note_tick(clock.t + 4.0, 0.3, [])
check("işsiz tur (görüntü alınamadı) da kaydedilir", tr.ticks[-1][1:] == (300, "", 0))
sd = tr.status_dict(True)
check("durum dosyasında tur özeti, son saatteki vazgeçme, bölge ve ölçek var", sd.get("tur", {}).get("yavas") == 1 and sd.get("vazgecme_son_saat") == 0
      and "bolge_log" in sd and "arayuz_olcegi" in sd and "scroll" in sd["log_okuma"], {k: sd.get(k) for k in ("tur", "vazgecme_son_saat")})

import tempfile, json, shutil
tmp = tempfile.mkdtemp(prefix="kt_test_ğü_")              # (Türkçe harfli klasör: cv2.imwrite orada sessizce yazmaz)
app0 = core.APP_DIR
core.APP_DIR = tmp
try:
    d = os.path.join(tmp, "Raporlar", "teshis_hizalama")
    os.makedirs(d)
    for i in range(24):                                   # eski olaylar: 4.21 biçimi (iki PNG) ve 4.22 biçimi karışık
        st_ = "202611%02d_120000" % (i + 1)
        for ek in ("_once.png", "_simdi.png") + (("_film.png", "_bilgi.json") if i % 2 else ()):
            open(os.path.join(d, st_ + ek), "wb").close()
    open(os.path.join(d, "notlar.txt"), "wb").close()     # damgasız dosyaya dokunulmaz
    kare = lambda v, w=414: np.full((272, w, 3), v, np.uint8)
    t0 = _time.time()
    tr.log_reader.trace.clear()
    for i, (durum, kayma, yeni) in enumerate((("ok", 2, 2), ("ok", 0, 0), ("ok", 3, 3), ("hizasiz", None, 0), ("hizasiz", None, 0),
                                               ("hizasiz", None, 0), ("vazgec", None, 0))):
        tr.log_reader.trace.append((t0 - 3.0 + 0.5 * i, kare(10 + i, 414 if i else 400), durum, kayma, 17, yeni))
    tr._giveup_t = 0.0
    real_time, tracker.time = tracker.time, _time          # dosya damgası gerçek saatle
    try:
        KAYIT(tr, kare(1), kare(2))
        KAYIT(tr, kare(3), kare(4))                       # aynı dakikada ikinci olay yazılmaz
    finally:
        tracker.time = real_time
    files = sorted(os.listdir(d))
    yeni = sorted(f for f in files if not f.startswith("202611") and f != "notlar.txt")
    check("vazgeçmede dört dosya yazılır: önce / şimdi / film / bilgi (dakikada en çok bir olay)", len(yeni) == 4
          and [f[15:] for f in yeni] == ["_bilgi.json", "_film.png", "_once.png", "_simdi.png"], yeni)
    damgalar = sorted(set(f[:15] for f in files if f != "notlar.txt"))
    check("en çok %d olay saklanır; eskiler bütün dosyalarıyla silinir, damgasız dosyaya dokunulmaz" % tr.GIVEUP_KEEP,
          len(damgalar) == tr.GIVEUP_KEEP and damgalar[0] == "20261106_120000" and "notlar.txt" in files
          and not [f for f in files if f.startswith("20261105")], (len(damgalar), damgalar[:2]))
    film = cv2.imdecode(np.fromfile(os.path.join(d, [f for f in yeni if f.endswith("_film.png")][0]), np.uint8), cv2.IMREAD_COLOR)
    info = json.load(open(os.path.join(d, [f for f in yeni if f.endswith("_bilgi.json")][0]), encoding="utf-8"))
    check("film: son kareler alt alta, aralarında ayraç (Türkçe harfli klasörde de yazılır)", film is not None
          and film.shape[:2] == (7 * 272 + 6 * tr.FILM_SEP, 414) and int(film[0, 0, 0]) == 10 and int(film[-1, 0, 0]) == 16
          and tuple(int(v) for v in film[272, 0]) == (255, 0, 255), None if film is None else film.shape)
    k_ = info.get("kareler", [])
    check("bilgi: her karenin anı (vazgeçmeye göre sn), kararı, kayması ve boyutu", len(k_) == 7 and k_[0]["durum"] == "ok" and k_[0]["kayma"] == 2
          and k_[-1]["durum"] == "vazgec" and k_[0]["genislik"] == 400 and k_[0]["dt"] < k_[-1]["dt"] <= 0.5 and k_[3]["dt"] - k_[2]["dt"] == 0.5, k_[:2])
    check("bilgi: işçinin son turları ve özeti, bölge, ölçek, sürüm, okuyucu sayaçları", len(info.get("turlar", [])) == 6
          and info["turlar"][3]["is"] == "alert" and info["turlar"][3]["ms"] == 2400 and info["tur_ozeti"]["yavas"] == 1
          and info["surum"] == core.VERSION and "bolge" in info and "giveup" in info["okuyucu"], {k: info.get(k) for k in ("surum", "bolge")})
finally:
    core.APP_DIR = app0
    shutil.rmtree(tmp, ignore_errors=True)

tr, ev = make()
cagri = []
tr.log_reader.reset = lambda grid=False: cagri.append(("log", grid))
tr.chat_reader.reset = lambda grid=False: cagri.append(("chat", grid))
tr.regions_changed(["log", "chat", "party_hp"])
check("Kurulum'dan değişen bölge: yalnızca okuyuculu bölgeler işaretlenir", tr._reader_reset == {"log", "chat"}, tr._reader_reset)
bos = np.zeros((60, 200, 3), np.uint8)
tr.process_log(bos)
check("mesaj kutusu okuyucusu bir sonraki okumada sıfırlanır (ızgarasıyla); sohbet okuyucusu kendi sırasını bekler",
      cagri == [("log", True)] and tr._reader_reset == {"chat"}, cagri)
tr.process_chat(bos)
tr.process_log(bos)
tr.process_chat(bos)
check("her okuyucu yalnızca bir kez sıfırlanır", cagri == [("log", True), ("chat", True)] and not tr._reader_reset, cagri)
tr.regions_changed([])
check("bölge değişmediyse hiçbir şey işaretlenmez", not tr._reader_reset)

if len(files_gercek := sorted(glob.glob(os.path.join(HERE, "veri", "mesaj_kutusu_1", "0*.png")))) >= 100:
    tr, ev = make()
    for f in files_gercek[:60]:
        clock.t += 0.41
        tr.process_log(cv2.imread(f))
    izz = list(tr.log_reader.trace)
    check("gerçek karelerle: okuyucu son %d okumayı saklar (kare, durum, kayma), kayan kareler sayılır" % tr.log_reader.TRACE_N,
          len(izz) == tr.log_reader.TRACE_N and all(e[2] in ("ok", "ilk", "atla", "hizasiz", "vazgec") for e in izz)
          and all(e[1].shape[0] > 100 for e in izz) and tr.log_reader.stats["scroll"] >= 5
          and all(izz[i][0] <= izz[i + 1][0] for i in range(len(izz) - 1)), (len(izz), tr.log_reader.stats["scroll"]))
else:
    print("  (gerçek kareler bulunamadı: okuyucu izi bölümü atlandı)")

print("\nSONUÇ:", "TAMAM" if not fails else "HATA (%d): %s" % (len(fails), "; ".join(fails)))
sys.exit(1 if fails else 0)
