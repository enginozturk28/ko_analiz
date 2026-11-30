# -*- coding: utf-8 -*-
"""Takip sürerken eşya adını değiştirme (4.17): oturumdaki sayım yeni ada taşınır; ad BAŞKA bir eşyaya çevrildiyse
eski adın okunuş biçimleri yeni eşyaya bağlı kalmaz. Motor geçici bir klasörde kurulur; kullanıcının dosyalarına,
çalışan uygulamaya, Telegram'a ve pazara dokunulmaz."""
import os, sys, time, shutil, tempfile, threading
sys.dont_write_bytecode = True
SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
TMP = os.path.join(tempfile.gettempdir(), "ko_takip_sinama_ad")
shutil.rmtree(TMP, ignore_errors=True)
os.makedirs(os.path.join(TMP, "Raporlar"), exist_ok=True)

import core, tracker, itemdb, market
import runtime as kt

cfg = dict(core.DEFAULT_CONFIG)
cfg.update(tg_enabled=False, tg_token="", tg_chat="", tray_enabled=False, update_check=False, status_file=False, market_auto=False,
           autostart=False, shots_enabled=False, shots_valuable=False, market_api_key="", mini_start=False, kucuk_start=False,
           call_enabled=False, main_name="SilentArcher", party_names="SilentBoss,SamGG,Dreasen")
for name in ("CFG_PATH", "ITEMS_PATH", "HISTORY_PATH", "STATUS_PATH", "ERR_LOG", "CAPTURE_DIAG_PATH"):
    setattr(kt, name, os.path.join(TMP, os.path.basename(getattr(kt, name))))
kt.APP_DIR = TMP
kt.REPORT_DIR = os.path.join(TMP, "Raporlar")
kt.SHOT_DIR = os.path.join(TMP, "Raporlar", "Goruntuler")
core.save_config(kt.CFG_PATH, cfg)
kt.set_autostart = lambda on: True
market._get = lambda *a, **k: (_ for _ in ()).throw(AssertionError("pazara istek atılmamalı"))

HP, INT = "Blessed Enchant Scroll(HP)", "Blessed Enchant Scroll(INT)"
seed = itemdb.ItemDB(kt.ITEMS_PATH)
seed.set(HP, 200000, aliases=["Blessed Enchant Scroll(HP"], user=True)
seed.set("Potion of Sagacity", 9000, aliases=["Potiuu: 21 Sayauicy se ae"], user=True)
seed.set("Priest Hackr", 40000, aliases=["Priest Hacke"], user=True)
seed.set("Raptor", 6000000, valuable=True, user=True)
seed.save()

import engine
engine.DIAG_PATH = os.path.join(TMP, "arayuz_teshis.txt")
fails = []


def check(name, ok, extra=""):
    print(("  TAMAM  " if ok else "  HATA   ") + name + (" · " + str(extra) if extra else ""))
    if not ok:
        fails.append(name)


eng = engine.Engine()


class W(object):
    last_frame = None

    def __init__(self):
        self.tracker = tracker.Tracker(eng.cfg, lambda k, t, l="info": None, eng.itemdb.copy())

    def stop(self):
        pass

    def join(self, timeout=None):
        pass


w = W()
eng.worker = w
tr = w.tracker
for line in ("Dreasen got Blessed Enchant Scroll(HP)", "SamGG got Blessed Enchant Scroll(HP)", "SilentBoss got Blessed Enchant Scroll(HP)",
             "SamGG got Raptor", "SilentBoss got Priest Hackr"):
    tr.handle_line(line)
d = [x for x in tr.snapshot()["drops"] if x[2] == "Raptor"][0]          # (zaman, görünen ad, eşya): arayüzün gönderdiği gibi
lab = tr.set_grade(d[0], d[1], "Raptor", 7)
s = tr.snapshot()
v0 = dict(s["value"])
check("başlangıç: 3 HP fiyatlı (3 x 200K), Raptor (+7) işaretli", s["prices"].get(HP) == 200000 and lab == "Raptor (+7)"
      and v0.get("Dreasen") == 200000, (v0, lab))

