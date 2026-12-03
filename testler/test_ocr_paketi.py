# -*- coding: utf-8 -*-
"""5.0 — OCR bileşeni (Tesseract) exe'nin içinde gelmeyebilir: bulunur, yoksa bir kez indirilir (ocrpaket.py).

4.22'ye kadar Tesseract exe'nin içindeydi (exe'nin yaklaşık yarısı). Artık uygulama onu sırayla arar: exe'nin içindeki
paket, daha önce açılmış kopya (4.x çalıştırılmış bilgisayarlarda durur), exe'nin yanına konmuş paket; hiçbiri yoksa
indirir. İndirilen dosya, uygulamanın içinde yazılı boyut ve SHA-256 özetiyle doğrulanmadan açılmaz.

1) açma: bir kez açılır, eski kopyalar silinir, yarım kalmış kopya kullanılmaz
2) arama sırası
3) güvenlik: klasörün dışına yazmak isteyen / içinde tesseract olmayan paket açılmaz
4) indirme (yerel sunucu): doğru dosya kurulur; özeti / boyutu tutmayan, yarım kalan, bulunamayan dosya kurulmaz
5) motor: Tesseract varsa indirme yok; yoksa indirir, durumu bildirir, bitince takip başlatılabilir; hata anlaşılır"""
import os, sys, io, time, types, zipfile, hashlib, threading, http.server
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ortak
from ortak import Sayac
import ocrpaket

s = Sayac()
TMP = ortak.gecici_klasor("kt_ocrpk_")
EXE = "tesseract.exe"


def paket(ad, icerik=b"MZ sahte tesseract", ek=None, exe=True):
    """Sahte bir Tesseract paketi (zip) yazar; yolunu döndürür. ek: {zip içindeki ad: bayt}"""
    p = os.path.join(TMP, ad)
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
        if exe:
            z.writestr(EXE, icerik)
        z.writestr("libornek-1.dll", b"dll")
        z.writestr("tessdata/eng.traineddata", b"dil dosyasi " * 50)
        for k, v in (ek or {}).items():
            z.writestr(k, v)
    return p


def taban(ad):
    d = os.path.join(TMP, ad)
    os.makedirs(d, exist_ok=True)
    return d


print("1) açma")
B = taban("b1")
z1 = paket("p1.zip")
p, note = ocrpaket.extract(z1, EXE, B)
s("paket açılır: tesseract, DLL ve dil dosyası yerinde", p and os.path.isfile(p) and os.path.isfile(os.path.join(os.path.dirname(p), "tessdata", "eng.traineddata"))
  and os.path.isfile(os.path.join(os.path.dirname(p), ".tamam")) and "açıldı" in note, (p, note))
t_ilk = os.path.getmtime(p)
p2, note2 = ocrpaket.extract(z1, EXE, B)
s("aynı paket ikinci kez açılmaz (açılmış kopya kullanılır)", p2 == p and os.path.getmtime(p) == t_ilk and note2 == "açılmış kopya", (p2, note2))
s("açılmış kopya bulunur", ocrpaket.installed(EXE, B) == p)
z2 = paket("p2.zip", icerik=b"MZ yeni surum" * 3)
p3, _n = ocrpaket.extract(z2, EXE, B)
s("yeni paket açılınca eski kopya silinir (yer tutmasın)", p3 != p and os.path.isfile(p3) and not os.path.exists(os.path.dirname(p)) and len(os.listdir(B)) == 1, os.listdir(B))
yarim = os.path.join(B, "999-yarim")
os.makedirs(yarim)
open(os.path.join(yarim, EXE), "wb").close()                # '.tamam' yok: açma yarıda kalmış
gecici = os.path.join(B, "888-abc.123.tmp")
os.makedirs(gecici)
open(os.path.join(gecici, EXE), "wb").close()
open(os.path.join(gecici, ".tamam"), "w").close()
s("yarım kalmış / geçici kopya kullanılmaz", ocrpaket.installed(EXE, B) == p3, ocrpaket.installed(EXE, B))
s("hiç kopya yoksa None (klasör yoksa da)", ocrpaket.installed(EXE, taban("bos")) is None and ocrpaket.installed(EXE, os.path.join(TMP, "yok")) is None)

