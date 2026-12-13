# -*- coding: utf-8 -*-
"""KO Takip — otomatik güncelleme (GitHub ya da Forgejo/Gitea deposu üzerinden; https doğrulaması: sertifika.py).

Nasıl çalışır
  1) Depodaki sürüm bilgisi okunur:  {"version": "4.3", "exe": "KO_Takip.exe", "size": N, "sha256": "...", "notes": "..."}
     Önce surum.json'a bakılır (4.19+); yoksa version.json'a (4.18'e kadarki düzen, başka depolar).
  2) Sürüm daha yeniyse KO_Takip.exe indirilir; boyutu ve SHA-256 özeti sürüm bilgisiyle karşılaştırılır.
     Tutmuyorsa dosya atılır, hiçbir şey değişmez.
  3) Uygulama kapanır; küçük bir yardımcı betik eski exe'yi KO_Takip.eski.exe yapar, yenisini yerine koyar
     ve uygulamayı yeniden açar. Bir şey ters giderse eski exe geri konur.
Ayarlar, eşya listesi, geçmiş ve raporlar exe'nin yanındaki ayrı dosyalardır; güncelleme bunlara dokunmaz.

Exe nerede durur (4.19)
  4.18'e kadar exe deponun içindeydi (Git LFS). GitHub'ın ücretsiz LFS kotası aylık 10 GiB indirme / 10 GiB depolamadır;
  indirme kotası dolunca ay sonuna kadar kimse güncelleyemez, eski exe'ler de depodan silinemez. 4.19'dan itibaren exe
  GitHub Releases'e yüklenir (boyut ve indirme sınırı yok): surum.json'daki "release" alanı sürümün etiketidir, exe
  <depo>/releases/download/<etiket>/KO_Takip.exe adresinden iner. 4.19 - 5.0 arasında depoda 4.19'da dondurulmuş bir
  'köprü' dururdu (version.json + LFS'teki exe: 4.18 ve öncesi oradan 4.19'a güncellenirdi); o sürümleri kullanan
  kalmayınca kaldırıldı. Aşağıdaki version.json / LFS yolu yalnızca eski düzendeki başka depolar için durur.
Yayınlama tarafı: yayinla.py exe'yi oluşturur, GitHub Releases'e yükler, surum.json'u yazar ve depoya gönderir."""
import os, re, sys, json, time, hashlib, tempfile, subprocess, urllib.request, urllib.error, urllib.parse

import sertifika

DEFAULT_REPO = "https://github.com/enginozturk28/ko_analiz"
OLD_REPOS = ("https://git.uxidee.com/engin/ko_analiz",)     # 4.16'ya kadarki depo: ayarda bu yazıyorsa yenisine çevrilir
DEFAULT_BRANCH = "main"
EXE_NAME = "KO_Takip.exe"
VERSION_FILE = "version.json"        # eski düzen (4.18'e kadar): surum.json yoksa bakılır; bu depoda artık yoktur
MANIFEST_FILE = "surum.json"         # 4.19+: asıl sürüm bilgisi ("release": exe'nin GitHub Releases etiketi)
TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
UA = "KO-Takip-Guncelleme"
LFS_MAGIC = b"version https://git-lfs"
FROZEN = getattr(sys, "frozen", False)


class UpdateError(Exception):
    pass


# ------------------------------------------------------------------ sürüm
def parse_version(v):
    """'4.2' -> (4, 2) ; 'v4.10.1' -> (4, 10, 1)"""
    return tuple(int(x) for x in re.findall(r"\d+", str(v or ""))[:4]) or (0,)


def is_newer(remote, local):
    a, b = parse_version(remote), parse_version(local)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def repo_base(cfg):
    url = str((cfg or {}).get("update_repo") or DEFAULT_REPO).strip().rstrip("/")
    if url.lower().endswith(".git"):
        url = url[:-4]
    if not url.lower().startswith("https://"):          # sadece https: araya giren biri exe değiştiremesin
        url = DEFAULT_REPO
    if url.lower() in OLD_REPOS:                        # depo GitHub'a taşındı (4.17)
        url = DEFAULT_REPO
    return url


def repo_branch(cfg):
    return str((cfg or {}).get("update_branch") or DEFAULT_BRANCH).strip() or DEFAULT_BRANCH


