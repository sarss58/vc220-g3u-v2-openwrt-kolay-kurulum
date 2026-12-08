#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

echo "============================================================"
echo " TP-Link VC220-G3u v2 - Topluluk OpenWrt 6.18.39 Araci"
echo "============================================================"

if ! command -v python3 >/dev/null 2>&1; then
    echo "[!] python3 bulunamadi. Otomatik kurulum deneniyor..."
    if command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update && sudo apt-get install -y python3
    elif command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y python3
    elif command -v pacman >/dev/null 2>&1; then
        sudo pacman -Sy --noconfirm python
    elif command -v zypper >/dev/null 2>&1; then
        sudo zypper install -y python3
    else
        echo "[HATA] Paket yoneticisi taninamadi. Lutfen python3 kurup tekrar deneyin."
        exit 1
    fi
fi

# Güvenlik duvarı aktifse 8090 ve 8097 portları için uyarı ver
if command -v ufw >/dev/null 2>&1 && sudo -n ufw status 2>/dev/null | grep -q "Status: active"; then
    echo "[!] UFW guvenlik duvari aktif. Modemin baglanabilmesi icin 8090/8097 portlarina izin veriliyor..."
    sudo ufw allow 8090/tcp >/dev/null 2>&1 || true
    sudo ufw allow 8097/tcp >/dev/null 2>&1 || true
elif command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
    echo "[!] firewalld aktif. Gerekirse 'sudo firewall-cmd --add-port=8090/tcp --add-port=8097/tcp' calistirin."
fi

echo "[*] Kurulum araci baslatiliyor... Tarayici acilmazsa http://127.0.0.1:8080 adresine gidin."
exec python3 "$(pwd)/kolay_kur.py" "$@"
