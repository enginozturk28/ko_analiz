# -*- coding: utf-8 -*-
"""5.0 — mesaj kutusu hiçbir şeyi beklemez: öbür okumaların Tesseract payı sınırlıdır (Tracker._ocr_gate).

İşçi tek sıra çalışır: bir iş Tesseract'ı beklerken mesaj kutusuna bakılamaz. Hızlı bilgisayarda çağrı ~0,1 sn sürer ve
sorun görünmez; zayıf bilgisayarda ~0,5 sn sürer: 2.12.2026'daki oturumda turlar 2-5 saniyeye çıkmış, kutu iki okuma
arasında 6-14 satır kaymış, satırların dörtte biri kaçmıştı.

1) kural (sanal saat): pay kapalıyken kısıt yok · bir turda Tesseract çalıştıysa öbür okumalar sıradaki tura kalır ·
   pay dolunca yalnızca süresi dolan okuma çalışır · hiçbir okuma sonsuza dek ertelenmez
2) takipçinin okumaları: payı dolan okuma yapılmaz ve bunu bildirir (False); düşük can doğrulaması beklemez
3) GERÇEK işçi döngüsü, yapay olarak yavaşlatılmış Tesseract'la: turlar kısa kalır, mesaj kutusu okunmaya devam eder"""
import os, sys, time, queue, shutil
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci
import numpy as np, cv2
import core, tracker

s = Sayac()
T = tracker.Tracker
saat = ortak._Saat(3000000.0)
tracker.time = saat


def cagri(sn=0.6):
    """Bir Tesseract çağrısının taklidi: sayaçlar ilerler, sanal saat 'sn' kadar akar."""
    core.OCR_STATS["launch"] += 1
    core.OCR_STATS["sec"] += sn
    saat.t += sn


def oku(tr, kind, sn=0.6):
    """'kind' okuması izin alırsa Tesseract'ı bir kez çağırır. Dönüş: çalıştı mı."""
    if not tr._ocr_gate(kind):
        return False
    m = tr._ocr_mark()
    cagri(sn)
    tr._ocr_done(kind, m)
    return True


print("1) kural")
tr = takipci()
s("işçi bağlamadan pay kısıtlamaz (tek tek çağrılan okumalar, testler)", all(oku(tr, "alert") for _ in range(40)) and not tr._ocr["skip"])
tr = takipci()
saat.t += 100
tr.ocr_tick()
s("turun ilk okuması çalışır", oku(tr, "alert"))
s("aynı turda ikinci bir okuma sıradaki tura kalır (ertelenen sayılır)", not oku(tr, "self") and not oku(tr, "names") and tr._ocr["skip"]["self"] == 1)
tr.ocr_tick()
s("sıradaki turda çalışır", oku(tr, "self"))
tr.ocr_tick()
cagri(0.6)                                             # mesaj kutusu bu turda Tesseract'ı çağırdı
s("mesaj kutusunun kendi çağrısı da 'bu turda çalıştı' sayılır", not oku(tr, "names"))

tr = takipci()
saat.t += 100
verilen = {"chat": [], "alert": []}
t0 = saat.t
while saat.t - t0 < 120:                               # her turda sohbet de ekran ortası da okumak istiyor; çağrı 0,6 sn
    tr.ocr_tick()
    for k in ("chat", "alert"):
        if oku(tr, k):
            verilen[k].append(saat.t)
    saat.t += 0.1
pay = (len(verilen["chat"]) + len(verilen["alert"])) * 0.6 / 120.0
s("sürekli istek altında Tesseract payı sınırlı kalır (sınırsız olsaydı %86 olurdu)", 0.15 <= pay <= 0.40, round(pay, 2))
ara = lambda ts: [round(b - a, 1) for a, b in zip(ts, ts[1:])]
s("hiçbir okuma sonsuza dek ertelenmez: ekran ortası en geç ~%d saniyede bir okunur" % (2 * T.OCR_STARVE["alert"]),
  len(verilen["alert"]) >= 6 and max(ara(verilen["alert"])) <= 2 * T.OCR_STARVE["alert"] + 2, ara(verilen["alert"]))
s("... sohbet daha sık (payı küçük okuma öne geçer)", len(verilen["chat"]) > len(verilen["alert"]), (len(verilen["chat"]), len(verilen["alert"])))
oz = tr.ocr_summary()
s("özet: pay yüzdesi, ertelenenler, toplam süre", 10 <= oz["pay_yuzde"] <= 45 and oz["ertelenen"].get("alert", 0) > 50 and oz["diger_okuma_sayi"] == len(verilen["chat"]) + len(verilen["alert"])
  and abs(oz["diger_okuma_sn"] - 0.6 * oz["diger_okuma_sayi"]) < 0.01, oz)
