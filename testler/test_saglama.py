# -*- coding: utf-8 -*-
"""4.19 — coin sağlaması (gözlem) ve altının yalnızca değişince okunması · 4.20 — altını önce rakam okuyucu okur ·
4.21 — sağlama sayımı düzeltir (satırı okunamayan coin cüzdandaki artıştan eklenir).

Sağlama: topladığın her coin cüzdanını aynı tutarda artırır; mesaj kutusundan sayılan coin ile cüzdandaki artış
birbirinin sağlamasıdır. Bu sürümde yalnızca ölçülür (sayım değişmez). Tesseract gerekmez: altın okuması taklit edilir."""
import os, sys, glob, random, shutil, tempfile
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci
import numpy as np
import core, tracker

s = Sayac()
if ortak.yazi_tipi(13) is None:
    s.atla("ekran yazı tipi (Tahoma / Arial) bulunamadı: altın alanı çizilemedi")
    s.bitir()

saat = ortak._Saat(1000000.0)
tracker.time = saat                                   # takipçinin gördüğü saat (digits ve diğer modüller gerçek saati görür)
okuma = {"n": 0, "v": None}


def read_gold(frame):
    okuma["n"] += 1
    return okuma["v"]


core.read_gold = read_gold


def altin(tr, v, dt=0.5, tohum=0, oku=None):
    """dt sn sonra altın alanına bakılır: alanda v yazıyor (Tesseract da v okur; oku verilirse onu okur)."""
    saat.t += dt
    okuma["v"] = v if oku is None else oku
    tr.process_gold(ortak.altin_alani(v, tohum=tohum))


def coin(tr, n, dt=0.0):
    saat.t += dt
    tr.handle_line("Picked up %d Coins." % n)


def yeni(**kw):
    tr = takipci(main="SilentArcher", **dict(dict(gold_enabled=True, inv_enabled=False), **kw))
    okuma["n"] = 0
    return tr


def basla(tr, v=1000000):
    """Altının ilk değeri iki okumayla kabul edilir (tek okumaya güvenilmez)."""
    altin(tr, v)
    altin(tr, v)
    return tr


print("1) altın yalnızca görüntüsü değişince okunur")
tr = yeni()
altin(tr, 1000000)
s("ilk değer tek okumayla kabul edilmez", tr.gold["now"] is None and okuma["n"] == 1)
altin(tr, 1000000)
s("ikinci okumada kabul edilir", tr.gold["now"] == 1000000 and tr.gold["start"] == 1000000 and okuma["n"] == 2)
for _ in range(20):
    altin(tr, 1000000)
s("görüntü değişmedikçe yeniden okunmaz (20 bakış, 0 okuma)", okuma["n"] == 2, okuma["n"])
altin(tr, 1000700)
s("değişince tek okumayla güncellenir", tr.gold["now"] == 1000700 and okuma["n"] == 3, (tr.gold, okuma["n"]))
altin(tr, 1000700, dt=tracker.Tracker.GOLD_RECHECK + 1)
s("değişmeyen alan en geç GOLD_RECHECK sn'de bir yeniden okunur", okuma["n"] == 4, okuma["n"])
n0 = okuma["n"]
altin(tr, 1000700, oku=1000799, dt=tracker.Tracker.GOLD_RECHECK + 1)       # Tesseract bu kez başka okudu (yakın değer)
altin(tr, 1000700, dt=tracker.Tracker.GOLD_RECHECK + 1)
s("yanlış okunan değer bir sonraki denetimde düzelir", tr.gold["now"] == 1000700, tr.gold)

tr = yeni()
basla(tr)
n0 = okuma["n"]
saat.t += 0.5
okuma["v"] = None
for i in range(8):                                    # envanter kapandı: alanda her bakışta değişen oyun görüntüsü var
    saat.t += 0.5
    tr.process_gold(ortak.zemin(150, 22, "orman", tohum=i))
s("okunamayan alan her bakışta denenmez (4 sn'de en çok 3 okuma)", okuma["n"] - n0 <= 3, okuma["n"] - n0)
s("okunamayan alan altını değiştirmez", tr.gold["now"] == 1000000)

tr = yeni()
basla(tr)
n0 = okuma["n"]
for i in range(40):                                   # alan titriyor: her bakışta görüntü farklı, değer aynı (20 sn)
    altin(tr, 1000000, tohum=100 + i)
s("titreyen alanda okuma sıklığı 4.18'i aşmaz (20 sn'de en çok 12 okuma)", okuma["n"] - n0 <= 12, okuma["n"] - n0)

tr = yeni()
basla(tr)
altin(tr, 3500000)
s("büyük sıçrama (satış) tek okumayla kabul edilmez", tr.gold["now"] == 1000000)
altin(tr, 3500000)
s("... ikinci okumada kabul edilir", tr.gold["now"] == 3500000, tr.gold)
tr = yeni(gold_enabled=False)
altin(tr, 1000000)
s("altın takibi kapalıysa hiç okunmaz", okuma["n"] == 0 and tr.gold["now"] is None)

