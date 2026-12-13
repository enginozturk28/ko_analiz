# -*- coding: utf-8 -*-
"""5.3 — toplama (loot) fiyat eşiği önerisi (toplama.py) ve çevresi: 'filtresiz farm' işareti, değerli eşyanın oyundaki
fiyat etiketi ('np'), istiflenen eşya işareti ('st'), motorun /api/loot yanıtı.

Hesap elle doğrulanabilir küçük örneklerle sınanır. Dosyalara ve çalışan uygulamaya dokunmaz (geçici klasör)."""
import os, sys, json, tempfile, shutil
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import core, itemdb, toplama

s_ = Sayac()
yak = lambda a, b, tol=1e-6: abs(a - b) <= tol * max(1.0, abs(b))


def liste():
    db = itemdb.ItemDB()
    db.set("Ucuz Kılıç", 100)                    # etiket 100
    db.set("Orta Balta", 5000)                   # etiket 5.000
    db.set("Pahalı Yay", 40000)                  # etiket 40.000
    db.set_levels("Pahalı Yay", {"5": 90000})    # 'Pahalı Yay (+5)': etiket 90.000
    db.set("Yüzük", 2000000, True)               # değerli: pazar 2m, etiketi ayrı
    db.set("Elma", 10)
    db.items["Elma"]["st"] = 1                   # istiflenir
    db.set("Fiyatsız Zırh", 0)
    db.set("Çöp", 30, junk=True)
    return db


def oturum(items, sn=3600, coins=100000, nf=True, spot="Test", main="Ben", sid="20260101_000000"):
    s = {"id": sid, "spot": spot, "start": 0, "end": sn, "duration": sn, "main": main, "coins": coins,
         "items": {main: dict(items), "Başkası": {"Pahalı Yay": 500}}}
    if nf:
        s["nf"] = True
    return s


print("1) veri yoksa öneri yok")
r = toplama.suggest([], liste())
s_("oturum yok: ok False ve neden", r["ok"] is False and "filtresiz" in r["why"], r)

print("2) eşyaların sınıflanması")
db = liste()
ses = [oturum({"Ucuz Kılıç": 60, "Orta Balta": 20, "Pahalı Yay": 4, "Pahalı Yay (+5)": 1, "Yüzük": 1, "Elma": 200,
               "Fiyatsız Zırh": 5, "Çöp": 10, "Bilinmeyen Şey": 2})]
r = toplama.suggest(ses, db, bag=45, trip_min=4, sleep_h=2, sleep_n=16)
row = {x["label"]: x for x in r["rows"]}
s_("yalnızca kendi karakterinin dropları sayılır (başkasının 500 yayı yok)", row["Pahalı Yay"]["n"] == 4, row["Pahalı Yay"])
s_("değerli olmayan eşyada etiket = fiyat; '+5' kendi seviye fiyatıyla", row["Ucuz Kılıç"]["tag"] == 100
   and row["Pahalı Yay (+5)"]["tag"] == 90000 and row["Pahalı Yay (+5)"]["value"] == 90000, row["Pahalı Yay (+5)"])
s_("değerli eşya: etiketi girilmemişse bilinmiyor, değeri pazar fiyatı", row["Yüzük"]["tag"] is None
   and row["Yüzük"]["value"] == 2000000 and "etiket" in row["Yüzük"]["why"], row["Yüzük"])
s_("fiyatı 0 olan ve listede olmayan eşya: etiketi bilinmiyor", row["Fiyatsız Zırh"]["tag"] is None
   and row["Bilinmeyen Şey"]["tag"] is None and row["Bilinmeyen Şey"]["kind"] == "unknown", (row["Fiyatsız Zırh"], row["Bilinmeyen Şey"]))
s_("değersiz eşya: etiketi var (30) ama kazanca değeri 0", row["Çöp"]["tag"] == 30 and row["Çöp"]["value"] == 0, row["Çöp"])
s_("istiflenen eşya işareti satıra geçer", row["Elma"]["stack"] is True and row["Ucuz Kılıç"]["stack"] is False)
s_("bilinmeyenler ayrı listelenir", sorted(u["label"] for u in r["unknown"]) == ["Bilinmeyen Şey", "Fiyatsız Zırh", "Yüzük"], r["unknown"])