print("2) arama sırası")
B = taban("b2")
RES, APP = taban("res"), taban("app")
s("hiçbir şey yoksa bulunamaz", ocrpaket.find(EXE, RES, APP, B)[0] is None)
yan = paket(os.path.join("app", ocrpaket.NAME), icerik=b"MZ yandaki")
p, note = ocrpaket.find(EXE, RES, APP, B)
s("exe'nin yanına konan paket açılır (internetsiz kurulum)", p and open(p, "rb").read() == b"MZ yandaki" and "yanındaki" in note, (p, note))
os.remove(yan)
p2, note = ocrpaket.find(EXE, RES, APP, B)
s("paket silinse de açılmış kopya kullanılır (4.x çalıştırılmış bilgisayar: indirme gerekmez)", p2 == p and "daha önce" in note, (p2, note))
paket(os.path.join("res", ocrpaket.NAME), icerik=b"MZ icindeki")
p3, note = ocrpaket.find(EXE, RES, APP, B)
s("exe'nin içinde paket varsa o açılır ve geçerli olur", p3 and open(p3, "rb").read() == b"MZ icindeki" and "içinden" in note and len(os.listdir(B)) == 1, (p3, note))
s("içindeki paket ile yanındaki aynı klasördeyse (kaynak koddan çalışma) iki kez açılmaz", ocrpaket.find(EXE, RES, RES, B)[0] == p3)

print("3) güvenlik")
B = taban("b3")
for ad, uye in (("ust klasor", "../disari.txt"), ("derin", "tessdata/../../disari.txt"), ("mutlak", "/disari.txt"), ("surucu", "C:/disari.txt"),
                ("ters bolu", "..\\disari.txt")):
    z = paket("kotu_%s.zip" % ad.replace(" ", "_"), ek={uye: b"kotu"})
    p, note = ocrpaket.extract(z, EXE, B)
    s("klasörün dışına yazmak isteyen paket (%s) açılmaz" % ad, p is None and "güvensiz" in note and not os.path.exists(os.path.join(TMP, "disari.txt"))
      and not os.path.exists(os.path.join(B, "disari.txt")) and ocrpaket.installed(EXE, B) is None, (p, note))
p, note = ocrpaket.extract(paket("exesiz.zip", exe=False), EXE, B)
s("içinde tesseract olmayan paket kurulmaz", p is None and "yok" in note and ocrpaket.installed(EXE, B) is None, (p, note))
bozuk = os.path.join(TMP, "bozuk.zip")
open(bozuk, "wb").write(b"bu bir zip degil" * 100)
p, note = ocrpaket.extract(bozuk, EXE, B)
s("bozuk dosya hata vermez, kurulmaz", p is None and "açılamadı" in note, (p, note))
asil_max = ocrpaket.MAX_BYTES
ocrpaket.MAX_BYTES = 100
p, note = ocrpaket.extract(paket("buyuk.zip"), EXE, B)
ocrpaket.MAX_BYTES = asil_max
s("açılmış boyutu sınırı aşan paket açılmaz", p is None and "büyük" in note, (p, note))
s("geçici klasör bırakılmaz", not [d for d in os.listdir(B) if d.endswith(".tmp")], os.listdir(B))

print("4) indirme (yerel sunucu)")
VERI = open(paket("sunucu.zip", icerik=b"MZ indirilen" * 2000), "rb").read()
durum = {"govde": VERI, "kod": 200, "yavas": False, "istek": 0}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        durum["istek"] += 1
        if durum["kod"] != 200:
            self.send_error(durum["kod"])
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(durum["govde"])))
        self.end_headers()
        for i in range(0, len(durum["govde"]), 4096):
            try:
                self.wfile.write(durum["govde"][i:i + 4096])
                if durum["yavas"]:
                    time.sleep(0.01)
            except OSError:
                return

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/tesseract.zip" % srv.server_address[1]
PK = {"url": URL, "sha256": hashlib.sha256(VERI).hexdigest(), "size": len(VERI)}
B = taban("b4")
ilerleme = []
p = ocrpaket.download(EXE, progress=lambda g, t: ilerleme.append((g, t)), base=B, package=PK)
s("doğru dosya indirilir, doğrulanır ve kurulur", p and os.path.isfile(p) and ocrpaket.installed(EXE, B) == p, p)
s("ilerleme bildirilir (son bildirim: tamamı)", ilerleme and ilerleme[-1] == (len(VERI), len(VERI)), ilerleme[-2:])
s("indirilen zip silinir (yalnızca açılmış kopya kalır)", not os.path.exists(os.path.join(B, "indirilen.zip.tmp")) and len(os.listdir(B)) == 1, os.listdir(B))


