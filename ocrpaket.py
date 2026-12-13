# -*- coding: utf-8 -*-
"""KO Takip — OCR bileşeni (Tesseract) paketi (5.0).

4.4 - 4.22: Tesseract, exe'nin içinde tek bir zip olarak geliyordu (exe'nin yaklaşık yarısı) ve ilk çalıştırmada
%LOCALAPPDATA%\\KO_Takip\\tesseract\\<damga> altına açılıyordu. 5.0'dan itibaren exe'nin içinde GELMEYEBİLİR: o zaman
ilk çalıştırmada bir kez indirilir (sabit adres, sabit boyut ve SHA-256; bkz. PACKAGE) ve aynı yere açılır. Daha önce
bir 4.x sürümü çalıştırılmış bilgisayarda açılmış kopya durur: hiçbir şey indirilmez.

Arama sırası (find):
  1) exe'nin İÇİNDEKİ tesseract.zip (Tesseract'lı derleme)  -> açılır, eski kopyalar silinir (4.22'deki davranış)
  2) daha önce açılmış kopya (yukarıdaki klasörde tamamlanmış bir alt klasör)
  3) exe'nin YANINDAKİ tesseract.zip (internetsiz kurulum: dosya elle konur) -> açılır
Hiçbiri yoksa ve bilgisayarda kurulu bir Tesseract da yoksa uygulama paketi indirir (download).

Güvenlik: indirilen dosyanın boyutu ve SHA-256 özeti uygulamanın İÇİNDE yazılıdır (adres değiştirilse / araya girilse
bile başka bir dosya kabul edilmez); zip açılmadan önce içindeki yollar denetlenir (klasörün dışına yazan, mutlak ya da
'..' içeren ad varsa hiçbir şey açılmaz).

Yalnızca standart kitaplığı kullanır (core bu modülü içe aktarır; tersi olmaz)."""
import os, time, zlib, shutil, hashlib, zipfile, tempfile, urllib.error, urllib.request

import sertifika

NAME = "tesseract.zip"
# İndirilecek paket (GitHub Releases). sha256 boşsa paket henüz yayınlanmamıştır: indirme denenmez.
# Bu üç değer, paket yayınlanırken yayinla.py tarafından yazılır (bkz. yayinla.py: tesseract paketi).
PACKAGE = {"url": "", "sha256": "", "size": 0}
UA = "KO-Takip"
MAX_FILES = 600                      # zip'te en çok bu kadar dosya (gerçek paket: ~70)
MAX_BYTES = 500 * 1024 * 1024        # açılmış içerik en çok bu kadar (gerçek paket: ~170 MB)


class PackageError(Exception):
    """Kullanıcıya gösterilecek, anlaşılır hata."""


def base_dir():
    return os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "KO_Takip", "tesseract")


def _stamp(z):
    """zip'in damgası: boyutu + dizininin (son 64 KB) özeti. İçerik değişince değişir; açılan klasörün adıdır."""
    size = os.path.getsize(z)
    with open(z, "rb") as f:
        f.seek(max(0, size - 65536))
        return "%d-%08x" % (size, zlib.crc32(f.read()) & 0xffffffff)


def installed(exe_name, base=None):
    """Daha önce açılmış, TAMAMLANMIŞ kopyadaki tesseract yolu (birden çoksa en yenisi) ya da None."""
    base = base or base_dir()
    best = None
    try:
        names = os.listdir(base)
    except OSError:
        return None
    for d in names:
        p = os.path.join(base, d)
        done, exe = os.path.join(p, ".tamam"), os.path.join(p, exe_name)
        if d.endswith(".tmp") or not (os.path.isdir(p) and os.path.exists(done) and os.path.exists(exe)):
            continue
        try:
            t = os.path.getmtime(done)
        except OSError:
            continue
        if best is None or t > best[0]:
            best = (t, exe)
    return best[1] if best else None