print("3) adaylar ve önerilen sayı")
T = [c["T"] for c in r["cands"]]
s_("adaylar: filtresiz (0) ve her etiket basamağının üstü", T == [0, 11, 31, 101, 5001, 40001, 90001], T)
c0 = r["cands"][0]
# filtresiz: slot açanlar 60+20+4+1+1+5+10+2 = 103 / sa; istiflenen 1 tür -> 44 slot
s_("filtresiz: saatte dolan slot (istiflenen sayılmaz)", yak(c0["slot_h"], 103.0) and c0["stacks"] == 1, c0)
dolma = 44 / 103.0
s_("filtresiz: farmda geçen oran = dolma / (dolma + 4 dk)", yak(c0["f"], dolma / (dolma + 4 / 60.0)), c0["f"])
deger = 60 * 100 + 20 * 5000 + 4 * 40000 + 90000 + 2000000 + 200 * 10
s_("filtresiz: değer hızı (değersiz ve bilinmeyen 0)", yak(c0["val_h"], deger), (c0["val_h"], deger))
s_("net = (coin + değer) × oran", yak(c0["net_h"], (100000 + deger) * c0["f"]), c0["net_h"])
c = r["cands"][T.index(101)]                       # 100'lük kılıç dışarıda: Elma (10) ve Çöp (30) de
s_("eşik 101: ucuz kılıç, elma ve çöp toplanmaz; etiketi bilinmeyenler toplanır", yak(c["slot_h"], 20 + 4 + 1 + 1 + 5 + 2)
   and c["stacks"] == 0, c)
s_("önerilen eşik en yüksek neti verir (binde 5 payla en düşük eşik)", r["cands"][r["best"]]["net_h"] >= max(x["net_h"] for x in r["cands"]) * 0.995
   and all(x["net_h"] < max(y["net_h"] for y in r["cands"]) * 0.995 for x in r["cands"][:r["best"]]), r["best"])
# yalnızca istiflenen, değeri sayılmayan bir eşyayı atmak 1 slot kazandırır: anlamlı kazanç değildir, eşik yükselmez
dk = liste()
dk.set("İksir", 4000, track=True)
dk.items["İksir"]["st"] = 1
rk = toplama.suggest([oturum({"İksir": 50, "Orta Balta": 3})], dk)
s_("anlamsız kazanç için eşya atılmaz (istiflenen iksir toplanmaya devam eder)", rk["cands"][rk["best"]]["T"] == 0
   and {x["label"]: x["pc"] for x in rk["rows"]}["İksir"] is True, (rk["best"], [(c["T"], round(c["net_h"])) for c in rk["cands"]]))
b = r["cands"][r["best"]]
s_("öneri filtresizden iyi ya da eşit", b["net_h"] >= c0["net_h"], (b["net_h"], c0["net_h"]))
s_("satırlarda 'önerilen eşikte toplanır mı' işareti", row["Yüzük"]["pc"] is True and all("pc" in x and "sl" in x for x in r["rows"]))

print("4) uyurken: 2 saatte en çok 16 slot")
i = r["sleep"]["i"]
sl = r["cands"][i]
s_("seçilen eşik sınırı tutar", r["sleep"]["fits"] and sl["sleep_slots"] <= 16, sl)
s_("bir düşük eşik sınırı aşar (en düşük uygun eşik)", i == 0 or r["cands"][i - 1]["sleep_slots"] > 16, r["cands"][i - 1] if i else None)
r2 = toplama.suggest([oturum({"Fiyatsız Zırh": 50})], db, sleep_n=16)
s_("hiçbir eşik yetmiyorsa (etiketsiz eşya çok) 'fits' False", r2["sleep"]["fits"] is False and r2["ok"], r2["sleep"])

print("5) şehir turu ve çanta ayarları")
az = toplama.suggest(ses, db, bag=45, trip_min=0)
s_("tur 0 dk: çanta maliyeti yok, filtresiz en iyisi", az["cands"][az["best"]]["T"] == 0 and az["cands"][0]["f"] == 1.0, az["best"])
cok = toplama.suggest(ses, db, bag=10, trip_min=30)
s_("tur uzadıkça eşik yükselir (ya da aynı kalır)", cok["cands"][cok["best"]]["T"] >= r["cands"][r["best"]]["T"],
   (cok["cands"][cok["best"]]["T"], r["cands"][r["best"]]["T"]))
