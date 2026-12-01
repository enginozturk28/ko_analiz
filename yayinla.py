# -*- coding: utf-8 -*-
"""KO Takip — derleme ve yayınlama (yazarın bilgisayarında; Python, Git, GitHub CLI (gh) ve kurulu Tesseract gerekir).

    python yayinla.py --surum 4.20 --not "kısa not" --evet     yeni sürüm: derle + GitHub Releases + surum.json + push
    python yayinla.py --sadece-derle                            yalnızca KO_Takip.exe'yi oluştur (yayınlamaz)
    python yayinla.py --sadece-kod --not "..." --evet           yalnızca kaynak kodu gönder (exe/sürüm değişmez)

Tek dosyadır: 4.9'a kadar ayrı duran Yayinla.bat ve Exe_Olustur.bat'ın işini de yapar (genellikle Claude çalıştırır).

Yayın düzeni (4.19'dan itibaren)
  Exe artık deponun içinde (Git LFS) DEĞİL, GitHub Releases'te durur: LFS'in aylık 10 GiB indirme kotası dolunca ay
  sonuna kadar kimse güncelleyemiyor, eski exe'ler de depodan silinemiyordu; Releases'te boyut / indirme sınırı yok.
  Sıra, yarım kalan bir yayının kimseyi bozuk bir güncellemeye götürmeyeceği şekildedir ("önce dosya, en son duyuru"):
    1) kaynak + fiyat listesi commit'lenir ve gönderilir            (uygulamalar henüz hiçbir şey görmez)
    2) exe, v<sürüm> etiketiyle GitHub Releases'e yüklenir, boyutu doğrulanır
    3) surum.json (sürüm, boyut, SHA-256, etiket) yazılır, commit'lenir, gönderilir   (DUYURU: uygulamalar yeni sürümü görür)
  Her adım yeniden çalıştırılabilir: yarıda kalan yayın aynı komutla (--derleme-yok ekleyerek) kaldığı yerden sürer.

  version.json ve depodaki KO_Takip.exe 4.18'e kadarki uygulamaların baktığı yerdir; 4.19'da DONAR (köprü sürüm):
  eski uygulamalar oradan 4.19'a güncellenir, 4.19 da sonrakileri surum.json'dan görür. Köprü sürüm --kopru ile
  yayınlanır (version.json + depodaki exe de güncellenir); sonraki sürümlerde bu ikisine dokunulmaz (yalnızca fiyat
  listesi bilgisi güncellenir).

Depoya GİRMEYENLER (.gitignore): ko_takip.json (Telegram token'ı burada!), durum.json, gecmis.json,
esyalar.json, oturum_devam.dat, rakam_sablon.dat, Raporlar\\ ve hata kayıtları; bunların '.onceki' / '.bozuk' / '.tmp'
kopyaları da (4.19.1: dayanıklı yazım). Bunlar kişisel veridir.

Derlemeden ve yayından önce hızlı testler çalışır (testler/calistir.py --hizli, ~1 dk); biri geçmezse durulur.

Seçenekler:  --sadece-derle  --sadece-kod  --derleme-yok  --surum 4.3  --not "metin"  --evet  --depo ADRES  --push-yok
             --kopru (köprü sürüm: version.json ve depodaki exe de güncellenir)
             --iz "satır" (commit iletilerinin sonuna eklenecek satır, ör. Co-Authored-By)
             --fiyat-yok (fiyat listesini bu yayında güncelleme)  --test-yok (testleri atla)"""