print("2) sağlama: sayılan coin = cüzdandaki artış")
tr = basla(yeni())
r = tr.recon_summary()
s("başlangıçta sağlama boş ve izleniyor", (r["wallet"], r["counted"], r["diff"], r["n"]) == (0, 0, 0, 0) and r["on"] is True, r)
coin(tr, 500)
altin(tr, 1000500)
r = tr.recon_summary()
s("coin satırı + aynı tutarda artış: fark yok", (r["wallet"], r["counted"], r["diff"], r["n"]) == (500, 500, 0, 1), r)
altin(tr, 1001100)                                    # +600, coin satırı okunamadı
r = tr.recon_summary()
s("satır kaçtıysa fark artı çıkar (cüzdan sayılandan fazla)", (r["wallet"], r["counted"], r["diff"]) == (1100, 500, 600), r)
coin(tr, 614)                                         # satır 674 yerine 614 okundu
altin(tr, 1001774)
r = tr.recon_summary()
s("tutar yanlış okunduysa fark kadar görünür", (r["wallet"], r["counted"], r["diff"]) == (1774, 1114, 660), r)
for n in (500, 600, 700):                             # art arda üç toplama, altına bir kez bakıldı
    coin(tr, n)
altin(tr, 1003574)
r = tr.recon_summary()
s("art arda toplamalar toplu eşleşir", (r["wallet"] - 1774, r["counted"] - 1114) == (1800, 1800), r)
altin(tr, 1004274)                                    # altın önce değişti, satır bir sonraki turda okundu
coin(tr, 700)
altin(tr, 1004274)
r = tr.recon_summary()
s("sıra ters gelse de (önce altın, sonra satır) denk gelir", r["diff"] == 660, r)
s("sayım değişmedi: coin toplamı yalnızca mesaj kutusundan", tr.coins == 500 + 614 + 1800 + 700, tr.coins)

tr = basla(yeni())
for n in (900, 950, 1000, 1050, 1100, 1150):         # altın bir süre okunamadı (titreme / yoğun an): altı toplama birikti
    coin(tr, n, dt=0.3)
altin(tr, 1006150)
r = tr.recon_summary()
s("biriken çok sayıda toplama da coin sayılır (o aralıkta sayılan coin ölçüdür)", (r["wallet"], r["counted"], r["other"], r["diff"]) == (6150, 6150, 0, 0), r)

print("2b) gösterilen fark: bir toplama kadar anlık oynama görünmez")
tr = basla(yeni())
coin(tr, 500)
altin(tr, 1000500)
altin(tr, 1000500, dt=4.0)
s("oturmuş fark gösterilir", tr.recon_summary()["shown"] == 0 and tr.recon_summary()["diff"] == 0)
altin(tr, 1001200)                                    # altın, coin satırından bir kare önce değişti
r = tr.recon_summary()
s("anlık fark +700, gösterilen hâlâ 0", (r["diff"], r["shown"]) == (700, 0), r)
coin(tr, 700)
altin(tr, 1001200)
r = tr.recon_summary()
s("satır gelince fark kapanır; gösterge hiç oynamadı", (r["diff"], r["shown"]) == (0, 0), r)
altin(tr, 1001800)                                    # +600, satırı hiç gelmedi
for _ in range(2):
    altin(tr, 1001800, dt=1.0)
s("kalıcı fark birkaç saniye beklemeden gösterilmez", tr.recon_summary()["shown"] == 0)
altin(tr, 1001800, dt=2.0)
r = tr.recon_summary()
s("... birkaç saniye değişmeden kalınca gösterilir", (r["diff"], r["shown"]) == (600, 600), r)
tr.finish()
s("oturum bitince gösterilen = son fark", tr.recon_summary()["shown"] == 600)

print("3) coin olmayan değişimler")
tr = basla(yeni())
coin(tr, 500)
altin(tr, 1000500)
altin(tr, 3000500, dt=1.0)
altin(tr, 3000500)
r = tr.recon_summary()
s("NPC satışı (büyük artış) coin sayılmaz", r["wallet"] == 500 and r["other"] == 2000000 and r["diff"] == 0, r)
altin(tr, 2995500)
r = tr.recon_summary()
s("harcama (azalış) ayrı tutulur", r["spent"] == 5000 and r["wallet"] == 500, r)
for _ in range(12):                                   # 1 dakika boyunca altın görünüyor ama coin satırı yok (şehirde)
    altin(tr, 2995500, dt=5.0)
altin(tr, 2996300)                                    # ... sonra küçük bir satış
r = tr.recon_summary()
s("coin toplanmıyorken gelen küçük artış coin sayılmaz", r["wallet"] == 500 and r["other"] == 2000800, r)

