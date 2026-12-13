@echo off
chcp 65001 >nul
cd /d "%~dp0"
title VC220-G3u v2 OpenWrt Topluluk Kurulum Araci

echo ============================================================
echo  TP-Link VC220-G3u v2 - Topluluk OpenWrt 6.18.39 Araci
echo ============================================================
echo.

set "PYCMD="
where py >nul 2>&1 && (
    py -3 -c "import sys" >nul 2>&1 && set "PYCMD=py -3"
)
if "%PYCMD%"=="" (
    where python >nul 2>&1 && (
        python -c "import sys; assert sys.version_info[0]==3" >nul 2>&1 && set "PYCMD=python"
    )
)

if "%PYCMD%"=="" (
    echo [!] Python 3 bulunamadi. Otomatik kurulum deneniyor...
    where winget >nul 2>&1
    if errorlevel 1 (
        echo [HATA] winget bulunamadi. Lutfen https://www.python.org/downloads/ adresinden Python 3 kurup tekrar calistirin.
        pause
        exit /b 1
    )
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    if errorlevel 1 (
        echo [HATA] Otomatik Python kurulumu basarisiz oldu.
        pause
        exit /b 1
    )
    set "PYCMD=py -3"
)

echo [*] Python bulundu: %PYCMD%
echo [*] Kurulum araci baslatiliyor... Tarayici acilmazsa http://127.0.0.1:8080 adresini acin.
echo [*] Windows Guvenlik Duvari sorarsa "Ozel/Ortak aglara izin ver" secin.
echo.

%PYCMD% "%~dp0kolay_kur.py"
if errorlevel 1 (
    echo.
    echo [HATA] Arac hata ile kapandi.
    pause
)
