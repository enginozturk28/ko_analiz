# -*- coding: utf-8 -*-
"""Eşya adı eşleştirmesi (4.17): adı benzeyen BAŞKA eşya, listedeki eşyanın adına sayılmamalı; OCR hatalı yazım ise
yine listedeki eşyaya bağlanmalı. Dosyalara dokunmaz (liste bellekte kurulur)."""
import os, sys, time, collections
sys.dont_write_bytecode = True
SRC = sys.argv[sys.argv.index("--kaynak") + 1] if "--kaynak" in sys.argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
import core, itemdb, tracker

fails = []


def check(name, ok, extra=""):
    print(("  TAMAM  " if ok else "  HATA   ") + name + (" · " + str(extra) if extra else ""))
    if not ok:
        fails.append(name)


def book(*names):
    return core.ItemBook([(n, n) if isinstance(n, str) else n for n in names])


HP = "Blessed Enchant Scroll(HP)"
print("1) Enchant Scroll türevleri (listede yalnızca HP var)")
b = book(HP, ("Blessed Enchant Scroll(HP", HP), "Blessed Upgrade Scroll", "Upgrade Scroll")
for raw in ("Blessed Enchant Scroll(INT)", "Blessed Enchant Scroll(STR)", "Blessed Enchant Scroll(DEX)", "Blessed Enchant Scroll(Dex)",
            "Blessed Enchant Scroll(MP)", "Blessed Enchant Scroll(MAGIC)", "Blessed Enchant Scroll", "Enchant Scroll(HP)"):
    check("%-32s listede yok sayılır" % raw, b.match_vocab(raw) is None, b.match_vocab(raw))
for raw in (HP, "Blessed Enchant Scroll(HP", "Blessed Enchant Scroll (HP)", "Blessed Enchant Scroll[HP]", "blessed enchant scroll(hp)",
            "BlessedEnchant Scroll(HP)", "Biessed Enchant Scroll(HP)", "Blessed Enchant Scro11(HP)", "Blessed Enchent Scroll(HP)",
            "Blessed Enchant Scrol(HP)", "Bessed Enchant Scroll(HP)."):
    check("%-32s HP'ye bağlanır" % raw, b.match_vocab(raw.strip(" .")) == HP, b.match_vocab(raw.strip(" .")))

print("2) türevler listeye eklenince her biri kendi adına")
b = book(HP, "Blessed Enchant Scroll(INT)", "Blessed Enchant Scroll(STR)")
for raw, want in ((HP, HP), ("Blessed Enchant Scroll(INT)", "Blessed Enchant Scroll(INT)"), ("Blessed Enchant Scroll(1NT)", "Blessed Enchant Scroll(INT)"),
                  ("Blessed Enchant Scroll(lNT)", "Blessed Enchant Scroll(INT)"), ("Blessed Enchant Scroll(STR)", "Blessed Enchant Scroll(STR)"),
                  ("Blessed Enchant Scroll(DEX)", None), ("Blessed Enchant Scroll(MP)", None)):
    check("%-32s -> %s" % (raw, want), b.match_vocab(raw) == want, b.match_vocab(raw))

print("3) tanınmayan türevler ayrı satırlarda kümelenir, aynı yazım aynı satırda")
b = book(HP)
keys = [b.resolve(r) for r in ("Blessed Enchant Scroll(STR)", "Blessed Enchant Scroll(DEX)", "Blessed Enchant Scroll(STR)",
                               "Blessed Enchant Scroll(MP)", "Blessed Enchant Scrol(STR)", "Blessed Enchant Scroll(Dex)")]
check("STR, DEX, MP ayrı tanınmayan satırlar", len({keys[0], keys[1], keys[3]}) == 3 and all(k[0] == "u" for k in keys), keys)
check("aynı yazım ve OCR hatalısı aynı satırda", keys[0] == keys[2] == keys[4] and keys[1] == keys[5], keys)