import os, re, sys, json, glob, shutil, hashlib, subprocess, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_URL = "https://github.com/enginozturk28/ko_analiz.git"
BRANCH = "main"
EXE = "KO_Takip.exe"
VERSION_FILE = "version.json"         # 4.18'e kadarki uygulamaların sürüm bilgisi (4.19'da donar)
MANIFEST_FILE = "surum.json"          # 4.19+: asıl sürüm bilgisi (exe GitHub Releases'te: "release" = etiket)
PERSONAL = ("ko_takip.json", "durum.json", "gecmis.json", "esyalar.json", "oturum_devam.dat", "rakam_sablon.dat", "Raporlar")
# kişisel dosyaların yan kopyaları (safeio: bir önceki sürüm / bozuk dosya / yazım sırasındaki geçici dosya).
# 'ko_takip.json.onceki' içinde de Telegram token'ı vardır.
PERSONAL_SUFFIX = (".onceki", ".bozuk", ".tmp")
ARGS = sys.argv[1:]
YES = "--evet" in ARGS


def opt(name, default=None):
    if name in ARGS and ARGS.index(name) + 1 < len(ARGS):
        return ARGS[ARGS.index(name) + 1]
    return default


def say(text=""):
    try:
        print(text, flush=True)
    except UnicodeEncodeError:                      # eski konsol kod sayfası
        print(text.encode("ascii", "replace").decode("ascii"), flush=True)


def ask(prompt, default=""):
    if YES:
        return default
    try:
        v = input("%s%s: " % (prompt, " [%s]" % default if default else "")).strip()
    except EOFError:
        v = ""
    return v or default


def die(text):
    say("")
    say("HATA: " + text)
    sys.exit(1)


