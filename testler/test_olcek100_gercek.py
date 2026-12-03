# -*- coding: utf-8 -*-
"""Mesaj kutusu bölgesi ve okuyucu, GERÇEK oyun kareleriyle (uzun test; Tesseract ve yerel veri gerekir). 4.19.2.

Veri depoda yoktur (testler/veri/, başka oyuncuların adlarını içerir); yoksa test atlanır:
  olcek100_1/   arayüz ölçeği 1,0: mesaj kutusu kareleri ÇEVRESİYLE (log_*.png, her yanda pay), altın alanı
                (altin_*.png), tam kareler (tam_*.png), meta.json. 200 saniyelik gerçek farm: 32 coin satırı, 11 drop.
  olcek110_1/   arayüz ölçeği 1,1: tam kareler (tam_*.png)

O oturumda uygulama mesaj kutusunu [1509, 724, 1918, 996] olarak bulmuştu: alt kenar en yeni satırı ortasından
kesiyor (satırlar 988-998 arasında), coin satırlarının 32'de 17'si sayılıyordu. Denetlenen:
1) bölge bulma artık kutuyu satır kesmeyecek yerde buluyor; eski kesik bölge kendiliğinden onarılıyor
2) okuyucu, ESKİ kesik bölgeyle bile satır kaybetmiyor (yalnızca kaydın son satırı, ardından satır gelmediği için bekler)
3) düzeltilmiş bölgeyle her coin satırı sayılıyor ve toplam, cüzdandaki artışa eşit"""
import os, sys, glob, json, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import numpy as np
import core, autodetect as ad

s = Sayac()
D = os.path.join(ortak.VERI, "olcek100_1")
if not ortak.tesseract_var():
    s.atla("Tesseract yok: gerçek karelerle bölge / okuyucu ölçümü yapılamadı")
    s.bitir()
if not os.path.exists(os.path.join(D, "meta.json")):
    s.atla("testler/veri/olcek100_1 yok (yerel kayıt): gerçek karelerle bölge / okuyucu ölçümü yapılamadı")
    s.bitir()
meta = json.load(open(os.path.join(D, "meta.json"), encoding="utf-8"))
ESKI, pad, frames = meta["regions"]["log"], meta["pad"], meta["frames"]
x_off, y_off = ESKI[0] - pad[0], ESKI[1] - pad[1]          # mesaj kutusu kesitinin ekrandaki yeri


def kesiyor(fr, box):
    """Kutunun alt kenarı bir yazı satırını kesiyor mu (kenarın üstünde en az 3 piksel yazı olan öbek)."""
    x0, _y0, x1, y1 = box
    on = core.text_mask(fr[y1 - 40:min(fr.shape[0], y1 + 24), x0:x1 - 38]).sum(axis=1) >= 2
    if not (on[39] and on[40]):
        return False
    a = 39
    while a > 0 and on[a - 1]:
        a -= 1
    return 40 - a >= 3


print("1) bölge bulma (tam kareler)")
tam = sorted(glob.glob(os.path.join(D, "tam_*.png")))
s("ölçek 1,0 tam kareleri var", len(tam) >= 3, len(tam))
for p in tam[:4]:
    fr = ortak.oku(p)
    r = ad.detect(fr)
    lb = r["regions"]["log"]
    ad_ = os.path.basename(p)
    s("%s: eski bölge son satırı kesiyordu (veri doğru)" % ad_, kesiyor(fr, ESKI))
    s("%s: mesaj kutusu satır kesmeyecek yerde bulunur (alt kenar 1007)" % ad_, lb[3] == 1007 and not kesiyor(fr, lb) and r["info"]["log"]["how"] == ad.FOUND, lb)
    fit = ad.fit_log_bottom(fr, ESKI, 1.0)
    s("%s: eski kesik bölge kendiliğinden onarılır (alt kenar 1004, başka kenar değişmez)" % ad_,
      fit == ESKI[:3] + [1004] and not kesiyor(fr, fit), fit)
for p in sorted(glob.glob(os.path.join(ortak.VERI, "olcek110_1", "tam_*.png")))[:2]:
    fr = ortak.oku(p)
    lb = ad.detect(fr)["regions"]["log"]
    s("%s (ölçek 1,1): bölge dünkü yerinde, onarım gerekmiyor" % os.path.basename(p), lb == [1462, 701, 1918, 1000]
      and ad.fit_log_bottom(fr, lb, 1.098) is None, lb)

print("2) okuyucu (200 saniyelik gerçek kayıt)")
gfiles = sorted(glob.glob(os.path.join(D, "altin_*.png")))
g0 = next((v for v in (core.read_gold(ortak.oku(f)) for f in gfiles[:12]) if v), None)
g1 = next((v for v in (core.read_gold(ortak.oku(f)) for f in reversed(gfiles[-12:])) if v), None)
cuzdan = (g1 - g0) if g0 and g1 else None
s("cüzdandaki artış okundu", bool(cuzdan) and 15000 < cuzdan < 40000, (g0, g1))