def dene(pk, **kw):
    b = taban("b4_%d" % len(os.listdir(TMP)))
    try:
        ocrpaket.download(EXE, base=b, package=pk, timeout=5, **kw)
        return "kuruldu", b
    except ocrpaket.PackageError as e:
        return str(e), b


m, b = dene(dict(PK, sha256="0" * 64))
s("özeti tutmayan dosya kurulmaz", "SHA-256" in m and ocrpaket.installed(EXE, b) is None and not os.listdir(b), (m, os.listdir(b)))
m, b = dene(dict(PK, size=len(VERI) + 10))
s("boyutu tutmayan (yarım kalmış) dosya kurulmaz", "boyutu tutmuyor" in m and not os.listdir(b), m)
m, b = dene(dict(PK, size=len(VERI) - 10))
s("beklenenden büyük dosya kurulmaz (indirme yarıda kesilir)", "büyük" in m and not os.listdir(b), m)
durum["kod"] = 404
m, b = dene(PK)
s("sunucuda bulunamayan dosya: anlaşılır hata", "indirilemedi" in m and "404" in m and not os.listdir(b), m)
durum["kod"] = 200
m, b = dene(dict(PK, url="http://127.0.0.1:9/yok.zip"))
s("sunucuya ulaşılamıyor: anlaşılır hata", "indirilemedi" in m and not os.listdir(b), m)
buyuk = os.urandom(3 * 1024 * 1024)                         # (iptal, parçalar arasında denetlenir: dosya birkaç parça olmalı)
durum.update(govde=buyuk, yavas=True)
say = {"n": 0}
m, b = dene({"url": URL, "sha256": hashlib.sha256(buyuk).hexdigest(), "size": len(buyuk)},
            cancel=lambda: say.__setitem__("n", say["n"] + 1) or say["n"] > 2)
durum.update(govde=VERI, yavas=False)
s("iptal edilen indirme kurulmaz, yarım dosya silinir", "iptal" in m and not os.listdir(b), m)
m, b = dene({"url": "", "sha256": "", "size": 0})
s("adres tanımlı değilse indirme denenmez", "tanımlı değil" in m and not ocrpaket.can_download({"url": URL, "sha256": "kisa", "size": 5}), m)
P = ocrpaket.PACKAGE
s("uygulamadaki paket tanımı tutarlı (boş = henüz yayınlanmadı; doluysa GitHub Releases adresi, 64 haneli özet, boyut)",
  (not P["url"] and not P["sha256"] and not P["size"]) or (P["url"].startswith("https://github.com/") and "/releases/download/" in P["url"]
                                                           and len(P["sha256"]) == 64 and P["size"] > 1000000), P)

print("5) motor")
import core, engine
olaylar = []
asil = (core.tesseract_version, core.tesseract_setup, dict(core.TESS_INFO), ocrpaket.download, dict(ocrpaket.PACKAGE))
var = {"tess": False, "indir": "ok", "kurulum": 0}
core.tesseract_version = lambda: "5.4" if var["tess"] else None


def sahte_kurulum():
    var["kurulum"] += 1
    core.TESS_INFO["path"] = "X:\\tesseract.exe" if var["tess"] else ""
    return core.TESS_INFO["path"]


def sahte_indir(exe_name, progress=None, cancel=None, **kw):
    if progress:
        progress(30 * 1048576, 60 * 1048576)
    time.sleep(0.05)
    if var["indir"] != "ok":
        raise ocrpaket.PackageError(var["indir"])
    var["tess"] = True
    return "X:\\tesseract.exe"


