# -*- coding: utf-8 -*-
"""Oturuma kaldığı yerden devam (4.17). Motor geçici bir klasörde kurulur; kullanıcının dosyalarına, çalışan uygulamaya,
oyuna, Telegram'a ve pazara dokunulmaz (oyun karesi ve işçi taklit edilir).
1) takipçi: kaydet -> yükle sonrası sayılar birebir; ara verilen süre duraklatma; duraklatılmışken kayıt
2) motor: çökme sonrası kurtarma (raporla ve bitir / devam et), kapat-aç-devam et, Geçmiş'te tek kayıt, yeni oturum
3) güvenlik ve dayanıklılık: bozuk / yabancı dosya, sürüm uyuşmazlığı; hız"""
import os, sys, time as _time, shutil, tempfile, pickle, json
sys.dont_write_bytecode = True
SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
TMP = os.path.join(tempfile.gettempdir(), "ko_takip_sinama_devam")
shutil.rmtree(TMP, ignore_errors=True)
os.makedirs(os.path.join(TMP, "Raporlar"), exist_ok=True)

import numpy as np
import core, tracker, itemdb, market
import runtime as kt

cfg = dict(core.DEFAULT_CONFIG)
cfg.update(tg_enabled=False, tg_token="", tg_chat="", tray_enabled=False, update_check=False, status_file=False, market_auto=False,
           autostart=False, shots_enabled=False, shots_valuable=False, market_api_key="", mini_start=False, kucuk_start=False,
           call_enabled=False, main_name="PressNova", party_names="PressBoss,SamGG,PressDreas", spot="Dark Knight", alarm_sound=False)
for name in ("CFG_PATH", "ITEMS_PATH", "HISTORY_PATH", "STATUS_PATH", "ERR_LOG", "CAPTURE_DIAG_PATH"):
    setattr(kt, name, os.path.join(TMP, os.path.basename(getattr(kt, name))))
kt.APP_DIR = TMP
kt.REPORT_DIR = os.path.join(TMP, "Raporlar")
kt.SHOT_DIR = os.path.join(TMP, "Raporlar", "Goruntuler")
core.save_config(kt.CFG_PATH, cfg)
kt.set_autostart = lambda on: True
market._get = lambda *a, **k: (_ for _ in ()).throw(AssertionError("pazara istek atılmamalı"))
seed = itemdb.ItemDB(kt.ITEMS_PATH)
seed.set("Iron Impact", 1500000, valuable=True, user=True)
seed.set("Wings of Harpy", 0, user=True)
seed.set("Potion of Soul", 5000, track=True, user=True)
seed.set("Mirage Dagger", 250000, user=True)
seed.save()

import engine
engine.DIAG_PATH = os.path.join(TMP, "arayuz_teshis.txt")
RESUME = os.path.join(TMP, "oturum_devam.dat")
fails = []


def check(name, ok, extra=""):
    print(("  TAMAM  " if ok else "  HATA   ") + name + (" · " + str(extra)[:300] if extra != "" else ""))
    if not ok:
        fails.append(name)


class Clock(object):
    def __init__(self):
        self.t = _time.time()

    def time(self):
        return self.t

    def __getattr__(self, k):
        return getattr(_time, k)


clock = Clock()
tracker.time = clock
tracker.Tracker._save_giveup = lambda self, a, b: None
LINES = ["Picked up 1,018 Coins.", "SamGG got Wings of Harpy", "PressBoss got Potion of Soul", "Picked up 968 Coins.",
         "PressDreas got Wings of Harpy", "Picked up Potion of Soul", "PressNova got Potion of Soul", "SamGG got Mirage Dagger",
         "PressBoss got Blessed Enchant Scroll(INT)", "Picked up 1,228 Coins.", "PressDreas got Iron Impact"]


def feed(tr, n, step=7.0):
    for i in range(n):
        clock.t += step
        tr.handle_line(LINES[i % len(LINES)])
    tr._flush_pending(clock.t + 99)