def oynat(box, adim=0.25):
    """Kareleri uygulamanın hızıyla (saniyede 4 tur) gerçek takipçiden geçirir: (coin satırı, coin, drop, okuyucu sayaçları)."""
    tr = ortak.takipci(main="SilentArcher", inv_enabled=False, gold_enabled=False)
    x0, y0, x1, y1 = box[0] - x_off, box[1] - y_off, box[2] - x_off, box[3] - y_off
    last = frames[0][1] - adim
    for num, t in frames:
        if t - last < adim:
            continue
        last = t
        tr.process_log(np.ascontiguousarray(ortak.oku(os.path.join(D, "log_%05d.png" % num))[y0:y1, x0:x1]))
    tr._flush_pending(time.time() + 99)
    sn = tr.snapshot()
    return sn["coin_lines"], sn["coins"], sum(sum(c.values()) for c in sn["items"].values()), dict(tr.log_reader.stats), [a for _t, a in tr.coin_log]


iyi = oynat([ESKI[0], 712, ESKI[2], 1004])
s("düzeltilmiş bölge: her coin satırı sayılır, toplam cüzdandaki artışa eşit", iyi[1] == cuzdan and iyi[0] >= 30 and iyi[3]["cut"] == 0,
  (iyi[0], iyi[1], cuzdan))
bulunan = oynat([ESKI[0], 735, ESKI[2], 1007])
s("bölge bulmanın şimdi verdiği kutu: aynı sonuç", bulunan[:3] == iyi[:3], (bulunan[:3], iyi[:3]))
kesik = oynat(ESKI)
s("eski kesik bölge: okuyucu satır kaybetmez (yalnızca kaydın son satırı bekler)", kesik[4] == iyi[4][:-1] and kesik[2] == iyi[2]
  and kesik[3]["giveup"] == 0, (kesik[0], iyi[0], kesik[2], iyi[2]))
s("... kesik satır 'olduğu gibi' okunmak yerine bekletilmiştir", kesik[3]["cut"] > 50 and kesik[3]["held"] >= kesik[3]["cut"], kesik[3])

print("3) parti paneli adları (ölçek 1,0 kaydı): seçili üyenin çerçevesi adın sonuna harf eklemez (4.20)")
pf = sorted(glob.glob(os.path.join(ortak.VERI, "panel100_1", "panel_*.png")))
if len(pf) >= 40:
    import collections
    import detectors
    hp = detectors.PartyHP()
    say, n = {0: collections.Counter(), 1: collections.Counter()}, 0
    for i, p in enumerate(pf):
        fr = ortak.oku(p)
        slots = hp.analyze(fr, 8)
        if i % 4:
            continue
        n += 1
        for v in (0, 1):
            for slot, nm in hp.read_names(fr, slots, force=True, variant=v).items():
                say[v][(slot, nm)] += 1
    print("   %d kare · ikili okuma %s" % (n, dict(say[1])))
    # 4.19.2'ye kadar seçili üye (3. sırada, 'SilentBoss') ikili okumada karelerin %14'ünde 'SilentBosslh' okunuyordu
    s("ikili okuma: üç üyenin adı da karelerin en az %95'inde doğru (seçili üye dahil)",
      all(say[1][(i, a)] >= 0.95 * n for i, a in ((0, "SilentArcher"), (1, "NaughtyThief"), (2, "SilentBoss"))), dict(say[1]))
    s("ikili okumada adın sonuna eklenmiş harf yok", not [k for k in say[1] if k[1].startswith("SilentBoss") and k[1] != "SilentBoss"], dict(say[1]))
    s("gri okuma: seçili üyenin adı karelerin en az %95'inde doğru", say[0][(2, "SilentBoss")] >= 0.95 * n and say[0][(0, "SilentArcher")] >= 0.95 * n, dict(say[0]))
else:
    s.atla("testler/veri/panel100_1 yok (yerel kayıt): parti adı okuması gerçek karelerle denetlenemedi")

print("4) kutu KÖŞEDE DEĞİLKEN (4.22): aynı kayıt, kutu 20 piksel sola ve 24 piksel yukarı taşınmış gibi")
# 2.12.2026'daki gerçek düzen: kutu sağ kenardan 20 piksel içeride, köşedeki yerinden 24 piksel yukarıda; sağında oyun
# zemini görünüyor. 4.21 bölgenin sağ kenarını ekran kenarında bırakıyordu: kaydırma çubuğunun düğmeleri okuyucunun
# karesine giriyordu. Kayıttaki her kare (kutunun çevresiyle birlikte) 1920x1080'lik bir sahneye kaydırılarak yapıştırılır;
# bölgeyi uygulamanın KENDİ izleme kodu (autodetect.Follower) bulur, satırları gerçek takipçi sayar.
SAHNE = ortak.zemin(1920, 1080, "orman", 7)
DX, DY = 20, 24


def sahne(num):
    fr = ortak.oku(os.path.join(D, "log_%05d.png" % num))
    img = SAHNE.copy()
    img[y_off - DY:y_off - DY + fr.shape[0], x_off - DX:x_off - DX + fr.shape[1]] = fr
    return img


