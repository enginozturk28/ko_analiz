# -*- coding: utf-8 -*-
"""Pazar Fiyat API istemcisi (market.py) + + seviyesi (itemdb / tracker) sınamaları.
Gerçek servise İSTEK ATILMAZ: _get taklit edilir, saat sanaldır. Taklit servis, belgedeki gibi davranır: arama temel
adla 'içeren' eşleşmedir, ilan adları derece ekiyle gelir ('Raptor (+1)'), eki olmayan eşyalar düz adla gelir."""
import os, sys, json, time as _time, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, market, itemdb, tracker
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak


class Clock(object):                                    # sanal saat: sleep() beklemez, zamanı ilerletir
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += max(0.0, s)


clock = Clock()
market.time = clock
calls = []


def listing(name, prices, seller="s", srv="CARNAC4"):
    return [{"item_id": 1, "item_name": name, "item_price": p, "quantity": 1, "user_name": "%s%d" % (seller, i), "server_name": srv}
            for i, p in enumerate(prices)]


def body(status, items, refreshing=False, retry=None, err=None, upd="2026-11-29T00:10:00Z", total=None):
    return json.dumps({"query": {}, "cache": {"status": status, "refreshing": refreshing, "retry_after_seconds": retry, "refresh_error": err,
                                              "age_seconds": 10, "stale": status == "STALE", "refreshed": status == "MISS",
                                              "fetched_at": upd, "expires_at": upd},
                       "summary": {"total": len(items) if total is None else total, "total_quantity": len(items), "returned": len(items),
                                   "best_price": None, "best_price_label": None, "price_updated_at": upd},
                       "is_complete": True, "warnings": [], "items": items})


# pazar: ilan adları derece ekiyle; 'Iron Bow' araması 'Iron Bow (+1..+8)' ve 'Iron Bow Fragment' de getirir (içeren)
RAPTOR = listing("Raptor (+1)", [30, 10, 20, 500, 40, 35], "a") + listing("Raptor (+7)", [900, 950], "b") + listing("Raptor (+8)", [5000], "c")
IRONBOW = listing("Iron Bow (+1)", [7, 9], "a") + listing("Iron Bow (+8)", [100, 120, 110], "b") + listing("Iron Bow Fragment", [1, 1, 1], "f")
state = {}