print("4) başka aileler: listede yalnızca biri varken diğeri yutulmaz")
for have, raw in (("Priest Hacker", "Priest Cracker"), ("Priest Cracker", "Priest Hacker"), ("Great Mace", "Great Axe"), ("Great Axe", "Great Mace"),
                  ("Giant Sword", "Great Sword"), ("Timber Axe", "Lumber Axe"), ("Dispell Scroll(Fire)", "Dispell Scroll(Ice)"),
                  ("Dispell Scroll(Fire)", "Dispell Scroll(Lightning)"), ("Green Treasure Chest", "Red Treasure Chest"),
                  ("Blue Treasure Chest", "Green Treasure Chest"), ("Potion of Soul", "Potion of Wisdom"), ("Chitin Boots", "Chitin Shell Boots"),
                  ("Chitin Shell Boots", "Chitin Boots"), ("Giant Morning Star", "Morning Star"), ("Priest Mace", "Priest Maul"),
                  ("Upgrade Scroll", "Blessed Upgrade Scroll"), ("Fragment of Arrogance", "Fragment of Avarice"),
                  ("Rogue Chitin Shell Helmet", "Rogue Chitin Shell Gauntlets"), ("Harsh Scythe", "War Scythe"), ("Horn Bow", "Short Bow"),
                  ("Scroll of Armor 350", "Scroll of Armor 300"), ("Kekuri Ring", "Kekuri Belt")):
    r = book(have).match_vocab(raw)
    check("%-28s varken %-28s ayrı eşya" % (have, raw), r is None, r)

print("5) OCR hataları yine listedeki eşyaya bağlanır")
names = ["Priest Hacker", "Priest Cracker", "Great Mace", "Great Axe", "Potion of Soul", "Potion of Sagacity", "Water of favors",
         "Golden Goblet", "Blessed Elemental Scroll", "Blessed Upgrade Scroll", "Upgrade Scroll", "Urkthron's Essence", "Two-Handed Sword",
         "Flame Resistance Potion", "Rogue Chitin Shell Gauntlets", "Kekuri Ring", "Iron Bow", "Raptor", HP, "Dispell Scroll(Fire)"]
b = book(*names)
for raw, want in (("Priest Hacke", "Priest Hacker"), ("Pricst Hacker", "Priest Hacker"), ("Priest Crackcr", "Priest Cracker"), ("Great Mace.", "Great Mace"),
                  ("Great Axc", "Great Axe"), ("Potion ot Soul", "Potion of Soul"), ("Potion of Sou1", "Potion of Soul"), ("Potionof Soul", "Potion of Soul"),
                  ("Potion of Sagaclty", "Potion of Sagacity"), ("Water of favers", "Water of favors"), ("Golden Gobiet", "Golden Goblet"),
                  ("Go1den Goblet", "Golden Goblet"), ("Blessed Elemental Scrol", "Blessed Elemental Scroll"), ("Blessed Elernental Scroll", "Blessed Elemental Scroll"),
                  ("Urkthrons Essence", "Urkthron's Essence"), ("Urkthron’s Essence", "Urkthron's Essence"), ("Two Handed Sword", "Two-Handed Sword"),
                  ("Flame Resistence Potion", "Flame Resistance Potion"), ("Rogue Chitin Shell Gauntlels", "Rogue Chitin Shell Gauntlets"),
                  ("Kekuri Rlng", "Kekuri Ring"), ("Kekuri Rinq", "Kekuri Ring"), ("lron Bow", "Iron Bow"), ("Iron Bcw", "Iron Bow"), ("Raptar", "Raptor"),
                  ("Dispell Scroll(Fire", "Dispell Scroll(Fire)"), ("Dispel Scroll(Fire)", "Dispell Scroll(Fire)"), ("DispellScroll(Fire)", "Dispell Scroll(Fire)")):
    r = b.match_vocab(raw.strip(" ."))
    check("%-30s -> %s" % (raw, want), r == want, r)
for raw in ("Potiuu: 21 Sayauicy se ae", "Feather of Harpy", "Wood Staff", "Blessing Potion", "Priest Maul"):
    check("%-30s listede yok" % raw, b.match_vocab(raw) is None, b.match_vocab(raw))

