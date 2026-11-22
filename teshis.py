# -*- coding: utf-8 -*-
"""KO Takip teşhis (konsoldan): uygulamadaki 'Test Et' ile aynı okumayı yapar, sonucu ve bölge kesitlerini
'teshis' klasörüne kaydeder. Oyun açık olmalı (küçültülmüş olmasın).
4.2: eski sürüm bölgeleri ekran koordinatı sanıyordu; artık uygulamayla aynı yakalama (oyun penceresi) kullanılır."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass
import cv2
import core, capture, tracker

out = os.path.join(HERE, "teshis")
os.makedirs(out, exist_ok=True)
L = []


def p(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    L.append(s)


p("KO Takip v%s" % core.VERSION)
p("Tesseract:", core.tesseract_version() or "ÇALIŞMIYOR (Kur_ve_Baslat.bat'ı çalıştır)")
cfg = core.load_config(os.path.join(HERE, "ko_takip.json"))
with capture.Capturer(cfg.get("capture"), cfg.get("game_process"), cfg.get("game_title")) as cap:
    capture.to_client_space(cfg, cap)
    frame, warn = cap.grab(wait=2.0)
    p(cap.report())
if frame is None:
    p("Görüntü alınamadı:", warn)
else:
    p("Oyun görüntüsü: %dx%d" % (frame.shape[1], frame.shape[0]))
    full = frame.copy()
    for k, r in tracker.diagnose(frame, cfg["regions"], cfg).items():
        p("\n== %s  bölge=%s" % (core.REGION_NAMES.get(k, k), cfg["regions"].get(k)))
        for line in r["lines"]:
            p("  " + line)
        if r["crop"] is not None:
            cv2.imencode(".png", r["crop"])[1].tofile(os.path.join(out, k + ".png"))
            x0, y0, x1, y1 = cfg["regions"][k]
            cv2.rectangle(full, (x0, y0), (x1, y1), (0, 255, 0), 2)
    cv2.imencode(".png", full)[1].tofile(os.path.join(out, "ekran_bolgeler.png"))
with open(os.path.join(out, "teshis.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(L))
p("\nTamam. 'teshis' klasöründeki teshis.txt ve png dosyalarını Claude'a gönder.")