def check_members(zf):
    """Zip'in içeriği güvenle açılabilir mi? Değilse PackageError. (Klasörün dışına yazan ad, aşırı büyük içerik.)"""
    infos = zf.infolist()
    if len(infos) > MAX_FILES:
        raise PackageError("paket beklenenden çok dosya içeriyor (%d)" % len(infos))
    total = 0
    for i in infos:
        n = i.filename.replace("\\", "/")
        if not n or n.startswith("/") or ":" in n or ".." in n.split("/"):
            raise PackageError("paketin içinde güvensiz bir dosya adı var: %r" % i.filename[:80])
        total += int(i.file_size)
    if total > MAX_BYTES:
        raise PackageError("paketin açılmış boyutu beklenenden büyük (%d MB)" % (total // 1048576))
    return infos


def extract(z, exe_name, base=None, prune=True):
    """zip'i <base>/<damga> altına BİR KEZ açar. Dönüş: (tesseract yolu ya da None, not).
    Neden ayrı klasör: Tesseract kendi (MinGW ile derlenmiş) DLL'leriyle gelir; aralarında Python'un kendi DLL'leriyle
    AYNI ADI taşıyanlar var (libffi-8.dll, zlib1.dll). 4.2-4.3 derlemesinde bu DLL'ler exe'nin kök klasörüne konmuştu:
    Tesseract'ın libffi-8.dll'i Python'unkinin yerini aldı. Zip ayrı bir klasöre açılır; iki DLL takımı hiç karşılaşmaz.
    prune: açma başarılıysa aynı klasördeki eski kopyalar silinir (yer tutmasın)."""
    base = base or base_dir()
    try:
        stamp = _stamp(z)
        dest = os.path.join(base, stamp)
        exe = os.path.join(dest, exe_name)
        note = "açılmış kopya"
        if not (os.path.exists(os.path.join(dest, ".tamam")) and os.path.exists(exe)):
            t0 = time.time()
            os.makedirs(base, exist_ok=True)
            tmp = "%s.%d.tmp" % (dest, os.getpid())
            shutil.rmtree(tmp, ignore_errors=True)
            with zipfile.ZipFile(z) as zf:
                check_members(zf)
                zf.extractall(tmp)
            if not os.path.exists(os.path.join(tmp, exe_name)):
                shutil.rmtree(tmp, ignore_errors=True)
                return None, "paketin içinde %s yok" % exe_name
            if os.name != "nt":
                os.chmod(os.path.join(tmp, exe_name), 0o755)
            open(os.path.join(tmp, ".tamam"), "w").close()
            try:
                os.replace(tmp, dest)
            except OSError:
                if os.path.exists(os.path.join(dest, ".tamam")):
                    shutil.rmtree(tmp, ignore_errors=True)        # aynı anda açılan başka kopya bitirmiş
                else:
                    shutil.rmtree(dest, ignore_errors=True)       # yarım kalmış eski deneme
                    os.replace(tmp, dest)
            note = "açıldı (%.1f sn)" % (time.time() - t0)
            if prune:
                for d in os.listdir(base):                        # eski sürümlerin kopyaları yer tutmasın
                    if d != stamp and os.path.isdir(os.path.join(base, d)):
                        shutil.rmtree(os.path.join(base, d), ignore_errors=True)
        return (exe if os.path.exists(exe) else None), note
    except PackageError as e:
        return None, "paket açılmadı: %s" % e
    except Exception as e:
        return None, "paket açılamadı: %r" % (e,)


def find(exe_name, res_dir, app_dir, base=None):
    """Uygulamanın kendi Tesseract'ı: (yol ya da None, not). Arama sırası için modülün başına bak."""
    note = ""
    z = os.path.join(res_dir or "", NAME)
    if res_dir and os.path.isfile(z):
        p, note = extract(z, exe_name, base)
        if p:
            return p, "exe'nin içinden " + note
    p = installed(exe_name, base)
    if p:
        return p, "daha önce açılmış kopya"
    z = os.path.join(app_dir or "", NAME)
    if app_dir and os.path.isfile(z) and os.path.abspath(app_dir) != os.path.abspath(res_dir or ""):
        p, note = extract(z, exe_name, base)
        if p:
            return p, "exe'nin yanındaki %s'ten %s" % (NAME, note)
    return None, note


def can_download(package=None):
    pk = package or PACKAGE
    return bool(pk.get("url")) and len(str(pk.get("sha256") or "")) == 64 and int(pk.get("size") or 0) > 0


def _friendly(e):
    if isinstance(e, urllib.error.HTTPError):
        return "sunucu hatası (%d)" % e.code
    if sertifika.is_cert_error(e):
        return sertifika.explain(e)
    if isinstance(e, urllib.error.URLError):
        return "sunucuya ulaşılamadı (%s)" % getattr(e, "reason", e)
    return str(e) or e.__class__.__name__


def download(exe_name, progress=None, cancel=None, timeout=30, base=None, package=None):
    """Paketi indirir, doğrular (boyut + SHA-256) ve açar. Dönüş: tesseract yolu. Sorun olursa PackageError.
    progress(indirilen_bayt, toplam_bayt) ara ara çağrılır; cancel() True dönerse indirme bırakılır.
    İndirilen dosya doğrulanmadan açılmaz; yarım / bozuk dosya silinir."""
    pk = package or PACKAGE
    if not can_download(pk):
        raise PackageError("OCR bileşeninin indirme adresi tanımlı değil")
    base = base or base_dir()
    tmp = os.path.join(base, "indirilen.zip.tmp")
    size = int(pk["size"])
    try:
        os.makedirs(base, exist_ok=True)
        rq = urllib.request.Request(pk["url"], headers={"User-Agent": UA})
        h = hashlib.sha256()
        got, t_last = 0, 0.0
        with sertifika.urlopen(rq, timeout) as r, open(tmp, "wb") as f:
            while True:
                if cancel and cancel():
                    raise PackageError("indirme iptal edildi")
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                got += len(chunk)
                if got > size:
                    raise PackageError("indirilen dosya beklenenden büyük")
                f.write(chunk)
                h.update(chunk)
                if progress and time.time() - t_last > 0.2:
                    t_last = time.time()
                    progress(got, size)
        if got != size:
            raise PackageError("dosya boyutu tutmuyor (%d / %d bayt): indirme yarım kalmış olabilir" % (got, size))
        if h.hexdigest() != str(pk["sha256"]).lower():
            raise PackageError("SHA-256 özeti tutmuyor: dosya bozuk ya da değiştirilmiş, açılmadı")
        if progress:
            progress(got, size)
        p, note = extract(tmp, exe_name, base)
        if not p:
            raise PackageError(note)
        return p
    except PackageError:
        raise
    except Exception as e:
        raise PackageError("indirilemedi: %s" % _friendly(e))
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