print("4) altın görünmüyorken (envanter kapalı / duraklatma) sağlama bekler")
tr = basla(yeni())
coin(tr, 500)
altin(tr, 1000500)
coin(tr, 600, dt=1.0)                                 # envanter kapandı: bu ve sonraki satırların karşılığı görülemez
coin(tr, 700, dt=20.0)
saat.t += 40
s("altın uzun süredir görülmüyorsa 'izlenmiyor'", tr.recon_summary()["on"] is False)
altin(tr, 1001800)                                    # envanter yeniden açıldı (arada +1300 toplanmış)
r = tr.recon_summary()
s("aradaki satırlar da aradaki artış da sağlamaya katılmaz", (r["wallet"], r["counted"], r["diff"]) == (500, 500, 0), r)
s("altın net yine doğru (başlangıca göre)", tr.snapshot()["gold_net"] == 1800)
coin(tr, 800)
altin(tr, 1002600)
r = tr.recon_summary()
s("yeniden açılınca kaldığı yerden sürer", (r["wallet"], r["counted"], r["diff"], r["on"]) == (1300, 1300, 0, True), r)
tr.pause()
s("duraklatılınca 'izlenmiyor'", tr.recon_summary()["on"] is False)
saat.t += 300
tr.resume()
altin(tr, 1009600)                                    # duraklamada 7000 değişmiş
r = tr.recon_summary()
s("duraklamadaki değişim sağlamaya katılmaz", (r["wallet"], r["counted"]) == (1300, 1300), r)

print("5) rapor, durum dosyası, oturuma devam")
sn = tr.snapshot()
s("anlık görüntüde sağlama var", sn["recon"]["wallet"] == 1300 and sn["recon"]["diff"] == 0 and sn["digits"] is None)
rep = core.build_report(sn)
s("raporda 'Sağlama' satırı ve notu", "Sağlama    : cüzdandaki coin artışı 1.300 · satırlardan sayılan 1.300 · sağlamadan eklenen 0 · kalan fark yok" in rep
  and " - Sağlama: topladığın her coin" in rep, [l for l in rep.splitlines() if "ağlama" in l])
st = tr.status_dict(True)
s("durum.json'da 'saglama'", st["saglama"]["cuzdan_artisi"] == 1300 and st["saglama"]["fark"] == 0 and st["rakam_okuyucu"] is None, st["saglama"])
t2 = takipci(main="SilentArcher", gold_enabled=True, inv_enabled=False)
t2.load_state(tr.dump_state(), note=False)
s("oturuma devam: sağlama sayaçları korunur", t2.recon == tr.recon and t2.recon_summary()["on"] is False, t2.recon)
st0 = tr.dump_state()
del st0["data"]["recon"]                               # 4.18'in yazdığı kayıt
t3 = takipci(main="SilentArcher")
t3.load_state(st0, note=False)
s("4.18 kaydı (sağlama alanı yok) sorunsuz yüklenir", t3.recon == {"wallet": 0, "counted": 0, "other": 0, "spent": 0, "n": 0, "fix": 0,
                                                              "fix_n": 0, "over": 0}, t3.recon)
s("sağlaması olmayan oturumun raporunda satır yok", "Sağlama" not in core.build_report(takipci().snapshot()))

print("6) ham kayıt (Raporlar/saglama) yalnızca çalışma zamanı bağlayınca yazılır")
tr = basla(yeni())
coin(tr, 500)
altin(tr, 1000500)
tr.check_timers(saat.t + 100)
tr.finish()
s("klasör bağlı değilken hiçbir şey biriktirilmez / yazılmaz", tr._recon_buf == [] and tr._recon_file is None)
TMP = ortak.gecici_klasor("kt_saglama_")
import runtime as kt
tr = yeni()
kt.attach_observers(tr, dict(tr.cfg, regions_size=[1920, 1080], ui_scale=1.098))
s("çalışma zamanı: ham kayıt klasörü ve rakam okuyucu geçici klasöre bağlandı",
  tr.recon_dir == os.path.join(TMP, "Raporlar", "saglama") and tr.digits is not None and tr.digits.path == os.path.join(TMP, "rakam_sablon.dat")
  and tr.digits.profile == "1920x1080@1.10", (tr.recon_dir, tr.digits and tr.digits.path))
basla(tr)
coin(tr, 500)
altin(tr, 1000500)
tr.pause()
tr.resume()
saat.t += 31
tr.check_timers(saat.t)
files = glob.glob(os.path.join(TMP, "Raporlar", "saglama", "*.csv"))
rows = open(files[0], encoding="utf-8").read().split() if files else []
s("ham kayıt: başlık + coin, altın, duraklat/devam satırları", len(files) == 1 and rows[0] == "zaman,tur,deger"
  and [r.split(",")[1:] for r in rows[1:]] == [["c", "500"], ["g", "1000500"], ["p", "1"], ["p", "0"]], rows)
coin(tr, 700)
tr.finish()
rows = open(files[0], encoding="utf-8").read().split()
s("oturum bitince kalan satırlar da yazılır", rows[-1].split(",")[1:] == ["c", "700"], rows[-2:])
s("dosya adı oturumun başlangıcıdır (devam edilen oturum aynı dosyaya ekler)", os.path.basename(files[0]).startswith("19") or os.path.basename(files[0])[:2] == "20", files)
d = os.path.join(TMP, "Raporlar", "saglama")
for i in range(15):
    open(os.path.join(d, "2026010%02d_000000.csv" % i), "w").close()
tr2 = yeni()
kt.attach_observers(tr2, dict(tr2.cfg))
saat.t += 5000
tr2.started = saat.t
basla(tr2)
coin(tr2, 5)
tr2.finish()
s("eski kayıtlar silinir (en çok 12 dosya kalır)", len(os.listdir(d)) <= 12, len(os.listdir(d)))
tr3 = yeni()
kt.attach_observers(tr3, dict(tr3.cfg, digit_shadow=False))
s("'digit_shadow' kapalıysa rakam okuyucu bağlanmaz", tr3.digits is None and tr3.recon_dir is not None)

