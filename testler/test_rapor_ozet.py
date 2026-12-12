# -*- coding: utf-8 -*-
"""5.2 — durdurma sonrası 'Oturum özeti' (core.report_summary) ve Drop'lar tablosunun sıralama tercihi.

Özet, durdurunca açılan pencerenin çizdiği yalın sözlüktür: önce sonuç (kazanç, saatlik hız, masraf düşülünce kalan),
sonra kazancın nereden geldiği, en sonda yalnızca dikkat gerektirenler. Rakamlar metin raporla aynı kaynaktan gelir.
Dosyalara ve çalışan uygulamaya dokunmaz."""
import os, sys, json
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci, panel, ekran_adi, satirlar
import core

s_ = Sayac()
ESYA = (("Mirage Dagger", 400000, {"valuable": True}), ("Wings of Harpy", 100, {}), ("Composite Bow", 5000, {}),
        ("Potion of Soul", 5000, {"track": True}), ("Old Boot", 0, {}))

print("1) parti oturumu: sonuç, döküm, değerli droplar, dikkat")
tr = takipci(items=ESYA)
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SamGG"], tekrar=4)
for i in range(10):
    satirlar(tr, "Picked up %d Coins" % (1000 + i))
satirlar(tr, "SilentArcher got Wings of Harpy", "SilentArcher got Wings of Harpy", "SilentArcher got Mirage Dagger",
         "SamGG got Composite Bow", "SilentArcher got Composite Bow", "SilentArcher got Old Boot",
         "SilentArcher got Potion of Soul", "SilentArcher got Iron Bardiche")
s = tr.snapshot()
q = core.report_summary(s)
try:
    yazi = json.dumps(q)
except Exception as e:
    yazi = "HATA: %r" % (e,)
s_("özet JSON'a çevrilebilir (arayüze gönderilir)", not yazi.startswith("HATA"), yazi[:200])
s_("kazanç metin raporla aynı: benim toplamım, coin ve drop payı", q["me"]["total"] == s["value_me"] and q["me"]["coin"] == s["coins"]
   and q["me"]["items"] == s["value_me"] - s["coins"] and q["party"]["total"] == s["value_total"], (q["me"], s["value_me"], s["coins"]))
s_("en çok kazandıran eşyalar değere göre dizilir; fiyatı olmayan ve kazanç dışı eşya listede yoktur",
   [(t["label"], t["n"], t["value"]) for t in q["top"]] == [("Mirage Dagger", 1, 400000), ("Composite Bow", 1, 5000), ("Wings of Harpy", 2, 200)]
   and q["top"][0]["valuable"] and not q["top"][1]["valuable"], q["top"])
s_("yalnızca BENİM droplarım sayılır (diğer üyenin Composite Bow'u değil)", q["drops"] == 7 and q["top_rest"] == {"n": 0, "value": 0}, (q["drops"], q["top_rest"]))
s_("değerli droplar saatiyle listelenir", [(v["who"], v["label"], v["me"]) for v in q["valuable"]] == [("SilentArcher", "Mirage Dagger", True)]
   and q["valuable_n"] == 1 and len(q["valuable"][0]["t"]) == 5, q["valuable"])
s_("parti: kişiler ve toplamları", [(p["who"], p["me"]) for p in q["people"]] == [("SilentArcher", True), ("SamGG", False)]
   and not q["solo"], q["people"])
s_("kazanç dışı eşyanın değeri ayrı gösterilir", q["track_value"] == 5000, q["track_value"])
s_("dikkat: tanınmayan ve fiyatı olmayan eşyalar, tahmini parti coin'i", any("1 eşya adı listede yok" in w for w in q["warn"])
   and any("1 eşyanın fiyatı yok" in w and "Old Boot" in w for w in q["warn"]) and any("tahminidir" in w for w in q["warn"]), q["warn"])
s_("mob sayısı ve masraf (kapalıyken yok)", q["mobs"]["n"] == 10 and "cost" not in q, (q["mobs"], q.get("cost")))

print("2) tek başına, sorunsuz oturum: uyarı yok")
tr = takipci(items=ESYA)
ekran_adi(tr, "SilentArcher", 2)
satirlar(tr, "Picked up 500 Coins")
q = core.report_summary(tr.snapshot())
s_("solo: parti listesi boş, dikkat listesi boş, drop yok", q["solo"] and q["people"] == [] and q["warn"] == [] and q["top"] == []
   and q["drops"] == 0 and q["events"]["rows"] == [], (q["solo"], q["people"], q["warn"], q["events"]))