def fake_get(url, key, timeout=25):
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    item = q["item"][0]
    off = int((q.get("offset") or ["0"])[0])
    calls.append((round(clock.t, 1), item, off))
    assert q["wait"] == ["false"] and q["match"] == ["contains"] and q["side"] == ["sell"] and q["server"] == ["CARNAC"] and q["limit"] == ["1000"], q
    assert "(+" not in item, "servise temel ad sorulmalı: %r" % item
    assert url.startswith("https://test.theai.com.tr/api/v1/market?"), url
    if key != "ANAHTAR":
        return 401, {}, json.dumps({"detail": "Geçerli bir X-API-Key başlığı gerekli."})
    n = state[item] = state.get(item, 0) + 1
    if item == "Raptor":                                # hiç kayıt yok: 202 -> sonra HIT
        return (202, {"Retry-After": "12"}, body("MISS", [], True, 12)) if n == 1 else (200, {}, body("MISS", RAPTOR))
    if item == "Blessed Upgrade Scroll":                # eki olmayan eşya; eski kayıt + tazeleniyor -> sonra yeni fiyat
        return (200, {}, body("STALE", listing(item, [100, 110, 120]), True, 20)) if n <= 2 else (200, {}, body("HIT", listing(item, [200, 210, 220])))
    if item == "Iron Bow":
        return 200, {"X-Cache": "HIT"}, body("HIT", IRONBOW)
    if item == "Yok Item":
        return 200, {}, body("HIT", listing("Baska Item (+1)", [5]))
    if item == "Hep Sirada":
        return 202, {"Retry-After": "30"}, body("MISS", [], True, None)
    if item == "Bayat":                                 # tazelenemedi: eski fiyat, refreshing yok
        return 200, {}, body("STALE", listing("Bayat (+1)", [50, 60, 70]), False, None, "E-TIMEOUT", "2026-11-28T20:00:00Z")
    if item == "Sinirli":                               # 429 -> Retry-After -> sonra tamam
        return (429, {"Retry-After": "7"}, json.dumps({"detail": "E-RATE"})) if n == 1 else (200, {}, body("HIT", listing("Sinirli (+1)", [3])))
    if item == "Yok Veri":                              # tazelenemedi ve kayıt yok
        return 503, {}, json.dumps({"detail": "E-QUEUE"})
    if item == "Eski Kalan":                            # hep STALE + refreshing: süre dolunca eldeki eski fiyat kullanılır
        return 200, {}, body("STALE", listing("Eski Kalan (+1)", [77]), True, 60)
    if item == "Kekuri Ring":                           # takı: +0'ın adında ek yok (gerçek serviste görülen durum)
        return 200, {}, body("HIT", listing("Kekuri Ring", [13500000, 13900000, 13999999, 14000000, 14200000, 15000000, 16000000], "t")
                             + listing("Kekuri Ring (+1)", [49999999, 49999999], "u")[:1] * 2 + listing("Kekuri Ring (+2)", [90000000], "w"))
    if item == "Sifir Ekli":                            # +0 'Ad (+0)' diye yazılsa da düz adla aynı sayılır
        return 200, {}, body("HIT", listing("Sifir Ekli (+0)", [10, 12]) + listing("Sifir Ekli (+1)", [50]))
    if item == "Yalniz Yuksek":                         # +1 ilanı yok, yalnızca +5 ve +7
        return 200, {}, body("HIT", listing("Yalniz Yuksek (+5)", [10]) + listing("Yalniz Yuksek (+7)", [20]))
    if item == "Cok Ilan":                              # 1000'i aşan ilan: ikinci sayfa da okunur (+1 ilanları 2. sayfada)
        page1 = listing("Cok Ilan (+3)", list(range(1, 1001)), "p")
        page2 = listing("Cok Ilan (+1)", [400, 410, 420], "q")
        return 200, {}, body("HIT", page1 if off == 0 else page2 if off == 1000 else [], total=1003)
    raise AssertionError(item)


market._get = fake_get
cfg = dict(core.DEFAULT_CONFIG, market_api_key="ANAHTAR")
assert cfg["market_url"] == "https://test.theai.com.tr" and cfg["market_server"] == "CARNAC"

# ---- 0) derece eki ayrıştırma
assert itemdb.split_grade("Raptor (+7)") == ("Raptor", 7) and itemdb.split_grade("Raptor(+1)") == ("Raptor", 1)
assert itemdb.split_grade("Blessed Upgrade Scroll") == ("Blessed Upgrade Scroll", None) and itemdb.split_grade("  Iron   Bow (+ 8) ") == ("Iron Bow", 8)
assert itemdb.grade_label("Raptor", 1) == "Raptor" and itemdb.grade_label("Raptor", 7) == "Raptor (+7)" and itemdb.grade_label("Raptor", 0) == "Raptor (+0)"

# ---- 1) tek soru biçimleri
r = market.ask(cfg, "Iron Bow")                         # 'Iron Bow' = +1 ilanları; (+8) ve 'Iron Bow Fragment' karışmaz
assert r["ok"] and r["price"] == 8 and r["sellers"] == 2 and r["grades"] == [1, 8] and r["form"] == "plus" and r["others"] == ["Iron Bow Fragment"], r
r = market.ask(cfg, "Iron Bow (+8)")                    # işaretlenen seviye
assert r["ok"] and r["price"] == 110 and r["sellers"] == 3, r
r = market.ask(cfg, "Iron Bow (+5)")
assert r["ok"] is False and r["empty"] and r["error"] == "+5 ilanı yok (pazarda: +1, +8)", r
r = market.ask(cfg, "Raptor")
assert r["pending"] and r["retry"] == 13 and r["have"] is None, r
r = market.ask(cfg, "Blessed Upgrade Scroll")           # eki olmayan eşya: düz adla eşleşir; tazeleniyor
assert r["pending"] and r["retry"] == 21 and r["have"]["price"] == 110 and r["have"]["form"] == "plain", r
r = market.ask(cfg, "Yok Item")
assert r["ok"] is False and r["empty"] and "Baska Item (+1)" in r["error"], r
r = market.ask(cfg, "Yalniz Yuksek")
assert r["ok"] is False and r["error"] == "+1 ilanı yok (pazarda: +5, +7)" and r["grades"] == [5, 7], r
r = market.ask(cfg, "Bayat")
assert r["ok"] and r["stale"] and r["price"] == 60 and r["updated"] == "2026-11-28 20:00:00" and "zaman aşımı" in r["note"], r
calls[:] = []
r = market.ask(cfg, "Cok Ilan")                         # 1000'den çok ilan: sayfalanır
assert r["ok"] and r["price"] == 410 and [c[2] for c in calls] == [0, 1000], (r, calls)
assert market.ask(dict(cfg, market_api_key=""), "Raptor")["fatal"]
assert market.ask(dict(cfg, market_url="http://ornek"), "Raptor")["fatal"]
print("1) tek soru: +1 varsayılan / işaretli seviye / eki olmayan eşya / sırada / eski fiyat / ilan yok / sayfalama — tamam")