print("7) rakam okuyucunun bağlantısı")


class Sahte(object):
    primary = False

    def __init__(self):
        self.lines, self.golds, self.flushed = [], [], 0

    def read_gold(self, frame, teacher=None):
        return None

    def coin_text(self, raw, teacher=None, color=None):
        return None

    def trusted(self, kind):
        return False

    def line(self, raw, parsed, color=None):
        self.lines.append(parsed)

    def gold(self, frame, v):
        self.golds.append(v)

    def flush(self, force=False):
        self.flushed += 1

    def summary(self):
        return {"gold": {"same": len(self.golds)}, "coin": {}, "line": {}}


tr = yeni()
tr.digits = Sahte()
s("mesaj kutusu okuyucusu her okunan satırı rakam okuyucuya da verir", tr.log_reader.on_text == tr._digits_line)
tr._digits_line(np.zeros((19, 100, 3), np.uint8), "Picked up 742 Coins.", True)
tr._digits_line(np.zeros((19, 100, 3), np.uint8), "SilentBoss got Shard", True)
s("satır çözülmüş hâliyle iletilir", tr.digits.lines[0] == ("coin", 742) and tr.digits.lines[1][0] == "item", tr.digits.lines)
basla(tr)
altin(tr, 1000500)
s("yalnızca KABUL EDİLEN altın okumaları iletilir (ilk tek okuma hariç)", tr.digits.golds == [1000000, 1000500], tr.digits.golds)
altin(tr, 1000500)
s("okunmayan (değişmeyen) bakışlar iletilmez", tr.digits.golds == [1000000, 1000500])
tr.check_timers(saat.t)
tr.finish()
s("öğrenilenler ara ara ve oturum bitince diske yazdırılır", tr.digits.flushed >= 2)
s("anlık görüntüde rakam okuyucunun özeti", tr.snapshot()["digits"]["gold"] == {"same": 2})
rep = core.build_report(tr.snapshot())
s("raporda 'Rakam okuyucu (gölge)' satırı", "Rakam okuyucu (gölge): altın 2 aynı, 0 farklı, 0 emin değil" in rep, [l for l in rep.splitlines() if "Rakam" in l])

print("8) 4.20: altını önce rakam okuyucu okur; Tesseract yedek")
import digits


def hazir(primary=True):
    """On rakamı da öğrenmiş okuyucu (dosyasız)."""
    sh = digits.Shadow(primary=primary)
    rnd = random.Random(3)
    for i in range(60):
        v = rnd.randint(100000, 99999999)
        sh.reader.learn_number(ortak.altin_alani(v, tohum=i), v)
    return sh


def bak(tr, v, oku, dt=0.5, px=13):
    """dt sn sonra altın alanına bakılır: alanda v yazıyor; Tesseract sorulursa 'oku' değerini okur (None: okuyamaz).
    px=13 okuyucunun öğrendiği yazıdır; başka boyut, okuyucunun OKUYAMADIĞI bir görüntü demektir."""
    saat.t += dt
    okuma["v"] = oku
    tr.process_gold(ortak.altin_alani(v, px=px))


sh = hazir()
tr = yeni()
tr.digits = sh
s("ön koşul: okuyucu hazır; öğrenmediği yazı boyutunu okumaz", sh.trusted("gold") and sh.read_gold(ortak.altin_alani(2000500, px=11)) is None)
bak(tr, 1000000, 42)
s("hazır okuyucuda da ilk değer tek bakışla kabul edilmez", tr.gold["now"] is None)
bak(tr, 1000000, 42)
s("ikinci bakışta kabul edilir; Tesseract hiç çağrılmaz", tr.gold["now"] == 1000000 and tr.gold["start"] == 1000000 and okuma["n"] == 0, (tr.gold, okuma["n"]))
bak(tr, 1000742, 742)
s("Tesseract'ın yanlış okuyacağı görüntüde değer doğru (şablondan)", tr.gold["now"] == 1000742 and okuma["n"] == 0, (tr.gold, okuma["n"]))
for i in range(30):
    bak(tr, 1000742 + 700 * (i + 1), 5)
s("30 değişim: Tesseract yalnızca denetim için çağrılır (1 kez); yanlış okuması değeri değiştirmez",
  okuma["n"] == 1 and tr.gold["now"] == 1000742 + 700 * 30, (okuma["n"], tr.gold))
sm = tr.snapshot()["digits"]["gold"]
s("sayaçlar: şablondan okunanlar, denetim, fark", sm.get("tpl") == 33 and sm.get("verify") == 1 and sm.get("diff") == 1 and not sm.get("ocr"), sm)
n0 = okuma["n"]
for _ in range(10):
    bak(tr, 1000742 + 700 * 30, 5)
