# -*- coding: utf-8 -*-
"""İşçi döngüsü (runtime.Worker) GERÇEKTEN dönüyor mu? (4.22)

Öbür testler takipçiyi ve motoru parça parça dener; kareleri alıp işleri sırayla çalıştıran döngünün kendisi hiçbir
testte dönmüyordu. Burada oyun yerine kayıttan kareler okunur (KT_REPLAY); ayar, durum ve rapor yolları geçici klasöre
çevrilir. Çalışan uygulamaya, oyuna ve kişisel dosyalara dokunulmaz; OCR çağrılmaz.
1) döngü döner, hata vermez; tur süreleri ve en uzun süren iş kaydedilir (teşhis), durum dosyasına yazılır
2) takip sürerken mesaj kutusu bölgesi kutunun gerçek köşesine oturur: ayara yazılır, olay bildirilir, okuyucu sıfırlanır
3) Kurulum'dan kaydedilen bölge okuyucuya bildirilir (engine.save_regions -> Tracker.regions_changed)"""
import os, sys, time, json, queue, types, shutil, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import numpy as np, cv2

s = Sayac()
if ortak.yazi_tipi(13) is None:
    s.atla("ekran yazı tipi bulunamadı (Tahoma / Arial): yapay mesaj kutusu çizilemiyor")
    s.bitir()
TMP = ortak.gecici_klasor("kt_isci_")
import core, tracker, itemdb, autodetect as ad
import runtime as kt

core.APP_DIR = TMP                                   # takipçinin kendi yazdıkları (teşhis kareleri) da geçici klasöre
tracker.SHOT_DIR = os.path.join(TMP, "Raporlar", "Goruntuler")
core.ocr_text = lambda *a, **k: ""                   # ekran ortası / ad satırı: OCR yok
core.ocr_lines = lambda imgs: [""] * len(imgs)
ad._words = lambda img, scale=3: []
# (5.0) Olağan denetim aralığı testin süresinden UZUN tutulur: bölgeyi yalnızca takibin ilk turlarındaki hızlı denetim
# düzeltebilir (bkz. autodetect.Follower.step, eager). 4.22'de düzeltme ancak ikinci olağan denetimde (~13. saniye)
# geliyordu; o ana kadar bölgenin dışında kalan en yeni satırlar okunmadan 'okundu' sayılıyordu.
ad.Follower.LOG_EVERY = 60.0

W, H = 1000, 700
KOSE = (W - 22, H - 97)                              # kutu sağdan 20, alttan 24 piksel içeride
SOL = KOSE[0] - 430
kareler = os.path.join(TMP, "kareler")
os.makedirs(kareler)
# Kutu kayıyor: her karede bir satır yukarı. Kayıt, testin süresi boyunca (en çok 12 sn, kare başına 0,4 sn) GERİ SARMAZ:
# 5.0'a kadar üç kare dönüyordu; sona gelince kutu 'geriye' kayıyor, okuyucu o kareleri hizalayamıyor ve kaç kez
# okunduklarına göre (zamanlama) test kimi zaman 'vazgeçme' görüp başarısız oluyordu.
AKIS = []
for j in range(4):
    for t in ortak.MESAJ_SATIRLARI:
        AKIS.append(t.replace("708", str(700 + 13 * j)).replace("6395", str(6000 + 111 * j)).replace("672", str(660 + 7 * j))
                    .replace("760", str(750 + 9 * j)).replace("822", str(810 + 5 * j)).replace("140 SP", "%d SP" % (140 + j))
                    .replace("90 SP", "%d SP" % (90 + j)).replace("40 SP", "%d SP" % (40 + j)).replace("100 SP", "%d SP" % (100 + j)))
for i in range(36):
    cv2.imencode(".png", ortak.mesaj_kutusu(KOSE[0], KOSE[1], sol=SOL, W=W, H=H, satirlar=AKIS[i:i + 14]))[1].tofile(os.path.join(kareler, "%02d.png" % i))
os.environ["KT_REPLAY"] = kareler
os.environ["KT_REPLAY_SEC"] = "0.4"