# ---- 2) toplu: her eşya için TEK istek; sıradakiler servisin söylediği süre kadar beklenip yeniden sorulur
state.clear(); calls[:] = []
prog = []
names = ["Iron Bow", "Iron Bow (+8)", "Raptor", "Raptor (+7)", "Raptor (+3)", "Blessed Upgrade Scroll", "Yok Item", "Bayat", "Sinirli", "Yok Veri"]
t0 = clock.t
res = market.fetch_many(cfg, names, progress=lambda p: prog.append(dict(p)))
took = clock.t - t0
assert res["Iron Bow"]["price"] == 8 and res["Iron Bow (+8)"]["price"] == 110
assert res["Raptor"]["ok"] and res["Raptor"]["price"] == 30 and res["Raptor"]["sellers"] == 6      # en ucuz 5 satıcının ortancası
assert res["Raptor (+7)"]["price"] == 925 and res["Raptor (+3)"]["error"] == "+3 ilanı yok (pazarda: +1, +7, +8)"
assert res["Blessed Upgrade Scroll"]["price"] == 210 and not res["Blessed Upgrade Scroll"]["stale"]  # eski 110 değil, tazelenen 210
assert res["Blessed Upgrade Scroll"]["form"] == "plain" and res["Raptor"]["form"] == "plus"
assert res["Yok Item"]["empty"] and res["Bayat"]["stale"] and res["Sinirli"]["price"] == 3
assert res["Yok Veri"]["ok"] is False and "kuyruk" in res["Yok Veri"]["error"], res["Yok Veri"]
per = {}
for t, i, _o in calls:
    per.setdefault(i, []).append(t)
assert len(per["Iron Bow"]) == 1 and len(per["Raptor"]) == 2 and len(per["Blessed Upgrade Scroll"]) == 3 and len(per["Sinirli"]) == 2, per
assert per["Raptor"][1] - per["Raptor"][0] >= 13 and per["Sinirli"][1] - per["Sinirli"][0] >= 8      # Retry-After'a uyuldu
assert any(p["queued"] for p in prog) and prog[-1] == {"done": 10, "total": 10, "queued": 0, "wait": 0}, prog[-1]
print("2) toplu sorgu: %d fiyat, %d eşya, %d istek, sanal süre %.0f sn (derece başına ayrı istek yok)" % (len(names), len(per), len(calls), took))

# ---- 3) hep sırada kalan: süre dolunca eski fiyat varsa o, yoksa 'yanıt gelmedi'
state.clear(); calls[:] = []
res = market.fetch_many(cfg, ["Hep Sirada", "Eski Kalan", "Eski Kalan (+4)", "Iron Bow"], max_wait=200)
assert res["Hep Sirada"]["ok"] is False and res["Hep Sirada"]["queued"] and "sırada" in res["Hep Sirada"]["error"]
assert res["Eski Kalan"]["ok"] and res["Eski Kalan"]["stale"] and res["Eski Kalan"]["price"] == 77 and "tazelenemedi" in res["Eski Kalan"]["note"]
assert res["Eski Kalan (+4)"]["ok"] is False and res["Eski Kalan (+4)"]["empty"] and res["Iron Bow"]["ok"]
print("3) süre doldu: 'Hep Sirada' -> %s | 'Eski Kalan' -> eski fiyat %d (%s)" % (res["Hep Sirada"]["error"][:40], res["Eski Kalan"]["price"], res["Eski Kalan"]["note"]))

