# -*- coding: utf-8 -*-
"""Dosyaların elektrik kesintisine dayanıklılığı (4.19.1, safeio.py). Her şey geçici klasörde yapılır; kullanıcının
dosyalarına, çalışan uygulamaya, oyuna, Telegram'a ve pazara dokunulmaz.

Gerçek olay (01.12.2026): elektrik kesilince, saniyeler önce yazılan oturum kaydı doğru boyutta ama TAMAMI SIFIR kaldı.
'yirt()' bunu taklit eder: dosyanın içeriğini aynı boyutta sıfırlarla değiştirir.
1) safeio: diske zorlanmış yazım, '.onceki' yedeği, bozuk dosyada yedekten onarma, sınır durumları
2) ayarlar / eşya listesi / geçmiş: yarım kalmış dosyada bir önceki sürümle açılır; veri ezilmez
3) motor: oturum kaydı yarım kalınca bir önceki kayıttan devam önerilir; vazgeçince yedeği de silinir
4) öteki yazıcılar da diske zorluyor: rakam şablonları, beş dakikalık rapor kaydı, sağlama kaydı, indirilen exe"""
import os, io, sys, json, time, pickle, shutil, hashlib, tempfile
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac

s = Sayac()
D = ortak.gecici_klasor("kt_dosya_")              # uygulamanın bütün dosya yolları buraya çevrildi
import numpy as np
import safeio, core, itemdb, tracker, digits, updater, market
import runtime as kt

# ---- os.fsync sayacı: 'diske zorlandı mı' sorusunun ölçüsü
_fsync, zorlama = os.fsync, []


def say_fsync(fd):
    zorlama.append(fd)
    return _fsync(fd)


os.fsync = say_fsync


def zorlandi(fn):
    """fn çalışırken kaç kez diske zorlandı."""
    n = len(zorlama)
    fn()
    return len(zorlama) - n


def yirt(path):
    """Elektrik kesintisindeki hâl: aynı boyut, tamamı sıfır."""
    n = os.path.getsize(path)
    with open(path, "wb") as f:
        f.write(b"\x00" * n)


def yeni_surec():
    """Uygulama kapanıp açılmış gibi: hangi dosyanın sağlam olduğu bilgisi ve bekleyen bildirimler sıfırlanır."""
    safeio._good.clear()
    safeio.take_notes()


def oku(path, mode="rb"):
    """Dosyanın içeriği: "rb" bayt, "r" UTF-8 metin."""
    if mode == "rb":
        with open(path, "rb") as f:
            return f.read()
    with io.open(path, encoding="utf-8") as f:
        return f.read()


def var(*names):
    return [os.path.exists(os.path.join(D, n)) for n in names]


J = json.loads
print("1) safeio")
p = os.path.join(D, "deneme.json")
n = zorlandi(lambda: safeio.write(p, '{"a": 1}\n'))
s("metin yazımı diske zorlanır; geçici dosya kalmaz", n >= 1 and J(oku(p)) == {"a": 1} and not os.path.exists(p + ".tmp"), n)
s("metin eskisi gibi Windows satır sonuyla yazılır", (b"\r\n" in oku(p)) == (os.name == "nt"), oku(p))
n = zorlandi(lambda: safeio.write(p + ".bin", b"\x01\x02\x00\x03"))
s("ikili yazım diske zorlanır ve birebir okunur", n >= 1 and oku(p + ".bin") == b"\x01\x02\x00\x03", n)
s("yedek istenmeyen dosyada '.onceki' oluşmaz", not os.path.exists(p + ".onceki") and safeio.load(p, J) == ({"a": 1}, "asil"))

k = os.path.join(D, "kayit.json")
for i in (1, 2, 3):
    safeio.write(k, json.dumps({"v": i}), keep=True)
s("yedekli yazım: asıl dosya son sürüm, '.onceki' bir önceki sürüm", J(oku(k)) == {"v": 3} and J(oku(k + ".onceki")) == {"v": 2},
  (oku(k), os.path.exists(k + ".onceki") and oku(k + ".onceki")))
s("artık dosya kalmaz ('.tmp', '.onceki.tmp')", not os.path.exists(k + ".tmp") and not os.path.exists(k + ".onceki.tmp"))
with open(k, "r+b") as f:                              # asıl dosya yerinde değiştirilse de (Not Defteri böyle kaydeder)
    f.write(b'{"v": 9}')
