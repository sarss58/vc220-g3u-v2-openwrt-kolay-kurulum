#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

echo "============================================================"
echo " TP-Link VC220-G3u v2 - Guvenli Surum Yukseltme Web Araci"
echo "============================================================"

install_pkg() {
    local deb_pkg="$1"
    local rpm_pkg="$2"
    local arch_pkg="$3"
    if command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update && sudo apt-get install -y "$deb_pkg"
    elif command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y "$rpm_pkg"
    elif command -v pacman >/dev/null 2>&1; then
        sudo pacman -Sy --noconfirm "$arch_pkg"
    elif command -v zypper >/dev/null 2>&1; then
        sudo zypper install -y "$rpm_pkg"
    elif command -v apk >/dev/null 2>&1; then
        sudo apk add "$deb_pkg"
    elif command -v brew >/dev/null 2>&1; then
        brew install "$arch_pkg"
    else
        return 1
    fi
}

if ! command -v python3 >/dev/null 2>&1; then
    echo "[!] python3 bulunamadi. Otomatik kurulum deneniyor..."
    if ! install_pkg python3 python3 python; then
        echo "[HATA] Paket yoneticisi taninamadi. Lutfen python3 kurup tekrar deneyin."
        exit 1
    fi
fi

if ! command -v ssh >/dev/null 2>&1; then
    echo "[!] OpenSSH istemcisi (ssh) bulunamadi. Otomatik kurulum deneniyor..."
    if ! install_pkg openssh-client openssh-clients openssh; then
        echo "[HATA] OpenSSH istemcisi (ssh) kurulamadi. Lutfen ssh paketini kurup tekrar deneyin."
        exit 1
    fi
fi

echo "[*] Yukseltme web arayuzu baslatiliyor... Tarayici acilmazsa http://127.0.0.1:8085 adresini acin."
exec python3 -B "$(pwd)/guncelle_web.py" "$@"
