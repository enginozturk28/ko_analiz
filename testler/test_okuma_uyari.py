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

print("\nSONUÇ:", "TAMAM" if not fails else "HATA (%d): %s" % (len(fails), "; ".join(fails)))
sys.exit(1 if fails else 0)
