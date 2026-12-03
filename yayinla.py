# -*- coding: utf-8 -*-
"""KO Takip — derleme ve yayınlama (yazarın bilgisayarında; Python, Git, GitHub CLI (gh) ve kurulu Tesseract gerekir).

    python yayinla.py --surum 4.20 --not "kısa not" --evet     yeni sürüm: derle + GitHub Releases + surum.json + push
    python yayinla.py --sadece-derle                            yalnızca KO_Takip.exe'yi oluştur (yayınlamaz)
    python yayinla.py --sadece-kod --not "..." --evet           yalnızca kaynak kodu gönder (exe/sürüm değişmez)
    python yayinla.py --tesseract-paketi [--yukle]              OCR bileşeni paketini üret (ve GitHub Releases'e yükle)

OCR bileşeni (5.0)
  Tesseract 4.22'ye kadar exe'nin içindeydi (exe'nin yaklaşık yarısı). 5.0'dan itibaren ayrı bir paket olarak da
  yayınlanabilir (tesseract.zip, 'tesseract-<sürüm>' etiketiyle GitHub Releases'te; bir kez yüklenir, uygulama
  sürümleriyle değişmez): --tesseractsiz ile derlenen exe onu içermez, ilk çalıştırmada indirir (bkz. ocrpaket.py).
  Paketin adresi, boyutu ve SHA-256 özeti --tesseract-paketi --yukle ile ocrpaket.py'ye yazılır; özet uygulamanın
  içinde durduğu için başka bir dosya kabul edilmez. Paket yayınlanmadan Tesseract'sız exe derlenemez.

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
             --fiyat-yok (fiyat listesini bu yayında güncelleme)  --test-yok (testleri atla)
             --tesseractsiz (exe'ye Tesseract'ı gömme: OCR bileşeni ilk çalıştırmada indirilir)"""
import io, os, re, sys, json, glob, shutil, hashlib, zipfile, subprocess, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_URL = "https://github.com/enginozturk28/ko_analiz.git"
BRANCH = "main"
EXE = "KO_Takip.exe"
TESS_ZIP = "tesseract.zip"            # OCR bileşeni paketi (5.0; bkz. ocrpaket.py)
TESS_OUT = "paket_cikti"              # --tesseract-paketi çıktısının klasörü (depoya girmez)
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
BUILD_RE = re.compile(r'^BUILD = "[^"]*"', re.M)          # deneme derlemesinin etiketi: sürüm yazılırken boşaltılır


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
        f.write(BUILD_RE.sub('BUILD = ""', VER_RE.sub('VERSION = "%s"' % v, s, count=1), count=1))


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