s("değişmeyen alan şablonla da yeniden okunmaz", tr.snapshot()["digits"]["gold"].get("tpl") == 33 and okuma["n"] == n0)
bak(tr, 6000000, 1)
s("büyük sıçrama (satış) şablondan da tek bakışla kabul edilmez", tr.gold["now"] == 1000742 + 700 * 30)
bak(tr, 6000000, 1)
s("... ikinci bakışta kabul edilir", tr.gold["now"] == 6000000 and okuma["n"] == n0, (tr.gold, okuma["n"]))
rep = core.build_report(tr.snapshot())
s("raporda asıl kip satırı", "Rakam okuyucu: altın 35 kez şablondan, 0 kez Tesseract'tan" in rep and "Tesseract'la karşılaştırma: 0 aynı, 1 farklı" in rep,
  [l for l in rep.splitlines() if "Rakam" in l])

tr = yeni()
sh = hazir()
tr.digits = sh
bak(tr, 2000000, None)
bak(tr, 2000000, None)
n0 = okuma["n"]
bak(tr, 2000500, 2000500, px=11)
s("okuyucu okuyamadı, Tesseract yakın bir değer okudu: hemen kabul edilir ve okuyucuya öğretilir",
  tr.gold["now"] == 2000500 and okuma["n"] == n0 + 1 and sh.summary()["gold"].get("ocr") == 1, (tr.gold, okuma["n"], sh.summary()["gold"]))
bak(tr, 2001000, 1000, px=11)                           # Tesseract baştaki rakamları düşürdü: 2,001,000 -> 1000
bak(tr, 2001000, 1000, px=11, dt=2.5)
bak(tr, 2001000, 1000, px=11, dt=2.5)
s("okuyucu okuyamazken Tesseract'ın UZAK değeri kabul edilmez (art arda aynı okunsa da)", tr.gold["now"] == 2000500, tr.gold)
bak(tr, 2001000, 1000, dt=2.5)                          # alan düzeldi: okuyucunun bildiği yazı
s("okuyucu yeniden okuyunca onun değeri geçer", tr.gold["now"] == 2001000, tr.gold)
r = tr.recon_summary()
s("sahte sıçrama sağlamaya girmedi: 2 milyonluk 'harcama' / 'diğer artış' yok (yalnızca coin satırsız 2 x 500 artış)",
  r["spent"] == 0 and r["other"] == 1000, r)

tr = yeni()
sh = hazir()
tr.digits = sh
bak(tr, 2000000, None)
bak(tr, 2000000, None)
t0 = saat.t
for _ in range(40):                                     # okuyucu hiç okuyamıyor, Tesseract hep aynı uzak değeri okuyor
    bak(tr, 7000000, 7000000, px=11, dt=2.5)
    if tr.gold["now"] == 7000000:
        break
s("okuyucu uzun süre okuyamaz, Tesseract aynı değeri okumayı sürdürürse değer GOLD_OCR_WAIT sonra kabul edilir",
  tr.gold["now"] == 7000000 and tracker.Tracker.GOLD_OCR_WAIT <= saat.t - t0 <= tracker.Tracker.GOLD_OCR_WAIT + 10, (tr.gold, saat.t - t0))
s("... ve okuyucu o okumadan öğrenir", sh.summary()["gold"].get("ocr") == 1 and sh.summary()["gold"].get("learn") == 1, sh.summary()["gold"])

tr = yeni()
tr.digits = hazir()
bak(tr, 3000000, 3000000, px=11)
bak(tr, 3000000, 3000000, px=11, dt=2.5)
bak(tr, 3000000, 3000000, px=11, dt=2.5)
s("oturum başında okuyucu hazır ama alanı okuyamıyorsa Tesseract'ın ilk değeri hemen kabul edilmez", tr.gold["now"] is None, tr.gold)
bak(tr, 3000000, None, dt=2.5)
s("okuyucu okuyunca ilk değer onunkidir", tr.gold["now"] == 3000000 and tr.gold["start"] == 3000000, tr.gold)

tr = yeni()
tr.digits = hazir(primary=False)
bak(tr, 4000000, 4000000)
bak(tr, 4000000, 4000000)
s("gölge kipte (digit_primary kapalı) altını eskisi gibi Tesseract okur", tr.gold["now"] == 4000000 and okuma["n"] == 2, (tr.gold, okuma["n"]))

tr = yeni()
sh = digits.Shadow(primary=True)
tr.digits = sh
rnd = random.Random(11)
v = 5000000
for i in range(80):
    v += rnd.randint(300, 900)
    bak(tr, v, v)
n1 = okuma["n"]
for i in range(20):
    v += rnd.randint(300, 900)
    bak(tr, v, v)
s("boş başlayan okuyucu Tesseract'tan öğrenir; hazır olunca Tesseract'a gerek kalmaz", sh.trusted("gold") and okuma["n"] - n1 <= 1 and tr.gold["now"] == v,
  (sh.summary()["ready"], n1, okuma["n"], tr.gold["now"], v))

tr = yeni()
sh = hazir()
tr.digits = sh
s("mesaj kutusu okuyucusu her yeni satırı önce rakam okuyucuya sorar", tr.log_reader.pre_text == tr._digits_pre)
rnd = random.Random(5)
for i in range(60):
    a = rnd.randint(1, 99999)
    sh.line(ortak.mesaj_satiri("Picked up %d Coins." % a, tohum=i), ("coin", a))
