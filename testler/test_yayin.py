# -*- coding: utf-8 -*-
"""Yayın düzeni (4.19): exe GitHub Releases'te, duyuru surum.json'da; version.json + depodaki exe köprü sürümde donar.

İki taraf birlikte sınanır, GitHub'a HİÇ dokunmadan:
  A) yayinla.py — geçici bir depo kopyasında, yerel bir 'uzak depo' ve TAKLİT bir gh ile (KT_GH) uçtan uca:
     köprü sürüm, sonraki sürüm, yarıda kalan yayının sürdürülmesi, sıralama ('önce dosya, en son duyuru').
  B) updater.py — taklit sunucuyla: surum.json öncelikli, exe Releases adresinden, eski düzen (version.json + LFS)."""
import os, io, sys, json, shutil, hashlib, tempfile, subprocess
sys.dont_write_bytecode = True
KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KOK)
sys.path.insert(0, os.path.join(KOK, "testler"))
from ortak import Sayac
import updater

s = Sayac()
GH = "https://github.com/enginozturk28/ko_analiz"

# ====================================================================== A) yayinla.py (kum havuzu)
print("A) yayın betiği: geçici depo + yerel uzak depo + taklit gh")
TMP = tempfile.mkdtemp(prefix="kt_yayin_")
WORK, REMOTE, GHDIR = os.path.join(TMP, "calisma"), os.path.join(TMP, "uzak.git"), os.path.join(TMP, "gh")
os.makedirs(WORK)
os.makedirs(GHDIR)
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", GIT_TERMINAL_PROMPT="0",
           GIT_CONFIG_GLOBAL=os.path.join(TMP, "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
open(ENV["GIT_CONFIG_GLOBAL"], "w").close()

# Taklit gh: 'release view / create / upload' komutlarını bir klasörde tutar; her çağrıyı günlüğe yazar.
STUB = os.path.join(TMP, "gh_taklit.py")
with open(STUB, "w", encoding="utf-8") as f:
    f.write('''# -*- coding: utf-8 -*-
import os, sys, json, shutil, hashlib
D = os.environ["KT_GH_DIR"]
a = sys.argv[1:]
with open(os.path.join(D, "cagrilar.txt"), "a", encoding="utf-8") as f:
    f.write(" ".join(a[:3]) + "\\n")
if os.environ.get("KT_GH_BOZ") and a[:2] == ["release", os.environ["KT_GH_BOZ"]]:
    print("taklit hata: baglanti koptu")
    sys.exit(1)
if a[:2] == ["release", "view"]:
    p = os.path.join(D, a[2])
    if not os.path.isdir(p):
        print("release not found")
        sys.exit(1)
    assets = []
    for n in sorted(os.listdir(p)):
        if n.endswith(".txt"):
            continue
        raw = open(os.path.join(p, n), "rb").read()
        assets.append({"name": n, "size": len(raw), "digest": "sha256:" + hashlib.sha256(raw).hexdigest()})
    print(json.dumps({"assets": assets, "isDraft": False, "tagName": a[2]}))
elif a[:2] in (["release", "create"], ["release", "upload"]):
    p = os.path.join(D, a[2])
    os.makedirs(p, exist_ok=True)
    shutil.copy2(a[3], os.path.join(p, os.path.basename(a[3])))
    if a[1] == "create":
        with open(os.path.join(p, "hedef.txt"), "w") as f:
            f.write(a[a.index("--target") + 1])
else:
    print("taklit gh: bilinmeyen komut", a)
    sys.exit(2)
''')
ENV["KT_GH"] = json.dumps([sys.executable, STUB])
ENV["KT_GH_DIR"] = GHDIR


def sh(*cmd, cwd=WORK, env=None):
    r = subprocess.run(list(cmd), cwd=cwd, env=env or ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       universal_newlines=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout


def yayinla(*args, **env_extra):
    return sh(sys.executable, os.path.join(WORK, "yayinla.py"), *args, "--evet", "--test-yok", "--derleme-yok", "--fiyat-yok",
              "--iz", "Co-Authored-By: Deneme <deneme@ornek.invalid>", env=dict(ENV, **env_extra))


def exe_yaz(icerik):
    with open(os.path.join(WORK, "KO_Takip.exe"), "wb") as f:
        f.write(b"MZ" + icerik)
    return hashlib.sha256(b"MZ" + icerik).hexdigest(), len(icerik) + 2


def oku(name, where=WORK):
    try:
        return json.load(open(os.path.join(where, name), encoding="utf-8"))
    except (OSError, ValueError):
        return None


def uzakta(path):
    """Uzak depodaki main dalında dosyanın içeriği (bayt) ya da None."""
    r = subprocess.run(["git", "--git-dir", REMOTE, "show", "main:" + path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=ENV)
    return r.stdout if r.returncode == 0 else None


def cagrilar():
    p = os.path.join(GHDIR, "cagrilar.txt")
    return open(p, encoding="utf-8").read().split("\n") if os.path.exists(p) else []


# --- kurulum: 4.18 yayındayken (version.json + depoda exe) ---
shutil.copy2(os.path.join(KOK, "yayinla.py"), WORK)
with open(os.path.join(WORK, "core.py"), "w", encoding="utf-8") as f:
    f.write('VERSION = "4.18"\n')
with open(os.path.join(WORK, ".gitignore"), "w") as f:
    f.write("ko_takip.json\nRaporlar/\n")
h418, n418 = exe_yaz(b"dort-on-sekiz" * 50)
with open(os.path.join(WORK, "version.json"), "w", encoding="utf-8") as f:
    json.dump({"version": "4.18", "exe": "KO_Takip.exe", "size": n418, "sha256": h418, "notes": "eski"}, f)
sh("git", "init", "-q", "--bare", "-b", "main", REMOTE, cwd=TMP)
sh("git", "init", "-q", "-b", "main")
sh("git", "config", "user.name", "Deneme")
sh("git", "config", "user.email", "deneme@ornek.invalid")
sh("git", "remote", "add", "origin", REMOTE)
sh("git", "add", "-A")
sh("git", "commit", "-q", "-m", "v4.18")
sh("git", "push", "-q", "-u", "origin", "main")
s("kurulum: uzak depoda 4.18 (version.json + exe)", (oku("version.json") or {}).get("version") == "4.18" and uzakta("KO_Takip.exe") is not None)

# --- 1) köprü sürüm 4.19, yükleme sırasında bağlantı kopuyor ---
print("1) köprü sürüm (4.19): yükleme yarıda kalır, sonra aynı komutla sürer")
with open(os.path.join(WORK, "core.py"), "w", encoding="utf-8") as f:
    f.write('VERSION = "4.19"\n# kaynak değişikliği\n')
with open(os.path.join(WORK, "ko_takip.json"), "w") as f:
    f.write('{"tg_token": "gizli"}')                         # kişisel dosya: depoya girmemeli
h419, n419 = exe_yaz(b"dort-on-dokuz" * 60)
code, out = yayinla("--surum", "4.19", "--not", "köprü sürüm notu", "--kopru", KT_GH_BOZ="create")
s("yükleme başarısız olunca betik hata ile durur", code != 0 and "Yayınlandı" not in out, out[-300:])
s("yarıda kalan yayında DUYURU YOK: uzakta surum.json yok", uzakta("surum.json") is None)
v = json.loads(uzakta("version.json") or b"{}")
s("köprü: uzaktaki version.json 4.19 oldu (eski uygulamalar güncellenebilir)", v.get("version") == "4.19" and v.get("sha256") == h419 and "release" not in v, v)
s("köprü: uzaktaki exe 4.19'un exe'si", hashlib.sha256(uzakta("KO_Takip.exe") or b"").hexdigest() == h419)
s("kişisel dosya depoya girmedi", uzakta("ko_takip.json") is None)
code, out = yayinla("--surum", "4.19", "--not", "köprü sürüm notu", "--kopru")
s("aynı komut kaldığı yerden sürer ve tamamlar", code == 0 and "Yayınlandı: v4.19" in out, out[-400:])
m = json.loads(uzakta("surum.json") or b"{}")
s("duyuru: uzaktaki surum.json 4.19, etiket v4.19, özet ve boyut exe ile aynı",
  m.get("version") == "4.19" and m.get("release") == "v4.19" and m.get("sha256") == h419 and m.get("size") == n419 and m.get("notes") == "köprü sürüm notu", m)
rel = os.path.join(GHDIR, "v4.19", "KO_Takip.exe")
s("GitHub Releases'e yüklenen dosya aynı exe", os.path.exists(rel) and hashlib.sha256(open(rel, "rb").read()).hexdigest() == h419)
_, log = sh("git", "log", "--format=%s%n%b", "-4")
s("commit iletileri: 'v4.19: not' ve 'v4.19 yayın bilgisi'; imza satırı eklendi",
  "v4.19: köprü sürüm notu" in log and "v4.19 yayın bilgisi (surum.json)" in log and log.count("Co-Authored-By: Deneme") >= 2, log[:400])
_, st = sh("git", "status", "--porcelain")
s("çalışma ağacı temiz, yerel ile uzak aynı", st.strip() == "" and sh("git", "rev-parse", "HEAD")[1] == sh("git", "rev-parse", "origin/main")[1], st)

# --- 2) sonraki sürüm 4.20: version.json ve depodaki exe DONMUŞ kalır ---
print("2) sonraki sürüm (4.20): yalnızca Releases + surum.json")
with open(os.path.join(WORK, "core.py"), "w", encoding="utf-8") as f:
    f.write('VERSION = "4.20"\n# yeni kaynak\n')
h420, n420 = exe_yaz(b"dort-yirmi" * 70)
before = len(cagrilar())
code, out = yayinla("--surum", "4.20", "--not", "yirmi")
s("4.20 yayınlandı", code == 0 and "Yayınlandı: v4.20" in out, out[-400:])
m = json.loads(uzakta("surum.json") or b"{}")
s("surum.json 4.20: etiket v4.20, özet yeni exe'nin", m.get("version") == "4.20" and m.get("release") == "v4.20" and m.get("sha256") == h420 and m.get("size") == n420, m)
v = json.loads(uzakta("version.json") or b"{}")
s("version.json 4.19'da kaldı (eski uygulamaların köprüsü)", v.get("version") == "4.19" and v.get("sha256") == h419, v)
s("depodaki exe 4.19'un exe'si olarak kaldı (silinmedi, değişmedi)", hashlib.sha256(uzakta("KO_Takip.exe") or b"").hexdigest() == h419)
rel = os.path.join(GHDIR, "v4.20", "KO_Takip.exe")
s("yeni exe GitHub Releases'te", os.path.exists(rel) and hashlib.sha256(open(rel, "rb").read()).hexdigest() == h420)
hedef = open(os.path.join(GHDIR, "v4.20", "hedef.txt")).read().strip()
_, ust = sh("git", "rev-parse", "HEAD~1")
s("etiket, kaynağın commit'ini gösterir (duyuru commit'inden bir önceki)", hedef == ust.strip(), (hedef, ust))
_, files = sh("git", "show", "--stat", "--format=", "HEAD")
s("duyuru commit'inde yalnızca surum.json var", "surum.json" in files and "core.py" not in files and "KO_Takip.exe" not in files, files)
_, st = sh("git", "status", "--porcelain")
s("klasördeki yeni exe 'değişmiş' görünür ama commit'lenmedi", st.strip() == "M KO_Takip.exe", st)

# --- 3) aynı sürümü yeniden çalıştırmak hiçbir şeyi bozmaz ---
print("3) yeniden çalıştırma ve hatalı kullanım")
head = sh("git", "rev-parse", "HEAD")[1]
before = len(cagrilar())
code, out = yayinla("--surum", "4.20", "--not", "yirmi")
s("aynı sürüm + aynı exe: yeni commit yok, yeniden yükleme yok", code == 0 and sh("git", "rev-parse", "HEAD")[1] == head
  and not any(c.startswith(("release create", "release upload")) for c in cagrilar()[before:]), (out[-300:], cagrilar()[before:]))
exe_yaz(b"baska-derleme" * 70)
code, out = yayinla("--surum", "4.20", "--not", "yirmi")
s("aynı sürüm numarası + BAŞKA exe reddedilir", code != 0 and "büyük değil" in out, out[-200:])
code, out = yayinla("--surum", "4.19", "--not", "geri")
s("eski sürüm numarası reddedilir", code != 0 and "büyük değil" in out, out[-200:])
exe_yaz(b"dort-yirmi" * 70)

# --- 4) sadece kod ---
print("4) sadece kod: sürüm ve exe değişmez")
with open(os.path.join(WORK, "notlar.txt"), "w") as f:
    f.write("kod\n")
code, out = sh(sys.executable, os.path.join(WORK, "yayinla.py"), "--sadece-kod", "--not", "ufak", "--evet", "--fiyat-yok")
s("kod gönderildi", code == 0 and uzakta("notlar.txt") is not None, out[-300:])
m, v = json.loads(uzakta("surum.json") or b"{}"), json.loads(uzakta("version.json") or b"{}")
s("sürüm dosyaları ve depodaki exe değişmedi", m.get("version") == "4.20" and v.get("version") == "4.19"
  and hashlib.sha256(uzakta("KO_Takip.exe") or b"").hexdigest() == h419, (m.get("version"), v.get("version")))

# --- 5) kişisel dosyaların yan kopyaları (4.19.1: '<dosya>.onceki' / '.bozuk' / '.tmp') ---
print("5) kişisel dosyaların yedek kopyaları depoya giremez")
for yan in ("ko_takip.json.onceki", "gecmis.json.bozuk", "oturum_devam.dat.tmp"):
    with open(os.path.join(WORK, yan), "w") as f:              # (bu denemede .gitignore'da YOK: betiğin kendi denetimi sınanır)
        f.write('{"tg_token": "gizli"}')
    code, out = sh(sys.executable, os.path.join(WORK, "yayinla.py"), "--sadece-kod", "--not", "yan dosya", "--evet", "--fiyat-yok")
    s("%s: betik durur, dosya uzak depoya gitmez" % yan, code != 0 and "kişisel dosyalar" in out and uzakta(yan) is None, out[-200:])
    os.remove(os.path.join(WORK, yan))
gi = open(os.path.join(KOK, ".gitignore"), encoding="utf-8").read().split("\n")
s("gerçek .gitignore yan kopyaları yok sayıyor (*.onceki, *.bozuk, *.tmp)", all(x in gi for x in ("*.onceki", "*.bozuk", "*.tmp")))

# ====================================================================== B) updater.py (taklit sunucu)
print("B) uygulama tarafı: sürüm bilgisi ve indirme adresi")
exe19, exe20 = b"MZ" + b"x19" * 5000, b"MZ" + b"x20" * 6000
man19 = {"version": "4.19", "exe": "KO_Takip.exe", "size": len(exe19), "sha256": hashlib.sha256(exe19).hexdigest(), "notes": "köprü"}
man20 = dict(version="4.20", exe="KO_Takip.exe", size=len(exe20), sha256=hashlib.sha256(exe20).hexdigest(), notes="yeni", release="v4.20")
RAW = "https://raw.githubusercontent.com/enginozturk28/ko_analiz/main/"
site, seen = {}, []


class Resp(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def fake_open(url, timeout=20):
    seen.append(url)
    base = url.split("?")[0]
    if base in site:
        return Resp(site[base])
    raise updater.urllib.error.HTTPError(url, 404, "yok", {}, None)


updater._open = fake_open
u = updater.release_url(GH, "v4.20", "KO_Takip.exe")
s("Releases adresi depo adresinden kurulur", u == GH + "/releases/download/v4.20/KO_Takip.exe", u)
s("geçersiz etiket / GitHub dışı depo: Releases adresi yok",
  updater.release_url(GH, "../x", "KO_Takip.exe") is None and updater.release_url(GH, "", "KO_Takip.exe") is None
  and updater.release_url("https://git.ornek.com/kisi/depo", "v1", "KO_Takip.exe") is None
  and updater.release_url(GH, "https://kotu.ornek/x.exe", "KO_Takip.exe") is None)

# yeni düzen: surum.json 4.20 (Releases), version.json 4.19 (köprü, LFS)
site.update({RAW + "surum.json": json.dumps(man20).encode(), RAW + "version.json": json.dumps(man19).encode(),
             GH + "/releases/download/v4.20/KO_Takip.exe": exe20,
             "https://media.githubusercontent.com/media/enginozturk28/ko_analiz/main/KO_Takip.exe": exe19})
r = updater.check({}, "4.19")
s("4.19 uygulaması surum.json'u okur ve 4.20'yi görür", r.get("ok") and r["available"] and r["version"] == "4.20" and r["release"] == "v4.20"
  and r["manifest"] == "surum.json", r)
d = tempfile.mkdtemp(prefix="kt_gunc_")
del seen[:]
p = updater.download(r, d)
s("exe GitHub Releases adresinden indirildi ve özeti doğrulandı", open(p, "rb").read() == exe20
  and seen == [GH + "/releases/download/v4.20/KO_Takip.exe"], seen)
s("4.20 uygulaması güncelleme görmez", updater.check({}, "4.20").get("available") is False)

# Releases'teki dosya bozuksa kurulmaz; depodaki (köprü) exe'ye DÜŞÜLMEZ (o başka sürümdür)
site[GH + "/releases/download/v4.20/KO_Takip.exe"] = b"MZ" + b"bozuk" * 100
try:
    updater.download(r, d)
    ok = False
except updater.UpdateError as e:
    ok = "tutmuyor" in str(e)
s("Releases'teki dosya özeti tutmuyorsa kurulmaz", ok)
del site[GH + "/releases/download/v4.20/KO_Takip.exe"]
del seen[:]
try:
    updater.download(r, d)
    ok = False
except updater.UpdateError as e:
    ok = "indirilemedi" in str(e) and not any("media.githubusercontent" in x for x in seen)
s("Releases'te dosya yoksa: 'indirilemedi' (depodaki eski exe denenmez)", ok, seen)

# surum.json'da sahte bir adres / etiket olsa da başka siteden indirilmez
site[RAW + "surum.json"] = json.dumps(dict(man20, release="https://kotu.ornek/x", url="https://kotu.ornek/x.exe")).encode()
r = updater.check({}, "4.19")
s("geçersiz etiket yok sayılır; indirme adresleri yalnızca depoya aittir", r.get("release") == ""
  and all(x.startswith(("https://media.githubusercontent.com/media/enginozturk28/ko_analiz/", "https://github.com/enginozturk28/ko_analiz/",
                        "https://raw.githubusercontent.com/enginozturk28/ko_analiz/")) for x in updater.exe_urls(r)), updater.exe_urls(r))

# eski düzen (surum.json yok): version.json + LFS — 4.18'e kadarki depolar ve başka depolar
del site[RAW + "surum.json"]
r = updater.check({}, "4.18")
s("surum.json yoksa version.json okunur (eski düzen)", r.get("ok") and r["version"] == "4.19" and r["manifest"] == "version.json" and r["release"] == "", r)
p = updater.download(r, d)
s("eski düzende exe depodan (LFS) iner", open(p, "rb").read() == exe19)

shutil.rmtree(TMP, ignore_errors=True)
shutil.rmtree(d, ignore_errors=True)
s.bitir()