# ---- 4) anahtar geçersiz: ilk yanıtta durur, kalanlar sorulmaz
state.clear(); calls[:] = []
res = market.fetch_many(dict(cfg, market_api_key="YANLIS"), names)
assert len(calls) == 1 and all(not r["ok"] and "anahtar" in r["error"].lower() for r in res.values()) and len(res) == len(names)
print("4) geçersiz anahtar: 1 istekten sonra duruldu ->", res["Raptor"]["error"])

# ---- 5) durdurma
state.clear(); calls[:] = []
res = market.fetch_many(cfg, ["Hep Sirada", "Raptor"], stop=lambda: clock.t > 1e9 or len(calls) >= 3)
assert len(calls) <= 4, calls

# ---- 6) eşya listesi: seviye fiyatları, piyasa sonucunun işlenmesi
db = itemdb.ItemDB()
db.set("Raptor", 10, True, user=True)
db.set("Blessed Upgrade Scroll", 5, True, user=True)
db.set("Bayat", 10, True, user=True)
db.set("Bill", 74000, user=True)
db.set_levels("Bill", {"2": 90000, "3": "120000", "4": 0, "1": 5, "x": 3, "99": 7})
assert db.items["Bill"]["lv"] == {"2": 90000, "3": 120000}
assert db.price("Bill") == 74000 and db.price("Bill (+2)") == 90000 and db.price("Bill (+3)") == 120000
assert db.price("Bill (+4)") == 74000 and db.level_price("Bill (+4)") is None          # tanımsız seviye: +1 fiyatı
assert db.resolve("Bill (+3)") == ("Bill", 3) and db.resolve("Bill") == ("Bill", None) and db.resolve("Yok (+3)") == ("Yok (+3)", None)
assert db.kind("Raptor (+7)") == "valuable" and db.valuable("Raptor (+7)") and not db.junk("Raptor (+7)") and db.kind("Bill (+2)") == "normal"
assert db.price_table()["Bill (+2)"] == 90000 and "Bill (+4)" not in db.price_table()
assert db.market_names() == ["Raptor", "Blessed Upgrade Scroll", "Bayat"]
db.want_level("Raptor", 7)                                                              # +7 işaretlenen drop: o seviye de sorulur
assert db.market_names() == ["Raptor", "Raptor (+7)", "Blessed Upgrade Scroll", "Bayat"] and db.market_names("Raptor") == ["Raptor", "Raptor (+7)"]
state.clear()
state["Raptor"] = 5; state["Blessed Upgrade Scroll"] = 5
res = market.fetch_many(cfg, db.market_names())
chg = {n: db.set_market(n, res[n], 1795900000) for n in res}
assert chg["Raptor"] == (10, 30) and chg["Raptor (+7)"] == (0, 925) and chg["Blessed Upgrade Scroll"] == (5, 210) and chg["Bayat"] == (10, 60), chg
assert db.items["Raptor"]["lv"] == {"7": 925} and db.items["Raptor"]["ml"]["7"]["s"] == 2 and db.items["Raptor"]["m"]["g"] == [1, 7, 8]
assert db.price("Raptor (+7)") == 925 and db.price("Raptor (+8)") == 30 and "ng" not in db.items["Raptor"]
assert db.items["Blessed Upgrade Scroll"]["ng"] == 1 and db.items["Bayat"]["m"]["st"] == 1 and db.items["Bayat"]["m"]["u"] == "2026-11-28 20:00"
db.want_level("Blessed Upgrade Scroll", 3)                                              # eki olmayan eşyanın seviyesi sorulmaz
assert "Blessed Upgrade Scroll (+3)" not in db.market_names()
# düzenleme ve kaydet / yükle: seviye alanları korunur
db.set("Raptor", 31, True, user=True)
assert db.items["Raptor"]["lv"] == {"7": 925} and db.items["Raptor"]["ml"]["7"]["p"] == 925
import tempfile, os
p = os.path.join(tempfile.mkdtemp(), "esyalar.json")
db.path = p; db.save()
db2 = itemdb.ItemDB.load(p)
assert db2.items["Raptor"]["lv"] == {"7": 925} and db2.items["Bill"]["lv"] == {"2": 90000, "3": 120000} and db2.items["Blessed Upgrade Scroll"]["ng"] == 1
d = db.export_defaults()
assert next(i for i in d["items"] if i["name"] == "Bill")["lv"] == {"2": 90000, "3": 120000} and "ml" not in json.dumps(d)
db3 = itemdb.ItemDB(); db3.set("Bill", 1, user=False); db3.merge_defaults(d)
assert db3.items["Bill"]["lv"] == {"2": 90000, "3": 120000} and db3.price("Bill (+2)") == 90000 and db3.items["Raptor"]["lv"] == {"7": 925}
print("6) eşya listesi: seviye fiyatları, piyasa sonucu (+1 / +7 / eki olmayan), kaydet-yükle, varsayılan liste — tamam")

