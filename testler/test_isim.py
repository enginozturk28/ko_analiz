# -*- coding: utf-8 -*-
"""Drop sahibini bulma (Tracker._owner) sınamaları: bozuk okunan her ad ayrı kişi OLMAZ."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import core, tracker, itemdb
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak

db = itemdb.ItemDB()
for n, p in (("Potion of Sagacity", 2000), ("Priest Cracker", 30000), ("Bill", 70000), ("Blessed Elemental Scroll", 1000000)):
    db.set(n, p, user=True)


def T(party=4, main="SilentArcher", **cfg):
    c = dict(core.DEFAULT_CONFIG)
    c.update(scope="party", party_coin_est=True, valuable_enabled=False)
    c.update(cfg)
    tr = ortak.bilinen(tracker.Tracker(c, lambda k, t, l="info": None, db.copy()), main)
    tr.party_now, tr.ref = party, party
    return tr


def people(tr):
    s = tr.snapshot()
    return {n: sum(c.values()) for n, c in s["items"].items()}


def panel(tr, names):
    """names: [(ad, bilinen_mi)] — bilinen: deftere kayıtlı kişi (anahtarı bulunur); bilinmeyen: panelde yalnızca okunuşu
    (ipucu) var, kişi anahtarı yok."""
    out = []
    for n, k in names:
        key = (tr.main_key if n == tr.main_display() else tr.names.find(n)) if k else None
        out.append({"name": n, "pct": 90, "watched": False, "low": False, "known": key is not None, "key": key,
                    "me": key is not None and key == tr.main_key, "hint": None if k else n})
    tr.party_hp = out


def akis(tr):
    """Zaman akışındaki kişiler (görünen adla), eskiden yeniye."""
    return [w for _t, w, _l in tr.snapshot()["drops"]]


GARBAGE = ["UsingThrust", "ctomattack", "7StopAttack", "Beginnin", "Nonateck", "veinPaes", "Maingterete", "eeenane", "jNene", "ovens",
           "Venabee", "engcat", "Sack", "wah", "aaa", "NGUIQHEYTIGTICE", "Neuaneymn", "otomateace", "chanAttack", "iUsingPierce"]

# ---- 1) panel yok (adlar yalnızca drop satırlarından): yeni ad ikinci görülüşte kişi olur, ilk dropu da ona taşınır
tr = T()
tr.handle_line("NaughtyThief got Potion of Sagacity")
assert people(tr) == {tracker.UNREAD_NAME: 1}, people(tr)
assert akis(tr)[-1] == tracker.UNREAD_NAME
tr.handle_line("NaughtyThief got Priest Cracker")
assert people(tr) == {"NaughtyThief": 2}, people(tr)
assert akis(tr) == ["NaughtyThief", "NaughtyThief"], akis(tr)
tr.handle_line("NaughtyThief got Bill")
tr.handle_line("SilentArcher got Bill")
assert people(tr) == {"SilentArcher": 1, "NaughtyThief": 3}
print("1) yeni üye ikinci dropta kişi oldu, ilk dropu taşındı:", people(tr))

# ---- 2) bir kez görülen bozuk adlar kişi açmaz: hepsi tek satırda
for g in GARBAGE:
    tr.handle_line("%s got Potion of Sagacity" % g)
pp = people(tr)
assert set(pp) == {"SilentArcher", "NaughtyThief", tracker.UNREAD_NAME} and pp[tracker.UNREAD_NAME] == len(GARBAGE), pp
s = tr.snapshot()
assert s["value_total"] == sum(s["value"].values()) and tracker.UNREAD_NAME in s["value"]
print("2) %d bozuk ad -> kişi sayısı %d (%s: %d drop)" % (len(GARBAGE), len(pp), tracker.UNREAD_NAME, pp[tracker.UNREAD_NAME]))

# ---- 3) kapalı parti (paneldeki herkes tanınıyor): yeni kişi HİÇ açılmaz; benzeyen en yakın üyeye, benzemeyen 'Okunamayan'a
tr = T()
panel(tr, [("SilentArcher", True), ("Üye 2", False), ("Üye 3", False), ("Üye 4", False)])   # adlar henüz bilinmiyor
for n in ("NaughtyThief", "NaughtyHunter", "shh"):
    tr.handle_line("%s got Potion of Sagacity" % n)
    tr.handle_line("%s got Potion of Sagacity" % n)
panel(tr, [("SilentArcher", True), ("NaughtyThief", True), ("NaughtyHunter", True), ("shh", True)])
base = people(tr)
assert base == {"NaughtyThief": 2, "NaughtyHunter": 2, "shh": 2}, base
for g in GARBAGE * 3:                                           # aynı bozuk ad defalarca gelse de kişi olmaz
    tr.handle_line("%s got Potion of Sagacity" % g)
for g in ("Neeaneyeunter", "NeuoneyBanter", "Nauonryrunter", "Nsuchtythiet", "NaugntyInier"):
    tr.handle_line("%s got Bill" % g)
pp = people(tr)
assert set(pp) <= {"SilentArcher", "NaughtyThief", "NaughtyHunter", "shh", tracker.UNREAD_NAME}, pp
assert sum(pp.values()) == 6 + 3 * len(GARBAGE) + 5
print("3) kapalı parti:", pp)

# ---- 4) panelde adı bilinmeyen üye var: adı panele benzeyen ilk görülüşte, benzemeyen ikinci görülüşte kişi olur
tr = T()
panel(tr, [("SilentArcher", True), ("Degisikherif", False), ("Üye 3", False)])
tr.handle_line("Degisikherif got Bill")
assert people(tr) == {"Degisikherif": 1}, people(tr)
tr.handle_line("SamGG got Bill")
assert people(tr) == {"Degisikherif": 1, tracker.UNREAD_NAME: 1}
tr.handle_line("SarnGG got Potion of Sagacity")                 # aynı adın başka okunuşu (rn = m)
pp = people(tr)
assert set(pp) == {"Degisikherif", "SamGG"} and pp["SamGG"] == 2, pp
tr.handle_line("ctomattack got Potion of Sagacity")
assert people(tr)[tracker.UNREAD_NAME] == 1
print("4) panelde bilinmeyen üye:", people(tr))

# ---- 5) 'Okunamayan ad' bir kişiye birleştirilebilir; yazım olarak öğrenilmez
assert tr.merge_names(tracker.UNREAD_NAME, "SamGG") is True
pp = people(tr)
assert tracker.UNREAD_NAME not in pp and pp["SamGG"] == 3, pp
assert tracker.UNREAD_NAME not in [sp for c in tr.names.party.spell.values() for sp in c]
assert tr.merge_names("SamGG", tracker.UNREAD_NAME) is False
tr.handle_line("ctomattack got Bill")                           # birleştirmeden sonra aday yeniden başlar
assert people(tr)[tracker.UNREAD_NAME] == 1
print("5) birleştirme:", people(tr))

# ---- 6) tahmini coin 'Okunamayan ad'a yazılmaz
tr = T(party=3)
tr.handle_line("NaughtyThief got Bill"); tr.handle_line("NaughtyThief got Bill")
tr.handle_line("ctomattack got Bill")
tr.handle_line("Picked up 900 Coins.")
s = tr.snapshot()
assert tracker.UNREAD_NAME not in s["coin_est"] and s["coin_est"].get("NaughtyThief") == 1800, s["coin_est"]
assert s["value"][tracker.UNREAD_NAME] == 70000
print("6) tahmini coin:", s["coin_est"])

# ---- 7) partisiz (solo) davranış değişmedi; kendi dropum 'Picked up' ile gelir
tr = T(party=0)
tr.party_now, tr.ref = None, 0
tr.handle_line("Picked up Bill")
tr._flush_pending(time.time() + 10)
assert people(tr) == {"SilentArcher": 1}, people(tr)

# ---- 8) rakamlı / başı kesik okunuşlar hâlâ doğru üyeye bağlanıyor (eski kurallar)
tr = T()
for n in ("SamGG", "Degisikherif"):
    tr.handle_line("%s got Bill" % n); tr.handle_line("%s got Bill" % n)
tr.handle_line("54mGG got Bill")
tr.handle_line("herif got Bill")
assert people(tr) == {"SamGG": 3, "Degisikherif": 3}, people(tr)
print("isim sınamaları: TAMAM")