def find_tesseract():
    """Bu bilgisayarda kurulu Tesseract'ın klasörü ya da None."""
    return next((d for d in (r"C:\Program Files\Tesseract-OCR",
                             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR"))
                 if os.path.exists(os.path.join(d, "tesseract.exe"))), None)


def tess_files(tess):
    """Uygulamayla dağıtılan Tesseract dosyaları: [(disk yolu, paketteki ad)] — tesseract.exe, bütün DLL'leri, İngilizce
    dil dosyası ve ayar klasörü (4.4'ten beri exe'ye gömülenle aynı içerik)."""
    out = [(os.path.join(tess, "tesseract.exe"), "tesseract.exe")]
    out += [(f, os.path.basename(f)) for f in glob.glob(os.path.join(tess, "*.dll"))]
    td = os.path.join(tess, "tessdata")
    out.append((os.path.join(td, "eng.traineddata"), "tessdata/eng.traineddata"))
    for root, _dirs, files in os.walk(os.path.join(td, "configs")):
        for f in files:
            p = os.path.join(root, f)
            out.append((p, "tessdata/" + os.path.relpath(p, td).replace(os.sep, "/")))
    return sorted(out, key=lambda t: t[1].lower())


def build_tess_zip(tess, dest):
    """OCR bileşeni paketini YENİDEN ÜRETİLEBİLİR biçimde yazar (sabit sıra, sabit tarih, sabit sıkıştırma): aynı Tesseract
    kurulumundan her seferinde bayt bayt aynı dosya çıkar. Dönüş: (boyut, sha256)."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path, name in tess_files(tess):
            zi = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            with open(path, "rb") as f:
                z.writestr(zi, f.read(), compresslevel=6)
    return os.path.getsize(dest), sha256(dest)


def tess_version(tess):
    try:
        out = subprocess.run([os.path.join(tess, "tesseract.exe"), "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace").stdout
    except OSError:
        out = ""
    m = re.search(r"tesseract\s+v?(\d+\.\d+\.\d+)", out or "")
    return m.group(1) if m else ""


PACKAGE_RE = re.compile(r'^PACKAGE = \{.*\}$', re.M)


def read_package():
    """ocrpaket.py'deki paket tanımı: {"url", "sha256", "size"} (yayınlanmadıysa boş değerler)."""
    with io.open(os.path.join(HERE, "ocrpaket.py"), encoding="utf-8") as f:
        m = PACKAGE_RE.search(f.read())
    try:
        return json.loads(m.group(0).split("=", 1)[1]) if m else {}
    except ValueError:
        return {}


def write_package(url, digest, size):
    """Paketin adresini, özetini ve boyutunu ocrpaket.py'ye yazar (uygulama indirdiği dosyayı bunlarla doğrular)."""
    p = os.path.join(HERE, "ocrpaket.py")
    with io.open(p, encoding="utf-8") as f:
        s = f.read()
    new, n = PACKAGE_RE.subn('PACKAGE = %s' % json.dumps({"url": url, "sha256": digest, "size": int(size)}), s)
    if n != 1:
        die("ocrpaket.py içinde PACKAGE satırı bulunamadı")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)


def step_tess_package():
    """--tesseract-paketi: OCR bileşeni paketini üretir; --yukle ile GitHub Releases'e ('tesseract-<sürüm>' etiketi)
    yükler, doğrular ve paketin tanımını ocrpaket.py'ye yazar. Paket bir kez yüklenir; uygulama sürümleriyle değişmez."""
    tess = find_tesseract()
    if not tess:
        die("Tesseract bulunamadı. Kur_ve_Baslat.bat'ı bir kez çalıştır (Tesseract'ı kurar), sonra yeniden dene.")
    ver = tess_version(tess)
    if not ver:
        die("Tesseract'ın sürümü okunamadı (%s)" % tess)
    dest = os.path.join(HERE, TESS_OUT, TESS_ZIP)
    say("OCR bileşeni paketi üretiliyor (Tesseract %s)…" % ver)
    size, digest = build_tess_zip(tess, dest)
    tag = "tesseract-" + ver
    say("  dosya : %s\\%s (%.1f MB)" % (TESS_OUT, TESS_ZIP, size / 1048576.0))
    say("  sha256: %s" % digest)
    if "--yukle" not in ARGS:
        say("Yalnızca üretildi; yayınlanmadı. Yayınlamak için: python yayinla.py --tesseract-paketi --yukle")
        return
    slug = repo_slug()
    if not slug:
        die("depo adresi GitHub'da değil: paket yüklenemez")
    url = "https://github.com/%s/releases/download/%s/%s" % (slug, tag, TESS_ZIP)
    if not YES:
        ask("'%s' etiketiyle GitHub Releases'e yüklenecek (herkese açık). Hazır olunca Enter'a bas" % tag)

    def good(x):
        return bool(x) and x["size"] == size and (not x["digest"] or x["digest"].lower() == "sha256:" + digest)

    a = release_asset(tag, TESS_ZIP)
    if good(a):
        say("GitHub Releases: %s zaten yüklü." % tag)
    else:
        notes = ("KO Takip'in yazı okuma bileşeni: Tesseract OCR %s (Apache License 2.0; Windows derlemesi: UB Mannheim) ve "
                 "İngilizce dil dosyası. Uygulama, exe'nin içinde gelmediği kurulumlarda bu dosyayı ilk çalıştırmada bir kez "
                 "indirir ve SHA-256 özetiyle doğrular.\n\nSHA-256: %s" % (ver, digest))
        if a is None:
            gh("release", "create", tag, dest, "--title", "Tesseract %s (KO Takip OCR bileşeni)" % ver, "--notes", notes,
               "--target", git_out("rev-parse", "origin/%s" % BRANCH), "--latest=false")
        else:
            gh("release", "upload", tag, dest, "--clobber")
        a = release_asset(tag, TESS_ZIP)
        if not good(a):
            die("GitHub Releases'teki paket doğrulanamadı (%s): beklenen %d bayt, sha256 %s…" % (a, size, digest[:12]))
        say("GitHub Releases: %s yüklendi ve doğrulandı." % tag)
    write_package(url, digest, size)
    say("ocrpaket.py güncellendi (adres, boyut, SHA-256). Bu değişiklik bir sonraki kaynak gönderimiyle depoya girer;")
    say("ardından --tesseractsiz ile derlenen exe paketi ilk çalıştırmada bu adresten indirir.")


