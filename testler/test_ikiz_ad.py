# -*- coding: utf-8 -*-
"""Adı baştan aynı, 2+ harf uzun/kısa olan iki parti üyesi ('PressDreas' / 'PressDreasen') ayrı kişilerdir (4.17).
Gerçek olay: 29.11 oturumunda PressDreasen'in iki Mirage Dagger'ı PressDreas'a yazıldı (ekran görüntüleri doğruladı).
Dosyalara dokunmaz."""
import os, sys
sys.dont_write_bytecode = True
SRC = sys.argv[sys.argv.index("--kaynak") + 1] if "--kaynak" in sys.argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
import core, itemdb, tracker
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak

fails = []


def check(name, ok, extra=""):
    print(("  TAMAM  " if ok else "  HATA   ") + name + (" · " + str(extra)[:260] if extra != "" else ""))
    if not ok:
        fails.append(name)


def make(members="", main="PressNova", panel=None):
    cfg = dict(core.DEFAULT_CONFIG)
    cfg.update(shots_enabled=False, cost_enabled=False)
    db = itemdb.ItemDB()
    db.set("Mirage Dagger", 400000, valuable=True)
    db.set("Potion of Soul", 5000, track=True)
    db.set("Wings of Harpy", 100)
    tr = ortak.bilinen(tracker.Tracker(cfg, lambda *a, **k: None, db), main, members)
    with tr.lock:
        tr.party_now, tr.ref = 7, 7
        if panel:                           # (bilinen üyenin anahtarı defterden; bilinmeyenin yalnızca okunuşu var)
            tr.party_hp = [{"name": n, "pct": 90, "watched": False, "low": False, "known": bool(k and tr.names.find(n)),
                            "key": tr.names.find(n) if k else None, "me": False, "hint": None if k else n} for n, k in panel]
    return tr


def rows(tr):
    return {w: dict(c) for w, c in tr.snapshot()["items"].items() if c}


print("1) 29.11 oturumundaki sıra: önce PressDreas tanınır, sonra PressDreasen'e Mirage Dagger düşer")
tr = make()
for l in ("PressDreas got Wings of Harpy", "PressDreas got Potion of Soul", "SamGG got Potion of Soul", "SamGG got Potion of Soul"):
    tr.handle_line(l)
tr.handle_line("PressDreasen got Mirage Dagger")
r = rows(tr)
check("ilk görülüşte PressDreas'a YAZILMAZ; 'Okunamayan ad'da bekler", r.get("PressDreas") == {"Wings of Harpy": 1, "Potion of Soul": 1}
      and r.get("Okunamayan ad") == {"Mirage Dagger": 1}, r)
tr.handle_line("PressDreasen got Potion of Soul")
r = rows(tr)
check("ikinci görülüşte PressDreasen ayrı kişi olur; bekleyen Mirage Dagger ona geçer", r.get("PressDreasen") == {"Mirage Dagger": 1, "Potion of Soul": 1}
      and r.get("PressDreas") == {"Wings of Harpy": 1, "Potion of Soul": 1} and "Okunamayan ad" not in r, r)
for l in ("PressDreas got Mirage Dagger", "PressDreasen got Mirage Dagger", "PressDreasen got Wings of Harpy", "PressDreas got Potion of Soul"):
    tr.handle_line(l)
r = rows(tr)
check("sonraki droplar doğru kişide", r["PressDreasen"] == {"Mirage Dagger": 2, "Potion of Soul": 1, "Wings of Harpy": 1}
      and r["PressDreas"] == {"Wings of Harpy": 1, "Potion of Soul": 2, "Mirage Dagger": 1}, r)
d = [x for x in tr.snapshot()["drops"] if x[2] == "Mirage Dagger"]
check("zaman akışında da sahipler doğru", [x[1] for x in d] == ["PressDreasen", "PressDreas", "PressDreasen"], [x[1] for x in d])

print("2) ikisi de baştan sırayla düşürürse (hiçbiri tanınmıyorken) tek aday olarak birleşmez")
tr = make()
for l in ("PressDreas got Potion of Soul", "PressDreasen got Potion of Soul", "PressDreasen got Mirage Dagger", "PressDreas got Wings of Harpy",
          "PressDreas got Wings of Harpy", "PressDreasen got Potion of Soul"):
    tr.handle_line(l)
r = rows(tr)
check("iki ayrı kişi, doğru sayılarla", r.get("PressDreas") == {"Potion of Soul": 1, "Wings of Harpy": 2}
      and r.get("PressDreasen") == {"Potion of Soul": 2, "Mirage Dagger": 1}, r)

print("3) ters sıra: önce uzun ad tanınır")
tr = make()
for l in ("PressDreasen got Potion of Soul", "PressDreasen got Potion of Soul", "PressDreas got Mirage Dagger", "PressDreas got Potion of Soul"):
    tr.handle_line(l)
r = rows(tr)
check("PressDreas ayrı kişi", r.get("PressDreasen") == {"Potion of Soul": 2} and r.get("PressDreas") == {"Mirage Dagger": 1, "Potion of Soul": 1}, r)

print("4) ikisi de Ayarlar'daki parti üyelerindeyse (ilk dropta doğru kişiye)")
tr = make(members="PressDreas, PressDreasen, SamGG")
for l in ("PressDreasen got Mirage Dagger", "PressDreas got Potion of Soul"):
    tr.handle_line(l)
r = rows(tr)
check("ayarlardaki iki ad tek kişide birleşmedi", r.get("PressDreasen") == {"Mirage Dagger": 1} and r.get("PressDreas") == {"Potion of Soul": 1}, r)
tr = make(members="Dreas, Dreasen")
for l in ("Dreasen got Mirage Dagger", "Dreas got Potion of Soul"):
    tr.handle_line(l)