ESKI = [SOL, KOSE[1] - 272, W - 2, KOSE[1]]          # 4.21'in bölgesi: sağ kenar ekran kenarında kalmış
cfg = dict(core.DEFAULT_CONFIG)
cfg["regions"] = dict(core.DEFAULT_CONFIG["regions"], log=list(ESKI), alert=[340, 245, 660, 458], party_hp=[100, 180, 250, 500],
                      self=[13, 29, 254, 73], hud=[27, 7, 218, 29], chat=[100, 520, 400, 620])
cfg.update(main_name="Deneme", fps=10, capture="auto", shots_enabled=False, shots_valuable=False, inv_enabled=False, gold_enabled=False,
           genie_enabled=False, hp_enabled=False, cost_enabled=False, status_file=True, auto_follow=True, ui_scale=1.0,
           regions_size=[W, H], digit_shadow=False, tg_enabled=False, save_lines=False, debug_record=False)

print("1) döngü döner; tur süreleri kaydedilir")
q = queue.Queue()
w = kt.Worker(cfg, q, itemdb.ItemDB())
sifir, sifir_an = [], []
gercek_sifirla = w.tracker.log_reader.reset


def sifirla(grid=False):
    st = w.tracker.log_reader.stats
    sifir.append(grid)
    sifir_an.append((round(time.time() - t0, 2), st["color"] + st["legacy"], w.tracker.log_reader.prev is not None))
    return gercek_sifirla(grid)


w.tracker.log_reader.reset = sifirla
t0 = time.time()
w.start()
while time.time() - t0 < 12 and not (cfg["regions"]["log"][2] == KOSE[0] and w.tracker.tick_stats["n"] >= 25):
    time.sleep(0.2)
w.stop()
w.join(8)
tr = w.tracker
olaylar = []
while not q.empty():
    olaylar.append(q.get())
ts = tr.tick_summary()
s("işçi durdu ve hata vermedi", not w.is_alive() and w.errors == 0, (w.errors, [o for o in olaylar if o[0] in ("error", "fatal")]))
s("turlar sayıldı (en az 25) ve son turlar saklandı", ts["sayi"] >= 25 and len(tr.ticks) >= 25 and ts["en_uzun_ms"] > 0, ts)
isler = set(t[2] for t in tr.ticks)
s("her turun en uzun süren işi adıyla kaydedilir", isler and isler <= {"yakalama", "log", "self", "chat", "party_hp", "inventory", "gold",
                                                                 "alert", "board", "hud", "izleme", "diger", ""}, isler)
s("tur süreleri gerçekçi (ms; hepsi 5 saniyenin altında, başlangıç anları sıralı)", all(0 <= t[1] < 5000 and t[3] <= t[1] + 1 for t in tr.ticks)
  and all(tr.ticks[i][0] <= tr.ticks[i + 1][0] for i in range(len(tr.ticks) - 1)), list(tr.ticks)[-3:])
s("arayüzün gösterdiği 'tur N' ilerledi", tr.dbg["ticks"] >= 25 and tr.dbg["source"] == "pencere", (tr.dbg["ticks"], tr.dbg["source"]))
try:
    durum = json.load(open(kt.STATUS_PATH, encoding="utf-8"))
except Exception as e:
    durum = {"hata": repr(e)}
s("durum dosyasında tur özeti, bölge ve ölçek var (uzaktan teşhis)", durum.get("tur", {}).get("sayi", 0) >= 1 and "yavas" in durum.get("tur", {})
  and durum.get("goruntu_boyutu") == [W, H] and durum.get("arayuz_olcegi") == 1.0 and len(durum.get("bolge_log") or []) == 4
  and "vazgecme_son_saat" in durum, {k: durum.get(k) for k in ("tur", "bolge_log", "hata")})

print("2) takip sürerken bölge kutunun köşesine oturur")
s("mesaj kutusu bölgesi kutuyla birlikte taşındı (sağ kenar %d -> %d)" % (ESKI[2], KOSE[0]), cfg["regions"]["log"][2:] == [KOSE[0], KOSE[1]]
  and abs(cfg["regions"]["log"][0] - SOL) <= 2, cfg["regions"]["log"])
s("olay bildirildi", any(o[0] == "bilgi" and "mesaj kutusu" in o[1] and "Yeni konumda" in o[1] for o in olaylar), [o for o in olaylar if o[0] == "bilgi"])
s("okuyucunun satır hafızası sıfırlandı (ızgarasıyla)", True in sifir, sifir)
s("(5.0) düzeltme takibin İLK turlarında gelir: okuyucu daha hiçbir kareyi 'okunmuş' saymadan (%s)" % (sifir_an[:1],),
  bool(sifir_an) and sifir_an[0][0] < 3.0 and sifir_an[0][1] <= kt.Worker.EAGER_TICKS and sifir_an[0][2] is False, sifir_an)
