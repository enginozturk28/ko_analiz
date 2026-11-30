# -*- coding: utf-8 -*-
"""Farklı ekran boyutlarında ve arayüz ölçeklerinde 'Otomatik bul' (autodetect.detect) ve boyut değişimine uyum (refit).

Elde yalnızca 1920x1080 gerçek görüntü var. Knight Online arayüzü çözünürlükle ÖLÇEKLENMEZ, köşelere tutunur: sol üstte
kendi barların, sol altta sohbet, sağ altta mesaj kutusu, sağda envanter. Bu test gerçek bir kareyi parçalarına ayırır ve
parçaları başka boyuttaki bir tuvale AYNI KÖŞELERE yerleştirir (istenirse arayüz ölçeği de değiştirilerek); sonra o
tuvalde bölgelerin doğru yerde bulunduğunu ve okunabildiğini denetler.

SINIRI: yerleşim varsayımı uygulamanınkiyle aynıdır (köşelere tutunma). Oyunun başka bir çözünürlükte pencereleri
gerçekten nereye koyduğu ancak o çözünürlükte alınmış gerçek görüntüyle doğrulanır; yeni monitörde ilk iş Kurulum >
'Otomatik bul' sonucuna bir kez bakmaktır. Gerçek görüntü yoksa test atlanır."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import Sayac, gercek_kareler, sabit_kareler, oku, tesseract_var
import numpy as np, cv2
import core, autodetect, detectors

s_ = Sayac()
if not tesseract_var():
    s_.atla("Tesseract yok")
    s_.bitir()


def kaynak_sec():
    """Her şeyin göründüğü (kendi barı, parti, envanter, mesaj kutusu bulunmuş) gerçek kareler: ölçek başına bir tane.
    testler/veri/tam_ekran'da seçilmiş kareler varsa onlar (sonuç her çalıştırmada aynı olsun); yoksa uygulamanın
    kaydettiği son görüntüler taranır."""
    sabit = sabit_kareler()
    out = {}
    for p in (sabit or list(reversed(gercek_kareler()[-60:]))):
        fr = oku(p)
        if fr is None or fr.shape[:2] != (1080, 1920):
            continue
        r = autodetect.detect(fr)
        how = {k: v["how"] for k, v in r["info"].items()}
        if all(how.get(k) == autodetect.FOUND for k in ("self", "hud", "party_hp", "inventory", "log", "chat")) and r["info"]["hud"]["detail"]:
            key = os.path.basename(p) if sabit else round(r["scale"], 1)      # seçilmiş karelerin hepsi; taramada ölçek başına bir
            if key not in out:
                out[key] = (os.path.basename(p), fr, r)
        if len(out) >= (3 if sabit else 2):
            break
    return out


def yerlestir(src, r0, W, H, k1, envanter=True):
    """Kaynak karedeki arayüz parçalarını W x H tuvale, tutundukları köşeye göre (ölçek k1) yerleştirir.
    Dönüş: (tuval, beklenen bölgeler, görünürlük {"inventory": bool, "party_hp": bool}) — küçük ekranlarda pencereler üst
    üste biner (oyunda da öyle); başka parçanın altında kalan pencere denetlenmez."""
    H0, W0 = src.shape[:2]
    k0 = r0["scale"]
    f = k1 / k0
    reg = r0["regions"]
    world = src[int(H0 * 0.30):int(H0 * 0.62), int(W0 * 0.30):int(W0 * 0.62)]          # oyun dünyası (arayüzsüz orta bölge)
    canvas = cv2.resize(world, (W, H), interpolation=cv2.INTER_LINEAR)

    def tr(box, ax, ay):
        """Kutuyu köşesine göre taşır. ax: 'L' | 'R', ay: 'T' | 'B'."""
        x0, y0, x1, y1 = box
        nx0 = x0 * f if ax == "L" else W - (W0 - x0) * f
        nx1 = x1 * f if ax == "L" else W - (W0 - x1) * f
        ny0 = y0 * f if ay == "T" else H - (H0 - y0) * f
        ny1 = y1 * f if ay == "T" else H - (H0 - y1) * f
        return [nx0, ny0, nx1, ny1]

    def paste(box, ax, ay):
        x0, y0, x1, y1 = [int(round(v)) for v in box]
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W0, x1), min(H0, y1)
        piece = src[y0:y1, x0:x1]
        d = tr([x0, y0, x1, y1], ax, ay)
        dx0, dy0 = int(round(d[0])), int(round(d[1]))
        w, h = int(round((x1 - x0) * f)), int(round((y1 - y0) * f))
        if w < 4 or h < 4:
            return None
        if abs(f - 1.0) > 1e-6:
            piece = cv2.resize(piece, (w, h), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)
        sx0, sy0 = max(0, -dx0), max(0, -dy0)
        ex, ey = min(W, dx0 + w), min(H, dy0 + h)
        if ex - max(0, dx0) < 4 or ey - max(0, dy0) < 4:
            return None
        canvas[max(0, dy0):ey, max(0, dx0):ex] = piece[sy0:sy0 + ey - max(0, dy0), sx0:sx0 + ex - max(0, dx0)]
        return [max(0, dx0), max(0, dy0), ex, ey]

    pad = lambda b, l, t, r, bt: [b[0] - l * k0, b[1] - t * k0, b[2] + r * k0, b[3] + bt * k0]
    paste([0, 0, 300 * k0, 100 * k0], "L", "T")                                    # kendi barların + ad
    par_d = paste(pad(reg["party_hp"], 30, 40, 30, 10), "L" if reg["party_hp"][0] < W0 / 2 else "R", "T")
    inv_d = paste(pad(reg["inventory"], 40, 150, 30, 60), "R", "T") if envanter else None   # envanter penceresi (altın üstte)
    chat_d = paste([0, H0 - 290 * k0, 740 * k0, H0], "L", "B")                     # sohbet + alt sekmeler (sol)
    log_d = paste([W0 - 540 * k0, H0 - 360 * k0, W0, H0], "R", "B")                # mesaj kutusu + sekmeleri (sağ)
    over = lambda a, b: bool(a and b) and a[1] < b[3] and b[1] < a[3] and a[0] < b[2] and b[0] < a[2]
    inv_e = tr(pad(reg["inventory"], 0, 45, 0, 0), "R", "T")                         # ızgara + üstündeki altın satırı
    par_e = tr(reg["party_hp"], "L" if reg["party_hp"][0] < W0 / 2 else "R", "T")
    vis = {"inventory": bool(inv_d) and not over(inv_e, log_d) and not over(inv_e, chat_d),      # (sonradan yapıştırılan parçanın altında mı)
           "party_hp": bool(par_d) and not over(par_e, chat_d) and not over(par_e, log_d) and not over(par_e, inv_d)}
    exp = {"self": tr(reg["self"], "L", "T"), "hud": tr(reg["hud"], "L", "T"),
           "party_hp": tr(reg["party_hp"], "L" if reg["party_hp"][0] < W0 / 2 else "R", "T"),
           "inventory": tr(reg["inventory"], "R", "T"), "gold": tr(reg["gold"], "R", "T"),
           "log": tr(reg["log"], "R", "B"), "chat": tr(reg["chat"], "L", "B")}
    return canvas, exp, vis


def yakin(a, b, tol):
    return a is not None and all(abs(x - y) <= tol for x, y in zip(a, b))


def dolu(fr, box):
    """Takipteki sayaçla (InventoryReader) kutudaki dolu slot sayısı; görünmüyorsa None."""
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    r = detectors.InventoryReader(7, 4).read(np.ascontiguousarray(fr[y0:y1, x0:x1]))
    return r["used"] if r["visible"] else None


kaynaklar = kaynak_sec()
if not kaynaklar:
    s_.atla("her şeyin göründüğü gerçek oyun karesi bulunamadı (Raporlar/Goruntuler ya da testler/veri/tam_ekran)")
    s_.bitir()

BOYUT = [(1920, 1080), (2560, 1440), (3440, 1440), (3840, 2160), (1600, 900), (1366, 768), (1280, 720), (1024, 768)]
for k0, (name, src, r0) in sorted(kaynaklar.items()):
    ad0 = r0["info"]["hud"]["detail"]
    inv0 = dolu(src, r0["regions"]["inventory"])
    print("kaynak kare: %s · ölçek x%.2f · karakter %s · envanterde %s dolu slot" % (name, r0["scale"], ad0, inv0))
    print("  1) aynı ölçekte, farklı ekran boyutları")
    for W, H in BOYUT:
        fr, exp, vis = yerlestir(src, r0, W, H, r0["scale"])
        r = autodetect.detect(fr)
        g = r["regions"]
        tag = "%dx%d" % (W, H)
        s_("%s: ölçek aynı ölçülür" % tag, abs(r["scale"] - r0["scale"]) <= 0.02, r["scale"])
        s_("%s: kendi barların + ad (%s)" % (tag, ad0), yakin(g.get("self"), exp["self"], 3) and (r["info"]["hud"]["detail"] or "").lower() == ad0.lower(), (g.get("self"), exp["self"], r["info"]["hud"]["detail"]))
        s_("%s: mesaj kutusu sağ alta tutunur" % tag, r["info"]["log"]["how"] == autodetect.FOUND and yakin(g.get("log")[1:], exp["log"][1:], 3)
           and abs(g["log"][0] - exp["log"][0]) <= 12, (g.get("log"), [round(v) for v in exp["log"]], r["info"]["log"]))
        s_("%s: sohbet kutusu sol alta tutunur" % tag, yakin(g.get("chat"), exp["chat"], 4), (g.get("chat"), [round(v) for v in exp["chat"]]))
        if vis["party_hp"]:
            s_("%s: parti paneli" % tag, yakin(g.get("party_hp"), exp["party_hp"], 4), (g.get("party_hp"), [round(v) for v in exp["party_hp"]]))
        if vis["inventory"]:
            s_("%s: envanter ve altın (%s dolu slot)" % (tag, inv0), yakin(g.get("inventory"), exp["inventory"], 3) and yakin(g.get("gold"), exp["gold"], 3)
               and dolu(fr, g["inventory"]) == inv0, (g.get("inventory"), [round(v) for v in exp["inventory"]], g.get("inventory") and dolu(fr, g["inventory"])))
        gizli = [core.REGION_NAMES[k] for k in ("party_hp", "inventory") if not vis[k]]
        if gizli:
            print("  (bilgi) %s: %s başka pencerenin altında kalıyor; denetlenmedi" % (tag, ", ".join(gizli)))
    print("  2) boyut değişince bölgeler yeniden bulunur (yeni monitör): refit")
    cfg = dict(core.DEFAULT_CONFIG, regions=dict(r0["regions"]), regions_size=[1920, 1080], ui_scale=r0["scale"])
    cfg["regions"]["alert"] = [653, 378, 1267, 706]
    fr, exp, vis = yerlestir(src, r0, 2560, 1440, r0["scale"])
    fo = autodetect.Follower()
    a = fo.step(fr, cfg, 4, True)
    b = fo.step(fr, cfg, 4, True)
    s_("ilk denetim bekler (pencere sürüklenirken ara boyutlar), ikincisi bölgeleri yeniden bulur", a == {} and b.get("size") == [2560, 1440], (a, b.get("size")))
    s_("yeni bölgeler doğru yerde", all(yakin(b.get(k), exp[k], 12 if k == "log" else 4) for k in ("self", "hud", "party_hp", "inventory", "log", "chat")),
       {k: b.get(k) for k in ("log", "chat", "inventory")})
    s_("ekran ortası (ölüm / bağlantı kutusu) alanı da yeni boyuta göre", b.get("alert") == [int(round(2560 * 0.34)), int(round(1440 * 0.35)), int(round(2560 * 0.66)), int(round(1440 * 0.654))], b.get("alert"))
    if yerlestir(src, r0, 1920, 1080, r0["scale"])[2]["inventory"]:     # (envanter mesaj kutusu parçasına girmiyorsa denenebilir)
        kapali, _e, _v = yerlestir(src, r0, 2560, 1440, r0["scale"], envanter=False)   # envanter penceresi kapalıyken
        c = autodetect.refit(kapali, cfg)
        bek = autodetect._reanchor(r0["regions"]["inventory"], 1920, 1080, 2560, 1440)  # yakın olduğu kenarlara uzaklığını korur
        s_("o an kapalı olan envanter eski yerinden, yakın olduğu kenarlara göre taşınır ('moved')", "inventory" in c.get("moved", []) and c.get("inventory") == bek,
           (c.get("moved"), c.get("inventory"), bek))
    print("  3) farklı arayüz ölçekleri (parçalar büyütülüp küçültülerek)")
    for (W, H), k1 in (((1920, 1080), 0.9), ((2560, 1440), 1.0), ((2560, 1440), 1.25), ((3840, 2160), 1.5), ((3840, 2160), 1.8), ((1920, 1080), 1.2)):
        if abs(k1 - r0["scale"]) < 0.01:
            continue
        fr, exp, vis = yerlestir(src, r0, W, H, k1)
        r = autodetect.detect(fr)
        g = r["regions"]
        tag = "%dx%d x%.2f" % (W, H, k1)
        tol = max(4, int(round(5 * k1)))
        s_("%s: ölçek ölçülür" % tag, abs(r["scale"] - k1) <= 0.03, r["scale"])
        s_("%s: kendi barların + ad" % tag, yakin(g.get("self"), exp["self"], tol) and (r["info"]["hud"]["detail"] or "").lower() == ad0.lower(), (g.get("self"), [round(v) for v in exp["self"]], r["info"]["hud"]["detail"]))
        s_("%s: mesaj ve sohbet kutuları" % tag, yakin(g.get("log")[1:], exp["log"][1:], tol + 2) and yakin(g.get("chat"), exp["chat"], tol + 4), (g.get("log"), [round(v) for v in exp["log"]], g.get("chat"), [round(v) for v in exp["chat"]]))
        if vis["party_hp"]:
            # (kutunun alt kenarı = 8 üyelik yükseklik: üye aralığındaki 1 piksellik yuvarlama 8 katına çıkar)
            s_("%s: parti paneli" % tag, yakin(g.get("party_hp")[:3], exp["party_hp"][:3], tol + 6) and abs(g["party_hp"][3] - exp["party_hp"][3]) <= tol + 14,
               (g.get("party_hp"), [round(v) for v in exp["party_hp"]]))
        if vis["inventory"]:
            s_("%s: envanter" % tag, yakin(g.get("inventory"), exp["inventory"], tol), (g.get("inventory"), [round(v) for v in exp["inventory"]], r["info"]["inventory"]))
s_.bitir()
