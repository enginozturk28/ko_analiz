# -*- mode: python ; coding: utf-8 -*-
# KO Takip — PyInstaller ayarları. yayinla.py (build_exe) bu dosyayı kullanır:  python -m PyInstaller --noconfirm --clean KO_Takip.spec
#
# 4.4 — Tesseract artık exe'nin içine TEK BİR ZIP olarak girer (tesseract.zip) ve ilk çalıştırmada
#   %LOCALAPPDATA%\KO_Takip\tesseract altına açılır (core._bundled_tesseract).
#   Neden: Tesseract kendi (MinGW derlemesi) DLL'leriyle gelir; aralarında Python'un kendi DLL'leriyle aynı adı
#   taşıyanlar var (libffi-8.dll, zlib1.dll). 4.2-4.3'te bu DLL'ler exe'nin kök klasörüne 'binaries' olarak
#   konuyordu: Tesseract'ın libffi-8.dll'i Python'unkinin YERİNİ ALDI ve exe'de ctypes yabancı bir libffi ile çalıştı
#   (yalnızca exe'de görülen ani kapanmanın baş şüphelisi). Zip'in içine PyInstaller bakmaz: hiçbir DLL köke
#   taşınmaz, iki takım hiç karşılaşmaz. Kökte yalnızca Python'un ve paketlerin kendi DLL'leri kalır.
# 4.2 — OpenCV'nin video eklentisi (opencv_videoio_ffmpeg*.dll, ~17 MB) alınmaz; uygulama video okumaz.
# 5.0 — KT_TESSERACTSIZ=1 ise (yayinla.py --tesseractsiz) Tesseract exe'ye HİÇ girmez: uygulama OCR bileşenini ilk
#   çalıştırmada indirir (ocrpaket.py; daha önce açılmış kopyası olan bilgisayarda indirme de olmaz). Exe yarıya iner.
import os, zipfile
from PyInstaller.utils.hooks import collect_submodules

T = "build_tess"                                    # yayinla.py Tesseract'ı buraya kopyalar
datas = [("webui", "webui"), ("ikon.ico", ".")]     # yeni arayüzün dosyaları + pencere simgesi

SLIM = os.environ.get("KT_TESSERACTSIZ") == "1"
_tess = None if SLIM else next((f for f in ("tesseract.exe", "tesseract") if os.path.exists(os.path.join(T, f))), None)
if SLIM:
    print("Tesseract'sız derleme: OCR bileşeni exe'ye girmiyor (ilk çalıştırmada indirilir).")
elif _tess:
    _zip = os.path.join(T, "tesseract.zip")
    if os.path.exists(_zip):
        os.remove(_zip)
    with zipfile.ZipFile(_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(os.listdir(T)):             # tesseract.exe + bütün DLL'leri (kendi klasöründe eksiksiz dursun)
            p = os.path.join(T, f)
            if os.path.isfile(p) and f != "tesseract.zip":
                z.write(p, f)
        for root, _dirs, files in os.walk(os.path.join(T, "tessdata")):
            for f in sorted(files):
                p = os.path.join(root, f)
                z.write(p, os.path.relpath(p, T))
    datas.append((_zip, "."))
else:
    print("UYARI: %s içinde tesseract bulunamadı; exe Tesseract'sız olacak (kurulu Tesseract aranır)." % T)

a = Analysis(
    ["ko_baslat.py"],                                # başlatıcı (yeni arayüz; --klasik ile eski arayüz)
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=["pystray._win32", "windows_capture", "engine", "webserver", "shell", "runtime", "ko_takip", "autodetect", "market", "overlay", "ko_arama", "digits", "safeio", "linemem", "hazir_rakam", "ocrpaket"] + collect_submodules("telethon"),   # ikinci hesapla arama
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
a.binaries = [b for b in a.binaries if "opencv_videoio_ffmpeg" not in os.path.basename(b[0]).lower()]
# Güvenlik ağı: kök klasöre Tesseract klasöründen gelen hiçbir ikili dosya girmemeli (yukarıdaki çakışma).
_bad = [b for b in a.binaries if os.path.abspath(b[1]).startswith(os.path.abspath(T) + os.sep)]
if _bad:
    raise SystemExit("HATA: Tesseract DLL'leri exe'nin kökune girmek üzereydi: %s" % ", ".join(b[0] for b in _bad[:8]))
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="KO_Takip",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    icon=["ikon.ico"],
)
