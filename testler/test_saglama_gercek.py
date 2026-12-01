# -*- coding: utf-8 -*-
"""4.21 — sağlamanın sayımı düzeltmesi, GERÇEK oturumların ham kayıtlarıyla (Tesseract gerekmez; yerel veri gerekir).

Veri depoda yoktur (testler/veri/saglama_1: uygulamanın Raporlar/saglama altına yazdığı ham kayıtların kopyası); yoksa
test atlanır. Kayıt biçimi: zaman,tur,deger — c = sayılan coin satırı · g = altının yeni değeri · p = duraklat / devam.
  20261130_092911.csv   4.19, ölçek 1,1: temiz gece oturumu (2.750 coin satırı)
  20261201_092831.csv   4.19.x, ölçek 1,0: ilk 25 dakikada mesaj kutusu bölgesi son satırı kesiyordu, coin satırlarının
                        yarısı kaçtı (cüzdan 217.000 artarken 134.000 sayıldı); kalan saatler temiz
  20261201_144640.csv   4.20, ölçek 1,0: temiz oturum
Olaylar GERÇEK takipçiden geçirilir (satırlar handle_line ile, altın bakışları sağlamanın kendi girişinden); takipçinin
saati kayıttaki zamanlardan yürür. Beklenen: temiz oturumlarda HİÇ ekleme yok; bozuk dönemde kaçan coin cüzdandaki
artıştan tamamlanır ve uyarı ilk dakikalarda verilir."""
import os, sys, glob, time, collections
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import tracker

s = Sayac()
D = os.path.join(ortak.VERI, "saglama_1")
if not glob.glob(os.path.join(D, "*.csv")):
    s.atla("testler/veri/saglama_1 yok (yerel kayıt): sağlama düzeltmesi gerçek oturum kayıtlarıyla denetlenemedi")
    s.bitir()

TUR, KOR = 0.25, tracker.Tracker.GOLD_SEEN_GAP


def olaylar(path):
    ev = []
    for l in open(path, encoding="utf-8").read().splitlines()[1:]:
        p = l.split(",")
        if len(p) == 3:
            ev.append((float(p[0]), p[1], int(p[2])))
    return ev


def temizle(ev):
    """4.20 öncesi kayıtlar: Tesseract'ın YANLIŞ okuduğu altın değerleri ayıklanır (4.20'den beri altını rakam okuyucu
    okur; bu okumalar artık olmuyor). Yanlış okuma = bir önceki doğru değerden küçük ya da çok uzak olup ardından eski
    düzeye dönülen değer. Dönüş: (olaylar, ayıklanan sayısı)."""
    gi = [i for i, e in enumerate(ev) if e[1] == "g"]
    drop, last = set(), None
    for n, i in enumerate(gi):
        v = ev[i][2]
        if last is None or 0 <= v - last <= 20000:
            last = v
            continue
        nxt = [ev[j][2] for j in gi[n + 1:n + 4]]
        if nxt and all(0 <= x - v <= 20000 for x in nxt) and not any(0 <= x - last <= 20000 for x in nxt):
            last = v                                         # gerçek değişim (uygulama kapalıyken toplanan / harcama)
        else:
            drop.add(i)
    return [e for i, e in enumerate(ev) if i not in drop], len(drop)


def kor_araliklar(ev):
    """Altının GÖRÜLMEDİĞİ aralıklar [(başlangıç, bitiş)]. Ham kayıtta 'altına bakıldı, değişmemişti' satırı yoktur; kör
    aralık şöyle anlaşılır: bir altın artışı, bir önceki altın kaydından beri sayılan (birden çok) satırın TOPLAMINA
    eşittir ve o satırların ilki KOR sn'den eskidir: satırlar sayılırken altın okunamamış, sonra hepsi birden görülmüştür."""
    out, last, since = [], None, []
    for t, k, v in ev:
        if k == "c":
            since.append((t, v))
        elif k == "p":
            last, since = None, []
        elif k == "g":
            if last is not None and len(since) > 1 and t - since[0][0] > KOR and v - last[1] == sum(a for _t, a in since):
                out.append((last[0], t))
            last, since = (t, v), []
    return out


def oynat(ev, **cfg):
    """Olayları gerçek takipçiden geçirir. Dönüş: (takipçi, satırların toplamı, [(an, satır toplamı, eklenen)],
    'okuma' uyarılarının verildiği anlar)."""
    saat = ortak._Saat(ev[0][0] - 1.0)
    tracker.time = saat
    try:
        tr = ortak.takipci(main="SilentArcher", gold_enabled=True, inv_enabled=False, **cfg)
        kor = kor_araliklar(ev)
        ki, lines, hist, uy = 0, 0, [], []
        last, t, i, n = None, ev[0][0], 0, len(ev)
        while i < n:
            saat.t = t
            cs, g, nxt = [], None, t + TUR
            while i < n and ev[i][0] < nxt:
                _tt, k, v = ev[i]
                if k == "c":
                    cs.append(v)
                elif k == "g":
                    if g is not None:
                        break
                    g = v
                elif k == "p":
                    (tr.pause if v else tr.resume)()
                i += 1
            for a in cs:                                      # önce mesaj kutusu ...
                tr.handle_line("Picked up %d Coins." % a)
                lines += a
            while ki < len(kor) and kor[ki][1] < t:
                ki += 1
            blind = ki < len(kor) and kor[ki][0] < t < kor[ki][1]
            with tr.lock:                                     # ... sonra altın (process_gold'un sağlamaya verdiği bilgi)
                if g is not None:
                    if last is not None:
                        tr._recon_seen(t, last, g)
                    else:
                        tr._gold_seen = t                     # ilk okuma: karşılaştırılacak önceki değer yok
                        tr._recon_pend = 0
                    last = g
                elif last is not None and not blind:
                    tr._recon_seen(t)
            tr.check_timers(t)
            hist.append((t, lines, tr.recon["fix"]))
            if len(uy) < sum(1 for e in tr.olaylar if e[0] == "okuma"):
                uy.append(t)
            if i < n and ev[i][0] >= nxt + 60:                # uzun boşluk (uygulama kapalı / envanter kapalı): altın görülmez
                for k in range(1, 161):
                    saat.t = t + k * TUR
                    tr.check_timers(saat.t)
                t = ev[i][0]
            else:
                t = nxt
        saat.t = t + 1
        tr.finish()
        return tr, lines, hist, uy
    finally:
        tracker.time = time