s("... ve bir kez: sonraki turlarda bölge yeniden oynamaz", len(sifir) == 1, sifir_an)
try:
    kayit = json.load(open(kt.CFG_PATH, encoding="utf-8"))
except Exception as e:
    kayit = {"hata": repr(e)}
s("yeni bölge ayar dosyasına yazıldı", (kayit.get("regions") or {}).get("log") == cfg["regions"]["log"], (kayit.get("regions") or {}).get("log") or kayit.get("hata"))
s("okuyucu kutuyu izleyebildi: kayan kareler hizalandı, hizalama hatası ve vazgeçme yok", tr.log_reader.stats["scroll"] >= 2
  and tr.log_reader.stats["giveup"] == 0 and tr.log_reader.stats["align_fail"] == 0, {k: tr.log_reader.stats[k] for k in ("scroll", "align_fail", "giveup")})
s("teşhis klasörüne gereksiz dosya yazılmadı", not os.path.exists(os.path.join(TMP, "Raporlar", "teshis_hizalama")))

print("3) Kurulum'dan kaydedilen bölge okuyucuya bildirilir")
import engine
t2 = ortak.takipci()
kaydedildi = []
sahte = types.SimpleNamespace(lock=threading.RLock(), cfg={"regions": {"log": [10, 10, 400, 280], "chat": [10, 300, 300, 400], "alert": [1, 1, 50, 50]}},
                              setup={"size": [W, H], "result": {"scale": 1.0}}, worker=types.SimpleNamespace(tracker=t2),
                              save_cfg=lambda: kaydedildi.append(1), event=lambda *a, **k: None)
engine.Engine.save_regions(sahte, {"log": [10, 10, 380, 280], "alert": [2, 2, 60, 60]})
s("mesaj kutusu bölgesi değişti: okuyucusu sıfırlanmak üzere işaretlendi (sohbet değişmedi: işaretlenmedi)", t2._reader_reset == {"log"}
  and sahte.cfg["regions"]["log"] == [10, 10, 380, 280] and kaydedildi == [1], t2._reader_reset)
t2._reader_reset.clear()
engine.Engine.save_regions(sahte, {"log": [10, 10, 380, 280], "chat": [10, 300, 300, 400]})
s("aynı bölgeler yeniden kaydedilirse okuyucuya dokunulmaz", not t2._reader_reset, t2._reader_reset)
engine.Engine.save_regions(sahte, {"chat": [12, 300, 300, 400]})
s("sohbet bölgesi değişince sohbet okuyucusu işaretlenir", t2._reader_reset == {"chat"}, t2._reader_reset)
sahte.worker = None
engine.Engine.save_regions(sahte, {"log": [10, 10, 390, 280]})
s("takip çalışmıyorken kaydetmek sorun çıkarmaz", sahte.cfg["regions"]["log"] == [10, 10, 390, 280])

print("4) işçiden gelen olayların düzeyi (motor)")
olay, tg = [], []
motor = types.SimpleNamespace(q=queue.Queue(), lock=threading.RLock(), event=lambda text, level="info", shot=None: olay.append((text, level)),
                              tg=types.SimpleNamespace(notify=lambda text, level="alarm", photo_fn=None: tg.append((text, level))),
                              _raise_alarm=lambda *a, **k: None, _maybe_call=lambda *a, **k: None, _finish_worker=lambda: None,
                              _shot_path_for=lambda t: None)
for item in (("okuma", "seyrek kayıp", "warn"), ("bilgi", "düz bilgi", "info"), ("envanter", "dolacak", "notice"), ("drop", "x", "info")):
    motor.q.put(item)
engine.Engine._drain(motor)
s("'warn' olayı Olaylar'da 'Dikkat' olur ama Telegram'a gitmez; 'notice' ikisini de yapar; drop olay listesine girmez",
  olay == [("seyrek kayıp", "warn"), ("düz bilgi", "info"), ("dolacak", "warn")] and tg == [("dolacak", "notice")], (olay, tg))
shutil.rmtree(TMP, ignore_errors=True)
s.bitir()
