# -*- mode: python ; coding: utf-8 -*-
# KO Takip — PyInstaller ayarları. Exe_Olustur.bat bu dosyayı kullanır:  python -m PyInstaller --noconfirm --clean KO_Takip.spec
#
# 4.2 değişiklikleri (exe ~195 MB -> ~125 MB):
#  - Tesseract (tesseract.exe + DLL'leri) exe'nin kök klasörüne TEK kopya olarak girer. Önceden 'tesseract\'
#    alt klasörüne veri olarak ekleniyor, PyInstaller aynı DLL'leri bir kez de köke kopyalıyordu (~50 MB çift).
#  - OpenCV'nin video eklentisi (opencv_videoio_ffmpeg*.dll, ~17 MB) alınmaz; uygulama video okumaz.
#  - osd.traineddata alınmaz (sayfa yönü tespiti; kullanılan okuma kiplerinde gerekmez).
import glob, os

T = "build_tess"                                    # Exe_Olustur.bat Tesseract'ı buraya kopyalar
binaries = [(f, ".") for f in glob.glob(os.path.join(T, "*.dll"))]
if os.path.exists(os.path.join(T, "tesseract.exe")):
    binaries.append((os.path.join(T, "tesseract.exe"), "."))
datas = [(os.path.join(T, "tessdata"), "tessdata")] if os.path.isdir(os.path.join(T, "tessdata")) else []
# 4.3: yeni arayüzün dosyaları (sayfa, stil, betik, yazı tipleri) ve pencere simgesi exe'nin içine girer
datas += [("webui", "webui"), ("ikon.ico", ".")]

a = Analysis(
    ["ko_baslat.py"],                                # 4.3: başlatıcı (yeni arayüz; --klasik ile eski arayüz)
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=["pystray._win32", "windows_capture", "engine", "webserver", "shell", "ko_takip", "autodetect"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
a.binaries = [b for b in a.binaries if "opencv_videoio_ffmpeg" not in os.path.basename(b[0]).lower()]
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