print("1) HP'nin adı INT yapılır (kullanıcının yaptığı)")
eng.item_save(INT, "200000", "normal", old=HP)
s = tr.snapshot()
its = {k: dict(c) for k, c in s["items"].items() if c}
check("oturumdaki 3 drop yeni adla sayılıyor", all(its[k].get(INT) == 1 and HP not in its[k] for k in ("Dreasen", "SamGG", "SilentBoss")), its)
check("değer kaybolmadı (4.16'da 0'a düşüyordu)", s["value"].get("Dreasen") == 200000 and s["prices"].get(INT) == 200000, s["value"])
check("zaman akışı da yeni adı gösteriyor", sum(1 for x in s["drops"] if x[2] == INT) == 3 and not any(x[2] == HP for x in s["drops"]),
      [x[2] for x in s["drops"]])
al = eng.itemdb.items[INT]["aliases"]
check("eski adın okunuşu ('…(HP') INT'e bağlı kalmadı", al == [], al)
tr.handle_line("Dreasen got Blessed Enchant Scroll(HP)")
tr.handle_line("Dreasen got Blessed Enchant Scroll(HP")
tr.handle_line("Dreasen got Blessed Enchant Scroll(INT)")
s = tr.snapshot()
its = {k: dict(c) for k, c in s["items"].items() if c}
check("sonraki HP satırları INT'e yazılmıyor, ayrı 'listede yok' satırında", its["Dreasen"].get(INT) == 2 and its["Dreasen"].get(HP) == 2
      and HP in s["unknown"], (its["Dreasen"], s["unknown"]))

print("2) HP yeniden listeye eklenir: bekleyen sayım oraya geçer")
eng.item_save(HP, "180000", "normal")
s = tr.snapshot()
its = {k: dict(c) for k, c in s["items"].items() if c}
check("HP ve INT ayrı eşyalar, ikisi de fiyatlı", its["Dreasen"] == {INT: 2, HP: 2} and s["prices"].get(HP) == 180000 and HP not in s["unknown"]
      and s["value"].get("Dreasen") == 2 * 200000 + 2 * 180000, (its["Dreasen"], s["value"].get("Dreasen")))

print("3) yazım düzeltmesi ve elle bağlanmış bozuk okunuş: takma adlar korunur")
eng.item_save("Priest Hacker", "40000", "normal", old="Priest Hackr")
check("'Priest Hackr' -> 'Priest Hacker': 'Priest Hacke' okunuşu korundu", eng.itemdb.items["Priest Hacker"]["aliases"] == ["Priest Hacke"],
      eng.itemdb.items["Priest Hacker"]["aliases"])
s = tr.snapshot()
check("sayım 'Priest Hacker'a geçti", {k: dict(c) for k, c in s["items"].items() if c}["SilentBoss"].get("Priest Hacker") == 1)
eng.item_save("Potion of Wisdom", "9000", "normal", old="Potion of Sagacity")
check("elle bağlanmış bozuk okunuş ad değişse de korunur", eng.itemdb.items["Potion of Wisdom"]["aliases"] == ["Potiuu: 21 Sayauicy se ae"],
      eng.itemdb.items["Potion of Wisdom"]["aliases"])

print("4) + seviyesi işaretli drop, eşyanın adı değişince yeni adla kalır")
eng.item_save("Raptor Bow", "6000000", "valuable", old="Raptor")
s = tr.snapshot()
its = {k: dict(c) for k, c in s["items"].items() if c}
check("'Raptor (+7)' -> 'Raptor Bow (+7)'", its["SamGG"].get("Raptor Bow (+7)") == 1 and "Raptor (+7)" not in its["SamGG"]
      and s["prices"].get("Raptor Bow (+7)") == 6000000, (its["SamGG"], s["prices"].get("Raptor Bow (+7)")))
saved = itemdb.ItemDB.load(kt.ITEMS_PATH)
check("liste dosyaya doğru yazıldı", set(saved.items) == {INT, HP, "Priest Hacker", "Potion of Wisdom", "Raptor Bow"}, sorted(saved.items))

print("\nSONUÇ:", "TAMAM" if not fails else "HATA (%d): %s" % (len(fails), "; ".join(fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