saat.t += 60
tr.ocr_tick()
s("yük kalkınca pay boşalır: okumalar yine hemen çalışır", oku(tr, "alert") and tr.ocr_summary()["pay_yuzde"] <= 5, tr.ocr_summary())

print("2) takipçinin okumaları")
sayac = {"n": 0}
asil_text = core.ocr_text


def sahte_text(img, psm=6, whitelist=None):
    sayac["n"] += 1
    cagri(0.5)
    return ""


core.ocr_text = sahte_text
tr = takipci()
saat.t += 100
tr.ocr_tick()
kare = ortak.pencere_ciz(np.full((328, 614, 3), 70, np.uint8))        # onay penceresi görünüyor: ekran ortası her bakışta okunmak ister
r1 = tr.process_alert(kare)
r2 = tr.process_alert(kare)
s("ekran ortası: turun ilk okuması yapılır; ikincisi yapılmaz ve False döner (işçi sonraki turda yeniden çağırır)", r1 is None and r2 is False and sayac["n"] == 1, (r1, r2, sayac["n"]))
with tr.lock:
    tr._hud["t"] = 0.0
r3 = tr.read_main_name(np.zeros((22, 190, 3), np.uint8))
s("karakter adı: aynı turda okunmaz; 'zamanı geldi' kalır", r3 is False and tr.hud_due() and sayac["n"] == 1, (r3, sayac["n"]))
tr.ocr_tick()
r4 = tr.read_main_name(np.zeros((22, 190, 3), np.uint8))
s("... sonraki turda iki hazırlığın İLKİ okunur (tek çağrı); okuma bitmedi: 'zamanı geldi' kalır", r4 is False and sayac["n"] == 2 and tr.hud_due(), (r4, sayac["n"]))
tr.ocr_tick()
r5 = tr.read_main_name(np.zeros((22, 190, 3), np.uint8))
s("... bir sonraki turda ikincisi: okuma tamam (4.22: ikisi aynı turda, iki çağrı)", r5 is None and sayac["n"] == 3 and not tr.hud_due(), (r5, sayac["n"]))

# düşük can: bar eşiğin altındaysa uyarıdan önce yazıyla doğrulanır; bu okuma paya takılmaz
hud = np.zeros((90, 262, 3), np.uint8)
ortak.hud_ciz(hud, hp=0.10, mp=0.5, yazi=False)
kes = np.ascontiguousarray(hud[29:73, 13:254])
tr = takipci(self_hp_threshold=20)
okundu = []
tr.selfbars.numbers = lambda fr: (okundu.append(1), cagri(0.5), None)[2]
saat.t += 100
tr.ocr_tick()
cagri(0.5)                                             # bu turda Tesseract zaten çalıştı
tr.process_self(kes)
bar = tr.me.get("hp")
s("ön koşul: çizilmiş bar düşük can gösteriyor (%%%s)" % bar, bar is not None and 1 <= bar < 20, tr.me)
s("düşük can doğrulaması pay dolu olsa da yapılır", len(okundu) == 1, len(okundu))
ortak.hud_ciz(hud, hp=0.90, mp=0.5, yazi=False)
tr2 = takipci(self_hp_threshold=20)
tr2.selfbars.numbers = lambda fr: (okundu.append(2), cagri(0.5), None)[2]
tr2.ocr_tick()
cagri(0.5)
tr2.process_self(np.ascontiguousarray(hud[29:73, 13:254]))
s("can normalken sayının gösterim için okunması sıradaki tura kalır", okundu == [1], okundu)
tr2.ocr_tick()
tr2.process_self(np.ascontiguousarray(hud[29:73, 13:254]))
s("... ve orada okunur", okundu == [1, 2], okundu)
core.ocr_text = asil_text
tracker.time = time                                    # (bundan sonrası gerçek saatle)

print("3) gerçek işçi döngüsü, yavaşlatılmış Tesseract")
if ortak.yazi_tipi(13) is None:
    s.atla("ekran yazı tipi bulunamadı: yapay mesaj kutusu çizilemiyor")
    s.bitir()
TMP = ortak.gecici_klasor("kt_ocr_")
import itemdb, autodetect as ad
import runtime as kt

core.APP_DIR = TMP
tracker.SHOT_DIR = os.path.join(TMP, "Raporlar", "Goruntuler")
ad._words = lambda img, scale=3: []
GECIKME = 0.35                                         # bir Tesseract çağrısı (zayıf bilgisayar: ~0,5 sn)


def yavas_text(img, psm=6, whitelist=None):
    t0 = time.time()
    time.sleep(GECIKME)
    core._ocr_spent(t0)
    return ""


def yavas_lines(imgs):
    imgs = list(imgs)
    if not imgs:
        return []
    t0 = time.time()
    time.sleep(GECIKME)                                # (bir turun yeni satırları tek çağrıda okunur)
    core._ocr_spent(t0)
    return [""] * len(imgs)


