# -*- coding: utf-8 -*-
"""Sol üstteki ad satırı ('Lv70 SilentArcher'): OCR metninden adın çıkarılması (core.hud_name) ve çizilmiş satırın okunması.

Örnek metinler GERÇEK ekran görüntülerinin OCR çıktılarıdır. 4.17'ye kadar kalıp 'Lv' harflerini de arıyordu; 'L' harfi
çerçevenin sol süsüne değdiği için sık bozuk okunur ve ad doğru okunduğu hâlde satır tanınmıyordu."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import Sayac, hud_ciz, zemin, tesseract_var
import numpy as np
import core

s_ = Sayac()

print("1) gerçek OCR çıktıları")
ORNEK = [
    ("* _Lv70 SilentArcher", "SilentArcher"), ("«_Lv70 SilentArcher", "SilentArcher"), ("©_Lv70 SilentArcher", "SilentArcher"),
    (".v70 Silentarcher", "Silentarcher"), ("“ .v70 Silentarcher", "Silentarcher"), ("1v70 Silentarcher", "Silentarcher"),
    ("~” 70 Silentarcher", "Silentarcher"), ("\\v70 SilentArcher", "SilentArcher"), ("of 170 SilentArcher", "SilentArcher"),
    ("A JAv7o Silentarcher", "Silentarcher"), ("ms _lLv6 1 PressNova", "PressNova"), ("»_LVv61PressNova", "PressNova"),
    ("~_Lv70SilentArcher |", "SilentArcher"), ("f “tv70 Silentarcher", "Silentarcher"), ("slv70 SilentArcher", "SilentArcher"),
    ("2 lv70 SilentArcher", "SilentArcher"), ("»_Lv61PressNova", "PressNova"), ("-_Lv61PressNova.", "PressNova"),
    ("> _Lv61PressNova__", "PressNova"), ("4 -\n~ Lv70 SilentArcher", "SilentArcher"), ("P” Lv70 SilentArcher _", "SilentArcher"),
    ("Lv70 SilentArcher", "SilentArcher"), ("Lv 70 SilentArcher", "SilentArcher"),
]
for text, want in ORNEK:
    s_("%-28r -> %s" % (text, want), core.hud_name(text) == want, core.hud_name(text))

print("2) sınır durumları")
for text, want in (("Lv83 Dark2Knight", "Dark2Knight"), ("Lv70Olaf", "Olaf"), ("Lv1 Abc", "Abc"), ("Lv70 Pre55Dreas", "Pre55Dreas"),
                   ("Lv59 PressNaughtyHunter", "PressNaughtyHunter"), ("Lv70 shh", "shh")):
    s_("%r -> %s" % (text, want), core.hud_name(text) == want, core.hud_name(text))
for text in ("", None, "SESLI ODALAR", "El Morad  609, 1260", "| 2480/2872", "1777/2067", "Lv70", "70", "Lv70 ab", "Lv70 12345", "Adonis Continent 360, 329"):
    s_("%r -> ad yok" % (text,), core.hud_name(text) is None, core.hud_name(text))

print("3) çizilmiş ad satırı (iki hazırlık da okur)")
if tesseract_var():
    for k, ad in ((1.0, "SilentArcher"), (1.1, "PressNova"), (1.25, "NaughtyHunter"), (1.5, "Degisikherif")):
        fr = hud_ciz(zemin(700, 280, "gok"), k=k, ad=ad)
        box = [int(round(v * k)) for v in (27, 7, 218, 29)]
        got = core.read_hud_all(np.ascontiguousarray(fr[box[1]:box[3], box[0]:box[2]]))
        ayni = lambda g: g is not None and g.lower() == ad.lower()        # (büyük/küçük harf OCR'da oynayabilir: 'Silentarcher')
        s_("ölçek x%.2f '%s'" % (k, ad), any(ayni(g) for g in got) and all(g is None or ayni(g) for g in got), got)
        old = [int(round(v * k)) for v in (13, 7, 154, 29)]                       # 4.17'nin dar kutusu (sol süs dahil)
        wide = core.widen_hud(old, k)
        got = core.read_hud(np.ascontiguousarray(fr[wide[1]:wide[3], wide[0]:wide[2]]))
        s_("   eski kayıtlı kutuyla da (genişletilerek)", ayni(got), got)
    s_("boş / geçersiz kare hata vermez", core.read_hud_all(np.zeros((0, 0, 3), np.uint8)) == [None, None] and core.read_hud(None) is None)
else:
    s_.atla("Tesseract yok: çizilmiş satır okunamadı")
s_.bitir()
