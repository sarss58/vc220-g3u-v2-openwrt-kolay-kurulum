@echo off
chcp 65001 >nul
cd /d "%~dp0"
title VC220-G3u v2 OpenWrt Guvenli Surum Yukseltme Araci

echo ============================================================
echo  TP-Link VC220-G3u v2 - Guvenli Surum Yukseltme Web Araci
echo ============================================================
echo.

call :find_python
if "%PYCMD%"=="" (
    echo [!] Python 3 bulunamadi. Otomatik kurulum baslatiliyor...
    where winget >nul 2>&1
    if errorlevel 1 (
        echo [HATA] winget bulunamadi. Lutfen https://www.python.org/downloads/ adresinden Python 3 kurup tekrar calistirin.
        pause
        exit /b 1
    )
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    call :find_python
    if "%PYCMD%"=="" (
        echo [HATA] Python 3 otomatik kurulamadi veya PATH henuz guncellenmedi.
        echo Lutfen pencereyi kapatip GUNCELLE.bat dosyasini yeniden calistirin.
        pause
        exit /b 1
    )
)
echo [OK] Python 3 hazir: %PYCMD%

call :find_ssh
if "%SSHOK%"=="0" (
    echo [!] OpenSSH istemcisi ^(ssh.exe^) bulunamadi. Otomatik kurulum deneniyor...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator); if ($isAdmin) { Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0 -ErrorAction Stop | Out-Null } else { $p = Start-Process powershell -ArgumentList '-NoProfile -ExecutionPolicy Bypass -Command \"Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0\"' -Verb RunAs -Wait -PassThru; exit $p.ExitCode } } catch { exit 1 }"
    call :find_ssh
    if "%SSHOK%"=="0" (
        where winget >nul 2>&1
        if not errorlevel 1 (
            winget install -e --id Microsoft.OpenSSH.Beta --accept-package-agreements --accept-source-agreements
            call :find_ssh
        )
    )
    if "%SSHOK%"=="0" (
        echo [HATA] OpenSSH istemcisi ^(ssh.exe^) otomatik kurulamadi.
        echo Windows Ayarlar -^> Sistem -^> Istege Bagli Ozellikler altindan "OpenSSH Istemcisi" kurup tekrar deneyin.
        pause
        exit /b 1
    )
)
echo [OK] OpenSSH istemcisi hazir.

echo.
echo [*] Yukseltme web arayuzu baslatiliyor...
echo [*] Tarayici otomatik acilmazsa ekranda gorunen http://127.0.0.1:... adresini acin.
echo.

%PYCMD% -B "%~dp0guncelle_web.py" %*
if errorlevel 1 (
    echo.
    echo [HATA] Web arayuzu hata ile kapandi.
    pause
    exit /b 1
)
exit /b 0

:find_python
set "PYCMD="
where py >nul 2>&1 && (
    py -3 -c "import sys; assert sys.version_info[0]==3" >nul 2>&1 && (set "PYCMD=py -3" & goto :eof)
)
where python >nul 2>&1 && (
    python -c "import sys; assert sys.version_info[0]==3" >nul 2>&1 && (set "PYCMD=python" & goto :eof)
)
where python3 >nul 2>&1 && (
    python3 -c "import sys; assert sys.version_info[0]==3" >nul 2>&1 && (set "PYCMD=python3" & goto :eof)
)
if exist "%SystemRoot%\py.exe" (
    "%SystemRoot%\py.exe" -3 -c "import sys" >nul 2>&1 && (set "PYCMD="%SystemRoot%\py.exe" -3" & goto :eof)
)
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if exist "%%~fD\python.exe" (
        "%%~fD\python.exe" -c "import sys" >nul 2>&1 && (set "PYCMD="%%~fD\python.exe"" & goto :eof)
    )
)
goto :eof

:find_ssh
set "SSHOK=0"
where ssh >nul 2>&1 && (set "SSHOK=1" & goto :eof)
if exist "%SystemRoot%\System32\OpenSSH\ssh.exe" (set "SSHOK=1" & goto :eof)
if exist "%SystemRoot%\Sysnative\OpenSSH\ssh.exe" (set "SSHOK=1" & goto :eof)
if exist "%ProgramFiles%\OpenSSH\ssh.exe" (set "SSHOK=1" & goto :eof)
goto :eof