s("asıl dosya ile yedeği ayrı dosyalardır: biri değişince öteki değişmez", J(oku(k + ".onceki")) == {"v": 2} and J(oku(k)) == {"v": 9})
safeio.write(k, json.dumps({"v": 3}), keep=True)
safeio.write(k, json.dumps({"v": 4}), keep=True)

yeni_surec()
yirt(k)
val, src = safeio.load(k, J)
s("yarım kalmış (tamamı sıfır) dosya: bir önceki sürüm yüklenir", (val, src) == ({"v": 3}, "onceki"), (val, src))
s("asıl dosya yedekten onarılır; yedek yerinde kalır", J(oku(k)) == {"v": 3} and J(oku(k + ".onceki")) == {"v": 3})
s("bozuk dosya '.bozuk' adıyla saklanır", os.path.exists(k + ".bozuk") and set(oku(k + ".bozuk")) == {0})
s("kullanıcıya bildirilecek not düşer (bir kez)", safeio.take_notes() == [("kayit.json", "onceki", True)] and safeio.take_notes() == [])
safeio.write(k, json.dumps({"v": 5}), keep=True)
s("onarımdan sonra yazım sürer: yedek = onarılan sürüm", J(oku(k)) == {"v": 5} and J(oku(k + ".onceki")) == {"v": 3})

yeni_surec()
with open(k, "w") as f:
    f.write("{ elle bozulmus")                         # açılışta okunmamış, sağlam olduğu bilinmeyen dosya
safeio.write(k, json.dumps({"v": 6}), keep=True)
s("sağlam olduğu bilinmeyen dosya yedeğin yerine GEÇMEZ", J(oku(k + ".onceki")) == {"v": 3} and J(oku(k)) == {"v": 6}, oku(k + ".onceki"))
s("... ama içeriği de kaybolmaz: '.bozuk' adıyla saklanır", oku(k + ".bozuk", "r") == "{ elle bozulmus" and not os.path.exists(k + ".bozuk.tmp"))

t = os.path.join(D, "tek.json")
safeio.write(t, '{"x": 1}', keep=True)                 # tek yazım: yedeği yok
yeni_surec()
yirt(t)
s("bozuk dosya + yedek yok: (None, None); bozuk dosya saklanır, not düşer",
  safeio.load(t, J) == (None, None) and os.path.exists(t + ".bozuk") and not os.path.exists(t) and safeio.take_notes() == [("tek.json", None, True)])

m = os.path.join(D, "silinen.json")
safeio.write(m, '{"x": 1}', keep=True)
safeio.write(m, '{"x": 2}', keep=True)
os.remove(m)                                           # kullanıcı sıfırlamak için asıl dosyayı sildi
yeni_surec()
s("asıl dosya YOKSA yedeğe bakılmaz (ilk açılış / bilerek silinmiş); not düşmez",
  safeio.load(m, J) == (None, None) and os.path.exists(m + ".onceki") and safeio.take_notes() == [])

b = os.path.join(D, "bom.json")
with open(b, "wb") as f:
    f.write(b"\xef\xbb\xbf" + b'{"x": 3}')
s("Not Defteri'nin eklediği BOM okumayı bozmaz", safeio.load(b, J) == ({"x": 3}, "asil"))

g = os.path.join(D, "gecici.json")
safeio.write(g, '{"x": 1}', keep=True)
with open(g + ".tmp", "w") as f:
    f.write("yarim")                                   # yazım sırasında kesilmiş: geçici dosya kaldı, asıl dosya eski hâliyle tam
yeni_surec()
s("yarıda kalan yazımın geçici dosyası okumayı etkilemez", safeio.load(g, J) == ({"x": 1}, "asil"))
safeio.write(g, '{"x": 2}', keep=True)
safeio.write(g, '{"x": 3}', keep=True)
safeio.remove(g)
s("remove: dosya, yedeği ve geçici kopyaları silinir", not any(os.path.exists(g + e) for e in ("", ".tmp", ".onceki", ".onceki.tmp")))

