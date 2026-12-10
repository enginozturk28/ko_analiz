# -*- coding: utf-8 -*-
"""5.1 — 'ikinci karakterim' işareti ve kendiliğinden tanınan iksirler.

İki karakterle farm: oyun, partideki ikinci karakterinin droplarını '<ad> got ...' diye yazar; coin'ini göstermez.
5.0'da o karakterin kazancı 'başka üye' sayılıyordu. Artık Drop'lar → kişi → 'Bu benim ikinci karakterim' ile işaretlenen
üyenin dropları ve tahmini coin payı 'Ben' kazancına yazılır; ad ayarlarda ('my_chars') hatırlanır ve sonraki oturumlarda
partide görülünce kendiliğinden tanınır. O karakter de masraf yapıyorsa masrafı senin masrafına eklenir (yapmıyorsa
Masraf penceresinden işareti kaldırılır: bkz. test_masraf_uye.py). Sayım değişmez; yalnızca kime yazıldığı.
İksirler: bilinen adlar (Water of ..., Potion of ...) Eşyalar'da 'Kullanım' işaretlenmeden de sayılır.
Dosyalara ve çalışan uygulamaya dokunmaz (motor geçici klasörde kurulur)."""
import os, sys, time, pickle
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci, panel, ekran_adi, satirlar
TMP = ortak.gecici_klasor("kt_ikinci_")
import core, tracker, itemdb

s_ = Sayac()
MASRAF = dict(cost_enabled=True, cost_genie=True, cash_tl="1", genie_cash=100, genie_hours=1, cost_hammer=False, cost_pots=False,
              gb_manual="")
P = ["SilentArcher", "PressBoss", "SamGG"]


def kur(**kw):
    tr = takipci(**kw)
    tr.cfg.update(MASRAF)
    ekran_adi(tr, "SilentArcher", 2)
    panel(tr, P, tekrar=4)
    return tr


print("1) işaret: ikinci karakterin dropları ve coin payı 'Ben' kazancına yazılır")
tr = kur()
satirlar(tr, "Picked up 1000 Coins", "SilentArcher got Wings of Harpy", "PressBoss got Mirage Dagger", "SamGG got Wings of Harpy")
a = tr.snapshot()
s_("önce: yalnızca kendi coin'in ve dropun (1.100); ikinci karakter 'başka üye'", a["value_me"] == 1100 and a["mine"] == ["SilentArcher"]
   and a["alts"] == [] and a["coins_me"] == 1000, (a["value_me"], a["mine"], a["alts"]))
s_("işaretlenir; aynı işaret ikinci kez 'değişmedi' döner", tr.set_alt("PressBoss", True) is True and tr.set_alt("PressBoss", True) is False)
b = tr.snapshot()
s_("'senin' adların: karakterin + ikinci karakterin", b["mine"] == ["SilentArcher", "PressBoss"] and b["alts"] == ["PressBoss"], (b["mine"], b["alts"]))
s_("kazancın = coin 1.000 + onun tahmini coin'i 1.000 + iki karakterin dropları (100 + 400.000)", b["value_me"] == 402100 and b["coins_me"] == 2000,
   (b["value_me"], b["coins_me"]))
r = core.rates(b)
s_("'Ben' görünümünde coin ve drop ayrımı doğru (coin 2.000 · drop 400.100)", (r["me"]["coin"], r["me"]["items"], r["me"]["total"]) == (2000, 400100, 402100), r["me"])
s_("parti toplamı ve sayım değişmez", b["value_total"] == a["value_total"] and b["coins"] == a["coins"] == 1000 and b["coins_party"] == a["coins_party"]
   and b["items"] == a["items"] and r["party"] == core.rates(a)["party"], (a["value_total"], b["value_total"]))
s_("saatlik ve eğilim 'ben' çizgileri de ikisini sayar", b["hourly_split"]["me"][0] == [2000, 400100] and b["trend"]["me"][0] == 402100
   and b["hourly_split"]["party"] == a["hourly_split"]["party"], (b["hourly_split"], b["trend"]["me"][:1]))
rep = core.build_report(b)
s_("raporda not düşülür", "ikinci karakterinin (PressBoss)" in rep, [l for l in rep.splitlines() if "ikinci" in l])
s_("kendi karakterin ve bilinmeyen ad işaretlenemez", tr.set_alt("SilentArcher", True) is False and tr.set_alt("Yok", True) is False)
s_("işaret kaldırılınca eski hâl", tr.set_alt("PressBoss", False) is True and tr.snapshot()["value_me"] == 1100 and tr.snapshot()["mine"] == ["SilentArcher"])