s_("bir saatten az veri 'short' diye işaretlenir", toplama.suggest([oturum({"Orta Balta": 3}, sn=600)], db)["short"] is True
   and r["short"] is False)

print("6) değerli eşyanın etiketi girilince")
db.items["Yüzük"]["np"] = 50
r3 = toplama.suggest(ses, db)
row3 = {x["label"]: x for x in r3["rows"]}
s_("etiket 'np' alanından okunur", row3["Yüzük"]["tag"] == 50 and "Yüzük" not in [u["label"] for u in r3["unknown"]])
s_("değeri yüksek olduğu için öneri onu dışarıda bırakmaz", row3["Yüzük"]["pc"] is True and r3["skipped"] == [], (r3["best"], r3["skipped"]))
s_("etiketler ardışıksa 'tie' bildirilir", any(c["tie"] for c in toplama.suggest(
    [oturum({"Ucuz Kılıç": 5, "Yüzde Bir": 5})], (lambda d: (d.set("Yüzde Bir", 101), d)[1])(liste()))["cands"]))
try:
    json.dumps(r3)
    tamam = True
except (TypeError, ValueError):
    tamam = False
s_("sonuç JSON'a çevrilebilir (arayüze gider)", tamam)

print("6b) saat başına hızlar, uyku hesabı ve seçimler (elle hesaplanmış sayılar)")
# iki oturum: 1800 sn + 5400 sn = 2 saat; coin 100.000 + 300.000 -> 200.000 / sa
iki = [oturum({"Ucuz Kılıç": 30, "Orta Balta": 10, "Elma": 40}, sn=1800, coins=100000, sid="X1"),
       oturum({"Ucuz Kılıç": 30, "Orta Balta": 30, "Elma": 60}, sn=5400, coins=300000, sid="X2")]
q = toplama.suggest(iki, liste(), bag=45, trip_min=4, sleep_h=2, sleep_n=16)
qr = {x["label"]: x for x in q["rows"]}
s_("süre toplanır, coin saat başına bölünür", q["sec"] == 7200 and q["n"] == 2 and yak(q["coin_h"], 200000.0), (q["sec"], q["coin_h"]))
s_("eşya hızı saat başınadır (60 kılıç / 2 sa = 30)", yak(qr["Ucuz Kılıç"]["per_h"], 30.0) and yak(qr["Orta Balta"]["per_h"], 20.0), qr["Ucuz Kılıç"])
q0 = q["cands"][0]
s_("filtresiz: slot 50 / sa, değer 30×100 + 20×5000 + 50×10 = 103.500 / sa", yak(q0["slot_h"], 50.0) and yak(q0["val_h"], 103500.0), q0)
s_("saatteki tur sayısı = 1 / (dolma + tur)", yak(q0["trips_h"], 1.0 / (44 / 50.0 + 4 / 60.0)), q0["trips_h"])
s_("uyku slotu = slot hızı × saat + istiflenen tür (50×2 + 1 = 101)", yak(q0["sleep_slots"], 101.0), q0["sleep_slots"])
qT = [c["T"] for c in q["cands"]]
s_("adaylar: 0, 11, 101, 5001", qT == [0, 11, 101, 5001], qT)
# uyku: T=101 -> 20×2 = 40 > 16; T=5001 -> 0. sleep_n=40 olunca iki aday sığar: DÜŞÜK olan (101) seçilmeli
q40 = toplama.suggest(iki, liste(), sleep_n=40)
s_("uyku: sığan adaylardan en düşük eşik seçilir (101, 5001 değil)", q40["cands"][q40["sleep"]["i"]]["T"] == 101 and q40["sleep"]["fits"], q40["sleep"])
s_("uyku: sınır 16 iken yalnızca 5001 sığar", q["cands"][q["sleep"]["i"]]["T"] == 5001, q["sleep"])
# PC (45 slot, 4 dk): net 0 -> 282.130 · 11 -> 282.100 · 101 -> 291.370 · 5001 -> 200.000: ucuz kılıcı atmak kârlı,
# baltayı atmak zararlı; beklenen eşik 101
net = [round(c["net_h"]) for c in q["cands"]]
s_("PC: netler elle hesapla aynı", all(abs(a - b) <= 15 for a, b in zip(net, (282130, 282099, 291370, 200000))), net)
s_("PC: beklenen eşik sayı olarak 101", q["cands"][q["best"]]["T"] == 101, net)
# çanta küçük, tur uzun (10 slot, 30 dk): her şeyi bırakıp yalnızca coin toplamak en iyisi -> 5001
qp = toplama.suggest(iki, liste(), bag=10, trip_min=30)
s_("PC: çanta 10 / tur 30 dk iken eşik 5001", qp["cands"][qp["best"]]["T"] == 5001, [(c["T"], round(c["net_h"])) for c in qp["cands"]])
dt = liste()
dt.set("Sayılmayan", 700, track=True)
dt.set("Pot", 300)
dt.items["Pot"]["use"] = "hp"
qt = {x["label"]: x for x in toplama.suggest([oturum({"Sayılmayan": 4, "Pot": 9})], dt)["rows"]}
s_("kazanç dışı eşyanın değeri 0, etiketi fiyatı", qt["Sayılmayan"]["value"] == 0 and qt["Sayılmayan"]["tag"] == 700, qt["Sayılmayan"])
s_("iksir (kullanım) her zaman istiflenir ve 'fixed' işaretlidir", qt["Pot"]["stack"] is True and qt["Pot"]["fixed"] is True
   and qt["Sayılmayan"]["fixed"] is False, qt["Pot"])