def dilim(hist, t0, t1):
    """[t0, t1) aralığında satırlardan sayılan ve sağlamadan eklenen coin."""
    a = next((h for h in hist if h[0] >= t0), hist[-1])
    b = next((h for h in hist if h[0] >= t1), hist[-1])
    return b[1] - a[1], b[2] - a[2]


print("1) temiz oturumlar: hiç ekleme olmamalı")
for ad, en_az in (("20261130_092911.csv", 2500), ("20261201_144640.csv", 600)):
    p = os.path.join(D, ad)
    if not os.path.exists(p):
        s.atla("%s yok" % ad)
        continue
    ev = olaylar(p)
    nc = sum(1 for e in ev if e[1] == "c")
    tr, lines, hist, uy = oynat(ev)
    r = tr.recon_summary()
    print("   %s: %d coin satırı · satırlardan %d · cüzdan %d · eklenen %d (%d kez) · fazla %d · uyarı %d" % (
        ad, nc, lines, r["wallet"], r["fix"], r["fix_n"], r["over"], len(uy)))
    s("%s: %d coin satırı, hiç ekleme / geri alma / uyarı yok" % (ad, nc), nc >= en_az and (r["fix"], r["fix_n"], r["over"]) == (0, 0, 0)
      and not uy and tr.coins == lines, (nc, r, len(uy)))
    s("%s: cüzdandaki artış = sağlamaya giren satırlar (fark 0)" % ad, r["wallet"] == r["counted"] and r["left"] == 0 and r["other"] == 0, r)

print("2) satırların yarısının kaçtığı oturum (1.12.2026 sabahı)")
p = os.path.join(D, "20261201_092831.csv")
if os.path.exists(p):
    ev, nbad = temizle(olaylar(p))
    t0 = ev[0][0]
    tr, lines, hist, uy = oynat(ev)
    r = tr.recon_summary()
    bozuk, sonra = dilim(hist, t0, t0 + 1800), dilim(hist, t0 + 1800, ev[-1][0] + 60)
    print("   %d yanlış altın okuması ayıklandı · satırlardan %d · cüzdan %d · eklenen %d (%d kez) · fazla %d · diğer artış %d" % (
        nbad, lines, r["wallet"], r["fix"], r["fix_n"], r["over"], r["other"]))
    print("   ilk yarım saat: satırlardan %d + eklenen %d = %d · sonrası: satırlardan %d + eklenen %d · oturum %s'de başladı, uyarılar: %s" % (
        bozuk[0], bozuk[1], sum(bozuk), sonra[0], sonra[1], time.strftime("%H:%M:%S", time.localtime(t0)),
        [time.strftime("%H:%M:%S", time.localtime(x)) for x in uy]))
    s("veri doğru: ilk yarım saatte satırlardan ~134.000 coin sayılmış", 130000 <= bozuk[0] <= 138000, bozuk)
    s("bozuk dönemde kaçan coin cüzdandan tamamlanır: satır + eklenen, cüzdandaki ~217.000 artışa %2 içinde",
      80000 <= bozuk[1] <= 88000 and abs(sum(bozuk) - 217100) <= 0.02 * 217100, (bozuk, sum(bozuk)))
    s("temiz saatlerde ekleme yok denecek kadar az (en çok 3 toplama)", 0 <= sonra[1] <= 2500, sonra)
    s("sayım = satırlar + eklenen; satırı sayılan hiçbir coin düşülmez", tr.coins == lines + r["fix"] and r["fix"] > 0 and r["over"] <= 3000, (tr.coins, lines, r))
    metin = [e[1] for e in tr.olaylar if e[0] == "okuma"]
    s("uyarı verilir ('COİN SATIRLARI OKUNAMIYOR'); ilki oturumun ilk 3 dakikasında", len(uy) >= 1 and uy[0] - t0 <= 180
      and "COİN SATIRLARI OKUNAMIYOR" in metin[0], (uy[:1] and uy[0] - t0, metin[:1]))
    s("uyarı sorun sürdükçe 10 dakikada bir yinelenir, sorun bitince durur", 2 <= len(uy) <= 4 and all(x - t0 <= 1800 for x in uy),
      [round(x - t0) for x in uy])
    t2, lines2, _h, uy2 = oynat(ev, recon_fix=False)
    s("'recon_fix' kapalıyken aynı kayıt: sayım yalnızca satırlar, uyarı yok", t2.coins == lines2 == lines and t2.recon["fix"] == 0 and not uy2, (t2.coins, lines2))
else:
    s.atla("20261201_092831.csv yok")
s.bitir()
