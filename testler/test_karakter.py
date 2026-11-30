# -*- coding: utf-8 -*-
"""Kendi karakterin kendiliğinden bulunur (4.18).

Gerçek olay (30.11): Ayarlar'da eski karakterin adı (PressNova) yazılı kalmış, oyunda SilentArcher ile oynanıyor. 4.17
ekrandaki adı hiç okumadığı için oturum PressNova adına tutuldu: coin PressNova'da (partide bile olmayan bir ad),
SilentArcher'ın dropları 'başka üye' olarak ayrı satırda, üstüne SilentArcher'a tahmini coin de yazılıyor (coin iki kez).

Kaynak sırası: (1) sol üstteki ad satırı, (2) 'Picked up X' + hemen ardından '<ad> got X', (3) Ayarlar'daki ad.
Dosyalara ve çalışan uygulamaya dokunmaz."""
import os, sys, time, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import Sayac, takipci, panel, ekran_adi, satirlar, kisiler
import core, tracker

s_ = Sayac()
P = ["SilentArcher", "NaughtyThief", "SilentBoss", "NaughtyHunter"]

print("1) Ayarlar'da eski ad, oyunda başka karakter: ekrandaki ad kazanır")
tr = takipci(main="PressNova")
panel(tr, P, tekrar=4)
satirlar(tr, "Picked up 1000 Coins", "SilentArcher got Wings of Harpy")
s = tr.snapshot()
s_("başta ad ayardan gelir (henüz ekrandan okunmadı)", s["main"] == "PressNova" and s["main_src"] == "ayar", (s["main"], s["main_src"]))
s_("o sırada coin tahmini kişi kişi yazılmaz (kendi karakterin 'diğer üye' sayılmasın): 3 kişilik pay", dict(tr.coin_est) == {"": 3000}, dict(tr.coin_est))
ekran_adi(tr, "Silentarcher")
s_("tek okuma yetmez (oylama)", tr.snapshot()["main"] == "PressNova")
ekran_adi(tr, "Silentarcher")
s = tr.snapshot()
s_("iki okumada karakter SilentArcher olur; yazım drop satırındaki ('SilentArcher')", s["main"] == "SilentArcher" and s["main_src"] == "ekran", (s["main"], s["main_src"]))
s_("coin ve drop tek satırda: SilentArcher; PressNova listede yok", list(s["items"])[0] == "SilentArcher" and "PressNova" not in s["items"]
   and s["items"]["SilentArcher"] == {"Wings of Harpy": 1} and s["value"]["SilentArcher"] == 1100, (dict(s["items"]), s["value"]))
s_("kazancın = coin + kendi dropun", s["value_me"] == 1100 and s["mine"] == ["SilentArcher"], (s["value_me"], s["mine"]))
s_("parti toplamı coin'i bir kez sayar: 1000 + 3 x 1000 tahmin + 100 drop", s["value_total"] == 4100 and s["coins_party"] == 4000, (s["value_total"], s["coins_party"]))
s_("olaylara açıklama düştü", any("Karakterin SilentArcher" in e[2] and "PressNova" in e[2] for e in s["events"]), [e[2] for e in s["events"]])
panel(tr, P)
satirlar(tr, "Picked up 500 Coins")
s_("sonraki coin diğer 3 üyeye kişi kişi yazılır, kendine yazılmaz",
   {k: v for k, v in tr.coin_est.items() if k} == {("p", n): 500 for n in P[1:]}, dict(tr.coin_est))
rep = core.build_report(tr)
s_("raporda Coin satırı SilentArcher'ın altında", rep.index("SilentArcher") < rep.index("1500 Coin") and "PressNova" not in rep, rep[:400])

print("2) Ayar boş: ad ekrandan; adı bilinmezken sayılanlar ona geçer")
tr = takipci()
tr.party_now, tr.ref = None, 0                          # solo
satirlar(tr, "Picked up 700 Coins", "Picked up Wings of Harpy")
tr._flush_pending(time.time() + 10)
s = tr.snapshot()
s_("ad bilinmiyorken 'Karakter'", s["main"] == "Karakter" and s["items"]["Karakter"] == {"Wings of Harpy": 1}, dict(s["items"]))
ekran_adi(tr, "SamGG", 2)
s = tr.snapshot()
s_("ad okununca aynı sayım o adın altında; akıştaki eski satır da", s["main"] == "SamGG" and s["items"] == {"SamGG": {"Wings of Harpy": 1}}
   and [d[1] for d in s["drops"]] == ["SamGG"] and s["value_me"] == 800, (dict(s["items"]), s["drops"]))