# ---- 7) takipçi: bir dropu + seviyesiyle işaretleme
ev = []
tr = ortak.bilinen(tracker.Tracker(dict(core.DEFAULT_CONFIG), lambda *a: ev.append(a), db.copy()), "Ben", "Ben, Dost")
for line in ("Ben got Bill", "Ben got Bill", "Dost got Raptor", "Ben got Raptor", "Ben got Bill"):
    tr.handle_line(line)
    _time.sleep(0.01)
s = tr.snapshot()
main = s["main"]
drops = list(s["drops"])
assert len(drops) == 5 and s["value"][main] == 3 * 74000 + 31, (drops, s["value"])
t_bill2 = drops[1]                                      # ikinci Bill -> +3
new = tr.set_grade(t_bill2[0], t_bill2[1], "Bill", 3)
assert new == "Bill (+3)"
s = tr.snapshot()
assert dict(s["items"][main]) == {"Bill": 2, "Bill (+3)": 1, "Raptor": 1} and s["prices"]["Bill (+3)"] == 120000
assert s["value"][main] == 2 * 74000 + 120000 + 31 and [d[2] for d in s["drops"]] == ["Bill", "Bill (+3)", "Raptor", "Raptor", "Bill"]
t_r = drops[2]                                          # Dost'un Raptor'u -> +7 (değerli; piyasadan gelen seviye fiyatı)
assert tr.set_grade(t_r[0], t_r[1], "Raptor", 7) == "Raptor (+7)"
s = tr.snapshot()
assert s["value"]["Dost"] == 925 and [d[2] for d in s["drops_valuable"]] == ["Raptor (+7)", "Raptor"]
rows = dict((n, rows) for n, _t, _v, rows in core.report_rows(s))
assert ("Raptor (+7)", "1", False, 925) in rows["Dost"] and ("Bill (+3)", "1", False, 120000) in rows[main]
# tanımsız seviye: +1 fiyatı sayılır; sonra fiyat tanımlanınca yeni fiyat
assert tr.set_grade(t_bill2[0], t_bill2[1], "Bill (+3)", 4) == "Bill (+4)"
s = tr.snapshot()
assert s["prices"]["Bill (+4)"] == 74000 and s["value"][main] == 3 * 74000 + 31
db.set_levels("Bill", {"2": 90000, "3": 120000, "4": 200000}); tr.update_itemdb(db.copy())
assert tr.snapshot()["value"][main] == 2 * 74000 + 200000 + 31
# geri alma: +1
assert tr.set_grade(t_bill2[0], t_bill2[1], "Bill (+4)", 1) == "Bill"
s = tr.snapshot()
assert dict(s["items"][main]) == {"Bill": 3, "Raptor": 1} and s["value"][main] == 3 * 74000 + 31
for bad in (lambda: tr.set_grade(1.0, main, "Bill", 2), lambda: tr.set_grade(t_bill2[0], main, "Bill", 99), lambda: tr.set_grade(t_bill2[0], main, "Yok", 2)):
    try:
        bad(); raise AssertionError("hata bekleniyordu")
    except ValueError:
        pass
