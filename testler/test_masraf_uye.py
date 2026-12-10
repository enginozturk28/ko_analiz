# -*- coding: utf-8 -*-
"""5.1 — parti masrafında üye üye 'masraf yapmıyor' işareti.

Parti masrafı tahmini, her üyenin senin kadar masraf yaptığını varsayar (senin masrafın × üye sayısı). İki karakterle
farm yapılıp yalnızca biri Genie / Magic Hammer kullanıyorsa bu varsayım parti masrafını iki katına çıkarır. Artık
Canlı → Masraf penceresinden bir üye 'masraf yapmıyor' diye işaretlenebilir: o üye çarpana katılmaz. Varsayılan
değişmez (herkes masraflı); işaret oturuma aittir (oturuma devam edilince korunur, yeni oturumda sıfırlanır).
Dosyalara ve çalışan uygulamaya dokunmaz (motor geçici klasörde kurulur; Telegram'a ve pazara istek atılmaz)."""
import os, sys, time, pickle
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac, takipci, panel, ekran_adi, satirlar
TMP = ortak.gecici_klasor("kt_masraf_")               # (motor kurulmadan ÖNCE: bütün dosya yolları geçici klasöre)
import core, tracker

s_ = Sayac()
MASRAF = dict(cost_enabled=True, cost_genie=True, cash_tl="1", genie_cash=100, genie_hours=1, cost_hammer=False, cost_pots=False,
              gb_manual="")


def kur(**kw):
    tr = takipci(**kw)
    tr.cfg.update(MASRAF)
    ekran_adi(tr, "SilentArcher", 2)
    return tr


pm = lambda tr: tr.snapshot()["cost"].get("party") or {}
uye = lambda tr: [(m["name"], m["free"], m["here"]) for m in pm(tr).get("members") or []]

print("1) varsayılan: herkes masraflı; işaretlenen üye çarpana katılmaz")
tr = kur()
t0 = time.time()
panel(tr, ["SilentArcher", "Dreas", "SamGG"], tekrar=4, now=t0)
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "SamGG"], tekrar=4, now=t0 + 200)            # Dreas ayrıldı
satirlar(tr, "Picked up 100 Coins")
panel(tr, ["SilentArcher", "SamGG", "YeniUye"], tekrar=4, now=t0 + 400)   # YeniUye katıldı
satirlar(tr, "Picked up 100 Coins")
tr.started -= 3600
c = tr.snapshot()["cost"]
me0 = c["tl"]
s_("varsayılan: çarpan ortalama üye sayısıdır (2,67), kimse işaretli değil", abs(c["party"]["k"] - 2.67) < 0.01 and c["party"]["free"] == []
   and c["party"]["unnamed"] is False, c.get("party"))
s_("üye listesi: önce paneldekiler (sırasıyla), sonra ayrılanlar; kendi karakterin listede yok",
   uye(tr) == [("SamGG", False, True), ("YeniUye", False, True), ("Dreas", False, False)], uye(tr))
s_("SamGG işaretlenir; aynı işaret ikinci kez 'değişmedi' döner", tr.set_cost_free("SamGG", True) is True and tr.set_cost_free("SamGG", True) is False)
c = tr.snapshot()["cost"]
s_("çarpan onun payı kadar azalır: 1 + (100 + 100) / 300 = 1,67", abs(c["party"]["k"] - 1.67) < 0.01 and c["party"]["free"] == ["SamGG"], c["party"])
s_("parti masrafı = benim masrafım × çarpan; benim masrafım değişmez", abs(c["party"]["tl"] - c["tl"] * 5 / 3.0) < 0.01 and abs(c["tl"] - me0) < 0.5,
   (me0, c["tl"], c["party"]["tl"]))
s = tr.snapshot()
s_("coin ve parti coin tahmini değişmez (işaret yalnızca masrafı etkiler)", s["coins"] == 300 and s["coins_party"] == 800
   and s["coin_est"] == {"Dreas": 100, "SamGG": 300, "YeniUye": 100}, (s["coins"], s["coins_party"], s["coin_est"]))
tr.set_cost_free("Dreas", True)
tr.set_cost_free("YeniUye", True)
c = tr.snapshot()["cost"]
s_("herkes işaretliyse çarpan 1: parti masrafı = benim masrafım (parti bilgisi yine gösterilir)", c["party"]["k"] == 1.0
   and abs(c["party"]["tl"] - c["tl"]) < 1e-9 and sorted(c["party"]["free"]) == ["Dreas", "SamGG", "YeniUye"], c["party"])
for n in ("Dreas", "YeniUye", "SamGG"):
    tr.set_cost_free(n, False)
s_("işaretler kaldırılınca eski çarpan (2,67)", abs(pm(tr)["k"] - 2.67) < 0.01 and pm(tr)["free"] == [], pm(tr))
s_("kendi karakterin ve bilinmeyen ad işaretlenemez", tr.set_cost_free("SilentArcher", True) is False and tr.set_cost_free("Yok", True) is False
   and tr.set_cost_free("", True) is False and tr.cost_free == set(), tr.cost_free)

print("2) rapor, oturum kaydı, ad birleştirme")
tr.set_cost_free("SamGG", True)
rep = core.build_report(tr.snapshot())
s_("raporda işaretli üye yazılır (satır ve not)", "masraf yapmıyor sayılan: SamGG" in rep and "işaretlediğin üyeler sayılmaz: SamGG." in rep,
   [l for l in rep.splitlines() if "asraf" in l])
st = pickle.loads(pickle.dumps(tr.dump_state()))
s_("oturum kaydında yalın veri olarak durur (demet listesi)", isinstance(st["data"]["cost_free"], list) and len(st["data"]["cost_free"]) == 1
   and isinstance(st["data"]["cost_free"][0], tuple), st["data"].get("cost_free"))