s_("saatlik / eğilim 'ben' çizgisi eski dropu da sayar", s["hourly_split"]["me"][0] == [700, 100] and s["trend"]["me"][0] == 800, (s["hourly_split"], s["trend"]))

print("3) Ekran okunamıyor: 'Picked up X' + hemen ardından '<ad> got X' satırından")
tr = takipci(main="PressNova")
panel(tr, P, tekrar=4)
for _ in range(2):
    satirlar(tr, "Picked up Wings of Harpy", "SilentArcher got Wings of Harpy", "NaughtyThief got Wings of Harpy")
s_("iki eşleşme henüz yetmez", tr.snapshot()["main"] == "PressNova", dict(tr.pair))
satirlar(tr, "NaughtyThief got Wings of Harpy", "Picked up Mirage Dagger", "SilentArcher got Mirage Dagger")
s = tr.snapshot()
s_("üçüncü eşleşmede karakter SilentArcher (drop satırlarından)", s["main"] == "SilentArcher" and s["main_src"] == "drop", (s["main"], s["main_src"], dict(tr.pair)))
s_("başkasının 'got' satırı eşleşme sayılmaz (yalnızca 'Picked up'ın HEMEN ardındaki)", dict(tr.pair) == {("p", "SilentArcher"): 3}, dict(tr.pair))
tr2 = takipci(main="SilentArcher")
panel(tr2, P, tekrar=4)
satirlar(tr2, "Picked up Wings of Harpy", "Picked up 300 Coins", "NaughtyThief got Wings of Harpy")
s_("araya başka satır girdiyse eşleşme yok", not tr2.pair, dict(tr2.pair))
ekran_adi(tr, "SilentArcher", 2)
s_("sonradan ekrandan da okunursa kaynak 'ekran' olur", tr.snapshot()["main_src"] == "ekran")
for _ in range(5):
    satirlar(tr, "Picked up Wings of Harpy", "NaughtyThief got Wings of Harpy")
s_("ekrandan doğrulanmış adı drop eşleşmeleri DEĞİŞTİREMEZ", tr.snapshot()["main"] == "SilentArcher")

print("4) Oturum sürerken karakter değiştirmek (aynı oturum, iki hesap)")
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SamGG"], tekrar=4)
satirlar(tr, "Picked up 1000 Coins", "SilentArcher got Mirage Dagger")
ekran_adi(tr, "PressNova")
s_("tek farklı okuma karakteri değiştirmez", tr.snapshot()["main"] == "SilentArcher")
ekran_adi(tr, "PressNova", 2)
panel(tr, ["PressNova", "SamGG"], tekrar=4)                 # aynı slotta artık yeni karakterin adı okunuyor
s_("paneldeki satır da yeni ada geçer (son okumalar geçerli)", [m["name"] for m in tr.snapshot()["party_hp"]] == ["PressNova", "SamGG"]
   and tr.snapshot()["party_hp"][0]["me"], tr.snapshot()["party_hp"])
satirlar(tr, "Picked up 500 Coins", "PressNova got Wings of Harpy")
s = tr.snapshot()
s_("yeni ad çoğunluğa geçince karakter değişir", s["main"] == "PressNova" and s["mine"] == ["PressNova", "SilentArcher"], (s["main"], s["mine"]))
s_("ikisinin kazancı da 'senin': coin 1500 + iki karakterin dropları", s["value_me"] == 1500 + 400000 + 100, s["value_me"])
s_("önceki karakterin dropları kendi adının altında kalır", s["items"]["SilentArcher"] == {"Mirage Dagger": 1} and s["items"]["PressNova"] == {"Wings of Harpy": 1}, dict(s["items"]))
s_("olay: karakter değişti", any("Karakter değişti: SilentArcher → PressNova" in e[2] for e in s["events"]), [e[2] for e in s["events"]])
s_("saatlik 'ben' çizgisi iki karakterin dropunu da sayar", s["hourly_split"]["me"][0] == [1500, 400100], s["hourly_split"])

print("5) Bozuk / kararsız okumalar")
tr = takipci(main="SilentArcher")
ekran_adi(tr, None, 5)
s_("okunamayan ad satırı: ayardaki ad kalır", tr.snapshot()["main"] == "SilentArcher" and tr.main_src == "ayar")
for nm in ("Si1entArcher", "SilentArchor", "SllentArcher"):
    ekran_adi(tr, nm)