# geçmiş kaydı: işaretli etiket ve fiyatı saklanır
tr.set_grade(t_r[0], t_r[1], "Raptor (+7)", 8)          # +8: fiyatı tanımsız -> +1 fiyatı (31)
tr.finish()
h = itemdb.session_from_snapshot(tr.snapshot(), "Sınama", "")
assert h["items"]["Dost"] == {"Raptor (+8)": 1} and h["prices"]["Raptor (+8)"] == 31, (h["items"], h["prices"].get("Raptor (+8)"))
print("7) takipçi: işaretleme, seviye fiyatı, tanımsız seviye, geri alma, rapor satırları, geçmiş — tamam")

# ---- 7b) takılar: varsayılan seviye +0 (pazarda düz ad); pazardan kendiliğinden öğrenilir, elle de seçilir
assert itemdb.grade_label("Kekuri Ring", 0, 0) == "Kekuri Ring" and itemdb.grade_label("Kekuri Ring", 1, 0) == "Kekuri Ring (+1)"
r = market.ask(cfg, "Kekuri Ring")                      # varsayılan seviye bilinmiyor: düz adlı ilan var -> +0
assert r["ok"] and r["price"] == 13999999 and r["sellers"] == 7 and r["base"] == 0 and r["form"] == "plus" and r["grades"] == [0, 1, 2], r
r = market.ask(cfg, "Kekuri Ring", 1)                   # kullanıcı varsayılanı +1 seçtiyse (+1) ilanları
assert r["ok"] and r["price"] == 49999999 and r["sellers"] == 1 and r["base"] == 1, r
assert market.ask(cfg, "Kekuri Ring (+1)")["price"] == 49999999 and market.ask(cfg, "Kekuri Ring (+0)")["price"] == 13999999
r = market.ask(cfg, "Sifir Ekli")
assert r["price"] == 11 and r["base"] == 0 and r["grades"] == [0, 1], r
r = market.ask(cfg, "Iron Bow")                         # silah: düz adlı ilan yok -> +1; kullanıcı +0 seçtiyse 'ilan yok'
assert r["base"] == 1 and r["price"] == 8
r = market.ask(cfg, "Iron Bow", 0)
assert r["ok"] is False and r["error"] == "+0 ilanı yok (pazarda: +1, +8)", r
state["Blessed Upgrade Scroll"] = 5
r = market.ask(cfg, "Blessed Upgrade Scroll", 1)        # hiç derecesi olmayan eşya: varsayılan ne olursa olsun düz ad
assert r["ok"] and r["price"] == 210 and r["form"] == "plain" and r["base"] == 0, r
db = itemdb.ItemDB()
db.set("Kekuri Ring", 49999999, True, user=True)        # 4.16'nın ilk derlemesi +1 fiyatını yazmıştı
db.set("Iron Bow", 1, True, user=True)
db.set("Blessed Upgrade Scroll", 1, True, user=True)
assert db.base_grade("Kekuri Ring") == 1 and db.base_grades() == {"Kekuri Ring": None, "Iron Bow": None, "Blessed Upgrade Scroll": None}
res = market.fetch_many(cfg, db.market_names(), base_grades=db.base_grades())
chg = {n: db.set_market(n, res[n], 1795900000) for n in res}
assert chg["Kekuri Ring"] == (49999999, 13999999) and db.items["Kekuri Ring"]["bg"] == 0 and db.items["Kekuri Ring"]["m"]["b"] == 0, (chg, db.items["Kekuri Ring"])
assert "bg" not in db.items["Iron Bow"] and db.items["Iron Bow"]["m"]["b"] == 1 and db.price("Iron Bow") == 8
assert "bg" not in db.items["Blessed Upgrade Scroll"] and db.items["Blessed Upgrade Scroll"]["ng"] == 1 and "b" not in db.items["Blessed Upgrade Scroll"]["m"]
assert db.base_grade("Kekuri Ring") == 0 and db.price("Kekuri Ring (+0)") == 13999999 and db.level_price("Kekuri Ring (+0)") is None
db.want_level("Kekuri Ring", 0)                         # varsayılan seviye ayrıca sorulmaz
db.want_level("Kekuri Ring", 1)
assert db.market_names("Kekuri Ring") == ["Kekuri Ring", "Kekuri Ring (+1)"]
res = market.fetch_many(cfg, db.market_names("Kekuri Ring"), base_grades=db.base_grades())
assert db.set_market("Kekuri Ring (+1)", res["Kekuri Ring (+1)"], 1795900000) == (0, 49999999) and db.set_market("Kekuri Ring", res["Kekuri Ring"], 1795900000) is None
assert db.items["Kekuri Ring"]["lv"] == {"1": 49999999} and db.price("Kekuri Ring (+1)") == 49999999 and db.price("Kekuri Ring") == 13999999
# takipçi: +0 varsayılan eşyada +1 işaretleme ayrı etiket olur; +0 seçmek geri alır
tr = ortak.bilinen(tracker.Tracker(dict(core.DEFAULT_CONFIG), lambda *a: None, db.copy()), "Ben", "Ben, Dost")
tr.handle_line("Ben got Kekuri Ring"); _time.sleep(0.01); tr.handle_line("Ben got Kekuri Ring")
d0, d1 = tr.snapshot()["drops"]
assert tr.set_grade(d0[0], "Ben", "Kekuri Ring", 0) == "Kekuri Ring"            # varsayılanı seçmek: değişiklik yok
assert tr.set_grade(d0[0], "Ben", "Kekuri Ring", 1) == "Kekuri Ring (+1)"
s = tr.snapshot()
assert dict(s["items"]["Ben"]) == {"Kekuri Ring": 1, "Kekuri Ring (+1)": 1} and s["value"]["Ben"] == 13999999 + 49999999
assert tr.set_grade(d0[0], "Ben", "Kekuri Ring (+1)", 0) == "Kekuri Ring" and dict(tr.snapshot()["items"]["Ben"]) == {"Kekuri Ring": 2}
# elle seçim: kullanıcı varsayılanı +1 yaparsa pazardan öğrenme onu ezmez; seviye fiyatındaki karşılığı silinir
db.set_base_grade("Kekuri Ring", 1)
assert db.items["Kekuri Ring"]["bg"] == 1 and "lv" not in db.items["Kekuri Ring"] and db.market_names("Kekuri Ring") == ["Kekuri Ring"]
res = market.fetch_many(cfg, ["Kekuri Ring"], base_grades=db.base_grades())
db.set_market("Kekuri Ring", res["Kekuri Ring"], 1795900000)
assert db.items["Kekuri Ring"]["bg"] == 1 and db.price("Kekuri Ring") == 49999999
db.set_base_grade("Kekuri Ring", 0); db.set_levels("Kekuri Ring", {"0": 5, "1": 50000000, "2": 90000000})
assert db.items["Kekuri Ring"]["lv"] == {"1": 50000000, "2": 90000000}
d = db.export_defaults()
assert next(i for i in d["items"] if i["name"] == "Kekuri Ring")["bg"] == 0
db3 = itemdb.ItemDB(); db3.set("Kekuri Ring", 1, True, user=False); db3.merge_defaults(d)
assert db3.base_grade("Kekuri Ring") == 0 and db3.items["Kekuri Ring"]["lv"] == {"1": 50000000, "2": 90000000}
p = os.path.join(tempfile.mkdtemp(), "esyalar.json"); db.path = p; db.save()
assert itemdb.ItemDB.load(p).base_grade("Kekuri Ring") == 0 and itemdb.ItemDB.load(p).items["Kekuri Ring"]["lv"] == {"1": 50000000, "2": 90000000}
print("7b) takılar: +0 = düz ad; pazardan öğrenme, elle seçim, +1 işaretleme, kaydet-yükle, varsayılan liste — tamam")

# ---- 8) GB fiyatı yalnızca elle
assert core.gb_price({"gb_manual": "2200"}) == (2200.0, "elle") and core.gb_price({"gb_manual": ""}) == (None, "")
c = dict(core.DEFAULT_CONFIG, market_url="https://www.enucuzgb.com/api/market/ares"); core.normalize_config(c)
assert c["market_url"] == "https://test.theai.com.tr" and "gb_api_key" not in core.DEFAULT_CONFIG
print("piyasa sınamaları: TAMAM")