# yeni sürüm yerine geçemezse (dosyayı o an başka bir program tutuyor) hiçbir şey bozulmaz
h = os.path.join(D, "kilitli.json")
safeio.write(h, '{"x": 1}', keep=True)
safeio.write(h, '{"x": 2}', keep=True)
_replace = os.replace


def tutuluyor(src, dst):
    if os.path.normcase(dst) == os.path.normcase(h):
        raise PermissionError(13, "dosya kullanımda")
    return _replace(src, dst)


os.replace = tutuluyor
try:
    safeio.write(h, '{"x": 3}', keep=True)
    hata = None
except OSError as e:
    hata = e
os.replace = _replace
s("yazılamayan dosya: hata çağırana iletilir; asıl dosya ve yedeği eski hâlinde", hata is not None and J(oku(h)) == {"x": 2}
  and J(oku(h + ".onceki")) == {"x": 1} and not os.path.exists(h + ".onceki.tmp"), hata)

_read = safeio._read


def acilamiyor(path, binary):
    if os.path.normcase(path) == os.path.normcase(h):
        raise PermissionError(13, "dosya kullanımda")
    return _read(path, binary)


yeni_surec()
safeio._read = acilamiyor
val, src = safeio.load(h, J)
safeio._read = _read
s("açılamayan (kilitli) dosya bozuk sayılmaz: yedekten okunur ama asıl dosya yerinden oynatılmaz",
  (val, src) == ({"x": 1}, "onceki") and os.path.exists(h) and not os.path.exists(h + ".bozuk") and J(oku(h)) == {"x": 2}, (val, src))
s("kilitli dosyanın notu 'bozuk dosya saklandı' demez", safeio.take_notes() == [("kilitli.json", "onceki", False)])
safeio.write(h, '{"x": 9}', keep=True)                 # (ör. ayarlar kaydedildi) okunamamış dosyanın üzerine yazılıyor
s("okunamamış dosyanın üzerine yazılırken eski içeriği '.bozuk' olarak saklanır; yedek değişmez",
  J(oku(h)) == {"x": 9} and J(oku(h + ".bozuk")) == {"x": 2} and J(oku(h + ".onceki")) == {"x": 1})

_link = os.link


def link_yok(a, b_):
    raise OSError("bu sürücü ikinci adı desteklemiyor")


os.link = link_yok
f2 = os.path.join(D, "fat.json")
for i in (1, 2, 3):
    safeio.write(f2, json.dumps({"v": i}), keep=True)
os.link = _link
s("ikinci adı desteklemeyen sürücüde yedek kopyalanarak alınır", J(oku(f2)) == {"v": 3} and J(oku(f2 + ".onceki")) == {"v": 2})

print("2) ayarlar, eşya listesi, geçmiş")
cfg = dict(core.DEFAULT_CONFIG)
cfg.update(tg_enabled=False, tg_token="", tg_chat="", tray_enabled=False, update_check=False, status_file=False, market_auto=False,
           autostart=False, shots_enabled=False, shots_valuable=False, market_api_key="", mini_start=False, kucuk_start=False,
           call_enabled=False, game_title="Deneme", spot="Birinci Spot", alarm_sound=False)
n = zorlandi(lambda: core.save_config(kt.CFG_PATH, cfg))
s("ayar kaydı diske zorlanır", n >= 1, n)
core.save_config(kt.CFG_PATH, dict(cfg, spot="İkinci Spot"))
yeni_surec()
yirt(kt.CFG_PATH)
c2 = core.load_config(kt.CFG_PATH)
s("ayar dosyası yarım kalınca varsayılanlara DÖNÜLMEZ: bir önceki ayarlar yüklenir",
  c2["spot"] == "Birinci Spot" and c2["game_title"] == "Deneme", (c2["spot"], c2["game_title"]))
s("ayar dosyası onarıldı, bozuğu saklandı, not düştü", J(oku(kt.CFG_PATH, "r"))["spot"] == "Birinci Spot" and os.path.exists(kt.CFG_PATH + ".bozuk")
  and safeio.take_notes() == [("ko_takip.json", "onceki", True)])
elle = os.path.join(D, "elle.json")
with open(elle, "w", encoding="utf-8") as f:
    f.write('{"spot": "Elle Yazdım", "fps": 4,,}')        # elle düzenlerken yapılan yazım hatası; yedeği yok