core.ocr_text, core.ocr_lines = yavas_text, yavas_lines
W, H = 1000, 700
KOSE = (W - 2, H - 73)
kareler = os.path.join(TMP, "kareler")
os.makedirs(kareler)
N = len(ortak.MESAJ_SATIRLARI)
for i in range(N):                                     # kutu her karede bir satır kayar (yeni satır = Tesseract çağrısı)
    rows = ortak.MESAJ_SATIRLARI[i:] + ortak.MESAJ_SATIRLARI[:i]
    img = ortak.mesaj_kutusu(KOSE[0], KOSE[1], W=W, H=H, satirlar=rows)
    ortak.hud_ciz(img, hp=0.8, mp=0.6)
    cv2.imencode(".png", img)[1].tofile(os.path.join(kareler, "%02d.png" % i))
os.environ["KT_REPLAY"] = kareler
os.environ["KT_REPLAY_SEC"] = "0.45"


def kos(butce, sn):
    cfg = dict(core.DEFAULT_CONFIG)
    cfg["regions"] = dict(core.DEFAULT_CONFIG["regions"], log=[KOSE[0] - 489, KOSE[1] - 272, KOSE[0], KOSE[1]], alert=[340, 245, 660, 458],
                          party_hp=[300, 120, 450, 400], self=[13, 29, 254, 73], hud=[27, 7, 218, 29], chat=[100, 520, 400, 620])
    cfg.update(main_name="", fps=5, capture="auto", shots_enabled=False, shots_valuable=False, inv_enabled=False, gold_enabled=False,
               genie_enabled=False, hp_enabled=False, cost_enabled=True, status_file=False, auto_follow=False, ui_scale=1.0,
               regions_size=[W, H], digit_shadow=False, tg_enabled=False, save_lines=False, debug_record=False)
    w = kt.Worker(cfg, queue.Queue(), itemdb.ItemDB())
    w.tracker.log_reader.on_giveup = None
    if not butce:
        w.tracker.ocr_tick = lambda: None              # 4.22 davranışı: pay yok ...
        w.tracker._alert["off"] = True                 # ... ve ekran ortası, pencere olsa da olmasa da, her bakışta okunur
    l0 = core.OCR_STATS["launch"]
    w.start()
    time.sleep(sn)
    w.stop()
    w.join(10)
    ms = sorted(t[1] for t in w.tracker.ticks)
    return w, ms, w.tracker._alert["ocr"], core.OCR_STATS["launch"] - l0


wa, ma, alert_a, la = kos(True, 14.0)
wb, mb, alert_b, lb = kos(False, 8.0)
p90 = lambda ms: ms[int(len(ms) * 0.9) - 1]
print("   pay açık : %d tur · ortanca %d ms · %%90 %d ms · en uzun %d ms · %d Tesseract çağrısı · ekran ortası %d kez okundu" % (
    len(ma), ma[len(ma) // 2], p90(ma), ma[-1], la, alert_a))
print("   pay kapalı: %d tur · ortanca %d ms · %%90 %d ms · en uzun %d ms · %d Tesseract çağrısı" % (len(mb), mb[len(mb) // 2], p90(mb), mb[-1], lb))
G = int(GECIKME * 1000)
s("işçi hata vermedi", wa.errors == 0 and wb.errors == 0 and not wa.is_alive() and not wb.is_alive(), (wa.errors, wb.errors))
s("pay açıkken turların %90'ında en çok BİR Tesseract çağrısı var", p90(ma) <= G + 300, (p90(ma), G))
s("pay açıkken en uzun tur iki çağrıyı aşmaz (karakter adının iki hazırlığı da ayrı turlarda okunur)", ma[-1] <= 2 * G + 600, ma[-1])
s("pay kapalıyken (4.22) aynı yükte turlar belirgin biçimde uzar", mb[-1] >= 3 * G - 50 and mb[-1] > ma[-1], (mb[-1], ma[-1]))
st = wa.tracker.log_reader.stats
s("mesaj kutusu okunmaya devam etti: kayan kareler hizalandı", st["scroll"] >= 8 and st["giveup"] == 0, {k: st[k] for k in ("scroll", "align_fail", "giveup")})
s("ekran ortası (bağlantı / ölüm) denetimi aç bırakılmadı: pencere yokken de en az bir kez okundu, öbür bakışlar atlandı",
  alert_a >= 1 and wa.tracker._alert["skip"] >= 3 and alert_b > alert_a, (alert_a, alert_b, wa.tracker._alert))
oz = wa.tracker.ocr_summary()
s("payın işlediği görülür: ertelenen okumalar sayıldı, öbür okumaların payı sınırın çevresinde", sum(oz["ertelenen"].values()) >= 3 and oz["pay_yuzde"] <= 45, oz)
shutil.rmtree(TMP, ignore_errors=True)
s.bitir()