def view(tr):
    s = tr.snapshot()
    return {"coins": s["coins"], "lines": s["coin_lines"], "items": {w: dict(c) for w, c in s["items"].items() if c},
            "value": dict(s["value"]), "value_me": s["value_me"], "value_total": s["value_total"], "main": s["main"],
            "unknown": sorted(s["unknown"]), "drops": [tuple(d) for d in s["drops"]], "started": s["started"],
            "mobs": s["mobs"], "hourly": s.get("hourly_split"), "track": s.get("track"), "coin_est": s.get("coin_est")}


def roundtrip(st):
    """Dosyaya yazılıp okunmuş gibi: motorun yalınlaştırması + pickle + kısıtlı okuyucu."""
    import io
    return engine._PlainUnpickler(io.BytesIO(pickle.dumps(engine._plain(st), protocol=4))).load()


print("1) takipçi: kaydet -> yükle")
db = itemdb.ItemDB.load(kt.ITEMS_PATH)
A = tracker.Tracker(dict(cfg), lambda *a, **k: None, db.copy())
with A.lock:
    A.party_now, A.ref = 4, 4
feed(A, 400)
d = [x for x in A.snapshot()["drops"] if x[2] == "Iron Impact"][0]
A.set_grade(d[0], d[1], "Iron Impact", 7)
A.pause(); clock.t += 300; A.resume()                       # oturum içinde 5 dk duraklatma
feed(A, 200)
A._read_health(A._giveup_n + 3, clock.t)                    # bir okuma sorunu dönemi (süresi korunmalı)
clock.t += 200; A._read_health(A._giveup_n + 1, clock.t); clock.t += 200; A._read_health(A._giveup_n, clock.t)
va, act_a, ev_a = view(A), A.active_seconds(), len(A.events)
st = roundtrip(A.dump_state())
check("kayıt yalnızca yalın türlerden oluşuyor (kısıtlı okuyucu kabul ediyor)", isinstance(st, dict) and st["v"] == tracker.Tracker.STATE_V)
clock.t += 1800                                             # uygulama 30 dk kapalı
B = tracker.Tracker(dict(cfg), lambda *a, **k: None, db.copy())
gap = B.load_state(st)
vb = view(B)
check("ara verilen süre ~30 dk", 1795 <= gap <= 1805, gap)
check("coin, satır, mob aynı", (vb["coins"], vb["lines"], vb["mobs"]) == (va["coins"], va["lines"], va["mobs"]), (vb["coins"], va["coins"]))
check("kişi bazında eşyalar aynı (+ seviyesi işaretli drop dahil)", vb["items"] == va["items"] and any("Iron Impact (+7)" in c for c in vb["items"].values()),
      [k for k in va["items"] if va["items"][k] != vb["items"].get(k)])
check("değerler aynı (senin / parti / kişi başı)", vb["value"] == va["value"] and vb["value_me"] == va["value_me"] and vb["value_total"] == va["value_total"])
check("ana karakter, listede olmayan eşyalar, tahmini coin aynı", vb["main"] == va["main"] and vb["unknown"] == va["unknown"] and vb["coin_est"] == va["coin_est"],
      (vb["main"], vb["unknown"]))
check("drop akışı ve saatlik döküm aynı", vb["drops"] == va["drops"] and vb["hourly"] == va["hourly"] and vb["track"] == va["track"])
check("oturumun başlangıcı aynı (Geçmiş kimliği değişmez)", vb["started"] == va["started"])
check("etkin süre kesintisiz: 30 dk'lık ara süreye katılmadı", abs(B.active_seconds() - act_a) <= 1, (B.active_seconds(), act_a))
check("olaylar korundu + 'devam ediliyor' satırı", len(B.events) == ev_a + 1 and "devam ediliyor" in B.events[-1][2] and "30 dk" in B.events[-1][2], B.events[-1])
check("okuma sorunu süresi korundu", abs(B.read_bad_seconds() - A.read_bad_seconds()) < 1 and B.read_bad_seconds() > 100, B.read_bad_seconds())
feed(B, 110)
feed(A, 110, step=0.0)                                      # aynı satırlar A'ya da (karşılaştırma için; saat ilerlemeden)
va2, vb2 = view(A), view(B)
check("devam eden oturumda yeni satırlar üstüne ekleniyor", vb2["coins"] == va2["coins"] and vb2["items"] == va2["items"] and vb2["coins"] > va["coins"],
      (vb2["coins"], va2["coins"]))