c3 = core.load_config(elle)
s("elle bozulmuş ayar dosyası: varsayılanla açılır ama yazdıkların '.bozuk' dosyasında durur (üstüne yazılmaz)",
  c3["spot"] == core.DEFAULT_CONFIG["spot"] and "Elle Yazdım" in oku(elle + ".bozuk", "r") and not os.path.exists(elle))
safeio.take_notes()
s("olmayan ayar dosyası: varsayılanlar, not yok", core.load_config(os.path.join(D, "yok.json"))["fps"] == core.DEFAULT_CONFIG["fps"]
  and safeio.take_notes() == [])

H = itemdb.History(kt.HISTORY_PATH)
n = zorlandi(lambda: H.add({"id": "20261201_000001", "spot": "A", "coins": 100}))
H.add({"id": "20261201_000002", "spot": "B", "coins": 200})
s("geçmiş kaydı diske zorlanır", n >= 1, n)
yeni_surec()
yirt(kt.HISTORY_PATH)
H2 = itemdb.History(kt.HISTORY_PATH)
s("geçmiş yarım kalınca BOŞ açılmaz: bir önceki sürümdeki oturumlar durur", [x["id"] for x in H2.sessions] == ["20261201_000001"],
  [x["id"] for x in H2.sessions])
H2.add({"id": "20261201_000003", "spot": "C", "coins": 300})
s("sonraki kayıt eski oturumları ezmez", [x["id"] for x in J(oku(kt.HISTORY_PATH, "r"))] == ["20261201_000001", "20261201_000003"])
safeio.take_notes()

db = itemdb.ItemDB(kt.ITEMS_PATH)
db.set("Shard", 13000000, valuable=True, user=True)
n = zorlandi(db.save)
db.set("Bill", 74215, user=True)
db.save()
s("eşya listesi kaydı diske zorlanır", n >= 1, n)
yeni_surec()
yirt(kt.ITEMS_PATH)
db2 = itemdb.ItemDB.load(kt.ITEMS_PATH, seed_names=("Yerlesik Esya",))
s("eşya listesi yarım kalınca yerleşik listeye DÖNÜLMEZ: fiyatların durur",
  "Shard" in db2.items and db2.items["Shard"]["price"] == 13000000 and "Yerlesik Esya" not in db2.items, list(db2.items)[:4])
safeio.take_notes()

print("3) motor: oturum kaydı")
core.save_config(kt.CFG_PATH, cfg)
market._get = lambda *a, **k_: (_ for _ in ()).throw(AssertionError("pazara istek atılmamalı"))
kt.set_autostart = lambda on: True
import engine
engine.DIAG_PATH = os.path.join(D, "arayuz_teshis.txt")
tracker.Tracker._save_giveup = lambda self, a, b_: None
RESUME = os.path.join(D, "oturum_devam.dat")


class FakeWorker(object):
    last_frame = None

    def __init__(self, cfg_, q, db_):
        self.tracker = tracker.Tracker(cfg_, lambda kind, text, level="info": q.put((kind, text, level)), db_)

    def start(self):
        pass

    def stop(self):
        pass

    def join(self, timeout=None):
        pass


kt.Worker = FakeWorker
kt.grab_game = lambda c: (np.zeros((1080, 1920, 3), np.uint8), "", "pencere", True)
core.tesseract_version = lambda: "sinama"


def besle(tr, adet):
    for _ in range(adet):
        tr.handle_line("Picked up 1,018 Coins.")
    tr._flush_pending(time.time() + 99)


def olaylar(e):
    return [x["text"] for x in e.events]