im = ortak.mesaj_satiri("Picked up 742 Coins.", tohum=99)
s("coin satırı şablondan okunur (Tesseract'a gitmez)", sh.trusted("log") and tr._digits_pre(im, True) == "Picked up 742 Coins.", tr._digits_pre(im, True))
s("mavi olmayan satıra bakılmaz; coin olmayan satır Tesseract'a bırakılır", tr._digits_pre(im, False) is None
  and tr._digits_pre(ortak.mesaj_satiri("SilentBoss got Shard", tohum=3), True) is None)
tr.digits = None
s("rakam okuyucu bağlı değilse satır Tesseract'a gider", tr._digits_pre(im, True) is None)
tr4 = yeni()
kt.attach_observers(tr4, dict(tr4.cfg))
s("çalışma zamanı: rakam okuyucu asıl kipte bağlanır ('digit_primary' varsayılan açık)", tr4.digits.primary is True
  and core.DEFAULT_CONFIG.get("digit_primary") is True)
tr5 = yeni()
kt.attach_observers(tr5, dict(tr5.cfg, digit_primary=False))
s("'digit_primary' kapalıysa okuyucu yalnızca gölgede çalışır", tr5.digits is not None and tr5.digits.primary is False)

print("9) 4.21: sağlama sayımı DÜZELTİR (satırı okunamayan coin cüzdandaki artıştan eklenir)")
EKLE, GEC = tracker.Tracker.RECON_ADD_AFTER, tracker.Tracker.RECON_LATE


def bekle(tr, sn, v, adim=1.0):
    """sn saniye boyunca her 'adim' saniyede altına bakılır (değişmedi) ve zamanlayıcılar çalışır."""
    for _ in range(int(round(sn / adim))):
        altin(tr, v, dt=adim)
        tr.check_timers(saat.t)


def toplama(tr, v, a):
    """Olağan toplama: satır ve aynı tutarda altın artışı birlikte. Dönüş: yeni altın."""
    coin(tr, a)
    altin(tr, v + a)
    tr.check_timers(saat.t)
    return v + a


def kacan(tr, v, a):
    """Satırı okunamayan toplama: yalnızca altın artar. Dönüş: yeni altın."""
    altin(tr, v + a)
    tr.check_timers(saat.t)
    return v + a


tr = basla(yeni())
v = toplama(tr, 1000000, 500)
v = kacan(tr, v, 600)                                 # cüzdan +600, satırı okunamadı
bekle(tr, 10, v)
r = tr.recon_summary()
s("satırı gelmeyen artış hemen eklenmez (satır geç sayılabilir): 10 sn sonra bekliyor", tr.coins == 500 and (r["fix"], r["left"]) == (0, 600), (tr.coins, r))
bekle(tr, EKLE - 5, v)
r, sn = tr.recon_summary(), tr.snapshot()
s("%d sn içinde satırı gelmezse coin'e eklenir" % EKLE, tr.coins == 1100 and (r["fix"], r["fix_n"], r["left"], r["over"]) == (600, 1, 0, 0), (tr.coins, r))
s("eklenen coin satırlı coin'in girdiği her yere girer: saatlik, 10 dakikalık dilim, kesilen mob", sum(tr.hourly_coin.values()) == 1100
  and sum(tr.coin_b.values()) == 1100 and tr.mobs == 2 and tr.coin_lines == 1 and sn["coins"] == 1100, (tr.hourly_coin, tr.coin_b, tr.mobs))
s("canlı akışa 'sağlamadan eklenen coin' olarak girer", [a for _t, a in sn["recon_feed"]] == [600], sn["recon_feed"])
v = toplama(tr, v, 500)                               # (olağan toplama: 1.600)
v = kacan(tr, v, 700)                                 # +700, satırı yok ...
bekle(tr, 8, v)
coin(tr, 700)                                         # ... 8 sn sonra sayıldı (alttaki satır bir sonrakiyle okundu): 2.300
bekle(tr, 30, v)
r = tr.recon_summary()
s("satırı geç sayılan toplama eklenmez (çift sayım yok)", tr.coins == 2300 and (r["fix"], r["fix_n"], r["left"]) == (600, 1, 0), (tr.coins, r))
v = toplama(tr, v, 500)                               # 2.800
v = kacan(tr, v, 800)                                 # +800, satırı yok
bekle(tr, EKLE + 5, v)
s("ikinci kaçan satır da eklenir", tr.coins == 3600 and tr.recon_summary()["fix"] == 1400, (tr.coins, tr.recon_summary()))
coin(tr, 800)                                         # satırı eklemeden SONRA geldi
bekle(tr, 6, v)
r, sn = tr.recon_summary(), tr.snapshot()
s("eklenmiş tutarın satırı sonradan gelirse ekleme geri alınır", tr.coins == 3600 and (r["fix"], r["fix_n"], r["left"], r["over"]) == (600, 1, 0, 0)
  and [a for _t, a in sn["recon_feed"]] == [600] and tr.mobs == 6 and sum(tr.hourly_coin.values()) == 3600, (tr.coins, r, sn["recon_feed"], tr.mobs))