check("aynı ad aynı kişide toplanıyor (yeni 'kişi' açılmadı)", sorted(vb2["items"]) == sorted(va["items"]), sorted(vb2["items"]))

print("   duraklatılmışken kaydedilen oturum")
C = tracker.Tracker(dict(cfg), lambda *a, **k: None, db.copy())
feed(C, 100)
act_c = C.active_seconds()
C.pause(); clock.t += 100
st = roundtrip(C.dump_state())
clock.t += 400
D = tracker.Tracker(dict(cfg), lambda *a, **k: None, db.copy())
gap = D.load_state(st)
check("duraklatma anından beri geçen süre (500 sn) sayılmadı; oturum çalışır durumda", 495 <= gap <= 505 and abs(D.active_seconds() - act_c) <= 1 and not D.paused,
      (gap, D.active_seconds(), act_c))

print("2) motor: çökme, kurtarma, devam")


class FakeWorker(object):
    last_frame = None

    def __init__(self, cfg_, q, db_):
        self.tracker = tracker.Tracker(cfg_, lambda k, t, l="info": q.put((k, t, l)), db_)
        with self.tracker.lock:
            self.tracker.party_now, self.tracker.ref = 4, 4

    def start(self):
        pass

    def stop(self):
        pass

    def join(self, timeout=None):
        pass


kt.Worker = FakeWorker
kt.grab_game = lambda c: (np.zeros((1080, 1920, 3), np.uint8), "", "pencere", True)
core.tesseract_version = lambda: "sinama"
engines = []


def new_engine():
    e = engine.Engine()
    engines.append(e)
    return e


def hist():
    return json.load(open(kt.HISTORY_PATH, encoding="utf-8")) if os.path.exists(kt.HISTORY_PATH) else []


E1 = new_engine()
check("ilk açılışta devam edilecek oturum yok", E1.resume_info() is None and not os.path.exists(RESUME))
ok, msg = E1.start()
check("takip başladı (taklit oyun)", ok, msg)
tr = E1.worker.tracker
feed(tr, 300)
E1._resume_write(tr.dump_state(), tr.snapshot())            # (dakikada bir yapılan kayıt)
v1, act1, sid = view(tr), tr.active_seconds(), itemdb.session_from_snapshot(tr.snapshot(), "", "")["id"]
feed(tr, 20)                                                # son kayıttan sonra gelen satırlar çökmede kaybolur
check("takip sürerken devam önerilmez; kayıt dosyası yazıldı", E1.resume_info() is None and os.path.exists(RESUME))
E1.worker = None                                            # --- uygulama çöktü / zorla kapatıldı (rapor yok, geçmiş yok)
E1.quit_ev.set()
check("çökmede Geçmiş'e bir şey yazılmamıştı", len(hist()) == 0)

clock.t += 600
E2 = new_engine()
r = E2.resume_info()
check("yeniden açılışta yarım kalan oturum bulundu", r and r["how"] == "run" and r["done"] is False and r["spot"] == "Dark Knight" and r["dur"] == act1
      and r["value"] == v1["value_me"], r)
st2 = E2.state("sinama")
check("arayüz durumunda 'resume' var", st2.get("resume") and st2["resume"]["done"] is False and st2["running"] is False)
ok, msg = E2.start(resume=True)
tr2 = E2.worker.tracker if E2.worker else None
check("kaldığı yerden devam edildi (son kayıttan beri ~12 dk)", ok and tr2 is not None and "devam" in msg and "12 dk" in msg, msg)
v2 = view(tr2)
check("devam eden oturum son kayıttaki sayılarla başladı", v2["coins"] == v1["coins"] and v2["items"] == v1["items"] and abs(tr2.active_seconds() - act1) <= 1,
      (v2["coins"], v1["coins"], tr2.active_seconds(), act1))