check("Dreas / Dreasen (sabahki parti) aynı şekilde ayrı", rows(tr) == {"Dreasen": {"Mirage Dagger": 1}, "Dreas": {"Potion of Soul": 1}}, rows(tr))

print("5) parti panelinde herkes 'tanınıyor' görünse de uzun ad en yakın üyeye yazılmaz")
tr = make(members="PressDreas, SamGG", panel=[("PressDreas", True), ("SamGG", True)])
with tr.lock:
    tr.party_now, tr.ref = 2, 2
for l in ("PressDreas got Potion of Soul", "PressDreas got Potion of Soul", "SamGG got Potion of Soul", "SamGG got Potion of Soul",
          "PressDreasen got Mirage Dagger", "PressDreasen got Potion of Soul"):
    tr.handle_line(l)
r = rows(tr)
check("PressDreasen ayrı kişi", r.get("PressDreasen") == {"Mirage Dagger": 1, "Potion of Soul": 1} and r.get("PressDreas") == {"Potion of Soul": 2}, r)

print("6) bozuk okunan adlar yine doğru üyeye bağlanır (davranış değişmedi)")
tr = make(members="PressDreas, PressDreasen, SamGG, PressNaughtyThief")
for l, who in (("PressDreaz got Potion of Soul", "PressDreas"), ("Pre55Dreas got Potion of Soul", "PressDreas"), ("PressDrcasen got Potion of Soul", "PressDreasen"),
               ("essDreasen got Potion of Soul", "PressDreasen"), ("ressDreas got Potion of Soul", "PressDreas"), ("54mGG got Potion of Soul", "SamGG"),
               ("PressNaughtyThlef got Potion of Soul", "PressNaughtyThief"), ("ssNaughtyThief got Potion of Soul", "PressNaughtyThief")):
    before = rows(tr).get(who, {}).get("Potion of Soul", 0)
    tr.handle_line(l)
    after = rows(tr).get(who, {}).get("Potion of Soul", 0)
    check("%-36s -> %s" % (l.split(" got")[0], who), after == before + 1, rows(tr))
check("yeni (sahte) kişi açılmadı", sorted(k for k in rows(tr)) == ["PressDreas", "PressDreasen", "PressNaughtyThief", "SamGG"], sorted(rows(tr)))

print("   ortak önekli adlar ('Press…') kendi karakterine yazılmaz (parti paneli okunamıyorken de)")
tr = make()
for l in ("PressBoss got Potion of Soul", "PressBoss got Mirage Dagger", "PressNaughtyThief got Potion of Soul", "PressNaughtyThief got Potion of Soul",
          "PressNova got Potion of Soul"):
    tr.handle_line(l)
r = rows(tr)
check("PressBoss ve PressNaughtyThief ayrı kişiler; PressNova'da yalnızca kendi dropu", r.get("PressNova") == {"Potion of Soul": 1}
      and r.get("PressBoss") == {"Potion of Soul": 1, "Mirage Dagger": 1} and r.get("PressNaughtyThief") == {"Potion of Soul": 2}, r)

print("7) panelde kısaltılmış görünen ad (PressNaughtyThi) bilinen üyeye eşlenmeye devam eder")
nb = core.NameBook()
ortak.kesin_adlar(nb, ["PressNaughtyThief", "PressNaughtyHunter", "PressDreas", "PressDreasen"])
check("PressNaughtyThi -> PressNaughtyThief", nb.match("PressNaughtyThi")[0] == ("p", "PressNaughtyThief"), nb.match("PressNaughtyThi"))
check("PressNaughtyHun -> PressNaughtyHunter", nb.match("PressNaughtyHun")[0] == ("p", "PressNaughtyHunter"), nb.match("PressNaughtyHun"))
check("PressDreasen -> PressDreasen, PressDreas -> PressDreas", nb.match("PressDreasen")[0] == ("p", "PressDreasen") and nb.match("PressDreas")[0] == ("p", "PressDreas"))

print("8) panelde kısaltılmış VE bir harfi yanlış okunmuş ad (5.0; gerçek oturum 03.12.2026: 'PressNeughtyHu')")
for okunan, kim in (("PressNeughtyHu", "PressNaughtyHunter"), ("PressNeughtyHun", "PressNaughtyHunter"), ("PressNaughtyHvn", "PressNaughtyHunter"),
                    ("PressNaghtyHun", "PressNaughtyHunter"), ("PressNeughtyThi", "PressNaughtyThief"), ("PressNaughtyTni", "PressNaughtyThief")):
    check("%s -> %s" % (okunan, kim), nb.match(okunan)[0] == ("p", kim), nb.match(okunan))
check("ikiz adlar yine ayrı kişilerdir (kısa adlara bu kural uygulanmaz)", nb.match("PressDreasen")[0] == ("p", "PressDreasen")
      and nb.match("PressDreas")[0] == ("p", "PressDreas") and nb.match("PressDrees")[0] != ("p", "PressDreasen"), nb.match("PressDrees"))
nb2 = core.NameBook()
ortak.kesin_adlar(nb2, ["PressNova", "PressBoss"])
check("bilinen uzun ad yoksa kesik okuma kimseye bağlanmaz (yeni üye olabilir)", nb2.match("PressNeughtyHu")[0] is None, nb2.match("PressNeughtyHu"))

print("\nSONUÇ:", "TAMAM" if not fails else "HATA (%d): %s" % (len(fails), "; ".join(fails)))
sys.exit(1 if fails else 0)