print("6) takma ad (kullanıcının bağladığı yanlış okunuş) birebir çalışır")
b = book("Potion of Sagacity", ("Potiuu: 21 Sayauicy se ae", "Potion of Sagacity"), HP, ("Blessed Enchant ScrollCHP)", HP))
check("bozuk yazım takma adla bağlanır", b.match_vocab("Potiuu: 21 Sayauicy se ae") == "Potion of Sagacity")
check("'(' yerine 'C' okunan yazım takma adla bağlanır", b.match_vocab("Blessed Enchant ScrollCHP)") == HP)

print("7) takipçi: listede HP varken INT ayrı satıra düşer; INT listeye eklenince sayım oraya taşınır")
db = itemdb.ItemDB()
db.set(HP, 200000, aliases=["Blessed Enchant Scroll(HP"], user=True)
db.set("Golden Goblet", 5000)
cfg = dict(core.DEFAULT_CONFIG)
cfg.update(main_name="SilentArcher", party_names="SilentBoss,SamGG")
tr = tracker.Tracker(cfg, lambda *a, **k: None, db.copy())
for line in ("SilentBoss got Blessed Enchant Scroll(INT)", "SamGG got Blessed Enchant Scroll(HP)", "SilentBoss got Blessed Enchant Scroll(HP",
             "SamGG got Blessed Enchant Scroll(STR)", "SilentBoss got Blessed Enchant Scroll(INT)"):
    tr.handle_line(line)
s = tr.snapshot()
its = {w: dict(c) for w, c in s["items"].items() if c}
check("SilentBoss: 1 HP + 2 INT", its.get("SilentBoss") == {HP: 1, "Blessed Enchant Scroll(INT)": 2}, its.get("SilentBoss"))
check("SamGG: 1 HP + 1 STR", its.get("SamGG") == {HP: 1, "Blessed Enchant Scroll(STR)": 1}, its.get("SamGG"))
check("INT ve STR 'listede yok' olarak işaretli, HP fiyatlı", set(s.get("unknown") or []) >= {"Blessed Enchant Scroll(INT)", "Blessed Enchant Scroll(STR)"}
      and s["prices"].get(HP) == 200000 and "Blessed Enchant Scroll(INT)" not in s["prices"], (s.get("unknown"), s["prices"].get(HP)))
db.set("Blessed Enchant Scroll(INT)", 350000, user=True)
tr.update_itemdb(db.copy())
s = tr.snapshot()
its = {w: dict(c) for w, c in s["items"].items() if c}
check("INT listeye eklenince: sayım INT'te, fiyatı 350.000; STR hâlâ ayrı", its.get("SilentBoss") == {HP: 1, "Blessed Enchant Scroll(INT)": 2}
      and s["prices"].get("Blessed Enchant Scroll(INT)") == 350000 and "Blessed Enchant Scroll(STR)" in (s.get("unknown") or [])
      and its.get("SamGG") == {HP: 1, "Blessed Enchant Scroll(STR)": 1}, (its, s.get("unknown")))
check("değer: HP 2x200K + INT 2x350K", sum(v for w, v in s["value"].items() if w != s["main"]) == 2 * 200000 + 2 * 350000,
      {w: v for w, v in s["value"].items()})

print("8) hız: 300 eşyalık listede 2000 eşleştirme")
big = book(*(["%s %s" % (p, n) for p in ("Priest", "Rogue", "Warrior", "Mage", "Great", "Giant") for n in names] + names))
t0 = time.time()
for i in range(2000):
    big.match_vocab(("Priest Hacke", "Blessed Enchant Scroll(INT)", "Golden Gobiet", "Feather of Harpy")[i % 4])
dt = time.time() - t0
check("eşleştirme hızlı (%.2f ms / satır, liste %d)" % (dt / 2.0, len(big.vds)), dt / 2000.0 < 0.03)

print("\nSONUÇ:", "TAMAM" if not fails else "HATA (%d): %s" % (len(fails), "; ".join(fails)))
sys.exit(1 if fails else 0)