s = tr.snapshot()
s_("bir harfi bozuk okumalar aynı kişiye oy verir; yeni kişi açılmaz", s["main"] == "SilentArcher" and tr.main_src == "ekran"
   and list(tr.names.party.spell) == ["SilentArcher"], (s["main"], tr.main_src, list(tr.names.party.spell)))
tr = takipci(members="PressDreas, PressDreasen")
ekran_adi(tr, "PressDreasen", 2)
s_("ikiz adlar karışmaz: ekranda PressDreasen ise karakter PressDreasen", tr.snapshot()["main"] == "PressDreasen", tr.snapshot()["main"])
tr = takipci()
ekran_adi(tr, "Alpha", 1); ekran_adi(tr, "Beta", 1); ekran_adi(tr, "Gamma", 1)
s_("her okumada başka ad: hiçbiri doğrulanmaz", tr.snapshot()["main"] == "Karakter")
ekran_adi(tr, "SilentArcher", 1, ikinci="Garbage")
ekran_adi(tr, "Garbage", 1, ikinci="SilentArcher")
s_("iki hazırlık farklı okursa bilinen ada / ilk okunana göre oylanır", tr.snapshot()["main"] in ("Karakter", "SilentArcher", "Garbage"))

print("6) Okuma sıklığı: oturana kadar sık, sonra seyrek; ad değişince yine sık")
tr = takipci()
s_("başta hemen okunur", tr.hud_due(time.time()))
ekran_adi(tr, "SilentArcher", 2)
now = time.time()
s_("oturunca 15 sn'de bir", not tr.hud_due(now + 5) and tr.hud_due(now + 16), tr._hud)
ekran_adi(tr, "PressNova")
s_("farklı ad okununca yeniden sık", tr.hud_due(time.time() + 1.5), tr._hud)

print("7) Takip sürerken Ayarlar'dan ad düzeltmek (ekran okunamıyorsa)")
tr = takipci(main="PressNova")
panel(tr, P, tekrar=4)
tr.cfg["main_name"] = "SilentArcher"
panel(tr, P)                                            # (panel her okunduğunda ayarlar yeniden uygulanır)
with tr.lock:
    tr._apply_manual()
s_("ayardaki yeni ad geçerli olur", tr.snapshot()["main"] == "SilentArcher" and tr.main_src == "ayar", (tr.snapshot()["main"], tr.main_src))
ekran_adi(tr, "SilentBoss", 2)
tr.cfg["main_name"] = "PressNova"
with tr.lock:
    tr._apply_manual()
s_("ekrandan doğrulanmış adı ayar EZMEZ", tr.snapshot()["main"] == "SilentBoss")

print("8) Kişi birleştirme kendi karakterinle")
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SamGG", None], tekrar=4)                # üçüncü üyenin adı panelden okunamıyor
satirlar(tr, "Zorro got Wings of Harpy", "Zorro got Wings of Harpy")         # tanınmayan ad: ikinci görülüşte ayrı kişi açılır
panel(tr, ["SilentArcher", "SamGG", "Zorro"], tekrar=4)
satirlar(tr, "Picked up 100 Coins")
s = tr.snapshot()
s_("(hazırlık) tanınmayan ad ayrı kişi oldu ve tahmini coin aldı", s["items"].get("Zorro") == {"Wings of Harpy": 2} and s["coin_est"].get("Zorro") == 100, (dict(s["items"]), s["coin_est"]))
ok = tr.merge_names("Zorro", "SilentArcher")
s = tr.snapshot()
s_("kendi karakterine birleştirilince hayalet satır da ona yazılmış tahmini coin de kalmaz", ok and "Zorro" not in s["items"]
   and s["items"]["SilentArcher"] == {"Wings of Harpy": 2} and set(s["coin_est"]) == {"SamGG"}, (dict(s["items"]), s["coin_est"]))
satirlar(tr, "SilentArcher got Wings of Harpy", "SilentArcher got Wings of Harpy", "SilentArcher got Wings of Harpy")
s_("görünen ad en sık okunan doğru yazımdır (bir kez okunan bozuk yazım adı değiştirmez)", tr.snapshot()["main"] == "SilentArcher", tr.snapshot()["main"])