core.tesseract_setup, ocrpaket.download = sahte_kurulum, sahte_indir


def motor():
    return types.SimpleNamespace(ocr={"state": "ok" if core.TESS_INFO["path"] else "yok", "label": "", "busy": False, "pct": 0},
                                 event=lambda t, k="info", shot=None: olaylar.append((t, k)), quit_ev=threading.Event())


def bekle(m, sn=3.0):
    t0 = time.time()
    while m.ocr["busy"] and time.time() - t0 < sn:
        time.sleep(0.02)


core.TESS_INFO["path"] = "X:\\tesseract.exe"
m = motor()
s("Tesseract varsa hiçbir şey indirilmez", engine.Engine.ocr_ensure(m) is False and m.ocr["state"] == "ok" and not olaylar)
core.TESS_INFO["path"] = ""
ocrpaket.PACKAGE.update(url="", sha256="", size=0)
m = motor()
r = engine.Engine.ocr_ensure(m)
s("Tesseract yok, indirme adresi de yok: ne yapılacağı söylenir (paketi exe'nin yanına koy)", r is False and m.ocr["state"] == "yok"
  and ocrpaket.NAME in m.ocr["label"] and "Yeniden dene" in m.ocr["label"], m.ocr)
ocrpaket.PACKAGE.update(url="https://github.com/x/y/releases/download/t/tesseract.zip", sha256="a" * 64, size=60 * 1048576)
m = motor()
r = engine.Engine.ocr_ensure(m)
s("Tesseract yok: indirme başlar, durum 'indiriliyor'", r is True and m.ocr["busy"] and m.ocr["state"] == "indiriliyor" and "60 MB" in m.ocr["label"], m.ocr)
s("indirme sürerken yeniden istenirse ikinci indirme başlamaz", engine.Engine.ocr_ensure(m) is True)
bekle(m)
s("indirme bitince Tesseract bağlanır, durum 'ok', kullanıcıya haber verilir", m.ocr["state"] == "ok" and not m.ocr["busy"] and var["kurulum"] >= 1
  and any("indirildi ve kuruldu" in t for t, _k in olaylar), (m.ocr, olaylar))
var.update(tess=False, indir="sunucuya ulaşılamadı (zaman aşımı)")
core.TESS_INFO["path"] = ""
olaylar.clear()
m = motor()
engine.Engine.ocr_ensure(m)
bekle(m)
s("indirilemezse: durum 'hata', neden ve çare yazılır, uyarı düşer", m.ocr["state"] == "hata" and "zaman aşımı" in m.ocr["label"]
  and ocrpaket.NAME in m.ocr["label"] and any(k == "warn" for _t, k in olaylar), (m.ocr, olaylar))
var["indir"] = "ok"
r = engine.Engine.ocr_ensure(m, manual=True)
bekle(m)
s("'Yeniden dene': indirme yeniden denenir ve kurulur", r is True and m.ocr["state"] == "ok", m.ocr)
var["tess"] = False
core.TESS_INFO["path"] = ""
m = motor()
var["tess"] = True                                           # kullanıcı paketi exe'nin yanına koydu / Tesseract'ı kurdu
olaylar.clear()
r = engine.Engine.ocr_ensure(m, manual=True)
s("'Yeniden dene': Tesseract bu arada bulunabiliyorsa indirmeden bağlanır", r is False and m.ocr["state"] == "ok" and any("bulundu" in t for t, _k in olaylar), (r, m.ocr, olaylar))
core.tesseract_version, core.tesseract_setup, ocrpaket.download = asil[0], asil[1], asil[3]
core.TESS_INFO.update(asil[2])
ocrpaket.PACKAGE.update(asil[4])
srv.shutdown()

print("6) paketin üretilmesi (yayinla.py; hiçbir şey yüklenmez)")
import shutil
argv0, sys.argv = sys.argv, ["yayinla.py"]
import yayinla
sys.argv = argv0
T1 = taban("tess_kurulu")
os.makedirs(os.path.join(T1, "tessdata", "configs"))
for ad, veri in (("tesseract.exe", b"MZ" + b"x" * 5000), ("libz.dll", b"z" * 3000), ("liba.dll", b"a" * 3000), ("unins000.dat", b"kaldirici"),
                 ("tessdata/eng.traineddata", b"dil" * 9000), ("tessdata/tur.traineddata", b"baska dil" * 100), ("tessdata/configs/digits", b"ayar")):
    open(os.path.join(T1, *ad.split("/")), "wb").write(veri)