print("2) değerli drop uyarısı 'yalnızca benim' ise ikinci karakterin dropu da uyarır")
tr = kur(valuable_scope="me")
satirlar(tr, "PressBoss got Mirage Dagger")
s_("işaretsizken başka üyenin değerli dropu uyarmaz", not any("DEĞERLİ DROP" in e[2] for e in tr.snapshot()["events"]))
tr.set_alt("PressBoss", True)
satirlar(tr, "PressBoss got Mirage Dagger")
s_("işaretliyken uyarır", sum(1 for e in tr.snapshot()["events"] if "DEĞERLİ DROP: PressBoss" in e[2]) == 1, [e[2] for e in tr.snapshot()["events"]])

print("3) masraf: ikinci karakter de masraf yapıyorsa senin masrafındır")
tr = kur()
satirlar(tr, "Picked up 1000 Coins")
tr.started -= 3600
c0 = tr.snapshot()["cost"]
tr.set_alt("PressBoss", True)
c = tr.snapshot()["cost"]
s_("işaretsiz: tek karakterin masrafı (~100 TL), parti × 3", abs(c0["tl"] - 100) < 1 and "chars" not in c0 and c0["party"]["k"] == 3.0, (c0["tl"], c0.get("party")))
s_("işaretli (masraflı): senin masrafın × 2 karakter", abs(c["tl"] - 2 * c0["tl"]) < 1 and c["chars"] == {"k": 2.0, "names": ["PressBoss"]}, (c["tl"], c.get("chars")))
s_("parti masrafı aynı kalır (tek karakter × 3 üye; iki kez sayılmaz)", c["party"]["k"] == 3.0 and abs(c["party"]["tl"] - 3 * c0["tl"]) < 1.5, c["party"])
s_("üye listesinde 'senin karakterin' işareti", [(m["name"], m["alt"], m["free"]) for m in c["members"]] == [("PressBoss", True, False), ("SamGG", False, False)], c["members"])
tr.set_cost_free("PressBoss", True)
c = tr.snapshot()["cost"]
s_("masraf yapmıyor diye işaretlenince: senin masrafın tek karakter, parti × 2", abs(c["tl"] - c0["tl"]) < 1 and "chars" not in c and c["party"]["k"] == 2.0
   and c["party"]["free"] == ["PressBoss"], (c["tl"], c.get("chars"), c["party"]))
s_("kazanç yine ikisini sayar (masraf işareti kazancı etkilemez)", tr.snapshot()["coins_me"] == 2000)

print("4) ad hatırlanır: ayarlardaki karakter partide görülünce kendiliğinden tanınır")
tr = takipci(my_chars="Baskasi, pressboss")
ekran_adi(tr, "SilentArcher", 2)
s_("parti yokken kimse işaretli değil", tr.snapshot()["alts"] == [])
panel(tr, P, tekrar=4)
s = tr.snapshot()
s_("panelde görülünce tanınır (büyük / küçük harf fark etmez) ve olay yazılır", s["alts"] == ["PressBoss"] and s["mine"] == ["SilentArcher", "PressBoss"]
   and sum(1 for e in s["events"] if "İkinci karakterin tanındı: PressBoss" in e[2]) == 1, (s["alts"], [e[2] for e in s["events"]]))
tr.set_alt("PressBoss", False)
panel(tr, P, tekrar=3)
s_("bu oturumda elle kaldırılan işaret yeniden konmaz", tr.snapshot()["alts"] == [])
tr = takipci(my_chars="SilentArcher")
ekran_adi(tr, "SilentArcher", 2)
panel(tr, P, tekrar=4)
s_("listede kendi karakterin yazıyorsa sorun olmaz (zaten sensin)", tr.snapshot()["alts"] == [] and tr.snapshot()["mine"] == ["SilentArcher"])

print("5) oturum kaydı ve ad birleştirme")
tr = kur()
satirlar(tr, "Picked up 1000 Coins", "PressBoss got Mirage Dagger")
tr.set_alt("PressBoss", True)
st = pickle.loads(pickle.dumps(tr.dump_state()))
s_("oturum kaydında yalın veri (demet listesi)", isinstance(st["data"]["alts"], list) and len(st["data"]["alts"]) == 1 and isinstance(st["data"]["alts"][0], tuple))
t2 = takipci()
t2.load_state(st, note=False)
s_("oturuma devam: işaret ve kazanç korunur", t2.alts == tr.alts and t2.snapshot()["value_me"] == tr.snapshot()["value_me"] == 402000, t2.snapshot()["value_me"])
st0 = tr.dump_state()
del st0["data"]["alts"]
t3 = takipci()
t3.load_state(st0, note=False)
s_("5.0 kaydı (alan yok) sorunsuz yüklenir", t3.alts == set() and t3.snapshot()["value_me"] == 1000)
ok = tr.merge_names("PressBoss", "SamGG")              # 'PressBoss aslında SamGG'
s_("ad birleştirilince işaret kişiyle taşınır", ok and tr.snapshot()["alts"] == ["SamGG"], tr.snapshot()["alts"])

