# -*- coding: utf-8 -*-
"""Parti üyeleri kendiliğinden ve dinamik tanınır (4.18).

4.17'ye kadar parti panelinden okunan ad, ancak Ayarlar'daki 'Parti üyeleri' listesinde ya da daha önce düşmüş bir
dropta geçiyorsa tanınıyordu. Liste elle tutulmak zorundaydı; listede olmayan üyenin tahmini coin'i 'adı bilinmeyenler'
payında bekliyordu. Artık panelde tutarlı okunan ad yeni üyedir; coin tahmini ŞU AN partide olanlara yazılır.
Dosyalara ve çalışan uygulamaya dokunmaz."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortak import Sayac, takipci, panel, ekran_adi, satirlar, kisiler
import core, tracker

s_ = Sayac()
uyeler = lambda tr: [(m["name"], m["known"]) for m in tr.snapshot()["party_hp"]]

print("1) Ayarlar'da liste yok: üyeler panelden tanınır")
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "NaughtyThief", "SamGG"], tekrar=2)
s_("iki okuma: bilinmeyen adlar henüz üye değil (kendi adın biliniyor)", uyeler(tr) == [("SilentArcher", True), ("Üye 2", False), ("Üye 3", False)], uyeler(tr))
panel(tr, ["SilentArcher", "NaughtyThief", "SamGG"])
s_("aynı yazım üçüncü kez okununca üye olur", uyeler(tr) == [("SilentArcher", True), ("NaughtyThief", True), ("SamGG", True)], uyeler(tr))
s_("panel 'sen' satırını işaretler", [m["me"] for m in tr.snapshot()["party_hp"]] == [True, False, False])
satirlar(tr, "Picked up 300 Coins")
s = tr.snapshot()
s_("hiç dropu olmayan üyeler de tahmini coin alır ve listede görünür", s["coin_est"] == {"NaughtyThief": 300, "SamGG": 300}
   and [r[0] for r in core.report_rows(s)] == ["SilentArcher", "NaughtyThief", "SamGG"], (s["coin_est"], [r[0] for r in core.report_rows(s)]))
satirlar(tr, "NaughtyThief got Wings of Harpy")
s_("panelden tanınan üyenin dropu doğrudan ona yazılır (aday beklemesi yok)", kisiler(tr) == {"NaughtyThief": {"Wings of Harpy": 1}}, kisiler(tr))

print("2) Üye ayrılır, yenisi katılır: tahmin o anda partide olanlara")
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
t0 = time.time()
panel(tr, ["SilentArcher", "Dreas", "SamGG"], tekrar=4, now=t0)
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "SamGG"], tekrar=4, now=t0 + 200)            # Dreas ayrıldı
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "SamGG", "YeniUye"], tekrar=4, now=t0 + 400)   # YeniUye katıldı
satirlar(tr, "Picked up 100 Coins")
s = tr.snapshot()
s_("ayrılan sonrasını, katılan öncesini almaz", s["coin_est"] == {"Dreas": 100, "SamGG": 300, "YeniUye": 100}, s["coin_est"])
s_("parti coin'i = benim 300 + tahminler 500", s["coins_party"] == 800, s["coins_party"])
s_("ayrılan üyenin satırı (tahmini coin'iyle) listede kalır", "Dreas" in s["items"])
co = tracker.Tracker._cost
tr.cfg.update(cost_enabled=True, cost_genie=True, cash_tl="1", genie_cash=100, genie_hours=1, cost_hammer=False, cost_pots=False, gb_manual="")
tr.started -= 3600
c = tr.snapshot()["cost"]
s_("parti masrafı çarpanı ortalama üye sayısıdır (1 + tahmin / coin = 2,67)", c.get("party") and abs(c["party"]["k"] - 2.67) < 0.01, c.get("party"))

print("3) Aynı slotta üye değişir (kişi sayısı aynı): son okumalar geçerli")
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "Dreas"], tekrar=6)
panel(tr, ["SilentArcher", "SamGG"], tekrar=2)
s_("iki yeni okuma: henüz eski ad", uyeler(tr)[1][0] == "Dreas", uyeler(tr))
with tr.lock:
    oturdu = all(tr._slot_choice(i)[2] for i in range(2))
s_("son okuma seçili kişiyi göstermiyorsa 'oturmadı' sayılır (sık okunur)", not oturdu)
panel(tr, ["SilentArcher", "SamGG"], tekrar=3)
s_("yeni üye çoğunluğa geçince slot onun olur", uyeler(tr) == [("SilentArcher", True), ("SamGG", True)], uyeler(tr))

print("4) Panel uzun adın sonunu keser")
tr = takipci()
ekran_adi(tr, "PressNova", 2)
panel(tr, ["PressNova", "PressNaughtyHun", "PressNaughtyThi"], tekrar=4)
s_("kesik adlar önce olduğu gibi tanınır", [n for n, _k in uyeler(tr)] == ["PressNova", "PressNaughtyHun", "PressNaughtyThi"], uyeler(tr))
satirlar(tr, "Picked up 100 Coins", "PressNaughtyHunter got Wings of Harpy")
panel(tr, ["PressNova", "PressNaughtyHun", "PressNaughtyThi"])
s = tr.snapshot()
s_("drop satırındaki tam ad aynı kişidir; görünen ad tam ada döner, tahmini coin'i taşınır", [n for n, _k in uyeler(tr)][1] == "PressNaughtyHunter"
   and "PressNaughtyHun" not in s["items"] and s["coin_est"].get("PressNaughtyHunter") == 100 and s["items"]["PressNaughtyHunter"] == {"Wings of Harpy": 1}, (uyeler(tr), s["coin_est"]))
satirlar(tr, "PressNaughtyThief got Mirage Dagger")
s_("ikinci kesik ad kendi tam adına bağlanır (diğerine değil)", kisiler(tr) == {"PressNaughtyHunter": {"Wings of Harpy": 1}, "PressNaughtyThief": {"Mirage Dagger": 1}}, kisiler(tr))
tr = takipci()
satirlar(tr, "PressNaughtyHunter got Wings of Harpy")
tr.party_now, tr.ref = 3, 3
satirlar(tr, "PressNaughtyHunter got Wings of Harpy", "PressNaughtyHunter got Wings of Harpy")
panel(tr, ["PressNova", "PressNaughtyHun"], tekrar=4)
s_("tam ad önce biliniyorsa paneldeki kesik okunuş ona bağlanır (ikinci kişi açılmaz)", [n for n, _k in uyeler(tr)][1] == "PressNaughtyHunter"
   and sorted(tr.names.party.spell) == ["PressNaughtyHunter", "PressNova"], (uyeler(tr), list(tr.names.party.spell)))
# 5.0 — gerçek oturum (03.12.2026): üçüncü üyenin o oturumda hiç dropu yok (adı drop satırında doğrulanamıyor); panel bir an
# iki kişi gösterince oylar sıfırlandı ve ad bundan sonra hep KESİLMİŞ ve BİR HARFİ BOZUK okundu ('PressNeughtyHu'). Bu okuma
# ne tam ön ek sayılıyor ne ikiz ad kuralından geçiyordu: ayrı bir kişi açıldı, üyenin tahmini coin'i iki ada bölündü.
tr = takipci(members="PressBoss, PressNaughtyHunter")
ekran_adi(tr, "PressNova", 2)
panel(tr, ["PressNova", "PressBoss", "PressNaughtyHun"], tekrar=4)
satirlar(tr, "Picked up 300 Coins")
panel(tr, ["PressNova", "PressBoss"])                                  # panel bir an iki kişi gösterdi: oylar sıfırlanır
panel(tr, ["PressNova", "PressBoss", "PressNeughtyHu"], tekrar=8)
satirlar(tr, "Picked up 600 Coins")
s = tr.snapshot()
s_("kesilmiş ve bir harfi bozuk okunan ad bilinen üyedir (5.0): ikinci kişi açılmaz, tahmini coin bölünmez",
   [n for n, _k in uyeler(tr)] == ["PressNova", "PressBoss", "PressNaughtyHunter"] and "PressNeughtyHu" not in s["coin_est"]
   and s["coin_est"].get("PressNaughtyHunter") == 900 and "PressNeughtyHu" not in tr.names.party.spell, (uyeler(tr), s["coin_est"], list(tr.names.party.spell)))

print("5) İkiz adlar panelde de ayrı kişilerdir")
tr = takipci()
ekran_adi(tr, "PressNova", 2)
panel(tr, ["PressNova", "PressDreas", "PressDreasen", "PressBoss"], tekrar=4)
s_("PressDreas ile PressDreasen ayrı üyeler", [n for n, _k in uyeler(tr)] == ["PressNova", "PressDreas", "PressDreasen", "PressBoss"], uyeler(tr))
satirlar(tr, "Picked up 50 Coins", "PressDreasen got Mirage Dagger", "PressDreas got Wings of Harpy")
s = tr.snapshot()
s_("dropları ve tahminleri karışmaz", s["items"]["PressDreasen"] == {"Mirage Dagger": 1} and s["items"]["PressDreas"] == {"Wings of Harpy": 1}
   and s["coin_est"] == {"PressDreas": 50, "PressDreasen": 50, "PressBoss": 50}, (dict(s["items"]), s["coin_est"]))

print("6) Panelde bozuk okunan ad kendini düzeltir")
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SemGG"], tekrar=3)                           # ilk üç okuma bozuk
s_("ilk tutarlı okuma bozuk yazımla üye olur", uyeler(tr)[1] == ("SemGG", True), uyeler(tr))
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "SamGG"], tekrar=5)                           # çoğunluk doğru yazımda
s = tr.snapshot()
s_("çoğunluk doğru yazıma geçince ad düzelir; kişi aynı kalır (tahmini coin'i yerinde)", uyeler(tr)[1] == ("SamGG", True) and s["coin_est"] == {"SamGG": 100}
   and len(tr.names.party.spell) == 2, (uyeler(tr), s["coin_est"], list(tr.names.party.spell)))
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "Dagizikharit"], tekrar=3)
satirlar(tr, "Picked up 100 Coins", "Degisikherif got Wings of Harpy")
s_("paneldeki herkes tanınıyorken gelen ad en yakın üyeye yazılır (yeni kişi açılmaz)", kisiler(tr) == {"Dagizikharit": {"Wings of Harpy": 1}}, kisiler(tr))
panel(tr, ["SilentArcher", "Degisikherif"], tekrar=4)                    # panel sonra doğru okuyor
s = tr.snapshot()
s_("panel doğru adı okuyunca kişi o ada döner; dropu ve tahmini coin'i yerinde", kisiler(tr) == {"Degisikherif": {"Wings of Harpy": 1}}
   and s["coin_est"] == {"Degisikherif": 100} and uyeler(tr)[1] == ("Degisikherif", True), (kisiler(tr), s["coin_est"], uyeler(tr)))
satirlar(tr, "Degisikherif got Mirage Dagger")
s_("sonraki dropu aynı kişiye", kisiler(tr) == {"Degisikherif": {"Wings of Harpy": 1, "Mirage Dagger": 1}}, kisiler(tr))
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "Xqzwvkpt"], tekrar=3)                        # hiçbir şeye benzemeyen bozuk okuma
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "NaughtyThief"], tekrar=8)                    # sonra gerçek ad oturuyor
s = tr.snapshot()
s_("slotun önceki panel adı hiç drop almadıysa yeni ada katılır: hayalet kişi kalmaz", uyeler(tr)[1] == ("NaughtyThief", True)
   and "Xqzwvkpt" not in s["items"] and s["coin_est"] == {"NaughtyThief": 100}, (uyeler(tr), list(s["items"]), s["coin_est"]))

print("7) Kendi adın panelde bulunamıyorsa coin iki kez sayılmaz")
tr = takipci(main="PressNova")                                           # ayar eski; ekran da okunamıyor
P = ["SilentArcher", "NaughtyThief", "SilentBoss", "NaughtyHunter"]
t0 = time.time()
panel(tr, P, tekrar=4, now=t0)
satirlar(tr, "Picked up 1000 Coins")
s = tr.snapshot()
s_("4 kişilik partide 3 kişilik tahmin (4 değil)", s["coins_party"] == 4000 and sum(s["coin_est"].values()) == 3000, (s["coins_party"], s["coin_est"]))
s_("henüz uyarı yok", not any("parti panelinde görünmüyor" in e[2] for e in s["events"]))
panel(tr, P, now=t0 + 120)
s = tr.snapshot()
s_("1,5 dakika sonra bir kez haber verilir", sum(1 for e in s["events"] if "parti panelinde görünmüyor" in e[2]) == 1, [e[2][:60] for e in s["events"]])
panel(tr, P, now=t0 + 300)
s_("aynı uyarı yinelenmez", sum(1 for e in tr.snapshot()["events"] if "parti panelinde görünmüyor" in e[2]) == 1)
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, [None, "NaughtyThief", "SilentBoss"], tekrar=4)                # kendi satırımın adı okunamıyor, diğerleri okunuyor
satirlar(tr, "Picked up 100 Coins")
s_("adı okunamayan tek satır sensin: diğerlerine kişi kişi yazılır", {k: v for k, v in tr.coin_est.items()} == {("p", "NaughtyThief"): 100, ("p", "SilentBoss"): 100}, dict(tr.coin_est))
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "NaughtyThief", None], tekrar=4)              # bir üyenin adı henüz okunamadı
satirlar(tr, "Picked up 100 Coins")
s = tr.snapshot()
s_("adı bilinen üyeye kişi olarak, bilinmeyene pay olarak yazılır", dict(tr.coin_est) == {("p", "NaughtyThief"): 100, "": 100}, dict(tr.coin_est))
s_("bilinmeyenin payı şu an paneldeki diğer üyelere bölünür", s["coin_est"] == {"NaughtyThief": 200}, s["coin_est"])

print("8) Solo ve tahmin kapalı")
tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
tr.party_now, tr.ref = None, 0
satirlar(tr, "Picked up 100 Coins")
s_("solo: tahmin yok", not tr.coin_est and tr.snapshot()["coins_party"] == 100)
tr = takipci(party_coin_est=False)
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SamGG"], tekrar=4)
satirlar(tr, "Picked up 100 Coins")
s_("ayar kapalıysa tahmin yazılmaz", not tr.coin_est)

print("9) Ayarlar'daki 'bilinen adlar' yazımı sabitler")
tr = takipci(members="SamGG")
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SemGG"], tekrar=4)
s_("bozuk okunan ad listedeki yazıma bağlanır", uyeler(tr)[1] == ("SamGG", True), uyeler(tr))

print("10) Kayıt / yükleme: panelden öğrenilen üyeler ve tahminleri korunur")
import pickle
tr = takipci()
ekran_adi(tr, "PressNova", 2)
panel(tr, ["PressNova", "PressNaughtyHun", "SamGG"], tekrar=4)
satirlar(tr, "Picked up 100 Coins", "SamGG got Wings of Harpy")
t2 = takipci()
t2.load_state(pickle.loads(pickle.dumps(tr.dump_state(), protocol=4)), note=False)
a, b = tr.snapshot(), t2.snapshot()
s_("tahminler ve kişiler aynı", a["coin_est"] == b["coin_est"] and a["items"] == b["items"], (b["coin_est"], dict(b["items"])))
s_("'yazımı kesin değil' işareti de korunur (kesik ad, tam adıyla birleşebilsin)", t2.names.soft == tr.names.soft == {"PressNaughtyHun"}, t2.names.soft)
ekran_adi(t2, "PressNova", 2)
panel(t2, ["PressNova", "PressNaughtyHun", "SamGG"], tekrar=4)
satirlar(t2, "PressNaughtyHunter got Mirage Dagger")
s_("devam edilen oturumda kesik ad tam adıyla birleşir", "PressNaughtyHunter" in t2.snapshot()["items"] and "PressNaughtyHun" not in t2.snapshot()["items"], list(t2.snapshot()["items"]))
print("11) Ayarlar'daki 'normal parti sayısı' partide olduğumuzu göstermez (yalnızca 'parti azaldı' ölçüsüdür)")
tr = takipci(ref_party=8)                                               # eski bir partiden kalmış sayı; oyuncu şu an solo
ekran_adi(tr, "SilentArcher", 2)
s_("panel parti göstermiyorsa solo sayılır", tr.snapshot()["solo"] and tr.party_size() == 1, (tr.snapshot()["solo"], tr.party_size()))
satirlar(tr, "Picked up 100 Coins", "Picked up Wings of Harpy")
tr._flush_pending(time.time() + 10)
s = tr.snapshot()
s_("soloda kendi aldığın eşya sayılır; olmayan üyelere tahmini coin yazılmaz", kisiler(tr) == {"SilentArcher": {"Wings of Harpy": 1}}
   and not tr.coin_est and s["coins_party"] == 100, (kisiler(tr), dict(tr.coin_est), s["coins_party"]))
t0 = time.time() + 20
for dt in (-6, -4, -2, 0):                                              # (kişi sayısı birkaç saniye boyunca aynı okununca işlenir)
    panel(tr, ["SilentArcher", "SamGG", "Dreas"], now=t0 + dt)
s_("panel 3 kişi gösterince partide (3 kişi)", not tr.snapshot()["solo"] and tr.party_size() == 3, tr.party_size())
s_("elle girilen sayı 'parti azaldı' uyarısının ölçüsü olarak geçerli (8 -> 3)", any("8 → 3" in e[2] for e in tr.snapshot()["events"]), [e[2] for e in tr.snapshot()["events"]])
panel(tr, [], now=t0 + 30)                                              # panel 30 sn sonra görünmüyor (üstü örtüldü / okunamadı)
s_("panel kısa süre görünmezse partiden çıkılmış sayılmaz; kişi sayısı son görülen", tr.party_known(now=t0 + 30) and tr.party_now == 0, (tr.party_now, tr.party_known(now=t0 + 30)))
import tracker as _trk
_real = _trk.time
_trk.time = type("S", (), {"time": staticmethod(lambda: t0 + 31), "__getattr__": lambda self, n: getattr(_real, n)})()
try:
    s_("o arada parti boyutu = son görülen (3)", tr.party_size() == 3, tr.party_size())
    tr.handle_line("Picked up 300 Coins")
finally:
    _trk.time = _real
s_("o arada toplanan coin'in tahmini 2 diğer üyeye yazılır", sum(tr.coin_est.values()) == 600, dict(tr.coin_est))
s_("2 dakikadan uzun görünmezse solo", not tr.party_known(now=t0 + 200))
tr = takipci(party_source="board", ref_party=4)
s_("eski yöntemde (Party War Board) elle girilen sayı parti sayılır", tr.party_known() and tr.party_size() == 4)

print("12) Genie kaydı kişiye bağlıdır: karakterin adı sonradan belirlense / yazımı değişse de kaybolmaz")
tr = takipci(genie_enabled=True, genie_minutes=5)
tr.party_now, tr.ref = None, 0
ekran_adi(tr, "Silentarcher", 2)                                        # ekrandan küçük 'a' ile okundu
now = time.time()
tr._genie("stop", "SilentArcher", now - 400)
tr.check_timers(now)
s = tr.snapshot()
s_("Genie 5 dakikadır kapalı: uyarı", s["state"]["genie"] and s["my_genie"] and s["my_genie"]["alarmed"], (s["state"]["genie"], s["my_genie"]))
panel(tr, ["SilentArcher", "SamGG"], tekrar=4)
satirlar(tr, "SilentArcher got Wings of Harpy", "SilentArcher got Wings of Harpy")       # görünen ad 'SilentArcher'a döner
s = tr.snapshot()
s_("görünen ad değişti ama Genie durumu yerinde", s["main"] == "SilentArcher" and s["my_genie"] and s["my_genie"]["alarmed"]
   and list(s["genie"]) == ["SilentArcher"], (s["main"], s["my_genie"], list(s["genie"])))
tr = takipci(main="PressNova", genie_enabled=True)                      # ayarda eski ad: Genie satırındaki ad 'ben' değil
tr.party_now, tr.ref = None, 0
tr._genie("stop", "SilentArcher", time.time())
s_("karakter yanlış bilinirken başkasının Genie satırı izlenmez (ayar kapalı)", not tr.genie)
ekran_adi(tr, "SilentArcher", 2)
tr._genie("stop", "SilentArcher", time.time())
s_("karakter ekrandan düzelince kendi Genie satırın izlenir", list(tr.snapshot()["genie"]) == ["SilentArcher"] and tr.snapshot()["my_genie"] is not None, tr.snapshot()["genie"])

print("13) 'can uyarısı sadece şu üyeler' listesi başka partiden kalmışsa haber verilir")
tr = takipci(hp_enabled=True, hp_threshold=30, hp_seconds=0, hp_members="Dreasen, PressBoss")
ekran_adi(tr, "SilentArcher", 2)
t0 = time.time()
panel(tr, ["SilentArcher", "SamGG", "NaughtyThief"], tekrar=4, now=t0, can={1: 10})
ev = [e[2] for e in tr.snapshot()["events"]]
s_("listedeki adlardan kimse partide değil: bir kez haber verilir", sum(1 for e in ev if "yalnızca şu üyeler için açık" in e) == 1, ev)
s_("o üyeler izlenmediği için can uyarısı verilmez (liste geçerli kalır)", not tr.snapshot()["state"]["hp"] and not any("canı %" in e for e in ev), ev)
panel(tr, ["SilentArcher", "SamGG", "NaughtyThief"], tekrar=3, now=t0 + 20, can={1: 10})
s_("haber yinelenmez", sum(1 for e in tr.snapshot()["events"] if "yalnızca şu üyeler için açık" in e[2]) == 1)
tr = takipci(hp_enabled=True, hp_threshold=30, hp_seconds=0, hp_members="SamGG")
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SamGG", "NaughtyThief"], tekrar=4, can={1: 10, 2: 10})
ev = [e[2] for e in tr.snapshot()["events"]]
s_("listedeki üye partideyse haber yok; yalnızca onun canı için uyarı", not any("yalnızca şu üyeler" in e for e in ev)
   and any(e.startswith("SamGG canı") for e in ev) and not any(e.startswith("NaughtyThief canı") for e in ev), ev)
tr = takipci(hp_enabled=True, hp_threshold=30, hp_seconds=0)
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "SamGG", "NaughtyThief"], tekrar=4, can={2: 10})
ev = [e[2] for e in tr.snapshot()["events"]]
s_("liste boşsa herkes izlenir", any(e.startswith("NaughtyThief canı") for e in ev) and tr.snapshot()["state"]["hp"], ev)
print("14) Kesinleşmiş üyenin slotunda bozuk okuma: hayalet üye oluşmaz / kalmaz (4.19.2)")


def uclu():
    """Üç kişilik parti; iki üye de drop satırında doğrulanmış (adları kesin)."""
    t = takipci()
    ekran_adi(t, "SilentArcher", 2)
    panel(t, ["SilentArcher", "NaughtyThief", "SilentBoss"], tekrar=4)
    satirlar(t, "SilentBoss got Wings of Harpy", "NaughtyThief got Wings of Harpy")
    return t


adlar = lambda t: sorted(t.names.party.spell)
tr = uclu()
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBosslh"], tekrar=5)     # adın sonuna simge parçası 'harf' diye eklenmiş
s_("slottaki kesin üyeye çok benzeyen okuma o üyedir: yeni kişi açılmaz", uyeler(tr)[2] == ("SilentBoss", True)
   and adlar(tr) == ["NaughtyThief", "SilentArcher", "SilentBoss"], (uyeler(tr), adlar(tr)))
satirlar(tr, "Picked up 100 Coins")
s_("tahmini coin gerçek üyeye yazılır", tr.snapshot()["coin_est"] == {"NaughtyThief": 100, "SilentBoss": 100}, tr.snapshot()["coin_est"])
panel(tr, ["SilentArcherl", "NaughtyThief", "SilentBoss"], tekrar=5)
s_("kendi adının bozuk okunuşu da sensin (kendine tahmini coin yazılmaz)", uyeler(tr)[0] == ("SilentArcher", True)
   and [m["me"] for m in tr.snapshot()["party_hp"]] == [True, False, False] and "SilentArcherl" not in adlar(tr), uyeler(tr))

tr = uclu()
panel(tr, ["SilentArcher", "NaughtyThief", "Navabtytvater"], tekrar=5)    # hiç benzemeyen ama tutarlı bozuk okuma (son 6 okumanın 5'i)
s_("bambaşka tutarlı bir yazım o an yeni üye sayılır (gerçek bir değişim olabilir)", uyeler(tr)[2] == ("Navabtytvater", True), uyeler(tr))
satirlar(tr, "Picked up 100 Coins")
s_("o sürede tahmini coin o ada yazılır", tr.snapshot()["coin_est"].get("Navabtytvater") == 100, tr.snapshot()["coin_est"])
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBoss"], tekrar=6)       # asıl üye aynı slota geri döndü
s = tr.snapshot()
s_("asıl üye geri dönünce o ad ona katılır: hayalet kişi kalmaz, tahmini coin'i taşınır", uyeler(tr)[2] == ("SilentBoss", True)
   and "Navabtytvater" not in s["items"] and s["coin_est"] == {"NaughtyThief": 100, "SilentBoss": 100}
   and "Navabtytvater" not in adlar(tr), (uyeler(tr), list(s["items"]), s["coin_est"], adlar(tr)))
panel(tr, ["SilentArcher", "NaughtyThief", "Navabtytvater"], tekrar=6)    # aynı bozuk okuma yinelendi
s_("aynı bozuk yazım bir daha kişi açmaz", uyeler(tr)[2] == ("SilentBoss", True) and "Navabtytvater" not in adlar(tr), (uyeler(tr), adlar(tr)))

tr = uclu()
t0 = time.time()
panel(tr, ["SilentArcher", "NaughtyThief", "YeniUye"], tekrar=5, now=t0)  # SilentBoss çıktı, yerine (aynı slota) başkası girdi
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "NaughtyThief"], tekrar=4, now=t0 + 60)         # YeniUye ayrıldı (kişi sayısı değişti)
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBoss"], tekrar=4, now=t0 + 120)
s = tr.snapshot()
s_("kişi sayısı değişerek ayrılan üye gerçektir: katılmaz, tahmini coin'i onda kalır", s["coin_est"].get("YeniUye") == 100
   and "YeniUye" in s["items"] and uyeler(tr)[2] == ("SilentBoss", True), (s["coin_est"], list(s["items"])))

tr = uclu()
t0 = time.time()
panel(tr, ["SilentArcher", "NaughtyThief", "UzunKalan"], tekrar=5, now=t0)
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "NaughtyThief", "UzunKalan"], tekrar=2, now=t0 + tr.GHOST_LIFE + 60)   # 10 dakikadan uzun süre partide
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBoss"], tekrar=6, now=t0 + tr.GHOST_LIFE + 120)
s = tr.snapshot()
s_("uzun süre partide kalmış ad gerçek üyedir: yerine eski üye gelse de katılmaz", s["coin_est"].get("UzunKalan") == 100
   and uyeler(tr)[2] == ("SilentBoss", True), (s["coin_est"], uyeler(tr)))

tr = uclu()
panel(tr, ["SilentArcher", "NaughtyThief", "Gercekuye"], tekrar=5)
satirlar(tr, "Picked up 100 Coins", "Gercekuye got Mirage Dagger")        # drop satırında doğrulandı
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBoss"], tekrar=6)
s = tr.snapshot()
s_("drop satırında görülmüş ad gerçek üyedir: katılmaz", s["items"].get("Gercekuye") == {"Mirage Dagger": 1}
   and s["coin_est"].get("Gercekuye") == 100, (dict(s["items"]), s["coin_est"]))

tr = takipci()
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "Xqzwvkpt"], tekrar=3)                         # boş slotta ilk okuma bozuk (önceki üye yok)
satirlar(tr, "Picked up 100 Coins", "NaughtyThief got Wings of Harpy")    # gerçek üye drop satırından tanındı
panel(tr, ["SilentArcher", "NaughtyThief"], tekrar=6)
s = tr.snapshot()
s_("ilk okuması bozuk olan slotta kesin üye okununca bozuk ad ona katılır", "Xqzwvkpt" not in s["items"]
   and s["coin_est"] == {"NaughtyThief": 100} and "Xqzwvkpt" not in adlar(tr), (list(s["items"]), s["coin_est"], adlar(tr)))
tr = uclu()
panel(tr, ["SilentArcher", "NaughtyThief", "Navabtytvater"], tekrar=5)    # ilk bozuk okuma
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "NaughtyThief", "iNadgheyHunrer"], tekrar=5)   # sonra başka bir bozuk okuma (aynı slot)
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBoss"], tekrar=6)
s = tr.snapshot()
s_("art arda iki farklı bozuk okuma da asıl üyeye katılır", s["coin_est"] == {"NaughtyThief": 200, "SilentBoss": 200}
   and adlar(tr) == ["NaughtyThief", "SilentArcher", "SilentBoss"], (s["coin_est"], adlar(tr)))
print("15) Bozuk okuma, Ayarlar'daki partide olmayan bir 'bilinen ad'a eşlenirse (4.19.2)")
BILINEN = "NaughtyThief, SilentBoss, PressNaughtyThief"        # başka karakter takımının adı da listede
tr = takipci(members=BILINEN)
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBoss"], tekrar=4)
satirlar(tr, "Picked up 100 Coins", "SilentBoss got Wings of Harpy", "NaughtyThief got Wings of Harpy")
panel(tr, ["SilentArcher", "PressNaughtyThief", "SilentBoss"], tekrar=5)   # NaughtyThief'in slotu yanlış ada eşlendi
s_("o an slot o bilinen ada geçer (gerçek bir değişim de olabilir)", uyeler(tr)[1] == ("PressNaughtyThief", True), uyeler(tr))
satirlar(tr, "Picked up 100 Coins")
s_("o sürede tahmini coin o ada yazılır; asıl üyeninki yerinde durur", tr.snapshot()["coin_est"] == {"NaughtyThief": 100, "SilentBoss": 200,
                                                                                               "PressNaughtyThief": 100}, tr.snapshot()["coin_est"])
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBoss"], tekrar=6)
s = tr.snapshot()
s_("asıl üye (dropu olan) aynı slota dönünce tahmini coin ona taşınır; listede hayalet kalmaz", s["coin_est"] == {"NaughtyThief": 200, "SilentBoss": 200}
   and "PressNaughtyThief" not in s["items"], (s["coin_est"], list(s["items"])))
s_("Ayarlar'daki bilinen ad defterde kalır (silinmez)", "PressNaughtyThief" in tr.names.party.spell, sorted(tr.names.party.spell))

tr = takipci(members=BILINEN)                                  # aynı durum, ama henüz kimsenin dropu yok
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBoss"], tekrar=4)
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "PressNaughtyThief", "SilentBoss"], tekrar=5)
satirlar(tr, "Picked up 100 Coins")
s_("dropu olmayan gerçek üye, yerine okunan ada KATILMAZ (hangisinin gerçek olduğu henüz belli değil)",
   tr.snapshot()["coin_est"] == {"NaughtyThief": 100, "SilentBoss": 200, "PressNaughtyThief": 100}, tr.snapshot()["coin_est"])
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBoss"], tekrar=6)
s_("üye geri döndü ama henüz drop satırında doğrulanmadı: beklenir", tr.snapshot()["coin_est"].get("PressNaughtyThief") == 100, tr.snapshot()["coin_est"])
satirlar(tr, "NaughtyThief got Wings of Harpy")
panel(tr, ["SilentArcher", "NaughtyThief", "SilentBoss"])
s_("üye drop satırında doğrulanınca yanlış adın tahmini coin'i ona taşınır", tr.snapshot()["coin_est"] == {"NaughtyThief": 200, "SilentBoss": 200},
   tr.snapshot()["coin_est"])

print("16) ad satırı kesiti, seçili üyenin sarı çerçevesinden ÖNCE biter (4.20)")
import numpy as np, cv2
import detectors
hp = detectors.PartyHP()
hp.tx0, hp.full_len = 12, 108                                # barın sol başı 12, ölçek 1.0
fr = np.full((120, 152, 3), 40, np.uint8)
cv2.putText(fr, "SilentBoss", (30, 46), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
temiz = hp.name_images(fr, [{"slot": 0, "y": 8}], 0)[0][1]
fr[28:54, 12 + 124:12 + 126] = (0, 255, 255)                 # seçili üyenin çerçevesi: sağ kenar (iki sarı çizgi)
fr[28:54, 12 + 128:12 + 130] = (0, 255, 255)
im = hp.name_images(fr, [{"slot": 0, "y": 8}], 0)
s_("ölçek 1.0: kesit barın başından 16-122 arası", len(im) == 1 and im[0][0] == 0 and im[0][1].shape[1] == 4 * (122 - 16), im and im[0][1].shape)
s_("çerçeve çizgisi kesite girmez: görüntü, çerçevesiz üyeninkiyle aynı", np.array_equal(im[0][1], temiz))
s_("ikili okuma hazırlığı da aynı kesiti kullanır", hp.name_images(fr, [{"slot": 0, "y": 8}], 1)[0][1].shape == temiz.shape)
hp.full_len = 119                                            # ölçek ~1.10
k = hp.scale()
im = hp.name_images(np.full((140, 170, 3), 40, np.uint8), [{"slot": 0, "y": 8}], 0)
s_("ölçek 1.1: sınır ölçekle büyür (çerçeve de ölçekle uzaklaşır)", 1.09 < k < 1.11 and im[0][1].shape[1] == 4 * (int(round(122 * k)) - int(round(16 * k)))
   and 12 + int(round(122 * k)) < 12 + 124 * k, (k, im[0][1].shape))
hp.full_len = 108
im = hp.name_images(np.full((120, 100, 3), 40, np.uint8), [{"slot": 0, "y": 8}], 0)
s_("bölge dar ise kesit bölgenin sağ kenarında biter", im[0][1].shape[1] == 4 * (100 - 28), im[0][1].shape)
s_.bitir()