print("9) 4.17'den kalan oturum kaydı (v1) yüklenir ve karakter onarılır")
v1 = {"v": 1, "app": "4.17", "saved": time.time() - 60, "paused": False, "pause_t": None, "data": {
    "coins": 5000, "coin_lines": 5, "coin_bad": 0, "events": [], "main_key": ("p", "PressNova"), "main_fixed": True, "ref": 4, "ref_auto": True,
    "coin_log": [], "coin_est": {"SilentArcher": 5000, "NaughtyThief": 5000, "SilentBoss": 5000, "NaughtyHunter": 5000},
    "hourly_coin_est": {0: 20000}, "hourly_coin": {0: 5000}, "hourly_mobs": {0: 5}, "coin_b": {0: 5000}, "est_b": {0: 20000},
    "gold": {"start": None, "now": None, "t": None},
    "drop_log": [(time.time() - 300, "SilentArcher", "Wings of Harpy"), (time.time() - 200, "NaughtyThief", "Mirage Dagger"),
                 (time.time() - 100, "Okunamayan ad", "Wings of Harpy")],
    "uses": {}, "hammers": 0, "paused_total": 0.0, "started": time.time() - 600,
    "items": {("p", "SilentArcher"): {("v", "Wings of Harpy"): 1}, ("p", "NaughtyThief"): {("v", "Mirage Dagger"): 1},
              ("o", "?"): {("v", "Wings of Harpy"): 1}},
    "names": {"party": {"spell": [("PressNova", {"PressNova": 1}), ("SilentArcher", {"SilentArcher": 3}), ("NaughtyThief", {"NaughtyThief": 2}),
                                  ("SilentBoss", {"SilentBoss": 1}), ("NaughtyHunter", {"NaughtyHunter": 1})],
                        "fixed": {"PressNova": "PressNova"}},
              "other": {"spell": [("?", {})], "fixed": {"?": "Okunamayan ad"}}, "manual": []},
    "unk": {"spell": [], "fixed": {}}, "cand": {"spell": [], "fixed": {}}, "read_bad": 0.0, "gaps": 0}}
tr = takipci(main="PressNova")
tr.load_state(pickle.loads(pickle.dumps(v1, protocol=4)), note=False)
s = tr.snapshot()
s_("v1 yüklendi: sayımlar ve tahminler yerinde", s["main"] == "PressNova" and s["coins"] == 5000 and s["coin_est"]["SilentArcher"] == 5000
   and kisiler(tr) == {"SilentArcher": {"Wings of Harpy": 1}, "NaughtyThief": {"Mirage Dagger": 1}, "Okunamayan ad": {"Wings of Harpy": 1}}, (s["coin_est"], kisiler(tr)))
s_("v1: akıştaki adlar kişi anahtarına çevrildi", [d[1] for d in tr.drop_log] == [("p", "SilentArcher"), ("p", "NaughtyThief"), tracker.UNREAD], [d[1] for d in tr.drop_log])
panel(tr, P, tekrar=4)
ekran_adi(tr, "SilentArcher", 2)
s = tr.snapshot()
s_("ekrandan okununca oturum onarılır: karakter SilentArcher, kendine yazılmış tahmin geri alınır", s["main"] == "SilentArcher"
   and "SilentArcher" not in s["coin_est"] and "PressNova" not in s["items"] and s["coins_party"] == 20000 and s["value_me"] == 5100, (s["coin_est"], s["coins_party"], s["value_me"]))
s_("zaman dilimlerindeki tahmin de düzeldi (20000 -> 15000)", tr.est_b[0] == 15000 and tr.hourly_coin_est[0] == 15000, (dict(tr.est_b), dict(tr.hourly_coin_est)))
tr = takipci(main="SilentArcher")                       # kullanıcı bu arada Ayarlar'daki adı düzeltmiş
tr.load_state(pickle.loads(pickle.dumps(v1, protocol=4)), note=False)
s = tr.snapshot()
s_("kayıttaki ad ayardan geliyorsa ŞİMDİKİ ayar geçerlidir (ekran beklenmeden)", s["main"] == "SilentArcher" and "SilentArcher" not in s["coin_est"], (s["main"], s["coin_est"]))

print("10) v2 kaydı: karakter bilgisi korunur")
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SamGG"], tekrar=4)
satirlar(tr, "Picked up 100 Coins", "Picked up Wings of Harpy", "SilentArcher got Wings of Harpy")
ekran_adi(tr, "PressNova", 3)
st = pickle.loads(pickle.dumps(tr.dump_state(), protocol=4))
t2 = takipci()
t2.load_state(st, note=False)
a, b = tr.snapshot(), t2.snapshot()
s_("kaydet -> yükle: karakter, kaynağı, 'senin' adların, eşleşme sayacı aynı", (b["main"], b["main_src"], b["mine"]) == (a["main"], a["main_src"], a["mine"])
   and t2.pair == tr.pair and b["value_me"] == a["value_me"], (b["main"], b["main_src"], b["mine"], dict(t2.pair)))
s_.bitir()
