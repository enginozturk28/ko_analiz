@echo off
chcp 65001 >nul
cd /d "%~dp0"
title KO Takip - yayinla

rem Yeni surumu yayinlar: surum numarasi -> KO_Takip.exe -> version.json -> git commit + push.
rem Arkadaslarindaki uygulama yeni surumu kendiliginden gorur ve uygulama icinden guncellenir.

set "PY="
python -c "import sys" >nul 2>nul && set "PY=python"
if not defined PY (
  py -3 -c "import sys" >nul 2>nul && set "PY=py -3"
)
if not defined PY (
  echo Python bulunamadi. Once Kur_ve_Baslat.bat'i calistir.
  pause
  exit /b 1
)
set PYTHONIOENCODING=utf-8
%PY% yayinla.py %*
echo.
pause
