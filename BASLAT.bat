@echo off
chcp 65001 >nul
cd /d "%~dp0tum_surumler_uartsiz"
call "%~dp0tum_surumler_uartsiz\BASLAT.bat" %*