check("takip sürerken devam önerisi kalktı", E2.resume_info() is None and E2.state("sinama").get("resume") is None)
feed(tr2, 150)
v2b, act2 = view(tr2), tr2.active_seconds()
rep = E2.stop()
h = hist()
check("durdurunca Geçmiş'te TEK kayıt, aynı kimlikle, birleşik toplamlarla", len(h) == 1 and h[0]["id"] == sid and h[0]["coins"] == v2b["coins"]
      and abs(h[0]["duration"] - act2) <= 1 and h[0]["spot"] == "Dark Knight", [(x["id"], x["coins"], x["duration"]) for x in h])
check("rapor yazıldı ve 'devam ediliyor' olayı raporda", bool(rep) and "devam ediliyor" in rep and os.path.exists(h[0]["report"] + ".html"))
r = E2.resume_info()
check("durdurulan oturuma da devam edilebilir (how=stop)", r and r["how"] == "stop" and r["done"] is True, r)

print("   durdurulmuş oturuma devam -> yine tek kayıt")
clock.t += 120
ok, msg = E2.start(resume=True)
check("devam edince Geçmiş kaydı geçici olarak kalktı", ok and len(hist()) == 0, (ok, len(hist())))
feed(E2.worker.tracker, 50)
v3 = view(E2.worker.tracker)
E2.stop(how="quit")                                         # --- uygulama kapatılıyor
h = hist()
check("kapanışta yine tek kayıt (aynı kimlik), toplam büyüdü", len(h) == 1 and h[0]["id"] == sid and h[0]["coins"] == v3["coins"] > v2b["coins"])
E2.quit_ev.set()

print("   kapat -> aç -> devam et (güncelleme senaryosu)")
clock.t += 300
E3 = new_engine()
r = E3.resume_info()
check("açılışta 'son oturum' önerisi (how=quit, raporlanmış)", r and r["how"] == "quit" and r["done"] is True and r["coins"] == v3["coins"], r)
ok, msg = E3.start(resume=True)
feed(E3.worker.tracker, 40)
v4, act4 = view(E3.worker.tracker), E3.worker.tracker.active_seconds()
E3.stop()
h = hist()
check("Geçmiş'te hâlâ tek kayıt; 5 dk'lık kapalı süre oturuma katılmadı", len(h) == 1 and h[0]["id"] == sid and h[0]["coins"] == v4["coins"]
      and abs(h[0]["duration"] - act4) <= 1, [(x["id"], x["duration"]) for x in h])

print("   yarım kalan oturum varken YENİ oturum başlatılırsa: eski oturum kendiliğinden raporlanır")
E3.resume_drop()
ok, msg = E3.start()
tr5 = E3.worker.tracker
clock.t += 5
feed(tr5, 80)
E3._resume_write(tr5.dump_state(), tr5.snapshot())
v5 = view(tr5)
E3.worker = None
E3.quit_ev.set()
clock.t += 900
E4 = new_engine()
check("yarım kalan ikinci oturum bulundu", (E4.resume_info() or {}).get("done") is False)
ok, msg = E4.start()                                        # 'Takibi başlat' (devam değil)
h = hist()
check("eski oturum Geçmiş'e yazıldı (2 kayıt), kayıt dosyası temizlendi, yeni oturum boş başladı",
      ok and len(h) == 2 and h[1]["coins"] == v5["coins"] and view(E4.worker.tracker)["coins"] == 0, [(x["id"], x["coins"]) for x in h])
E4.stop()
check("yeni oturum da ayrı kayıt (3)", len(hist()) == 3)

print("   'Raporla ve bitir' ve 'Gerek yok'")
clock.t += 30
E4.start()
tr6 = E4.worker.tracker
clock.t += 5
feed(tr6, 60)
E4._resume_write(tr6.dump_state(), tr6.snapshot())
v6 = view(tr6)
E4.worker = None
E4.quit_ev.set()
clock.t += 60
E5 = new_engine()
rep = E5.resume_finish()
h = hist()
check("raporla ve bitir: Geçmiş'e yazıldı, rapor döndü, bitiş = son kayıt", bool(rep) and len(h) == 4 and h[-1]["coins"] == v6["coins"] and "oturum sürerken kapandı" in rep,
      [(x["id"], x["coins"]) for x in h])