def file_urls(base, branch, path, lfs_first=False):
    """Depodaki bir dosyanın indirme adresleri. 'media' adresi LFS ile saklanan dosyanın kendisini verir,
    'raw' adresi normal dosyayı (LFS dosyasında sadece işaretçiyi).
    GitHub (4.17):  raw.githubusercontent.com/<sahip>/<depo>/<dal>/<dosya>  ve  media.githubusercontent.com/media/...;
                    github.com/<sahip>/<depo>/raw/<dal>/<dosya> ikisine de yönlendirir (yedek adres).
    Forgejo/Gitea:  <depo>/raw/branch/<dal>/<dosya>  ve  <depo>/media/branch/<dal>/<dosya>."""
    b, q = urllib.parse.quote(branch, safe=""), urllib.parse.quote(path)
    u = urllib.parse.urlsplit(base)
    if u.netloc.lower() in ("github.com", "www.github.com"):
        repo = u.path.strip("/")
        raw = "https://raw.githubusercontent.com/%s/%s/%s" % (repo, b, q)
        media = "https://media.githubusercontent.com/media/%s/%s/%s" % (repo, b, q)
        both = "https://github.com/%s/raw/%s/%s" % (repo, b, q)
        return [media, both, raw] if lfs_first else [raw, both, media]
    raw = "%s/raw/branch/%s/%s" % (base, b, q)
    media = "%s/media/branch/%s/%s" % (base, b, q)
    return [media, raw] if lfs_first else [raw, media]


def release_url(base, tag, exe):
    """GitHub Releases'teki exe'nin adresi; depo GitHub'da değilse ya da etiket geçersizse None. Adres sürüm bilgisinden
    ALINMAZ, depo adresinden KURULUR: sürüm bilgisi değiştirilse bile başka bir siteden dosya indirilemez."""
    u = urllib.parse.urlsplit(base or "")
    tag = str(tag or "")
    if u.netloc.lower() not in ("github.com", "www.github.com") or not TAG_RE.match(tag):
        return None
    return "https://github.com/%s/releases/download/%s/%s" % (u.path.strip("/"), urllib.parse.quote(tag, safe=""),
                                                              urllib.parse.quote(os.path.basename(exe)))


def exe_urls(info):
    """Exe'nin indirileceği adresler. Sürüm GitHub Releases'teyse yalnızca oradan iner; değilse (eski düzendeki bir
    depo) deponun içinden (LFS)."""
    rel = release_url(info.get("base"), info.get("release"), info.get("exe") or EXE_NAME)
    if rel:
        return [rel]
    return file_urls(info["base"], info["branch"], info["exe"], lfs_first=True)


def _open(url, timeout=20):
    rq = urllib.request.Request(url, headers={"User-Agent": UA, "Cache-Control": "no-cache", "Pragma": "no-cache"})
    return sertifika.urlopen(rq, timeout)                # Windows deposu + uygulamayla gelen kök sertifikalar (5.2.1)


def _friendly(e):
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 404:
            return "depoda bulunamadı (404) — henüz yayınlanmamış ya da depo herkese açık değil"
        if e.code in (401, 403):
            return "erişim reddedildi (%d) — depo herkese açık olmalı" % e.code
        return "sunucu hatası (%d)" % e.code
    if sertifika.is_cert_error(e):
        return sertifika.explain(e)
    if isinstance(e, urllib.error.URLError):
        return "sunucuya ulaşılamadı (%s)" % getattr(e, "reason", e)
    return str(e) or e.__class__.__name__


def manual_hint(info):
    """İndirme sertifika yüzünden olmuyorsa kullanıcının elle yapabileceği (yalnızca GitHub'daki depo için)."""
    u = urllib.parse.urlsplit(str((info or {}).get("base") or ""))
    if u.netloc.lower() not in ("github.com", "www.github.com"):
        return ""
    return (". Yeni sürümü tarayıcıyla https://github.com/%s/releases/latest adresinden indirip, uygulama kapalıyken eski "
            "%s dosyasının yerine koyabilirsin" % (u.path.strip("/"), EXE_NAME))


