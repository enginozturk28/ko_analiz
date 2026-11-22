@echo off
chcp 65001 >nul
cd /d "%~dp0"
title KO Takip - tek exe olusturma

rem Bu betik, Python ve Tesseract'in kurulu oldugu bu bilgisayarda Tesseract'i icine gomulu tek bir
rem KO_Takip.exe uretir. Exe'yi kullanmak icin Python/Tesseract gerekmez.
rem Yayinla.bat bu betigi kendisi cagirir (KT_NOPAUSE=1 ile, sonunda beklemeden).

set "PY="
python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY (
  py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  echo Python bulunamadi. Once Kur_ve_Baslat.bat'i calistir.
  goto hata
)

set "TESS=C:\Program Files\Tesseract-OCR"
if not exist "%TESS%\tesseract.exe" set "TESS=%LOCALAPPDATA%\Programs\Tesseract-OCR"
if not exist "%TESS%\tesseract.exe" (
  echo Tesseract kuruluyor...
  winget install -e --id UB-Mannheim.TesseractOCR --accept-package-agreements --accept-source-agreements
)
if not exist "%TESS%\tesseract.exe" set "TESS=C:\Program Files\Tesseract-OCR"
if not exist "%TESS%\tesseract.exe" (
  echo Tesseract bulunamadi. Kur_ve_Baslat.bat'i calistirip tekrar dene.
  goto hata
)

echo [1/3] Paketler hazirlaniyor...
rem Not: --upgrade bilerek yok. Her derlemede tum paketleri en yeni surume cekmek, calisan bir kurulumu
rem yeni bir paket surumu yuzunden bozabiliyordu. Eksik olan kurulur, kurulu olan oldugu gibi kalir.
%PY% -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (
  echo Paket kurulumu basarisiz. Yukaridaki hatayi Claude'a ilet.
  goto hata
)

echo [2/3] Tesseract kopyalaniyor...
if exist build_tess rmdir /s /q build_tess
mkdir build_tess\tessdata
copy /y "%TESS%\tesseract.exe" build_tess\ >nul
copy /y "%TESS%\*.dll" build_tess\ >nul
copy /y "%TESS%\tessdata\eng.traineddata" build_tess\tessdata\ >nul
if exist "%TESS%\tessdata\configs" xcopy /e /i /q /y "%TESS%\tessdata\configs" build_tess\tessdata\configs >nul

echo [3/3] KO_Takip.exe olusturuluyor (birkac dakika surebilir)...
rem Ayarlar KO_Takip.spec dosyasinda. 4.4: Tesseract exe'nin icine tek bir zip olarak girer (kendi DLL'leri
rem Python'unkilerle karismasin diye); ilk calistirmada %LOCALAPPDATA%\KO_Takip\tesseract altina acilir.
%PY% -m PyInstaller --noconfirm --clean KO_Takip.spec
if errorlevel 1 (
  echo Olusturma basarisiz oldu. Yukaridaki hatayi Claude'a ilet.
  goto hata
)
if not exist dist\KO_Takip.exe (
  echo dist\KO_Takip.exe olusmadi. Yukaridaki ciktiyi Claude'a ilet.
  goto hata
)

rem Calisan KO_Takip.exe'nin uzerine yazilamaz: once uygulamayi kapat.
copy /y dist\KO_Takip.exe KO_Takip.exe >nul
if errorlevel 1 (
  echo KO_Takip.exe degistirilemedi - uygulama acik olabilir. KO Takip'i kapatip tekrar dene.
  echo Yeni exe su an dist\KO_Takip.exe olarak duruyor.
  goto hata
)
rmdir /s /q build >nul 2>nul
rmdir /s /q build_tess >nul 2>nul
rmdir /s /q dist >nul 2>nul
echo.
echo Tamam! KO_Takip.exe hazir.
echo - Bu tek dosyayi istedigin klasore tasiyabilir, baska bilgisayara da kopyalayabilirsin.
echo - Ayarlar, esya listesi, gecmis ve raporlar exe'nin yaninda tutulur.
echo - Arkadaslarina dagitmak icin: Yayinla.bat (depoya gonderir, herkes uygulama icinden gunceller).
if not defined KT_NOPAUSE pause
exit /b 0

:hata
if not defined KT_NOPAUSE pause
exit /b 1