adlar = [n for _p, n in yayinla.tess_files(T1)]
s("pakete yalnızca gereken dosyalar girer: tesseract, DLL'ler, İngilizce dil dosyası, ayarlar (sıralı)",
  adlar == ["liba.dll", "libz.dll", "tessdata/configs/digits", "tessdata/eng.traineddata", "tesseract.exe"], adlar)
z_a, z_b = os.path.join(TMP, "ur_a", "tesseract.zip"), os.path.join(TMP, "ur_b", "tesseract.zip")
r_a = yayinla.build_tess_zip(T1, z_a)
os.utime(os.path.join(T1, "libz.dll"), (1700000000, 1700000000))        # dosya tarihleri değişse de paket aynı kalmalı
r_b = yayinla.build_tess_zip(T1, z_b)
s("paket yeniden üretilebilir: iki üretim bayt bayt aynı (boyut ve SHA-256)", r_a == r_b and open(z_a, "rb").read() == open(z_b, "rb").read()
  and r_a[1] == hashlib.sha256(open(z_a, "rb").read()).hexdigest(), (r_a, r_b))
pp, note = ocrpaket.extract(z_a, EXE, taban("b6"))
s("üretilen paket uygulamanın açtığı biçimdedir", pp and os.path.isfile(os.path.join(os.path.dirname(pp), "tessdata", "eng.traineddata"))
  and os.path.isfile(os.path.join(os.path.dirname(pp), "tessdata", "configs", "digits")), (pp, note))
H0 = yayinla.HERE
yayinla.HERE = taban("depo")
shutil.copy2(os.path.join(H0, "ocrpaket.py"), os.path.join(yayinla.HERE, "ocrpaket.py"))
ilk = yayinla.read_package()
yayinla.write_package("https://github.com/x/y/releases/download/tesseract-5.4.0/tesseract.zip", "ab" * 32, 59694683)
yeni = yayinla.read_package()
s("paketin adresi / özeti / boyutu ocrpaket.py'ye yazılır ve geri okunur", yeni == {"url": "https://github.com/x/y/releases/download/tesseract-5.4.0/tesseract.zip",
                                                                                     "sha256": "ab" * 32, "size": 59694683} and set(ilk) == set(yeni), (ilk, yeni))
kaynak = open(os.path.join(yayinla.HERE, "ocrpaket.py"), encoding="utf-8").read()
import ast
ast.parse(kaynak)
s("... dosyanın geri kalanı bozulmaz (tek satır değişir, sözdizimi geçerli)", kaynak.count("PACKAGE = {") == 1
  and len(kaynak.splitlines()) == len(open(os.path.join(H0, "ocrpaket.py"), encoding="utf-8").read().splitlines()))
ck = open(os.path.join(H0, "core.py"), encoding="utf-8").read()
ck = yayinla.BUILD_RE.sub('BUILD = "5.0 deneme 9"', ck, count=1)
io.open(os.path.join(yayinla.HERE, "core.py"), "w", encoding="utf-8", newline="").write(ck)
yayinla.write_version("5.0")
ck = open(os.path.join(yayinla.HERE, "core.py"), encoding="utf-8").read()
s("sürüm yazılırken deneme derlemesinin etiketi boşaltılır (yayınlanan sürümde 'deneme' yazmaz)",
  yayinla.read_version() == "5.0" and 'BUILD = ""' in ck.splitlines() and "deneme 9" not in ck, yayinla.read_version())
yayinla.HERE = H0
s("depodaki ocrpaket.py'ye ve core.py'ye dokunulmadı", yayinla.read_package() == dict(ocrpaket.PACKAGE) and yayinla.read_version() == core.VERSION,
  (yayinla.read_package(), yayinla.read_version()))
s.bitir()