print("6c) + seviyeli eşyada etiket")
ds = liste()
ds.items["Yüzük"]["np"] = 50
ds.set_levels("Yüzük", {"3": 9000000})
qs = toplama.suggest([oturum({"Pahalı Yay (+7)": 1, "Pahalı Yay (+5)": 1, "Pahalı Yay": 3, "Yüzük (+3)": 1, "Yüzük": 1})], ds)
qz = {x["label"]: x for x in qs["rows"]}
s_("seviye fiyatı tanımlı değilse etiket bilinmiyor (taban fiyat etiket sayılmaz)", qz["Pahalı Yay (+7)"]["tag"] is None
   and "seviye" in qz["Pahalı Yay (+7)"]["why"] and qz["Pahalı Yay (+5)"]["tag"] == 90000, qz["Pahalı Yay (+7)"])
s_("değerli eşyanın + seviyesi: 'np' yalnızca varsayılan seviyenin", qz["Yüzük (+3)"]["tag"] is None and qz["Yüzük"]["tag"] == 50
   and qz["Yüzük (+3)"]["value"] == 9000000, qz["Yüzük (+3)"])
s_("bilinmeyen seviyeler her eşikte toplanır ve listelenir", all(qz[k]["pc"] and qz[k]["sl"] for k in ("Pahalı Yay (+7)", "Yüzük (+3)"))
   and {"Pahalı Yay (+7)", "Yüzük (+3)"} <= {u["label"] for u in qs["unknown"]}, qs["unknown"])

print("6d) değersiz eşyalar çantayı doldurur")
dj = liste()
sj = oturum({"Orta Balta": 10})
sj["junk"] = {"Çöp": 90}
qj = toplama.suggest([sj], dj)
jr = {x["label"]: x for x in qj["rows"]}
s_("kayıttaki 'junk' dropları hesaba girer: slot 100 / sa, değeri 0", "Çöp" in jr and jr["Çöp"]["n"] == 90 and jr["Çöp"]["value"] == 0
   and yak(qj["cands"][0]["slot_h"], 100.0), qj["cands"][0])
s_("'junk' alanı olan kayıt eski sayılmaz; olmayan sayılır", qj["no_junk"] == 0 and toplama.suggest([oturum({"Orta Balta": 1})], dj)["no_junk"] == 1)
import tracker as _tr
kok0 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
kay = open(os.path.join(kok0, "tracker.py"), encoding="utf-8").read()
s_("takipçi kendi karakterinin değersiz droplarını anlık görüntüye yazar", '"junk_me": dict(junk_me)' in kay)
snap = {"started": 0, "ended": 3600, "main": "Ben", "coins": 5, "items": {"Ben": {"Orta Balta": 1}}, "events": [], "value_total": 0,
        "value": {}, "junk_me": {"Çöp": 7}}
s_("geçmiş kaydına 'junk' olarak geçer", itemdb.session_from_snapshot(snap, "Test", "").get("junk") == {"Çöp": 7})