print("2b) bağımsız incelemenin bulduğu durumlar (12.12.2026)")
q = core.report_summary(dict(s, solo=True))             # s: 1. bölümdeki parti oturumu; durdururken panel görünmüyordu
s_("parti durdurmadan önce dağıldıysa / 'Raporla ve bitir' ile kapatıldıysa özet yine parti oturumudur",
   not q["solo"] and [p["who"] for p in q["people"]] == ["SilentArcher", "SamGG"] and any("tahminidir" in w for w in q["warn"]),
   (q["solo"], q["people"], q["warn"]))
tr = takipci(items=ESYA)
ekran_adi(tr, "SilentArcher", 2)
satirlar(tr, "Picked up 1500 Coins", "SilentArcher got Mirage Dagger", "SilentArcher got Composite Bow")
ekran_adi(tr, "OtherMage", 4)                           # oturum sürerken karakter değiştirdim
satirlar(tr, "Picked up 1500 Coins", "OtherMage got Wings of Harpy")
s = tr.snapshot()
q = core.report_summary(s)
s_("ön koşul: iki karakter de 'benim' sayılıyor", s["mine"] == ["OtherMage", "SilentArcher"] and s["value_me"] == 408100, (s["main"], s["mine"], s["value_me"]))
s_("karakter değiştirdiysem döküm önceki karakterin droplarını da içerir (toplamı tutar)",
   q["me"]["total"] == q["me"]["coin"] + sum(t["value"] for t in q["top"]) and q["drops"] == 3
   and [(v["label"], v["me"]) for v in q["valuable"]] == [("Mirage Dagger", True)] and q["solo"] and q["alts"] == [],
   (q["me"], q["top"], q["drops"], q["valuable"], q["solo"]))
tr = takipci(items=ESYA)
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SamGG", "ThirdGuy"], tekrar=4)
tr.set_alt("SamGG", True)                               # SamGG: ikinci karakterim
for i in range(10):
    satirlar(tr, "Picked up %d Coins" % (1000 + i))
s = dict(tr.snapshot(), active_sec=7200)
q = core.report_summary(s)
s_("ikinci karakterim varsa: topladığım coin ayrıca bildirilir (coin'im onun tahmini payını içerir)", q["alts"] == ["SamGG"]
   and q["coin_own"] == s["coins"] == 10045 and q["me"]["coin"] == s["coins_me"] == 20090, (q["alts"], q.get("coin_own"), q["me"]))
s_("... metin rapordaki 'sadece coin' de aynı tabandan (özetle ve Canlı ile tutarlı)",
   "sadece coin ~%s/sa" % core.fmt_coin(s["coins_me"] * 3600.0 / 7200) in core.build_report(s), core.build_report(s)[:400])
iksir = dict(cost_enabled=True, cost_pots=True, gb_coin=100000000)
co = core.costs(dict(iksir, gb_manual=""), 7200, 0, {"HP Pot": 40}, {"HP Pot": 500}, {"HP Pot": "hp"})
q = core.report_summary(dict(s, cost=co))
s_("masraf: GB fiyatı yoksa uyarı asıl nedeni söyler (iksirin fiyatı var)", co["partial"] and any("GB fiyatı girilmediği" in w for w in q["warn"])
   and not any("Fiyatı olmayan iksirler" in w for w in q["warn"]) and "net" not in q["cost"], (co, q["warn"]))
co = core.costs(dict(iksir, gb_manual="250"), 7200, 0, {"HP Pot": 40}, {}, {"HP Pot": "hp"})
q = core.report_summary(dict(s, cost=co))
s_("masraf: fiyatı olmayan iksir adıyla bildirilir", any("Fiyatı olmayan iksirler masrafa katılmadı: HP Pot" in w for w in q["warn"])
   and not any("GB fiyatı girilmediği" in w for w in q["warn"]), (co, q["warn"]))
co = core.costs(dict(iksir, cost_genie=True, cash_tl="0,025", genie_cash=1500, genie_hours=1, gb_manual="250"), 7200, 0, {}, {}, {})
q = core.report_summary(dict(s, cost=co))
s_("masraf kazançtan büyükse net eksi çıkar (arayüz işaretiyle yazar)", q["cost"]["net"] < 0 and q["cost"]["net_tl"] < 0
   and "−" in open(os.path.join(ortak.KOK, "webui", "app.js"), encoding="utf-8").read().split("tile('Masraf düşülünce'")[1].split("\n")[0],
   q["cost"])

print("3) Drop'lar tablosunun sıralama tercihi")
s_("varsayılan: uygulamanın sırası", core.DEFAULT_CONFIG.get("drops_sort") == "" and "" in core.DROPS_SORT)
s_("geçerli değerler: sütun + yön", set(core.DROPS_SORT) == {"", "label+", "label-", "n+", "n-", "price+", "price-", "value+", "value-"})
s_.bitir()