t2 = kur()
t2.load_state(st, note=False)
s_("oturuma devam edilince işaret korunur", t2.cost_free == tr.cost_free and len(t2.cost_free) == 1, t2.cost_free)
panel(t2, ["SilentArcher", "SamGG", "YeniUye"], tekrar=4)
s_("devam eden oturumda da çarpana katılmaz (1,67)", abs(pm(t2).get("k", 0) - 1.67) < 0.01 and pm(t2).get("free") == ["SamGG"], pm(t2))
st0 = tr.dump_state()
del st0["data"]["cost_free"]                           # 5.0'ın yazdığı kayıt
t3 = kur()
t3.load_state(st0, note=False)
s_("5.0 kaydı (alan yok) sorunsuz yüklenir: kimse işaretli değil", t3.cost_free == set())
s_("yeni oturum: herkes yeniden masraflı", kur().cost_free == set())
ok = tr.merge_names("SamGG", "YeniUye")                # 'SamGG aslında YeniUye'
s_("ad birleştirilince işaret kişiyle taşınır (YeniUye: 400 tahmin, işaretli; çarpan 1 + 100 / 300)", ok and pm(tr)["free"] == ["YeniUye"]
   and abs(pm(tr)["k"] - 1.33) < 0.01, pm(tr))

print("3) coin tahmini kapalıyken: şimdiki üye sayısından düşülür")
tr = kur(party_coin_est=False)
t0 = time.time()
panel(tr, ["SilentArcher", "Dreas", "SamGG"], tekrar=4, now=t0)
satirlar(tr, "Picked up 100 Coins")
tr.started -= 3600
s_("tahmin yok: çarpan şimdiki üye sayısı (3)", pm(tr).get("k") == 3.0 and uye(tr) == [("Dreas", False, True), ("SamGG", False, True)], pm(tr))
tr.set_cost_free("Dreas", True)
s_("işaretli üye düşülür (2)", pm(tr)["k"] == 2.0 and pm(tr)["free"] == ["Dreas"], pm(tr))
tr.set_cost_free("SamGG", True)
c = tr.snapshot()["cost"]
s_("ikisi de işaretli: çarpan 1, parti masrafı = benim masrafım", c["party"]["k"] == 1.0 and abs(c["party"]["tl"] - c["tl"]) < 1e-9, c["party"])
tr.set_cost_free("SamGG", False)
panel(tr, ["SilentArcher", "SamGG"], tekrar=4, now=t0 + 200)            # işaretli Dreas ayrıldı
s_("ayrılmış işaretli üye şimdiki sayıdan bir daha düşülmez (2 kişi: 2)", pm(tr)["k"] == 2.0 and uye(tr) == [("SamGG", False, True), ("Dreas", True, False)],
   (pm(tr).get("k"), uye(tr)))

print("4) solo ve ayar kapalı")
tr = kur()
satirlar(tr, "Picked up 100 Coins")
tr.started -= 3600
c = tr.snapshot()["cost"]
s_("solo: parti masrafı yok, benim masrafım var", "party" not in c and c["tl"] > 0, c)
tr = kur(cost_party=False)
panel(tr, ["SilentArcher", "Dreas", "SamGG"], tekrar=4)
satirlar(tr, "Picked up 100 Coins")
tr.started -= 3600
s_("'cost_party' kapalıysa parti masrafı (ve üye listesi) yok", "party" not in tr.snapshot()["cost"])

print("5) arayüz komutu: cost_member")
import runtime as kt
import engine, webserver, market
cfg = dict(core.DEFAULT_CONFIG)
cfg.update(tg_enabled=False, tg_token="", tg_chat="", tray_enabled=False, update_check=False, status_file=False, market_auto=False,
           autostart=False, shots_enabled=False, shots_valuable=False, market_api_key="", mini_start=False, kucuk_start=False,
           call_enabled=False)
cfg.update(MASRAF)
core.save_config(kt.CFG_PATH, cfg)
kt.set_autostart = lambda on: True
market._get = lambda *a, **k: (_ for _ in ()).throw(AssertionError("pazara istek atılmamalı"))
engine.DIAG_PATH = os.path.join(TMP, "arayuz_teshis.txt")
eng = engine.Engine()


class Srv(object):
    engine = eng


do = lambda b: webserver.Server.do(Srv(), b)
try:
    do({"a": "cost_member", "name": "SamGG", "free": True})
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
tr.log_reader.on_giveup = None                        # (test takipçisi uygulamanın teşhis klasörüne yazmaz)
ekran_adi(tr, "SilentArcher", 2)
panel(tr, ["SilentArcher", "Dreas", "SamGG"], tekrar=4)
satirlar(tr, "Picked up 100 Coins")
n0 = len(eng.events)
r = do({"a": "cost_member", "name": "SamGG", "free": True})
yeni = [e["text"] for e in list(eng.events)[n0:]]
s_("komut işareti koyar ve Olaylar'a yazar", r == {"ok": True} and len(tr.cost_free) == 1 and yeni == ["Parti masrafı: SamGG masraf yapmıyor sayılıyor"], (r, yeni))
r = do({"a": "cost_member", "name": "SamGG", "free": False})
s_("geri alınır", r == {"ok": True} and tr.cost_free == set() and eng.events[-1]["text"] == "Parti masrafı: SamGG yeniden masraflı sayılıyor", eng.events[-1])
s_("bilinmeyen ad: değişmedi, olay yazılmaz", do({"a": "cost_member", "name": "Yok", "free": True}) == {"ok": False} and len(eng.events) == n0 + 2)
s_.bitir()