# ------------------------------------------------------------------ denetle
def check(cfg, current_version, timeout=15):
    """Dönüş: {"ok": True, "available": bool, "version", "notes", "date", "size", "sha256", "exe", "base", "branch",
               "release": GitHub Releases etiketi ya da "", "manifest": okunan dosyanın adı}
    ya da {"ok": False, "error": metin}. Ağ hatası uygulamayı asla durdurmaz.
    Önce surum.json'a bakılır; depoda yoksa (4.19 öncesi düzen, başka bir depo) version.json'a."""
    base, branch = repo_base(cfg), repo_branch(cfg)
    last = None
    for name in (MANIFEST_FILE, VERSION_FILE):
        for url in file_urls(base, branch, name):
            try:
                with _open(url + "?t=%d" % int(time.time()), timeout) as r:
                    raw = r.read(256 * 1024)
                if raw.startswith(LFS_MAGIC):
                    continue
                info = json.loads(raw.decode("utf-8-sig"))
                if not isinstance(info, dict) or not info.get("version"):
                    raise UpdateError("%s geçersiz" % name)
                exe = os.path.basename(str(info.get("exe") or EXE_NAME))
                tag = str(info.get("release") or "")
                return {"ok": True, "available": is_newer(info["version"], current_version),
                        "version": str(info["version"]), "notes": str(info.get("notes") or ""),
                        "date": str(info.get("date") or ""), "size": int(info.get("size") or 0),
                        "sha256": str(info.get("sha256") or "").lower(), "exe": exe, "base": base, "branch": branch,
                        "release": tag if release_url(base, tag, exe) else "", "manifest": name,
                        "prices": info.get("prices") if isinstance(info.get("prices"), dict) else None}
            except Exception as e:
                last = e
    return {"ok": False, "error": _friendly(last) if last else "sürüm bilgisi okunamadı"}


def fetch_json(info, path, sha256="", max_bytes=2 * 1024 * 1024, timeout=20):
    """Depodan küçük bir JSON dosyası (ör. varsayılan fiyat listesi). sha256 verilmişse içerik doğrulanır."""
    last = None
    for url in file_urls(info["base"], info["branch"], os.path.basename(path)):
        try:
            with _open(url + "?t=%d" % int(time.time()), timeout) as r:
                raw = r.read(max_bytes + 1)
            if len(raw) > max_bytes or raw.startswith(LFS_MAGIC):
                continue
            if sha256 and hashlib.sha256(raw).hexdigest() != sha256.lower():
                raise UpdateError("fiyat listesinin özeti tutmuyor")
            return json.loads(raw.decode("utf-8-sig"))
        except UpdateError:
            raise
        except Exception as e:
            last = e
    raise UpdateError("indirilemedi: %s" % (_friendly(last) if last else "bilinmeyen hata"))


# ------------------------------------------------------------------ indir
def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download(info, dest_dir, progress=None, cancel=None, timeout=30):
    """Yeni exe'yi dest_dir'e indirir ve doğrular; dönen yol 'KO_Takip.yeni.exe'.
    progress(indirilen_bayt, toplam_bayt) ara ara çağrılır; cancel() True dönerse indirme bırakılır."""
    if not info.get("sha256") or len(info["sha256"]) != 64:
        raise UpdateError("sürüm bilgisinde SHA-256 özeti yok; güvenli doğrulanamadığı için kurulmadı")
    tmp = os.path.join(dest_dir, "KO_Takip.indir")
    final = os.path.join(dest_dir, "KO_Takip.yeni.exe")
    last = None
    for url in exe_urls(info):
        try:
            with _open(url, timeout) as r, open(tmp, "wb") as f:
                total = int(r.headers.get("Content-Length") or 0) or info.get("size") or 0
                got, first, t_last = 0, True, 0.0
                while True:
                    if cancel and cancel():
                        raise UpdateError("indirme iptal edildi")
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    if first:
                        first = False
                        if chunk.startswith(LFS_MAGIC):      # LFS işaretçisi geldi: diğer adresi dene
                            raise LookupError("sunucu exe yerine Git LFS işaretçisi gönderdi (sunucunun LFS ayarı)")
                        if not chunk.startswith(b"MZ"):
                            raise UpdateError("indirilen dosya bir Windows programı değil")
                    f.write(chunk)
                    got += len(chunk)
                    if progress and time.time() - t_last > 0.2:
                        t_last = time.time()
                        progress(got, total)
                f.flush()
                try:
                    os.fsync(f.fileno())     # diske zorla: yeni exe yerine konduktan hemen sonra elektrik giderse içi boş kalmasın
                except OSError:
                    pass
            if info.get("size") and got != info["size"]:
                raise UpdateError("dosya boyutu tutmuyor (%d / %d bayt) — indirme yarım kalmış olabilir" % (got, info["size"]))
            if _sha256(tmp) != info["sha256"]:
                raise UpdateError("SHA-256 özeti tutmuyor — dosya bozuk ya da değiştirilmiş, kurulmadı")
            if progress:
                progress(got, got)
            os.replace(tmp, final)
            return final
        except UpdateError:
            _remove(tmp)
            raise
        except Exception as e:
            last = e
            _remove(tmp)
    hint = manual_hint(info) if last is not None and sertifika.is_cert_error(last) else ""
    raise UpdateError("indirilemedi: %s%s" % (_friendly(last) if last else "bilinmeyen hata", hint))