coin(tr, 900)                                         # satır önce okundu, altın 1,5 sn sonra değişti
altin(tr, v)
v += 900
altin(tr, v, dt=1.5)
bekle(tr, 30, v)
r = tr.recon_summary()
s("satır önce, altın biraz sonra: düzeltme de 'fazla' da yok", tr.coins == 4500 and (r["fix"], r["over"], r["left"]) == (600, 0, 0), (tr.coins, r))
coin(tr, 614)                                         # satır 674 yerine 614 okundu
v += 674
altin(tr, v)
bekle(tr, EKLE + 5, v)
r = tr.recon_summary()
s("eksik okunan tutarın farkı eklenir (614 okundu, cüzdan 674 arttı: +60)", tr.coins == 4500 + 674 and (r["fix"], r["fix_n"]) == (660, 2), (tr.coins, r))
coin(tr, 500)                                         # satır sayıldı ama cüzdan artmadı (aynı satır iki kez okundu gibi)
bekle(tr, 30, v)
r = tr.recon_summary()
s("cüzdanda karşılığı görülmeyen satır sayımdan DÜŞÜLMEZ; 'fazla' olarak görünür", tr.coins == 5174 + 500 and (r["fix"], r["over"], r["left"]) == (660, 500, -500), (tr.coins, r))
v += 500
altin(tr, v)                                          # aynı tutar sonradan cüzdana geldi (cüzdan bilgisi gecikmişti)
bekle(tr, 30, v)
r = tr.recon_summary()
s("... aynı tutar sonradan cüzdana gelirse 'fazla' kapanır, ekleme yapılmaz", tr.coins == 5674 and (r["fix"], r["over"], r["left"]) == (660, 0, 0), (tr.coins, r))
rep = core.build_report(tr.snapshot())
s("rapor: sağlamadan eklenen coin ve kaç kez", "sağlamadan eklenen 660 (2 kez) · kalan fark yok" in rep and "bu oturumda 2 kez, 660 coin" in rep,
  [l for l in rep.splitlines() if "ağlama" in l])
st = tr.status_dict(True)["saglama"]
s("durum.json: eklenen, ekleme sayısı, kalan fark", (st["eklenen"], st["ekleme_sayisi"], st["fazla"], st["kalan_fark"], st["duzeltme"]) == (660, 2, 0, 0, True), st)

tr = basla(yeni())
v = toplama(tr, 1000000, 700)
coin(tr, 700)                                         # toplama + aynı anda 5.000 harcama: cüzdan AZALDI
v += 700 - 5000
altin(tr, v)
bekle(tr, 40, v)
r = tr.recon_summary()
s("toplamayla aynı anda yapılan harcama: satır sayılır, hiçbir şey geri alınmaz", tr.coins == 1400 and (r["spent"], r["fix"], r["over"]) == (4300, 0, 700), (tr.coins, r))
v += 2000000
altin(tr, v)                                          # satış: büyük artış
bekle(tr, 40, v)
s("coin'e benzemeyen artış (satış) eklenmez", tr.coins == 1400 and tr.recon_summary()["other"] == 2000000 and tr.recon_summary()["fix"] == 0, tr.recon_summary())
bekle(tr, 60, v)                                      # bir dakika sonra, şehirde küçük bir satış (toplama büyüklüğünde ama görülmemiş bir tutar)
v += 800
altin(tr, v)
bekle(tr, 40, v)
r = tr.recon_summary()
s("farm bittikten sonra gelen küçük artış coin sayılmaz, eklenmez", tr.coins == 1400 and (r["other"], r["fix"]) == (2000800, 0), (tr.coins, r))

tr = basla(yeni())
v = toplama(tr, 1000000, 500)
saat.t += 40                                          # envanter kapalı: altın 40 sn görülmedi; o sırada 3 toplama (satırları okunamadı)
altin(tr, v + 2100)
bekle(tr, 40, v + 2100)
r = tr.recon_summary()
s("altının görülmediği aralıktaki artış eklenmez (ne olduğu bilinmez)", tr.coins == 500 and (r["wallet"], r["fix"]) == (500, 0), (tr.coins, r))

tr = basla(yeni())
v = toplama(tr, 1000000, 500)
v = kacan(tr, v, 600)                                 # +600, satır yok; okuyucu en alttaki satırı BEKLETİYOR (yazısı kesik)
tr.log_reader.held_now = True
bekle(tr, 60, v)
s("okuyucu satır bekletirken ekleme yapılmaz (satır bir sonrakiyle okunacak)", tr.coins == 500 and tr.recon_summary()["left"] == 600, tr.recon_summary())
tr.log_reader.held_now = False
bekle(tr, 2, v)
s("bekletme bitince (satır yine gelmediyse) eklenir", tr.coins == 1100 and tr.recon_summary()["fix"] == 600, tr.recon_summary())

tr = basla(yeni())                                    # satırlar art arda kaçıyor: 15 sn arayla dört toplama, hiçbirinin satırı yok
v = toplama(tr, 1000000, 500)
for i in range(4):
    bekle(tr, 14, v)
    v = kacan(tr, v, 600 + 10 * i)
bekle(tr, EKLE + 5, v)
r = tr.recon_summary()
s("satırlar art arda kaçsa da bağlam kopmaz: dört toplama da eklenir", r["fix"] == 600 + 610 + 620 + 630 and r["fix_n"] == 4 and r["other"] == 0
  and tr.coins == 500 + r["fix"], (tr.coins, r))