def oynat_sahne(box, adim=0.25, renk=True):
    """oynat() gibi, ama kareler taşınmış kutulu sahneden kesilir. Ek dönüş: okuyucunun karesinin sağ ucunda (son 8 sütun)
    yazı sayılan piksel bulunan kare sayısı (kaydırma çubuğu kareye giriyor mu; eski maskeyle ölçülür).
    renk=False: 4.22'nin okuyucusu (yazı parlaklığa göre ayrılır; 5.0'ın renk kipi kapalı)."""
    tr = ortak.takipci(main="SilentArcher", inv_enabled=False, gold_enabled=False, log_color=renk)
    x0, y0, x1, y1 = box
    last, leke = frames[0][1] - adim, 0
    for num, t in frames:
        if t - last < adim:
            continue
        last = t
        crop = np.ascontiguousarray(sahne(num)[y0:y1, x0:x1])
        leke += bool(core.text_mask(crop[:, :crop.shape[1] - tr.log_reader.crop_right])[:, -8:].any())
        tr.process_log(crop)
    tr._flush_pending(time.time() + 99)
    sn = tr.snapshot()
    return sn["coin_lines"], sn["coins"], sum(sum(c.values()) for c in sn["items"].values()), dict(tr.log_reader.stats), leke


eski_bolge = [ESKI[0] - DX, 735 - DY, ESKI[2], 1007 - DY]      # 4.21: dikey yer doğru, sağ kenar ekran kenarında (1918)
dogru = [ESKI[0] - DX, 735 - DY, ESKI[2] - DX, 1007 - DY]
ilk = sahne(frames[0][0])
s("taşınmış kutunun köşesi kaydırma çubuğundan bulunur", ad.find_log_bar(ilk, 1.0) == (dogru[2], dogru[3]), ad.find_log_bar(ilk, 1.0))
cfg = {"regions": {"log": list(eski_bolge)}, "ui_scale": 1.0, "regions_size": [1920, 1080], "auto_follow": True, "inv_enabled": False}
fo = ad.Follower()
adim1 = fo.step(ilk, cfg, None, None, now=1000.0)
adim2 = fo.step(sahne(frames[40][0]), cfg, None, None, now=1000.0 + ad.Follower.LOG_EVERY + 1)
s("takipte bölge iki denetimde kutuya oturur (sağ kenar 1918 -> 1898)", "log" not in adim1 and adim2.get("log") == dogru, (adim1, adim2))
bozuk = oynat_sahne(eski_bolge, renk=False)
print("   4.21'in bölgesi, 4.22'nin okuyucusu : coin satırı %d · coin %d · drop %d · veto %d · kısmi %d · vazgeçme %d · çubuğun kareye girdiği kare %d"
      % (bozuk[0], bozuk[1], bozuk[2], bozuk[3]["veto"], bozuk[3]["partial"], bozuk[3]["giveup"], bozuk[4]))
s("veri sorunu yeniden üretiyor: 4.21'in bölgesinde kaydırma çubuğu okuyucunun karesine giriyor ve hizalama bozuluyor",
  bozuk[4] > 100 and (bozuk[0] < iyi[0] or bozuk[3]["veto"] + bozuk[3]["partial"] > 0), (bozuk[:3], bozuk[4]))
# 5.0: renk kipinde kaydırma çubuğunun düğmeleri (turuncu, camgöbeği) yazı sayılmaz: bölge yanlış kalsa bile satır kaçmaz
renkli = oynat_sahne(eski_bolge)
print("   4.21'in bölgesi, 5.0 renk kipi       : coin satırı %d · coin %d · drop %d · veto %d · kısmi %d · vazgeçme %d · renk kipiyle okunan kare %d"
      % (renkli[0], renkli[1], renkli[2], renkli[3]["veto"], renkli[3]["partial"], renkli[3]["giveup"], renkli[3]["color"]))
s("5.0 renk kipi: aynı yanlış bölgede de her coin satırı sayılır, hizalama temiz", renkli[:3] == iyi[:3] and renkli[3]["veto"] == 0
  and renkli[3]["partial"] == 0 and renkli[3]["giveup"] == 0 and renkli[3]["color"] > 100 and renkli[3]["legacy"] <= 3, (renkli[:3], iyi[:3], renkli[3]))
if adim2.get("log"):
    yeni = oynat_sahne(adim2["log"])
    print("   bulunan bölge   : coin satırı %d · coin %d · drop %d · veto %d · kısmi %d · vazgeçme %d · çubuğun kareye girdiği kare %d"
          % (yeni[0], yeni[1], yeni[2], yeni[3]["veto"], yeni[3]["partial"], yeni[3]["giveup"], yeni[4]))
    s("bulunan bölgeyle: her coin satırı sayılır, toplam cüzdandaki artışa eşit (köşedeki kutuyla aynı sonuç)", yeni[:3] == iyi[:3], (yeni[:3], iyi[:3]))
    s("... kaydırma çubuğu kareye girmez; hizalama temiz (veto / kısmi / vazgeçme 0)", yeni[4] == 0 and yeni[3]["veto"] == 0
      and yeni[3]["partial"] == 0 and yeni[3]["giveup"] == 0, (yeni[4], yeni[3]))
s.bitir()