def _remove(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def cleanup(app_dir):
    """Yarım kalmış indirmeleri siler (açılışta çağrılır). KO_Takip.eski.exe yedek olarak kalır."""
    for n in ("KO_Takip.indir", "KO_Takip.yeni.exe"):
        _remove(os.path.join(app_dir, n))


# ------------------------------------------------------------------ uygula
# Yollar betiğe ortam değişkeniyle verilir: betik dosyası saf ASCII kalır, Türkçe karakterli klasörler sorun çıkarmaz.
_SWAP_CMD = r"""@echo off
setlocal
set /a N=0
:bekle
tasklist /FI "PID eq %KT_PID%" /NH 2>nul | find " %KT_PID% " >nul
if errorlevel 1 goto degistir
set /a N+=1
if %N% GEQ 120 goto vazgec
ping -n 2 127.0.0.1 >nul
goto bekle
:degistir
set /a K=0
:dene
if exist "%KT_OLD%" del /f /q "%KT_OLD%" >nul 2>nul
move /y "%KT_EXE%" "%KT_OLD%" >nul 2>nul
if exist "%KT_EXE%" goto tekrar
move /y "%KT_NEW%" "%KT_EXE%" >nul 2>nul
if not exist "%KT_EXE%" goto geri
start "" "%KT_EXE%" --guncellendi %KT_ARGS%
goto son
:tekrar
set /a K+=1
if %K% GEQ 40 goto vazgec
ping -n 2 127.0.0.1 >nul
goto dene
:geri
move /y "%KT_OLD%" "%KT_EXE%" >nul 2>nul
:vazgec
if exist "%KT_EXE%" start "" "%KT_EXE%" --guncelleme-basarisiz %KT_ARGS%
:son
endlocal
del "%~f0" >nul 2>nul
"""


def clean_env(extra=None):
    """Yeniden başlatılacak exe için temiz ortam: PyInstaller'ın bu çalışan kopyaya ait değişkenleri
    (geçici klasör yolları) yeni kopyaya geçerse yeni exe eski geçici klasörü kullanmaya çalışıp açılamaz."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("_PYI") or k.startswith("_MEI") or k in ("TCL_LIBRARY", "TK_LIBRARY", "TESSDATA_PREFIX"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    env.update(extra or {})
    return env


def can_self_update():
    return FROZEN and os.name == "nt"


def launch_swap(new_exe, restart_args=()):
    """Uygulama kapandıktan sonra yeni exe'yi yerine koyup yeniden açacak yardımcı betiği başlatır.
    Çağıran bunun ardından uygulamayı hemen kapatmalıdır."""
    if not can_self_update():
        raise UpdateError("kendini güncelleme sadece KO_Takip.exe ile çalışırken yapılabilir")
    exe = os.path.abspath(sys.executable)
    if not os.path.exists(new_exe):
        raise UpdateError("indirilen dosya bulunamadı")
    script = os.path.join(tempfile.gettempdir(), "ko_takip_guncelle_%d.cmd" % os.getpid())
    with open(script, "w", encoding="ascii", newline="\r\n") as f:
        f.write(_SWAP_CMD)
    args = " ".join(a for a in restart_args if re.match(r"^--[a-z-]+$", a))
    env = clean_env({"KT_PID": str(os.getpid()), "KT_EXE": exe, "KT_NEW": os.path.abspath(new_exe),
                     "KT_OLD": os.path.join(os.path.dirname(exe), "KO_Takip.eski.exe"), "KT_ARGS": args})
    try:
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)       # alt süreç PyInstaller'ın DLL klasörünü devralmasın
    except Exception:
        pass
    flags = 0x08000000 | 0x00000200                          # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(["cmd.exe", "/c", script], env=env, cwd=os.path.dirname(exe), creationflags=flags,
                     close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return script


def fmt_size(n):
    return "%.0f MB" % (n / 1048576.0) if n >= 1048576 else "%d KB" % max(1, n // 1024)
