# -*- coding: utf-8 -*-
"""KO Takip — derleme ve yayınlama (yazarın bilgisayarında; Python, Git ve kurulu Tesseract gerekir).

    python yayinla.py --surum 4.9 --not "kısa not" --evet      yeni sürüm: derle + version.json + commit + push
    python yayinla.py --sadece-derle                            yalnızca KO_Takip.exe'yi oluştur (yayınlamaz)
    python yayinla.py --sadece-kod --not "..." --evet           yalnızca kaynak kodu gönder (exe/sürüm değişmez)

Tek dosyadır: 4.9'a kadar ayrı duran Yayinla.bat ve Exe_Olustur.bat'ın işini de yapar (genellikle Claude çalıştırır).
Sırasıyla: sürüm numarasını belirler -> KO_Takip.exe'yi oluşturur (PyInstaller + gömülü Tesseract) -> version.json'u
yazar (sürüm, boyut, SHA-256) -> git commit + push. Arkadaşlardaki uygulama version.json'a bakıp yeni exe'yi indirir.

Depoya GİRMEYENLER (.gitignore): ko_takip.json (Telegram token'ı burada!), durum.json, gecmis.json,
esyalar.json, Raporlar\\ ve hata kayıtları. Bunlar kişisel veridir; güncelleme de bunlara dokunmaz.

İki kip: yeni SÜRÜM (exe + version.json + kod) ya da SADECE KOD (exe ve sürüm bilgisi değişmez).
KO_Takip.exe depoya yalnızca version.json'daki özetle birebir tutuyorsa girer; böylece depodaki exe ile
sürüm bilgisi hiçbir zaman birbirinden farklı olamaz.

Derlemeden ve yayından önce hızlı testler çalışır (testler/calistir.py --hizli, ~1 dk); biri geçmezse durulur.

Seçenekler:  --sadece-derle  --sadece-kod  --derleme-yok  --surum 4.3  --not "metin"  --evet  --depo ADRES  --push-yok
             --fiyat-yok (fiyat listesini bu yayında güncelleme)  --test-yok (testleri atla)"""
import os, re, sys, json, glob, shutil, hashlib, subprocess, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_URL = "https://github.com/enginozturk28/ko_analiz.git"
BRANCH = "main"
EXE = "KO_Takip.exe"
VERSION_FILE = "version.json"
ARGS = sys.argv[1:]
YES = "--evet" in ARGS


def opt(name, default=None):
    if name in ARGS and ARGS.index(name) + 1 < len(ARGS):
        return ARGS[ARGS.index(name) + 1]
    return default


def say(text=""):
    try:
        print(text)
    except UnicodeEncodeError:                      # eski konsol kod sayfası
        print(text.encode("ascii", "replace").decode("ascii"))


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
                       stderr=subprocess.STDOUT if quiet else None, universal_newlines=True)
    if check and r.returncode != 0:
        if quiet and r.stdout:
            say(r.stdout.strip())
        die("komut başarısız: %s" % " ".join(cmd))
    return r


def git(*a, **kw):
    return run(["git"] + list(a), **kw)


def git_out(*a):
    r = subprocess.run(["git"] + list(a), cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True)
    return r.stdout.strip() if r.returncode == 0 else ""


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


def published():
    try:
        with open(os.path.join(HERE, VERSION_FILE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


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
    cur, pub = read_version(), published().get("version")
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
        die("v%s, yayındaki v%s sürümünden büyük değil" % (want, pub))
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
        import tempfile, shutil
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


def step_prices_only():
    """'Sadece kod' kipinde: yayındaki version.json varsa yalnızca fiyat listesi bilgisini günceller."""
    p = step_prices()
    man = published()
    if not p or not man.get("version") or man.get("prices") == p:
        return
    man["prices"] = p
    with open(os.path.join(HERE, VERSION_FILE), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
        f.write("\n")
    say("version.json: fiyat listesi bilgisi güncellendi (sürüm aynı, arkadaşlar yalnızca yeni fiyatları alır).")


def step_manifest(version):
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
    with open(os.path.join(HERE, VERSION_FILE), "w", encoding="utf-8", newline="\n") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
        f.write("\n")
    say("version.json yazıldı: v%s · %.0f MB · sha256 %s…" % (version, info["size"] / 1048576.0, info["sha256"][:12]))
    return info


def step_git(info):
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
    # exe Git LFS ile saklanır (.gitattributes): depo geçmişi her sürümde ~130 MB büyümez
    if subprocess.run(["git", "lfs", "version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        git("lfs", "install", "--local", quiet=True)
    else:
        say("UYARI: Git LFS kurulu değil; exe depoya normal dosya olarak girecek (depo her sürümde büyür).")
    git("add", "-A", quiet=True)
    exe, man = os.path.join(HERE, EXE), published()
    if os.path.exists(exe) and (not man.get("sha256") or sha256(exe) != man["sha256"]):
        # klasördeki exe yayındaki sürüm bilgisiyle uyuşmuyor (ör. eski derleme): depoya koyma
        git("rm", "--cached", "-q", "--ignore-unmatch", "--", EXE, check=False, quiet=True)
        say("Not: KO_Takip.exe, version.json ile uyuşmadığı için gönderilmiyor (sadece kod gidiyor).")
    # güvenlik ağı: kişisel dosyalar yanlışlıkla eklenmiş olmasın
    staged = git_out("diff", "--cached", "--name-only").splitlines()
    bad = [f for f in staged if f.split("/")[0] in ("ko_takip.json", "durum.json", "gecmis.json", "esyalar.json", "Raporlar")]
    if bad:
        git("reset", "-q", quiet=True, check=False)
        die("kişisel dosyalar eklenmek üzereydi, durduruldu: %s (.gitignore'u kontrol et)" % ", ".join(bad[:5]))
    if staged:
        msg = ("v%s" % info["version"] if info.get("release") else "Kod güncellemesi (v%s)" % info["version"]) \
            + (": " + info["notes"] if info["notes"] else "")
        git("commit", "-q", "-m", msg, quiet=True)
        say("Commit: %s (%d dosya)" % (msg, len(staged)))
    else:
        say("Değişen dosya yok; commit atlanıyor.")
    if "--push-yok" in ARGS:
        return
    say("Gönderiliyor (git push)… İlk seferde GitHub oturum açma penceresi açılabilir.")
    if git("push", "-u", "origin", BRANCH, check=False).returncode != 0:
        die("push başarısız.\n"
            " - Depo var mı? GitHub'da 'ko_analiz' adında HERKESE AÇIK bir depo olmalı (github.com/enginozturk28/ko_analiz).\n"
            " - GitHub oturumu açık mı? (gh auth status)\n"
            " - 'LFS' hatası varsa: GitHub'ın aylık LFS kotası (10 GiB depolama / 10 GiB indirme) dolmuş olabilir; Claude'a yaz.\n"
            "Sorunu giderince yeniden çalıştır (--derleme-yok ile derleme yeniden yapılmaz).")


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
        step_prices_only()
        step_git({"version": read_version(), "notes": notes, "release": False})
        say("")
        say("Kod gönderildi. (Arkadaşlarda güncelleme çıkması için kip 1 ile yeni sürüm yayınla.)")
        return
    step_tests()
    version, changed = step_version()
    step_build(changed)
    info = step_manifest(version)
    info["release"] = True
    step_git(info)
    say("")
    say("Yayınlandı: v%s" % version)
    say("Arkadaşların uygulamayı açtığında (ya da Ayarlar → Güncelleme → Şimdi denetle) yeni sürümü görür.")


if __name__ == "__main__":
    main()