def build_exe():
    """Tek dosyalık KO_Takip.exe'yi oluşturur (eski Exe_Olustur.bat). Ayarlar KO_Takip.spec dosyasındadır.
    Varsayılan: Tesseract exe'nin içine tek bir zip olarak girer (4.4'ten beri). --tesseractsiz: girmez (5.0); uygulama
    onu ilk çalıştırmada indirir. Bunun için paket yayınlanmış olmalıdır (ocrpaket.py'de adres ve özet)."""
    if os.name != "nt":
        die("exe sadece Windows'ta oluşturulabilir")
    slim = "--tesseractsiz" in ARGS
    tess = find_tesseract()
    if slim:
        pk = read_package()
        if not (pk.get("url") and len(str(pk.get("sha256") or "")) == 64 and int(pk.get("size") or 0) > 0):
            die("Tesseract'sız exe için önce OCR bileşeni paketi yayınlanmalı: python yayinla.py --tesseract-paketi --yukle")
    elif not tess:
        die("Tesseract bulunamadı. Kur_ve_Baslat.bat'ı bir kez çalıştır (Tesseract'ı kurar), sonra yeniden dene.")
    say("[1/3] Paketler denetleniyor…")
    # Not: --upgrade bilerek yok. Her derlemede bütün paketleri en yeni sürüme çekmek, çalışan bir kurulumu
    # yeni bir paket sürümü yüzünden bozabiliyordu. Eksik olan kurulur, kurulu olan olduğu gibi kalır.
    run([sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt", "pyinstaller"])
    bt = os.path.join(HERE, "build_tess")
    shutil.rmtree(bt, ignore_errors=True)
    if slim:
        say("[2/3] Tesseract exe'ye gömülmüyor (OCR bileşeni ilk çalıştırmada indirilir)…")
    else:
        say("[2/3] Tesseract kopyalanıyor…")
        for path, name in tess_files(tess):
            os.makedirs(os.path.dirname(os.path.join(bt, name)), exist_ok=True)
            shutil.copy2(path, os.path.join(bt, name))
    say("[3/3] KO_Takip.exe oluşturuluyor (birkaç dakika sürebilir)…")
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "KO_Takip.spec"],
        env=dict(os.environ, KT_TESSERACTSIZ="1" if slim else "0"))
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


def release_asset(tag, name=EXE):
    """GitHub Releases'teki <tag> yayınının 'name' dosyası (varsayılan: exe): {"size", "digest"} · yayın var ama dosya
    yoksa {} · yayın yoksa None."""
    code, out = gh("release", "view", tag, "--json", "assets,isDraft,tagName", check=False)
    if code != 0:
        return None
    try:
        for a in json.loads(out).get("assets") or []:
            if a.get("name") == name:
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
    if "--tesseract-paketi" in ARGS:
        step_tess_package()
        return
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