r = E5.resume_info()
check("raporlandıktan sonra da devam edilebilir (how=crash)", r and r["done"] is True and r["how"] == "crash" and E5.state("sinama")["report"] is True, r)
E5.resume_drop()
check("'Gerek yok': öneri ve dosya kalktı; Geçmiş kaydı yerinde", E5.resume_info() is None and not os.path.exists(RESUME) and len(hist()) == 4)

print("3) dayanıklılık ve güvenlik")
open(RESUME, "wb").write(b"bozuk dosya \x00\x01\x02")
E6 = new_engine()
check("bozuk dosya: yok sayılır, uygulama açılır", E6.resume_info() is None)
MARK = os.path.join(TMP, "calisti.txt")


class Evil(object):
    def __reduce__(self):
        return (open, (MARK, "w"))


pickle.dump({"v": 1, "data": {}, "x": Evil()}, open(RESUME, "wb"), protocol=4)
E7 = new_engine()
check("dosyaya gömülü çağrı çalıştırılmaz (kısıtlı okuyucu reddeder)", E7.resume_info() is None and not os.path.exists(MARK))
pickle.dump({"v": 99, "data": {}, "saved": _time.time()}, open(RESUME, "wb"), protocol=4)
E8 = new_engine()
ok, msg = E8.start(resume=True)
check("başka biçim sürümü: yok sayılır; 'devam' isteği anlaşılır hatayla döner", E8.resume_info() is None and not ok and "bulunamadı" in msg, msg)
os.remove(RESUME)
# 24 saatten eski yarım kalan oturum: açılışta kendiliğinden raporlanır
clock.t += 30
E8.start()
tr9 = E8.worker.tracker
clock.t += 5
feed(tr9, 30)
st = engine._plain(tr9.dump_state())
st["saved"] = _time.time() - 30 * 3600
snap9 = tr9.snapshot()
E8._resume_write(st, snap9)
E8.worker = None
E8.quit_ev.set()
n0 = len(hist())
E9 = new_engine()
check("24 saatten eski yarım oturum: açılışta raporlanıp Geçmiş'e yazıldı, öneri yok", len(hist()) == n0 + 1 and E9.resume_info() is None and not os.path.exists(RESUME),
      (len(hist()), n0))

print("   hız: 12.000 droplu oturumun kaydı")
big = tracker.Tracker(dict(cfg), lambda *a, **k: None, db.copy())
with big.lock:
    big.party_now, big.ref = 4, 4
    for i in range(12000):
        big.drop_log.append((clock.t + i, ("p", "SamGG"), "Wings of Harpy"))
        big.items[("p", "SamGG")][("v", "Wings of Harpy")] += 1
    big._dirty()