def run(cmd, check=True, quiet=False, env=None):
    r = subprocess.run(cmd, cwd=HERE, env=env, stdout=subprocess.PIPE if quiet else None,
                       stderr=subprocess.STDOUT if quiet else None, universal_newlines=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        if quiet and r.stdout:
            say(r.stdout.strip())
        die("komut başarısız: %s" % " ".join(cmd))
    return r


def git(*a, **kw):
    return run(["git"] + list(a), **kw)


def git_out(*a):
    r = subprocess.run(["git"] + list(a), cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True,
                       encoding="utf-8", errors="replace")
    return r.stdout.strip() if r.returncode == 0 else ""


# ------------------------------------------------------------------ GitHub CLI
def gh_cmd():
    """gh komutu (liste) ya da None. KT_GH ortam değişkeni (JSON listesi) testlerde taklit bir gh kullanmak içindir."""
    if os.environ.get("KT_GH"):
        return list(json.loads(os.environ["KT_GH"]))
    p = shutil.which("gh")
    return [p] if p else None


def repo_slug():
    """'sahip/depo' (GitHub CLI'nin --repo değeri)."""
    url = opt("--depo", REPO_URL)
    m = re.search(r"github\.com[/:]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return m.group(1) if m else ""


def gh(*a, check=True):
    """gh komutunu çalıştırır; dönüş: (çıkış kodu, çıktı metni)."""
    cmd = gh_cmd()
    if not cmd:
        die("GitHub CLI (gh) bulunamadı. https://cli.github.com adresinden kur ve 'gh auth login' ile oturum aç.")
    full = cmd + list(a) + (["--repo", repo_slug()] if repo_slug() else [])
    r = subprocess.run(full, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        say((r.stdout or "").strip())
        die("gh komutu başarısız: gh %s" % " ".join(a[:3]))
    return r.returncode, (r.stdout or "").strip()


# ------------------------------------------------------------------ sürüm
VER_RE = re.compile(r'^VERSION = "([^"]+)"', re.M)


def read_version():
    with open(os.path.join(HERE, "core.py"), encoding="utf-8") as f:
        m = VER_RE.search(f.read())
    if not m:
        die("core.py içinde VERSION satırı bulunamadı")
    return m.group(1)


def write_version(v):
    p = os.path.join(HERE, "core.py")
    with open(p, encoding="utf-8", newline="") as f:
        s = f.read()
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(VER_RE.sub('VERSION = "%s"' % v, s, count=1))


def vt(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4]) or (0,)


def newer(a, b):
    x, y = vt(a), vt(b)
    n = max(len(x), len(y))
    return x + (0,) * (n - len(x)) > y + (0,) * (n - len(y))


def bump(v):
    parts = [int(x) for x in re.findall(r"\d+", v)] or [0]
    parts[-1] += 1
    return ".".join(str(x) for x in parts)


def read_json(name):
    try:
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(name, data):
    with open(os.path.join(HERE, name), "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def published():
    """DUYURULMUŞ son sürümün bilgisi: surum.json (4.19+), yoksa version.json."""
    return read_json(MANIFEST_FILE) or read_json(VERSION_FILE)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def newest_source():
    files = [os.path.join(HERE, f) for f in os.listdir(HERE) if f.endswith(".py") and f != "yayinla.py"]
    web = os.path.join(HERE, "webui")                 # yeni arayüzün dosyaları da exe'nin içinde
    if os.path.isdir(web):
        files += [os.path.join(web, f) for f in os.listdir(web)]
    return max(os.path.getmtime(f) for f in files)


# ------------------------------------------------------------------ adımlar
def step_tests():
    """Derlemeden / yayından önce hızlı testler (testler/calistir.py --hizli). Biri bile geçmezse durulur: bozuk bir
    sürüm arkadaşlara gitmesin. Testler çalışan uygulamaya ve kişisel dosyalara dokunmaz."""
    runner = os.path.join(HERE, "testler", "calistir.py")
    if "--test-yok" in ARGS or not os.path.exists(runner):
        say("Testler atlandı.")
        return
    say("Testler çalışıyor (yaklaşık 1 dakika)…")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    if subprocess.run([sys.executable, runner, "--hizli"], cwd=HERE, env=env).returncode != 0:
        die("testler geçmedi; işlem durduruldu. Hatayı düzelt (ya da bilerek atlamak için --test-yok ekle).")
    say("")


def step_version():
    cur, man = read_version(), published()
    pub = man.get("version")
    want = opt("--surum")
    if not want:
        if pub and not newer(cur, pub):
            say("Yayındaki sürüm v%s, koddaki sürüm v%s. Arkadaşlarda güncelleme çıkması için numara büyümeli." % (pub, cur))
            want = ask("Yeni sürüm numarası", bump(pub))
        else:
            want = ask("Yayınlanacak sürüm numarası", cur)
    want = want.lstrip("vV").strip()
    if not re.match(r"^\d+(\.\d+){0,3}$", want):
        die("sürüm numarası 4.3 ya da 4.3.1 gibi olmalı: %s" % want)
    if pub and not newer(want, pub):
        # Aynı sürümün AYNI derlemesi yeniden yayınlanabilir: yarıda kalan yayın kaldığı yerden sürer.
        exe = os.path.join(HERE, EXE)
        same = vt(want) == vt(pub) and os.path.exists(exe) and man.get("sha256") == sha256(exe)
        if not same:
            die("v%s, yayındaki v%s sürümünden büyük değil" % (want, pub))
        say("v%s zaten duyurulmuş ve klasördeki exe aynı derleme: eksik adımlar tamamlanacak." % want)
    if want != cur:
        write_version(want)
        say("core.py: sürüm v%s -> v%s" % (cur, want))
    return want, want != cur


def step_build(changed):
    exe = os.path.join(HERE, EXE)
    if "--derleme-yok" in ARGS:
        if not os.path.exists(exe):
            die("%s yok (önce: python yayinla.py --sadece-derle)" % EXE)
        return
    stale = changed or not os.path.exists(exe) or os.path.getmtime(exe) < newest_source()
    if not stale and ask("KO_Takip.exe kaynak koddan yeni görünüyor. Yine de yeniden oluşturulsun mu? (e/h)", "h").lower() != "e":
        return
    if os.name != "nt":
        die("exe sadece Windows'ta oluşturulabilir")
    say("")
    say("KO_Takip.exe oluşturuluyor (birkaç dakika). KO Takip açıksa şimdi KAPAT, yoksa exe değiştirilemez.")
    if not YES:
        ask("Hazır olunca Enter'a bas")
    build_exe()


def build_exe():
    """Tesseract'ı içine gömülü tek dosyalık KO_Takip.exe'yi oluşturur (eski Exe_Olustur.bat).
    Ayarlar KO_Takip.spec dosyasındadır: Tesseract exe'nin içine tek bir zip olarak girer."""
    if os.name != "nt":
        die("exe sadece Windows'ta oluşturulabilir")
    tess = next((d for d in (r"C:\Program Files\Tesseract-OCR",
                             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR"))
                 if os.path.exists(os.path.join(d, "tesseract.exe"))), None)
    if not tess:
        die("Tesseract bulunamadı. Kur_ve_Baslat.bat'ı bir kez çalıştır (Tesseract'ı kurar), sonra yeniden dene.")
    say("[1/3] Paketler denetleniyor…")
    # Not: --upgrade bilerek yok. Her derlemede bütün paketleri en yeni sürüme çekmek, çalışan bir kurulumu
    # yeni bir paket sürümü yüzünden bozabiliyordu. Eksik olan kurulur, kurulu olan olduğu gibi kalır.
    run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt", "pyinstaller"])
    say("[2/3] Tesseract kopyalanıyor…")
    bt = os.path.join(HERE, "build_tess")
    shutil.rmtree(bt, ignore_errors=True)
    os.makedirs(os.path.join(bt, "tessdata"))
    for f in [os.path.join(tess, "tesseract.exe")] + glob.glob(os.path.join(tess, "*.dll")):
        shutil.copy2(f, bt)
    shutil.copy2(os.path.join(tess, "tessdata", "eng.traineddata"), os.path.join(bt, "tessdata"))
    if os.path.isdir(os.path.join(tess, "tessdata", "configs")):
        shutil.copytree(os.path.join(tess, "tessdata", "configs"), os.path.join(bt, "tessdata", "configs"))
    say("[3/3] KO_Takip.exe oluşturuluyor (birkaç dakika sürebilir)…")
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "KO_Takip.spec"])
    built = os.path.join(HERE, "dist", EXE)
    if not os.path.exists(built):
        die("dist\\%s oluşmadı (yukarıdaki çıktıya bak)" % EXE)
    try:
        shutil.copy2(built, os.path.join(HERE, EXE))     # çalışan exe'nin üzerine yazılamaz
    except OSError as e:
        die("%s değiştirilemedi (%s). KO Takip açıksa kapatıp yeniden dene; yeni exe dist\\%s olarak duruyor." % (EXE, e, EXE))
    for d in ("build", "build_tess", "dist"):
        shutil.rmtree(os.path.join(HERE, d), ignore_errors=True)
    say("KO_Takip.exe hazır (%.0f MB)." % (os.path.getsize(os.path.join(HERE, EXE)) / 1048576.0))


PRICES_FILE = "esyalar.varsayilan.json"


def step_prices():
    """Kendi eşya listenden (esyalar.json) herkese dağıtılacak varsayılan fiyat listesini üretir.
    Arkadaşlardaki uygulama bunu kendi listesine katar; onların elle düzenlediği fiyat/tür korunur.
    Dönüş: {"file", "sha256"} ya da None (liste yok / üretilemedi)."""
    src = os.path.join(HERE, "esyalar.json")
    if "--fiyat-yok" in ARGS or not os.path.exists(src):
        return None
    try:
        import tempfile
        sys.path.insert(0, HERE)
        import itemdb
        with tempfile.TemporaryDirectory() as td:          # kopya üzerinde çalış: kişisel dosyaya asla yazılmasın
            tmp = os.path.join(td, "esyalar.json")
            shutil.copyfile(src, tmp)
            data = itemdb.ItemDB.load(tmp).export_defaults()
        if not data["items"]:
            return None
        data["items"].sort(key=lambda it: it["name"].lower())
        raw = (json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
    except Exception as e:
        say("UYARI: fiyat listesi üretilemedi (%s); bu yayında fiyat listesi güncellenmiyor." % e)
        return None
    path = os.path.join(HERE, PRICES_FILE)
    old = b""
    if os.path.exists(path):
        with open(path, "rb") as f:
            old = f.read()
    if raw != old:
        with open(path, "wb") as f:
            f.write(raw)
        say("Fiyat listesi güncellendi: %s (%d eşya)" % (PRICES_FILE, len(data["items"])))
    return {"file": PRICES_FILE, "sha256": hashlib.sha256(raw).hexdigest()}


def update_prices_info(prices):
    """Fiyat listesi bilgisini iki sürüm dosyasında da günceller (sürüm / exe bilgisine dokunmadan): 4.18 ve öncesi
    version.json'a, 4.19+ surum.json'a bakar. Dönüş: değişen dosya sayısı."""
    n = 0
    for name in (MANIFEST_FILE, VERSION_FILE):
        man = read_json(name)
        if prices and man.get("version") and man.get("prices") != prices:
            man["prices"] = prices
            write_json(name, man)
            n += 1
    return n


def step_info(version):
    """Yayınlanacak sürümün bilgisi (dosyaya yazılmaz; bkz. publish)."""
    exe = os.path.join(HERE, EXE)
    with open(exe, "rb") as f:
        if f.read(2) != b"MZ":
            die("%s geçerli bir Windows programı değil" % EXE)
    notes = opt("--not")
    if notes is None:
        notes = ask("Bu sürümde ne değişti? (kısa not, boş bırakılabilir)")
    info = {"version": version, "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "exe": EXE,
            "size": os.path.getsize(exe), "sha256": sha256(exe), "notes": notes}
    prices = step_prices()
    if prices:
        info["prices"] = prices
    say("Sürüm bilgisi: v%s · %.0f MB · sha256 %s…" % (version, info["size"] / 1048576.0, info["sha256"][:12]))
    return info


def git_prepare():
    if subprocess.run(["git", "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
        die("Git bulunamadı. https://git-scm.com/download/win adresinden kur, sonra yeniden dene.")
    url = opt("--depo", REPO_URL)
    if not os.path.isdir(os.path.join(HERE, ".git")):
        say("İlk yayın: Git deposu oluşturuluyor…")
        if git("init", "-b", BRANCH, check=False, quiet=True).returncode != 0:
            git("init", quiet=True)
            git("checkout", "-b", BRANCH, quiet=True)
    if not git_out("remote", "get-url", "origin"):
        git("remote", "add", "origin", url, quiet=True)
    elif opt("--depo"):
        git("remote", "set-url", "origin", url, quiet=True)
    if not git_out("config", "user.name"):
        git("config", "user.name", ask("Git için adın", "Engin"), quiet=True)
    if not git_out("config", "user.email"):
        git("config", "user.email", ask("Git için e-posta", "enginozturk28@users.noreply.github.com"), quiet=True)
    # depodaki (köprü sürümün) exe'si Git LFS ile saklanır (.gitattributes)
    if subprocess.run(["git", "lfs", "version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        git("lfs", "install", "--local", quiet=True)


def unstage(path):
    """Dosyadaki değişikliği commit'e katmaz (depodaki hâli olduğu gibi kalır). 'git rm --cached' DEĞİL: o, dosyayı
    depodan siler; depodaki exe ise eski uygulamaların indirdiği köprü sürümdür."""
    git("reset", "-q", "HEAD", "--", path, check=False, quiet=True)


def commit(msg, release_note=""):
    """Sahnelenmiş değişiklik varsa commit'ler. Dönüş: commit'lenen dosya sayısı."""
    staged = git_out("diff", "--cached", "--name-only").splitlines()
    bad = [f for f in staged if f.split("/")[0] in PERSONAL or f.endswith(PERSONAL_SUFFIX)]
    if bad:
        git("reset", "-q", quiet=True, check=False)
        die("kişisel dosyalar eklenmek üzereydi, durduruldu: %s (.gitignore'u kontrol et)" % ", ".join(bad[:5]))
    if not staged:
        return 0
    trailer = opt("--iz")
    args = ["commit", "-q", "-m", msg] + (["-m", trailer] if trailer else [])
    git(*args, quiet=True)
    say("Commit: %s (%d dosya)" % (msg[:110], len(staged)))
    return len(staged)


def push():
    say("Gönderiliyor (git push)…")
    env = dict(os.environ, GCM_INTERACTIVE="never", GIT_TERMINAL_PROMPT="0")
    cmd = ["git"]
    if gh_cmd() and not os.environ.get("KT_GH"):          # oturum açma penceresi çıkmasın: gh'nin oturumu kullanılır
        cmd += ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
    cmd += ["push", "-u", "origin", BRANCH]
    if run(cmd, check=False, env=env).returncode != 0:
        die("push başarısız.\n"
            " - Depo var mı? GitHub'da 'ko_analiz' adında HERKESE AÇIK bir depo olmalı (github.com/enginozturk28/ko_analiz).\n"
            " - GitHub oturumu açık mı? (gh auth status)\n"
            " - 'LFS' hatası varsa: GitHub'ın LFS kotası dolmuş olabilir; Claude'a yaz.\n"
            "Sorunu giderince aynı komutu --derleme-yok ekleyerek yeniden çalıştır (kaldığı yerden sürer).")


def release_asset(tag):
    """GitHub Releases'teki v<sürüm> yayınının exe dosyası: {"size", "digest"} · yayın var ama dosya yoksa {} · yayın
    yoksa None."""
    code, out = gh("release", "view", tag, "--json", "assets,isDraft,tagName", check=False)
    if code != 0:
        return None
    try:
        for a in json.loads(out).get("assets") or []:
            if a.get("name") == EXE:
                return {"size": int(a.get("size") or 0), "digest": str(a.get("digest") or "")}
    except ValueError:
        die("gh çıktısı okunamadı: %s" % out[:200])
    return {}


def step_release(info):
    """Exe'yi GitHub Releases'e yükler (yoksa) ve yüklenen dosyanın boyutunu / özetini doğrular."""
    tag = "v" + info["version"]
    exe = os.path.join(HERE, EXE)
    a = release_asset(tag)

    def good(x):
        return bool(x) and x["size"] == info["size"] and (not x["digest"] or x["digest"].lower() == "sha256:" + info["sha256"])

    if good(a):
        say("GitHub Releases: %s zaten yüklü (%.0f MB)." % (tag, info["size"] / 1048576.0))
        return tag
    say("Exe GitHub Releases'e yükleniyor: %s (%.0f MB, birkaç dakika sürebilir)…" % (tag, info["size"] / 1048576.0))
    if a is None:
        target = git_out("rev-parse", "HEAD")
        gh("release", "create", tag, exe, "--title", tag, "--notes", info["notes"] or tag, "--target", target)
    else:                                                   # yayın var, dosya eksik / yarım / başka derleme
        gh("release", "upload", tag, exe, "--clobber")
    a = release_asset(tag)
    if not good(a):
        die("GitHub Releases'teki dosya doğrulanamadı (%s): beklenen %d bayt, sha256 %s…" % (a, info["size"], info["sha256"][:12]))
    say("GitHub Releases: %s yüklendi ve doğrulandı." % tag)
    return tag


def publish(info, bridge):
    """Yeni sürümü yayınlar: 'önce dosya, en son duyuru' (bkz. modülün başı). Her adım yeniden çalıştırılabilir."""
    version = info["version"]
    git_prepare()
    if not gh_cmd():
        die("GitHub CLI (gh) bulunamadı: exe GitHub Releases'e onunla yüklenir. https://cli.github.com")
    # 1) duyuru DIŞINDAKİ her şey: kaynak, fiyat listesi; köprü sürümde version.json + depodaki exe
    if bridge:
        leg = read_json(VERSION_FILE)
        if (leg.get("version"), leg.get("sha256"), leg.get("prices")) != (version, info["sha256"], info.get("prices")):
            write_json(VERSION_FILE, {k: v for k, v in info.items() if k != "release"})
        say("Köprü sürüm: version.json ve depodaki exe de güncelleniyor (4.18 ve öncesi buradan güncellenir).")
    elif info.get("prices"):
        leg = read_json(VERSION_FILE)
        if leg.get("version") and leg.get("prices") != info["prices"]:
            leg["prices"] = info["prices"]                  # eski uygulamalar da yeni fiyat listesini alsın
            write_json(VERSION_FILE, leg)
    git("add", "-A", quiet=True)
    unstage(MANIFEST_FILE)                                  # duyuru en son, ayrı commit'te
    exe = os.path.join(HERE, EXE)
    if not (bridge and read_json(VERSION_FILE).get("sha256") == sha256(exe)):
        unstage(EXE)                                        # exe depoya girmez: GitHub Releases'e yüklenir
    commit("v%s" % version + (": " + info["notes"] if info["notes"] else ""))
    if "--push-yok" in ARGS:
        say("")
        say("--push-yok: commit yapıldı; gönderme, GitHub Releases ve duyuru (surum.json) YAPILMADI.")
        say("Tamamlamak için aynı komutu --push-yok olmadan, --derleme-yok ekleyerek çalıştır.")
        return False
    push()
    # 2) exe GitHub Releases'e (uygulamalar henüz yeni sürümü görmüyor)
    tag = step_release(info)
    # 3) duyuru
    man = dict(info, release=tag)
    cur = read_json(MANIFEST_FILE)
    if {k: cur.get(k) for k in ("version", "sha256", "release", "size")} != {k: man.get(k) for k in ("version", "sha256", "release", "size")} \
            or cur.get("prices") != man.get("prices"):
        write_json(MANIFEST_FILE, man)
    git("add", "--", MANIFEST_FILE, quiet=True)
    if commit("v%s yayın bilgisi (surum.json)" % version):
        push()
    elif git_out("rev-list", "--count", "origin/%s..HEAD" % BRANCH) not in ("", "0"):
        push()                                              # (önceki denemede commit'lenmiş ama gönderilememiş)
    return True


def step_code_only(notes):
    """Yalnızca kaynak kod: exe ve sürüm değişmez; fiyat listesi değiştiyse bilgisi iki sürüm dosyasında da güncellenir."""
    prices = step_prices()
    if update_prices_info(prices):
        say("Fiyat listesi bilgisi güncellendi (sürüm aynı, arkadaşlar yalnızca yeni fiyatları alır).")
    git_prepare()
    git("add", "-A", quiet=True)
    unstage(EXE)                                            # klasördeki exe yeni bir derleme olabilir: depoya girmez
    n = commit("Kod güncellemesi (v%s)" % read_version() + (": " + notes if notes else ""))
    if not n:
        say("Değişen dosya yok; commit atlanıyor.")
    if "--push-yok" not in ARGS:
        push()


def main():
    say("KO Takip — yayınla")
    say("==================")
    if "--sadece-derle" in ARGS:
        step_tests()
        build_exe()
        return
    code_only = "--sadece-kod" in ARGS
    if not code_only and not YES and not opt("--surum"):
        say("1) Yeni sürüm: exe oluşturulur, arkadaşlarda güncelleme çıkar")
        say("2) Sadece kod: kaynak kod depoya gider, exe ve sürüm bilgisi değişmez")
        code_only = ask("Seçim (1/2)", "1").strip() == "2"
    if code_only:
        notes = opt("--not")
        if notes is None:
            notes = ask("Kısa not (boş bırakılabilir)")
        step_code_only(notes)
        say("")
        say("Kod gönderildi. (Arkadaşlarda güncelleme çıkması için kip 1 ile yeni sürüm yayınla.)")
        return
    step_tests()
    version, changed = step_version()
    step_build(changed)
    info = step_info(version)
    if publish(info, "--kopru" in ARGS):
        say("")
        say("Yayınlandı: v%s" % version)
        say("Arkadaşların uygulamayı açtığında (ya da Ayarlar → Güncelleme → Şimdi denetle) yeni sürümü görür.")


if __name__ == "__main__":
    main()
