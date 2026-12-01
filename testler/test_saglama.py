# -*- coding: utf-8 -*-
"""4.19 — coin sağlaması (gözlem) ve altının yalnızca değişince okunması.

Sağlama: topladığın her coin cüzdanını aynı tutarda artırır; mesaj kutusundan sayılan coin ile cüzdandaki artış
birbirinin sağlamasıdır. Bu sürümde yalnızca ölçülür (sayım değişmez). Tesseract gerekmez: altın okuması taklit edilir."""
import os, sys, glob, shutil, tempfile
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
s("raporda 'Sağlama' satırı ve notu", "Sağlama    : cüzdandaki coin artışı 1.300" in rep and "fark yok" in rep and "Sağlama (gözlem)" in rep,
  [l for l in rep.splitlines() if "ağlama" in l])
st = tr.status_dict(True)
s("durum.json'da 'saglama'", st["saglama"]["cuzdan_artisi"] == 1300 and st["saglama"]["fark"] == 0 and st["rakam_okuyucu"] is None, st["saglama"])
t2 = takipci(main="SilentArcher", gold_enabled=True, inv_enabled=False)
t2.load_state(tr.dump_state(), note=False)
s("oturuma devam: sağlama sayaçları korunur", t2.recon == tr.recon and t2.recon_summary()["on"] is False, t2.recon)
st0 = tr.dump_state()
del st0["data"]["recon"]                               # 4.18'in yazdığı kayıt
t3 = takipci(main="SilentArcher")
t3.load_state(st0, note=False)
s("4.18 kaydı (sağlama alanı yok) sorunsuz yüklenir", t3.recon == {"wallet": 0, "counted": 0, "other": 0, "spent": 0, "n": 0}, t3.recon)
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
    def __init__(self):
        self.lines, self.golds, self.flushed = [], [], 0

    def line(self, raw, parsed):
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

shutil.rmtree(TMP, ignore_errors=True)
s.bitir()