t0 = _time.perf_counter()
E9._resume_write(big.dump_state(), big.snapshot())
dt = (_time.perf_counter() - t0) * 1000
check("kayıt hızlı (%.0f ms, dosya %d KB)" % (dt, os.path.getsize(RESUME) // 1024), dt < 400)
for e in engines:
    e.quit_ev.set()
err = os.path.join(TMP, "hata_kaydi.txt")
errs = open(err, encoding="utf-8").read() if os.path.exists(err) else ""
check("beklenmeyen hata kaydı yok (yalnızca bozuk dosya denemeleri)", errs.count("Traceback") <= 2 and "oturuma devam" not in errs, errs[-600:])

print("4) 5.3.1: yazma hatasında kayıp olmaz, 'filtresiz' işareti kesintide korunur")
import glob as _glob
for e in engines:
    e.worker = None
F1 = new_engine()
F1.resume_drop()
ok, msg = F1.start()
feed(F1.worker.tracker, 60)
F1.stop()
sidf = hist()[-1]["id"]
F1.history_flag(sidf, True)
ok, msg = F1.start(resume=True)
check("işaretli oturuma devam edildi; işaret kurtarma kaydında taşınıyor", ok and F1._nf_run is True
      and (F1._resume_read().get("engine") or {}).get("nf") is True, msg)
feed(F1.worker.tracker, 10)
F1._resume_write(F1.worker.tracker.dump_state(), F1.worker.tracker.snapshot())
F1.worker = None                                            # --- çökme: yeni süreç yalnızca diski görür
F1.quit_ev.set()
F2 = new_engine()
check("yeni süreçte işaret bellekte yok (yalnızca dosyada)", F2._nf_run is False and not [x for x in hist() if x["id"] == sidf])
r = F2.resume_finish()
rec = [x for x in hist() if x["id"] == sidf]
check("'Raporla ve bitir': aynı kimlikle TEK kayıt ve 'filtresiz' işareti duruyor", r is not None and len(rec) == 1 and rec[0].get("nf") is True, rec[:1])
ok, msg = F2.start(resume=True)                             # kesintiden sonra 'devam et' + olağan durdurma
feed(F2.worker.tracker, 5)
F2.stop()
rec = [x for x in hist() if x["id"] == sidf]
check("kesinti sonrası devam + durdur: yine tek kayıt, işaret duruyor", len(rec) == 1 and rec[0].get("nf") is True, rec[:1])
# işaret kaldırıldıktan sonra devam: kaldırma geri gelmez (işaretin kaynağı Geçmiş kaydı)
F2.history_flag(sidf, False)
ok, msg = F2.start(resume=True)
feed(F2.worker.tracker, 3)
F2.stop()
rec = [x for x in hist() if x["id"] == sidf]
check("işaret kaldırılıp devam edilirse işaret geri gelmez", len(rec) == 1 and not rec[0].get("nf"), rec[:1])
F2.resume_drop()
ok, msg = F2.start()
check("yeni (devam olmayan) oturum işaretsiz başlar", ok and F2._nf_run is False)
feed(F2.worker.tracker, 30)
F2._resume_write(F2.worker.tracker.dump_state(), F2.worker.tracker.snapshot())
F2.worker = None                                            # --- yarım oturum kaldı
F2.quit_ev.set()
F3 = new_engine()
n0 = len(hist())
gercek_save = itemdb.History.save
itemdb.History.save = lambda self: (_ for _ in ()).throw(OSError("deneme: geçmiş yazılamadı"))
olaylar, gercek_event = [], F3.event
F3.event = lambda text, *a, **k: (olaylar.append(str(text)), gercek_event(text, *a, **k))[1]
try:
    ok, msg = F3.start()                                    # 'Takibi başlat': yarım oturum raporlanamaz
finally:
    itemdb.History.save = gercek_save
aside = _glob.glob(os.path.join(TMP, "oturum_devam.kurtarma_*.dat"))
check("geçmiş yazılamadı: yarım oturumun kaydı SİLİNMEDİ, kenara alındı", len(aside) == 1 and os.path.getsize(aside[0]) > 500, aside)
st_a = engine._PlainUnpickler(open(aside[0], "rb")).load() if aside else {}
check("kenara alınan kayıt okunabilir bir oturum durumu", isinstance(st_a, dict) and isinstance(st_a.get("data"), dict))
check("raporlanamayan oturum bellekteki Geçmiş'te de yok (sonradan iki kez yazılmaz)", len(F3.history.sessions) == n0, (len(F3.history.sessions), n0))
check("kullanıcı uyarıldı; yeni takip başladı", ok and any("raporlanamadı" in t and "saklandı" in t for t in olaylar), olaylar[-3:])
F3.stop()
F3.resume_drop()
# 24 saatten eski yarım oturum: açılışta raporlanamazsa kayıt ve kart kalır
clock.t += 5                                                # (oturum kimliği başlangıç saniyesidir: öncekiyle çakışmasın)
ok, msg = F3.start()
feed(F3.worker.tracker, 20)
F3._resume_write(F3.worker.tracker.dump_state(), F3.worker.tracker.snapshot())
F3.worker = None
F3.quit_ev.set()
clock.t += 30 * 3600
gercek_time = engine.time
engine.time = clock
itemdb.History.save = lambda self: (_ for _ in ()).throw(OSError("deneme: geçmiş yazılamadı"))
try:
    F4 = new_engine()
finally:
    itemdb.History.save = gercek_save
check("eski yarım oturum açılışta raporlanamadı: kayıt dosyası ve 'devam' kartı duruyor", os.path.exists(RESUME) and (F4.resume_info() or {}).get("done") is False)
n1 = len(hist())
check("yazım düzelince 'Raporla ve bitir' oturumu Geçmiş'e yazar", F4.resume_finish() is not None and len(hist()) == n1 + 1, (n1, len(hist())))
engine.time = gercek_time
F4.resume_drop()
# tek yazım: aynı kimlikli kayıt yerine koyma bir kez diske yazar
sayac = []
itemdb.History.save = lambda self: (sayac.append(1), gercek_save(self))[1]
try:
    F4._hist_put(dict(hist()[-1]))
finally:
    itemdb.History.save = gercek_save
check("aynı kimlikli kaydı yenilemek TEK disk yazımı", len(sayac) == 1 and len(hist()) == n1 + 1, sayac)
# yazma hatası 'Kaydedildi' gibi görünmez
gercek_cfg = core.save_config
core.save_config = lambda *a, **k: (_ for _ in ()).throw(OSError("deneme: ayar yazılamadı"))
try:
    try:
        F4.save_config({"spots": "Deneme"})
        sonuc = "hata yok"
    except ValueError as ex:
        sonuc = str(ex)
finally:
    core.save_config = gercek_cfg
check("ayar yazılamazsa hata çağırana iletilir (arayüz 'Kaydedildi' demez)", "YAZILAMADI" in sonuc, sonuc)
gercek_isave = itemdb.ItemDB.save
itemdb.ItemDB.save = lambda self: (_ for _ in ()).throw(OSError("deneme: eşya yazılamadı"))
try:
    try:
        F4.item_save("Örnek eşya", "5k", "normal")
        sonuc = "hata yok"
    except ValueError as ex:
        sonuc = str(ex)
finally:
    itemdb.ItemDB.save = gercek_isave
check("eşya yazılamazsa hata çağırana iletilir", "YAZILAMADI" in sonuc, sonuc)
check("yazım düzelince aynı pencereden 'yeniden kaydet' çalışır (ad çakışması sayılmaz)", F4.item_save("Örnek eşya", "6k", "normal") == "Örnek eşya"
      and F4.itemdb.items["Örnek eşya"]["price"] == 6000 and F4._item_retry is None)
# ad çakışması
F4.item_save("Elma", "100", "normal", lv={"5": "900"})
F4.item_save("Armut", "50", "normal")
try:
    F4.item_save("Elma", "50", "normal", old="Armut")
    sonuc = "hata yok"
except ValueError as ex:
    sonuc = str(ex)
el = F4.itemdb.items.get("Elma") or {}
check("başka bir eşyanın adına çevirme engellenir; iki kayıt da değişmedi", "zaten listede" in sonuc and el.get("price") == 100
      and (el.get("lv") or {}).get("5") == 900 and F4.itemdb.items.get("Armut", {}).get("price") == 50, (sonuc[:60], el))
try:
    F4.item_save("Elma", "70", "normal")                    # 'yeni eşya' penceresinden var olan ad
    sonuc = "hata yok"
except ValueError as ex:
    sonuc = str(ex)
check("yeni eşya olarak var olan ad da üzerine yazmaz", "zaten listede" in sonuc and F4.itemdb.items["Elma"]["price"] == 100, sonuc[:60])
check("kendi adıyla düzenleme ve gerçek yeniden adlandırma çalışır", F4.item_save("Elma", "120", "normal", old="Elma") == "Elma"
      and F4.itemdb.items["Elma"]["price"] == 120 and (F4.itemdb.items["Elma"].get("lv") or {}).get("5") == 900
      and F4.item_save("Ayva", "50", "normal", old="Armut") == "Ayva" and "Armut" not in F4.itemdb.items)
# spot adı: büyük / küçük harf
hh = hist()
if len(hh) >= 2:
    F4.history.rename(hh[0]["id"], "Savage")
    yeni = F4.history_rename(hh[1]["id"], "savage")
    check("Geçmiş'te spot adı var olan yazıma çevrilir ('savage' -> 'Savage')", yeni == "Savage" and list(F4.history.by_spot()).count("Savage") == 1
          and "savage" not in F4.history.by_spot(), list(F4.history.by_spot()))
for e in engines:
    e.quit_ev.set()

print("\nSONUÇ:", "TAMAM" if not fails else "HATA (%d): %s" % (len(fails), "; ".join(fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