print("6) iksirler: bilinen adlar 'Kullanım' işaretlenmeden sayılır; fiyatı olmayan gösterilir")
db = itemdb.ItemDB()
db.set("Potion of Wisdom", 4000)                       # listede var, 'Kullanım' işaretli DEĞİL
db.set("Ozel Iksir", 700)
db.set_use("Ozel Iksir", "hp")                         # listede olmayan türü kullanıcı işaretler
k = db.use_kinds()
s_("yerleşik iksirler tanınır; listedeki yazım ve fiyat geçerli", k.get("Potion of Wisdom") == "mp" and "Potion of wisdom" not in k
   and k.get("Water of favors") == "hp" and k.get("Potion of soul") == "mp" and k.get("Ozel Iksir") == "hp", k)
tr = takipci(items=(("Potion of Wisdom", 4000, {}), ("Wings of Harpy", 100, {})), cost_enabled=True, cost_pots=True, cost_genie=False,
             cost_hammer=False, cash_tl="1", gb_manual="")
for line in ("Using Potion Of Wisdom", "Using Potion Of Wisdom", "Using Water Of Favors", "Using Perfect Shot", "Using Potion Of Wisdom"):
    with tr.lock:
        tr._check_use(line)                          # (mesaj kutusunun mavi olmayan satırları buraya gelir)
s_("'Using <iksir>' satırları sayılır; beceri ('Using Perfect Shot') sayılmaz", dict(tr.uses) == {"Potion of Wisdom": 3, "Water of favors": 1}, dict(tr.uses))
rows = {r["k"]: r for r in tr.snapshot()["cost"]["rows"]}
s_("mana potu: 3 adet × 4.000; fiyatı olmayan yok", rows["mp"]["n"] == 3 and rows["mp"]["coin"] == 12000 and rows["mp"]["noprice"] == [], rows.get("mp"))
s_("can potu: 1 adet, fiyatı yok (masrafa 0 yazılır, adı bildirilir)", rows["hp"]["n"] == 1 and rows["hp"]["coin"] == 0 and rows["hp"]["noprice"] == ["Water of favors"], rows.get("hp"))

print("7) arayüz komutu: alt")
import runtime as kt
import engine, webserver, market
cfg = dict(core.DEFAULT_CONFIG)
cfg.update(tg_enabled=False, tg_token="", tg_chat="", tray_enabled=False, update_check=False, status_file=False, market_auto=False,
           autostart=False, shots_enabled=False, shots_valuable=False, market_api_key="", mini_start=False, kucuk_start=False,
           call_enabled=False)
core.save_config(kt.CFG_PATH, cfg)
kt.set_autostart = lambda on: True
market._get = lambda *a, **k: (_ for _ in ()).throw(AssertionError("pazara istek atılmamalı"))
engine.DIAG_PATH = os.path.join(TMP, "arayuz_teshis.txt")
eng = engine.Engine()


class Srv(object):
    engine = eng


do = lambda b: webserver.Server.do(Srv(), b)
try:
    do({"a": "alt", "name": "PressBoss", "on": True})
    hata = None
except ValueError as ex:
    hata = str(ex)
s_("takip yokken anlaşılır hata", bool(hata) and "takip sürerken" in hata, hata)


class W(object):
    last_frame = None

    def __init__(self):
        self.tracker = tracker.Tracker(eng.cfg, lambda k, t, l="info": None, eng.itemdb.copy())

    def stop(self):
        pass

    def join(self, timeout=None):
        pass


eng.worker = W()
tr = eng.worker.tracker
tr.log_reader.on_giveup = None
ekran_adi(tr, "SilentArcher", 2)
panel(tr, P, tekrar=4)
r = do({"a": "alt", "name": "PressBoss", "on": True})
s_("komut işareti koyar, adı ayarlara yazar ve Olaylar'a düşer", r == {"ok": True} and eng.cfg["my_chars"] == "PressBoss" and len(tr.alts) == 1
   and "PressBoss ikinci karakterin olarak işaretlendi" in eng.events[-1]["text"], (r, eng.cfg.get("my_chars"), eng.events[-1]))
s_("ayar dosyasına da yazıldı", core.load_config(kt.CFG_PATH)["my_chars"] == "PressBoss")
s_("arayüz durumunda 'alts' var", (eng.state("sinama", 0).get("s") or {}).get("alts") == ["PressBoss"], (eng.state("sinama", 0).get("s") or {}).get("alts"))
r = do({"a": "alt", "name": "PressBoss", "on": False})
s_("geri alınır: ad ayarlardan da çıkar", r == {"ok": True} and eng.cfg["my_chars"] == "" and tr.alts == set(), (r, eng.cfg.get("my_chars")))
s_("bilinmeyen ad: değişmedi", do({"a": "alt", "name": "Yok", "on": True}) == {"ok": False} and eng.cfg["my_chars"] == "")
s_.bitir()
