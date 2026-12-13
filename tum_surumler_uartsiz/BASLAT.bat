@echo off
chcp 65001 >nul
cd /d "%~dp0"
title VC220-G3u v2 (Tum Surumler) - UART'siz OpenWrt Kurulum Araci

:: Ag/guvenlik duvari otomasyonu icin yonetici yetkisi kontrolu
net session >nul 2>&1
if errorlevel 1 (
    echo [*] Yonetici yetkisi isteniyor ^(gecici IP/guvenlik duvari ayari icin^)...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b 0
)

echo ============================================================
echo  TP-Link VC220-G3u v2 (210129 - 260605) - UART'siz OpenWrt 6.18.39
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
echo [*] Web arayuzu baslatiliyor: http://127.0.0.1:8080
echo [*] Islem bitince veya pencere kapaninca ag ayarlariniz otomatik geri yuklenir.
echo.

%PYCMD% "%~dp0kolay_kur_uartsiz.py"
if errorlevel 1 (
    echo.
    echo [HATA] Arac hata ile kapandi.
    pause
)