ev = [e for e in tr.olaylar if e[0] == "okuma"]
s("5 dakikada 3 ekleme: 'COİN SATIRLARI OKUNAMIYOR' uyarısı (bir kez)", len(ev) == 1 and "COİN SATIRLARI OKUNAMIYOR" in ev[0][1]
  and "DROP" in ev[0][1] and ev[0][2] == ("alarm" if tr.on("alarm_read") else "info"), ev)
saat.t += 400                                         # (ara: envanter kapalı)
altin(tr, v)
altin(tr, v)
v = kacan(tr, v, 500)                                 # uzun aradan sonra, satırı okunamayan ama TANIDIK tutar (500 daha önce satırda görüldü)
bekle(tr, EKLE + 5, v)
r = tr.recon_summary()
s("uzun aradan sonra gelen, daha önce görülmüş tutardaki artış coin sayılır ve eklenir", r["fix_n"] == 5 and r["other"] == 0 and tr.coins == 500 + 2460 + 500, (tr.coins, r))
s("uyarı 10 dakika içinde yinelenmez", len([e for e in tr.olaylar if e[0] == "okuma"]) == 1)

tr = basla(yeni(alarm_read=False))
v = toplama(tr, 1000000, 500)
for i in range(3):
    v = kacan(tr, v, 600)
    bekle(tr, 5, v)
bekle(tr, EKLE + 5, v)
ev = [e for e in tr.olaylar if e[0] == "okuma"]
s("'alarm_read' kapalıysa uyarı yalnızca Olaylar'a düşer (alarm değil)", len(ev) == 1 and ev[0][2] == "info" and tr.recon_summary()["fix_n"] == 3, (ev, tr.recon_summary()))

tr = basla(yeni(recon_fix=False))
v = toplama(tr, 1000000, 500)
v = kacan(tr, v, 600)
bekle(tr, 60, v)
r = tr.recon_summary()
s("'recon_fix' kapalıysa sağlama yalnızca ölçer (4.20 davranışı)", tr.coins == 500 and (r["fix"], r["left"], r["shown"], r["fixing"]) == (0, 600, 600, False), (tr.coins, r))
s("... raporda eski satır", "fark +600  (gözlem; sayımı değiştirmez)" in core.build_report(tr.snapshot()), [l for l in core.build_report(tr.snapshot()).splitlines() if "ağlama" in l])

tr = basla(yeni())
v = toplama(tr, 1000000, 500)
v = kacan(tr, v, 600)                                 # +600, satır yok; 5 sn sonra oturum bitiyor
bekle(tr, 5, v)
tr.finish()
r = tr.recon_summary()
s("oturum biterken bekleyen aday eklenir (satırı artık gelemez)", tr.coins == 1100 and (r["fix"], r["left"]) == (600, 0), (tr.coins, r))
t2 = takipci(main="SilentArcher", gold_enabled=True, inv_enabled=False)
t2.load_state(tr.dump_state(), note=False)
s("oturuma devam: eklenen coin ve akış kaydı korunur", t2.coins == 1100 and t2.recon["fix"] == 600 and t2.recon["fix_n"] == 1
  and [a for _t, a in t2.recon_log] == [600] and t2.mobs == 2, (t2.coins, t2.recon, list(t2.recon_log)))
st0 = tr.dump_state()
st0["data"]["recon"] = {"wallet": 5000, "counted": 4400, "other": 0, "spent": 0, "n": 7}      # 4.20'nin yazdığı kayıt: fark 600, düzeltme yok
st0["data"].pop("recon_log", None)
st0["data"]["coins"] = 4400
t3 = takipci(main="SilentArcher", gold_enabled=True, inv_enabled=False)
t3.load_state(st0, note=False)
for _ in range(40):
    saat.t += 1.0
    t3.check_timers(saat.t)
r = t3.recon_summary()
s("4.20 kaydındaki eski fark sonradan EKLENMEZ (kalan fark olarak görünür)", t3.coins == 4400 and (r["fix"], r["left"]) == (0, 600), (t3.coins, r))

tr = takipci(gold_enabled=True, inv_enabled=False)    # partide: diğer üyelerin tahmini coin'i
ortak.ekran_adi(tr, "SilentArcher", 2)
ortak.panel(tr, ["SilentArcher", "NaughtyThief", "SamGG"], tekrar=3)
okuma["n"] = 0
basla(tr)
v = toplama(tr, 1000000, 500)
v = kacan(tr, v, 600)                                 # +600, satır yok
bekle(tr, EKLE + 5, v)
est = tr.snapshot()["coin_est"]
s("eklenen coin parti tahminine de girer (diğer üyelere aynı tutar)", tr.coins == 1100 and est == {"NaughtyThief": 1100, "SamGG": 1100}, est)
coin(tr, 600)                                         # satırı sonradan geldi: ekleme geri alınır, satır kendi payını yazar
bekle(tr, 6, v)
est = tr.snapshot()["coin_est"]
s("ekleme geri alınınca parti tahmini de geri alınır", tr.coins == 1100 and est == {"NaughtyThief": 1100, "SamGG": 1100} and tr.recon["fix"] == 0, (tr.coins, est, tr.recon))

shutil.rmtree(TMP, ignore_errors=True)
s.bitir()