E1 = engine.Engine()
ok, msg = E1.start()
s("takip başladı (taklit oyun)", ok, msg)
tr = E1.worker.tracker
besle(tr, 10)
n = zorlandi(lambda: E1._resume_write(tr.dump_state(), tr.snapshot()))          # dakikada bir yapılan kayıt
c1 = tr.snapshot()["coins"]
besle(tr, 5)
E1._resume_write(tr.dump_state(), tr.snapshot())                                # bir dakika sonraki kayıt
s("oturum kaydı diske zorlanır; bir önceki kayıt '.onceki' olarak durur", n >= 1 and os.path.exists(RESUME + ".onceki") and c1 == 10180, (n, c1))
E1.worker = None                                                                # --- elektrik kesildi
E1.quit_ev.set()
yeni_surec()
yirt(RESUME)
E2 = engine.Engine()
r = E2.resume_info()
s("açılışta oturum kaybolmaz: bir önceki kayıttan 'devam et' önerilir", bool(r) and r["how"] == "run" and r["coins"] == c1, r)
s("kullanıcıya haber verilir (Olaylar)", any("Oturum kaydı okunamadı" in x and "bir önceki kayıttan" in x for x in olaylar(E2)), olaylar(E2))
s("oturum kaydı onarıldı; bozuk dosya saklandı", os.path.exists(RESUME + ".bozuk")
  and engine._PlainUnpickler(io.BytesIO(oku(RESUME))).load()["info"]["coins"] == c1)
ok, msg = E2.start(resume=True)
s("bir önceki kayıttan devam edildi", ok and E2.worker is not None and E2.worker.tracker.snapshot()["coins"] == c1, msg)
E2.worker = None
E2.quit_ev.set()
E3 = engine.Engine()
E3.resume_drop()
s("vazgeçilen oturumun yedeği de silinir (sonradan geri gelmez)", not os.path.exists(RESUME) and not os.path.exists(RESUME + ".onceki"))
E3.quit_ev.set()

E4 = engine.Engine()
ok, msg = E4.start()
besle(E4.worker.tracker, 3)
E4._resume_write(E4.worker.tracker.dump_state(), E4.worker.tracker.snapshot())   # tek kayıt: yedeği yok
E4.worker = None
E4.quit_ev.set()
yeni_surec()
yirt(RESUME)
E5 = engine.Engine()
s("yedeği olmayan bozuk oturum kaydı: uygulama açılır, devam önerilmez, haber verilir",
  E5.resume_info() is None and any("Oturum kaydı okunamadı" in x and "oturuma devam edilemiyor" in x for x in olaylar(E5)), olaylar(E5))

print("4) öteki yazıcılar")
ok, msg = E5.start()
besle(E5.worker.tracker, 4)
E5.last_autosave = 0.0
oto = os.path.join(kt.REPORT_DIR, "_otomatik_kayit.txt")
n = zorlandi(E5._tick1s)
s("beş dakikalık rapor kaydı diske zorlanarak yazılır", n >= 1 and os.path.exists(oto) and oku(oto, "rb").decode("utf-8").startswith("KO Takip Raporu"), n)
E5.worker = None
E5.quit_ev.set()

rd = digits.DigitReader()
sp = os.path.join(D, "rakam_sablon.dat")
n = zorlandi(lambda: digits.save(rd, sp, "1920x1080@1.00"))
s("rakam şablonları diske zorlanarak yazılır ve okunur", n >= 1 and isinstance(digits.load(sp, "1920x1080@1.00"), digits.DigitReader), n)

tr = ortak.takipci(main="Deneme")
tr.recon_dir = os.path.join(D, "saglama")
tr._recon_row("c", 742, time.time())
n = zorlandi(lambda: tr._recon_flush(time.time(), force=True))
csv = os.path.join(tr.recon_dir, os.listdir(tr.recon_dir)[0]) if os.path.isdir(tr.recon_dir) else ""
s("sağlama kaydına eklenen satırlar diske zorlanır", n >= 1 and csv and ",c,742" in oku(csv, "r"), n)

exe = b"MZ" + os.urandom(300000)


class Yanit(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


updater._open = lambda url, timeout=20: Yanit(exe)
info = {"base": "https://github.com/enginozturk28/ko_analiz", "branch": "main", "exe": "KO_Takip.exe", "release": "v9.9",
        "size": len(exe), "sha256": hashlib.sha256(exe).hexdigest()}
dl = tempfile.mkdtemp(prefix="kt_indir_")
n = zorlandi(lambda: updater.download(info, dl))
s("indirilen yeni exe diske zorlanır (yerine konduktan sonra elektrik gitse de içi boş kalmaz)",
  n >= 1 and oku(os.path.join(dl, "KO_Takip.yeni.exe")) == exe, n)
shutil.rmtree(dl, ignore_errors=True)

os.fsync = _fsync
shutil.rmtree(D, ignore_errors=True)
s.bitir()
