#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

echo "============================================================"
echo " TP-Link VC220-G3u v2 (210129 - 260605) - UART'siz OpenWrt"
echo "============================================================"

if [ "$(id -u)" -ne 0 ]; then
    echo "[*] DHCP/DNS (UDP 67/53) ve gecici IP ayari icin root yetkisi isteniyor..."
    exec sudo -E bash "$0" "$@"
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "[!] python3 bulunamadi. Otomatik kurulum deneniyor..."
    if command -v apt-get >/dev/null 2>&1; then
        apt-get update && apt-get install -y python3
    elif command -v dnf >/dev/null 2>&1; then
        dnf install -y python3
    elif command -v pacman >/dev/null 2>&1; then
        pacman -Sy --noconfirm python
    elif command -v zypper >/dev/null 2>&1; then
        zypper install -y python3
    else
        echo "[HATA] Paket yoneticisi taninamadi. Lutfen python3 kurup tekrar deneyin."
        exit 1
    fi
fi

if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    echo "[*] UFW aktif: gecici UDP 53/67 ve TCP 80/7547 izni ekleniyor..."
    ufw allow 53/udp >/dev/null 2>&1 || true
    ufw allow 67/udp >/dev/null 2>&1 || true
    ufw allow 80/tcp >/dev/null 2>&1 || true
    ufw allow 7547/tcp >/dev/null 2>&1 || true
elif command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
    echo "[*] firewalld aktif: gecici UDP 53/67 ve TCP 80/7547 izni ekleniyor..."
    firewall-cmd --add-port=53/udp --add-port=67/udp --add-port=80/tcp --add-port=7547/tcp >/dev/null 2>&1 || true
fi

echo "[*] Web arayuzu baslatiliyor: http://127.0.0.1:8080"
exec python3 "$(pwd)/kolay_kur_uartsiz.py" "$@"
