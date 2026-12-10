# -*- coding: utf-8 -*-
"""5.1 — düşme oranı: bir eşya kaç mobda bir düşüyor.

Kesilen mob sayısı coin satırlarından bilinir (her mobun kutusundan bir coin satırı gelir); eşya adetleri drop
satırlarından. Oran = mob / adet. Drop'lar sayfasında (arayüz), raporda ve Geçmiş'te spot bazında gösterilir.
Dosyalara ve çalışan uygulamaya dokunmaz."""
import os, sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci, panel, ekran_adi, satirlar
TMP = ortak.gecici_klasor("kt_oran_")
import core, itemdb

s_ = Sayac()

print("1) hesap ve yazım")
r = core.drop_rates({"A": {"Wings of Harpy": 3, "Mirage Dagger": 1}, "B": {"Wings of Harpy": 2}}, 100)
s_("kişiler toplanır, çok düşenden aza sıralanır", r == [("Wings of Harpy", 5, 20.0), ("Mirage Dagger", 1, 100.0)], r)
s_("düz sözlük de olur; sınır uygulanır; eşitlikte ada göre", core.drop_rates({"b": 2, "a": 2, "c": 9}, 18, 2) == [("c", 9, 2.0), ("a", 2, 9.0)],
   core.drop_rates({"b": 2, "a": 2, "c": 9}, 18, 2))
s_("mob sayısı yoksa oran yok; adet sıfırsa satır yok", core.drop_rates({"a": 2, "b": 0}, 0) == [("a", 2, None)])
s_("yazım: 10 ve üstü tam sayı, altı tek ondalık, mob başına birden çoksa 'mob başına'",
   [core.fmt_rate(v) for v in (1250.4, 37.0, 3.44, 1.0, 0.5, None)]
   == ["her 1.250 mobda 1", "her 37 mobda 1", "her 3,4 mobda 1", "her 1,0 mobda 1", "mob başına 2,0", ""],
   [core.fmt_rate(v) for v in (1250.4, 37.0, 3.44, 1.0, 0.5, None)])

print("2) raporda düşme oranı")
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SamGG"], tekrar=4)
for i in range(8):
    satirlar(tr, "Picked up %d Coins" % (700 + i))
satirlar(tr, "SilentArcher got Wings of Harpy", "SamGG got Wings of Harpy", "SamGG got Mirage Dagger", "SilentArcher got Wings of Harpy",
         "SamGG got Wings of Harpy")
s = tr.snapshot()
rep = core.build_report(s)
blok = rep[rep.index("Düşme oranı"):].splitlines()[:3] if "Düşme oranı" in rep else []
s_("8 mob, 4 Wings of Harpy, 1 Mirage Dagger: 'her 2,0 mobda 1' ve 'her 8,0 mobda 1'", s["mobs"] == 8 and blok[:1] == ["Düşme oranı (8 mob · bütün parti):"]
   and "Wings of Harpy" in blok[1] and "4 adet   her 2,0 mobda 1" in blok[1] and "Mirage Dagger" in blok[2] and "1 adet   her 8,0 mobda 1" in blok[2], blok)
t2 = takipci()
satirlar(t2, "Picked up 700 Coins")
s_("drop yoksa raporda blok yok", "Düşme oranı" not in core.build_report(t2.snapshot()))

print("3) Geçmiş: spot bazında (yalnızca mob sayısı bilinen oturumlar)")
h = itemdb.History(os.path.join(TMP, "gecmis.json"))
kay = lambda sid, spot, mobs, items: {"id": sid, "spot": spot, "start": 1.0, "end": 2.0, "duration": 3600, "main": "A", "coins": 1000,
                                      "mobs": mobs, "value_total": 1000, "value_main": 1000, "items": items, "counts": {}}
h.add(kay("1", "Keilan", 400, {"A": {"Wings of Harpy": 10}, "B": {"Wings of Harpy": 10, "Mirage Dagger": 1}}))
h.add(kay("2", "Keilan", 600, {"A": {"Wings of Harpy": 5, "Mirage Dagger": 1}}))
h.add(kay("3", "Keilan", 0, {"A": {"Wings of Harpy": 99}}))          # 4.9 öncesi: mob sayısı yok -> orana katılmaz
h.add(kay("4", "Uruk", 100, {"A": {"Raptor": 2}}))
a = h.by_spot()
s_("spotun mobları ve dropları toplanır; mob sayısı olmayan oturum katılmaz", a["Keilan"]["mobs"] == 1000 and dict(a["Keilan"]["drops"]) == {"Wings of Harpy": 25, "Mirage Dagger": 2}
   and dict(a["Uruk"]["drops"]) == {"Raptor": 2}, (a["Keilan"]["mobs"], dict(a["Keilan"]["drops"])))
r = core.drop_rates(a["Keilan"]["drops"], a["Keilan"]["mobs"])
s_("Keilan: Wings of Harpy her 40 mobda 1, Mirage Dagger her 500 mobda 1", [(l, core.fmt_rate(p)) for l, _n, p in r]
   == [("Wings of Harpy", "her 40 mobda 1"), ("Mirage Dagger", "her 500 mobda 1")], r)

print("4) arayüze giden geçmiş listesi")
import runtime as kt
import engine, market
cfg = dict(core.DEFAULT_CONFIG)
cfg.update(tg_enabled=False, tg_token="", tg_chat="", tray_enabled=False, update_check=False, status_file=False, market_auto=False,
           autostart=False, shots_enabled=False, shots_valuable=False, market_api_key="", mini_start=False, kucuk_start=False,
           call_enabled=False)
core.save_config(kt.CFG_PATH, cfg)
kt.set_autostart = lambda on: True
market._get = lambda *a, **k: (_ for _ in ()).throw(AssertionError("pazara istek atılmamalı"))
engine.DIAG_PATH = os.path.join(TMP, "arayuz_teshis.txt")
eng = engine.Engine()                                  # (geçmişi aynı geçici dosyadan yükler: yukarıdaki dört oturum)
sp = {x["spot"]: x for x in eng.history_list()["spots"]}
s_("spot satırında toplam mob ve en çok düşenler [ad, adet]", sp["Keilan"]["mobs"] == 1000 and sp["Keilan"]["drops"] == [["Wings of Harpy", 25], ["Mirage Dagger", 2]]
   and sp["Uruk"]["drops"] == [["Raptor", 2]], (sp["Keilan"].get("mobs"), sp["Keilan"].get("drops")))
s_.bitir()