print("7) geçmiş işareti, eşya alanları ve motor")
tmp = tempfile.mkdtemp(prefix="kt_toplama_")
try:
    h = itemdb.History(os.path.join(tmp, "gecmis.json"))
    h.add(oturum({"Orta Balta": 3}, nf=False, sid="A"))
    h.add(oturum({"Orta Balta": 9}, nf=False, sid="B", spot="Başka"))
    s_("işaret konur ve dosyaya yazılır", h.flag("A", True) and itemdb.History(os.path.join(tmp, "gecmis.json")).get("A").get("nf") is True)
    s_("işaret kaldırılır (alan silinir)", h.flag("A", False) and "nf" not in h.get("A"))
    s_("olmayan oturum: False", h.flag("YOK", True) is False)
    p = os.path.join(tmp, "esyalar.json")
    d2 = itemdb.ItemDB(p)
    d2.set("Yüzük", 2000000, True)
    d2.items["Yüzük"].update(np=75, st=1)
    d2.save()
    d3 = itemdb.ItemDB.load(p)
    s_("'np' ve 'st' kayıtta korunur", d3.items["Yüzük"].get("np") == 75 and d3.items["Yüzük"].get("st") == 1, d3.items["Yüzük"])
    d3.set("Yüzük", 1900000, True)
    s_("eşya düzenlenince de korunur", d3.items["Yüzük"].get("np") == 75 and d3.items["Yüzük"].get("st") == 1)
    s_("dağıtılan varsayılan listeye girmez (kişisel)", all("np" not in it and "st" not in it for it in d3.export_defaults()["items"]))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
s_("ayar varsayılanları: 45 slot, 4 dk, 2 saat, 16 slot", (core.DEFAULT_CONFIG.get("loot_bag"), core.DEFAULT_CONFIG.get("loot_trip_min"),
   core.DEFAULT_CONFIG.get("loot_sleep_h"), core.DEFAULT_CONFIG.get("loot_sleep_n")) == (45, 4, 2, 16))
kok = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
oku = lambda n: open(os.path.join(kok, n), encoding="utf-8").read()
s_("motor ve sunucu: /api/loot, hist_flag, item_stack", "def loot_suggest" in oku("engine.py") and '"/api/loot"' in oku("webserver.py")
   and '"hist_flag"' in oku("webserver.py") and '"item_stack"' in oku("webserver.py"))
s_("exe'ye girer (spec)", '"toplama"' in oku("KO_Takip.spec"))
eng = oku("engine.py")
s_("devam edilen oturumda 'filtresiz' işareti korunur (davranışı test_devam.py sınar)", "def _hist_put(self, ses, nf=False)" in eng
   and "self._nf_run" in eng and '"nf": bool(nf)' in eng)
# 5.3.1: uyku eşiğinin elediği değerli eşya ayrıca bildirilir (arkadaşın incelemesindeki örnek)
du = itemdb.ItemDB()
du.set("Yüzük", 2000000, True)
du.items["Yüzük"]["np"] = 50
du.set("Taş", 100)
ru = toplama.suggest([oturum({"Yüzük": 1, "Taş": 8}, coins=100000)], du)
s_("örnek: PC filtresiz, uyku 51", (ru["cands"][ru["best"]]["T"], ru["cands"][ru["sleep"]["i"]]["T"]) == (0, 51), ru["sleep"])
s_("uyku eşiğinin elediği değerli eşya 'skipped_sleep'te, PC listesinde değil", ru["skipped"] == [] and ru["skipped_sleep"] == ["Yüzük"], (ru["skipped"], ru["skipped_sleep"]))
du.items["Yüzük"].pop("np")
s_("etiketi girilmemiş değerli eşya 'unsure' listesinde", toplama.suggest([oturum({"Yüzük": 1, "Taş": 8})], du)["unsure"] == ["Yüzük"])
s_("etiket ve seviye fiyatları eşya değiştirilmeden ÖNCE ayrıştırılır", eng.index("tag_n = None if tag is None") < eng.index("name = self.itemdb.set(name, p, kind == \"valuable\", old_name=old"))
s_("öneri, Geçmiş'teki spot kartıyla aynı anahtarı kullanır (büyük / küçük harf ayrı)", '(s.get("spot") or "(adsız)") == key' in eng)
s_.bitir()
