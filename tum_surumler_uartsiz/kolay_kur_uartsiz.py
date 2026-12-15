#!/usr/bin/env python3
"""TP-Link VC220-G3u v2 (210129 / 230301 / 241120 / 260605) — UART'siz OpenWrt 6.18.39 Kurulum Araci."""

import atexit
import base64
import ctypes
import hashlib
import http.client
import http.server
import json
import os
import pathlib
import re
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser

BASE_DIR = pathlib.Path(__file__).resolve().parent
ARACLAR_DIR = BASE_DIR / "araclar"
IMAJ_PATH = BASE_DIR / "imaj" / "openwrt-vc220-g3u-v2-6.18.39-topluluk.bin"
SHA256_PATH = BASE_DIR / "imaj" / "SHA256SUMS"
NET_BACKUP_FILE = BASE_DIR / ".net_backup.json"

UI_PORT = 8080
TR069_IP = "10.99.99.1"
MODEM_EWAN_IP = "10.99.99.50"
NETMASK = "255.255.255.0"
TR069_PORT = 7547
SHELL_PORT = 2324

FW_RULE_UDP = "KK-TR069-UDP67"
FW_RULE_TCP = "KK-TR069-TCP7547"
FW_RULE_DNS = "KK-TR069-UDP53"
FW_RULE_HTTP80 = "KK-TR069-TCP80"
LEGACY_FW_RULES = ("KK26-TR069-UDP67", "KK26-TR069-TCP7547")

SETUP_SCRIPT = (
    "#!/bin/sh\n"
    "export PATH=/bin:/sbin:/usr/bin:/usr/sbin\n"
    "echo '#!/bin/sh' > /var/tmp/sh.sh\n"
    "echo 'export PATH=/bin:/sbin:/usr/bin:/usr/sbin' >> /var/tmp/sh.sh\n"
    "echo 'exec /bin/sh' >> /var/tmp/sh.sh\n"
    "/bin/chmod 755 /var/tmp/sh.sh\n"
    "/usr/bin/iptables -I INPUT 1 -p tcp --dport 2324 -j ACCEPT\n"
    "/usr/sbin/telnetd -l /var/tmp/sh.sh -p 2324 &\n"
    "echo TR069_SH_OK > /var/tmp/tr069_ok\n"
).encode("ascii")


def is_admin() -> bool:
    if os.name == "nt":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return os.geteuid() == 0


def get_image_sha256() -> tuple[str, int]:
    if not IMAJ_PATH.is_file():
        raise FileNotFoundError(f"Imaj dosyasi bulunamadi: {IMAJ_PATH}")
    want = ""
    if SHA256_PATH.is_file():
        for ln in SHA256_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = ln.strip().split()
            if len(parts) >= 2 and parts[1].endswith(IMAJ_PATH.name):
                want = parts[0].lower()
                break
    h = hashlib.sha256()
    with IMAJ_PATH.open("rb") as f:
        while True:
            buf = f.read(131072)
            if not buf:
                break
            h.update(buf)
    actual = h.hexdigest().lower()
    if want and actual != want:
        raise ValueError(f"Imaj SHA256 uyusmuyor! Beklenen={want}, Bulunan={actual}")
    return actual, IMAJ_PATH.stat().st_size


# ============================================================================
# 1. Durum Yonetimi
# ============================================================================
class AppState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.logs: list[str] = []
        self.modem_ip = "192.168.1.1"
        self.selected_iface = ""
        self.net_applied = False
        self.net_saved: dict | None = None
        self.eth_mode_ready = False
        self.step1_checked = False
        self.fw_profile = ""  # "rsa" (23/24/26) | "v21-b64" (210129)
        self.sys_mode_info: dict = {}
        self.tr069_running = False
        self.dhcp_ack = False
        self.dns_hit = False
        self.inform_ok = False
        self.download_sent = False
        self.script_fetched = False
        self.transfer_complete = False
        self.shell_ready = False
        self.mtdinfo_out = ""
        self.proc_mtd_out = ""
        self.cmdline_out = ""
        self.mtd_sizes: dict[int, int] = {}
        self.slot0_mtd: int | None = None
        self.slot1_mtd: int | None = None
        self.ubi_mtd: int | None = None
        self.dualboot_ok = False
        self.boot_slot = ""
        self.backup_dir: pathlib.Path | None = None
        self.backup_done = False
        self.backup_progress: dict[str, int] = {}
        self.slot0_clone_done = False
        self.slot0_clone_info: dict = {}
        self.install_done = False
        self.install_ok = False
        self.openwrt_ready = False
        self.active_job = ""  # "", "check_step1", "step1", "step2", "backup", "clone_slot0", "install", "wait_openwrt"
        self.last_error = ""

    def log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        with self.lock:
            self.logs.append(line)
            if len(self.logs) > 400:
                self.logs = self.logs[-400:]
        print(line, flush=True)

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "is_admin": is_admin(),
                "os_name": os.name,
                "modem_ip": self.modem_ip,
                "selected_iface": self.selected_iface,
                "net_applied": self.net_applied,
                "eth_mode_ready": self.eth_mode_ready,
                "step1_checked": self.step1_checked,
                "fw_profile": self.fw_profile,
                "sys_mode_info": self.sys_mode_info,
                "tr069_running": self.tr069_running,
                "dhcp_ack": self.dhcp_ack,
                "dns_hit": self.dns_hit,
                "inform_ok": self.inform_ok,
                "download_sent": self.download_sent,
                "script_fetched": self.script_fetched,
                "transfer_complete": self.transfer_complete,
                "shell_ready": self.shell_ready,
                "mtdinfo_out": self.mtdinfo_out,
                "proc_mtd_out": self.proc_mtd_out,
                "cmdline_out": self.cmdline_out,
                "mtd_sizes": self.mtd_sizes,
                "slot0_mtd": self.slot0_mtd,
                "slot1_mtd": self.slot1_mtd,
                "ubi_mtd": self.ubi_mtd,
                "dualboot_ok": self.dualboot_ok,
                "boot_slot": self.boot_slot,
                "backup_dir": str(self.backup_dir) if self.backup_dir else "",
                "backup_done": self.backup_done,
                "backup_progress": dict(self.backup_progress),
                "slot0_clone_done": self.slot0_clone_done,
                "slot0_clone_info": dict(self.slot0_clone_info),
                "install_done": self.install_done,
                "install_ok": self.install_ok,
                "openwrt_ready": self.openwrt_ready,
                "active_job": self.active_job,
                "last_error": self.last_error,
                "logs": list(self.logs[-120:]),
            }


STATE = AppState()


# ============================================================================
# 2. Ag ve Guvenlik Duvari Otomasyonu (Windows / Linux)
# ============================================================================
def _run_ps(script: str) -> tuple[int, str]:
    cp = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        timeout=15,
    )
    out = (cp.stdout or "") + (cp.stderr or "")
    return cp.returncode, out.strip()


def _run_cmd(cmd: list[str]) -> tuple[int, str]:
    cp = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    out = (cp.stdout or "") + (cp.stderr or "")
    return cp.returncode, out.strip()


def list_adapters() -> list[dict]:
    adapters: list[dict] = []
    if os.name == "nt":
        ps = (
            "$ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue; "
            "$routes = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue; "
            "$res = Get-NetAdapter | ForEach-Object { "
            "$a = $_; "
            "$ip = $ips | Where-Object { $_.InterfaceIndex -eq $a.ifIndex } | Select-Object -First 1; "
            "$rt = $routes | Where-Object { $_.InterfaceIndex -eq $a.ifIndex } | Select-Object -First 1; "
            "[PSCustomObject]@{ "
            "name=$a.Name; desc=$a.InterfaceDescription; status=[string]$a.Status; "
            "virtual=[bool]$a.Virtual; "
            "ip=if($ip){$ip.IPAddress}else{''}; prefix=if($ip){[int]$ip.PrefixLength}else{24}; "
            "origin=if($ip){[string]$ip.PrefixOrigin}else{'Dhcp'}; "
            "gw=if($rt){$rt.NextHop}else{''} "
            "} }; "
            "$res | ConvertTo-Json -Compress"
        )
        rc, out = _run_ps(ps)
        if rc == 0 and out:
            try:
                raw = json.loads(out)
                if isinstance(raw, dict):
                    raw = [raw]
                for item in raw:
                    name = item.get("name", "")
                    desc = item.get("desc", "")
                    ip = item.get("ip", "")
                    gw = item.get("gw", "")
                    is_virt = bool(item.get("virtual")) or any(
                        k in (name + " " + desc).lower()
                        for k in ("vethernet", "hyper-v", "virtual", "vmware", "virtualbox", "vpn", "wireguard", "tailscale")
                    )
                    rec = (not is_virt) and (ip.startswith("192.168.1.") or ip == TR069_IP or ip.startswith("169.254."))
                    other_net = bool(gw and not gw.startswith("192.168.1."))
                    adapters.append(
                        {
                            "name": name,
                            "desc": desc,
                            "status": item.get("status", ""),
                            "ip": ip,
                            "prefix": item.get("prefix", 24),
                            "origin": item.get("origin", "Dhcp"),
                            "gw": gw,
                            "virtual": is_virt,
                            "apipa": ip.startswith("169.254."),
                            "recommended": rec,
                            "wan_warning": other_net,
                        }
                    )
            except Exception:
                pass
    else:
        rc, out = _run_cmd(["ip", "-j", "-4", "addr", "show"])
        if rc == 0 and out:
            try:
                for it in json.loads(out):
                    ifname = it.get("ifname", "")
                    if ifname == "lo":
                        continue
                    addr_info = (it.get("addr_info") or [{}])[0]
                    ip = addr_info.get("local", "")
                    is_virt = any(ifname.startswith(p) for p in ("docker", "br-", "virbr", "veth", "tun", "wg"))
                    adapters.append(
                        {
                            "name": ifname,
                            "desc": ifname,
                            "status": it.get("operstate", ""),
                            "ip": ip,
                            "prefix": addr_info.get("prefixlen", 24),
                            "origin": "Manual" if ip else "Dhcp",
                            "gw": "",
                            "virtual": is_virt,
                            "apipa": ip.startswith("169.254."),
                            "recommended": (not is_virt) and (ip.startswith("192.168.1.") or ip == TR069_IP or ip.startswith("169.254.")),
                            "wan_warning": False,
                        }
                    )
            except Exception:
                pass
    # Onerilen karti listenin en ustune koy
    adapters.sort(key=lambda a: (not a["recommended"], a["virtual"], a["wan_warning"], a["name"]))
    return adapters


def apply_temp_network(iface: str) -> None:
    if not iface:
        raise ValueError("Lutfen modem kablosunun bagli oldugu kablolu ag kartini secin.")
    if not is_admin():
        raise PermissionError(
            "Yonetici yetkisi yok! Ustteki 'Yonetici Yetkisiyle Yeniden Baslat' butonuna tiklayin "
            "veya sayfaki elle komutlari Yonetici PowerShell'de calistirin."
        )

    adapters = {a["name"]: a for a in list_adapters()}
    prev = adapters.get(iface, {"name": iface, "origin": "Dhcp", "ip": "", "prefix": 24, "gw": ""})
    backup = {
        "os": os.name,
        "iface": iface,
        "origin": prev.get("origin", "Dhcp"),
        "ip": prev.get("ip", ""),
        "prefix": prev.get("prefix", 24),
        "gw": prev.get("gw", ""),
    }
    if backup["ip"] != TR069_IP or not NET_BACKUP_FILE.is_file():
        NET_BACKUP_FILE.write_text(json.dumps(backup, indent=2), encoding="utf-8")
        STATE.net_saved = backup

    if os.name == "nt":
        rc, out = _run_cmd(
            ["netsh", "interface", "ip", "set", "address", f"name={iface}", "static", TR069_IP, NETMASK]
        )
        if rc != 0:
            raise RuntimeError(f"Gecici IP atanamadi ({iface}): {out}")
        ps_fw = (
            f"Remove-NetFirewallRule -DisplayName '{FW_RULE_UDP}' -ErrorAction SilentlyContinue; "
            f"Remove-NetFirewallRule -DisplayName '{FW_RULE_TCP}' -ErrorAction SilentlyContinue; "
            f"Remove-NetFirewallRule -DisplayName '{FW_RULE_DNS}' -ErrorAction SilentlyContinue; "
            f"Remove-NetFirewallRule -DisplayName '{FW_RULE_HTTP80}' -ErrorAction SilentlyContinue; "
            f"New-NetFirewallRule -DisplayName '{FW_RULE_UDP}' -Direction Inbound -Protocol UDP -LocalPort 67 -Action Allow | Out-Null; "
            f"New-NetFirewallRule -DisplayName '{FW_RULE_DNS}' -Direction Inbound -Protocol UDP -LocalPort 53 -Action Allow | Out-Null; "
            f"New-NetFirewallRule -DisplayName '{FW_RULE_HTTP80}' -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow | Out-Null; "
            f"New-NetFirewallRule -DisplayName '{FW_RULE_TCP}' -Direction Inbound -Protocol TCP -LocalPort {TR069_PORT} -Action Allow | Out-Null"
        )
        rc2, out2 = _run_ps(ps_fw)
        if rc2 != 0:
            raise RuntimeError(f"Guvenlik duvari kurallari eklenemedi: {out2}")
    else:
        _run_cmd(["ip", "addr", "flush", "dev", iface])
        rc, out = _run_cmd(["ip", "addr", "add", f"{TR069_IP}/24", "dev", iface])
        if rc != 0:
            raise RuntimeError(f"Gecici IP atanamadi ({iface}): {out}")
        _run_cmd(["ip", "link", "set", iface, "up"])

    # OS yeni IP'yi sokete hazirlayana kadar kisa bekleme (en fazla 5 sn)
    for _ in range(10):
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((TR069_IP, 0))
            probe.close()
            break
        except OSError:
            time.sleep(0.5)

    STATE.net_applied = True
    STATE.log(f"Ag hazirlandi: {iface} -> {TR069_IP}/24 (gecici UDP 53/67 & TCP 80/{TR069_PORT} izni acildi)")


def restore_network(force_iface: str = "") -> str:
    saved = STATE.net_saved
    if not saved and NET_BACKUP_FILE.is_file():
        try:
            saved = json.loads(NET_BACKUP_FILE.read_text(encoding="utf-8"))
        except Exception:
            saved = None
    iface = force_iface or (saved or {}).get("iface", "") or STATE.selected_iface
    if not iface:
        return "Geri yuklenecek ag karti bulunamadi."

    if os.name == "nt":
        rm_rules = [FW_RULE_UDP, FW_RULE_TCP, FW_RULE_DNS, FW_RULE_HTTP80, *LEGACY_FW_RULES]
        _run_ps(
            "; ".join(
                f"Remove-NetFirewallRule -DisplayName '{rname}' -ErrorAction SilentlyContinue"
                for rname in rm_rules
            )
        )
        origin = (saved or {}).get("origin", "Dhcp")
        old_ip = (saved or {}).get("ip", "")
        if origin == "Manual" and old_ip and old_ip != TR069_IP:
            gw = (saved or {}).get("gw", "")
            cmd = ["netsh", "interface", "ip", "set", "address", f"name={iface}", "static", old_ip, NETMASK]
            if gw:
                cmd.append(gw)
            _run_cmd(cmd)
            msg = f"{iface} onceki sabit IP ({old_ip}) ve guvenlik duvari ayarlarina donduruldu."
        else:
            for _ in range(3):
                _run_ps(
                    f"Remove-NetIPAddress -InterfaceAlias '{iface}' -IPAddress '{TR069_IP}' -Confirm:$false -ErrorAction SilentlyContinue; "
                    f"Set-NetIPInterface -InterfaceAlias '{iface}' -Dhcp Enabled -ErrorAction SilentlyContinue"
                )
                _run_cmd(["netsh", "interface", "ip", "set", "address", f"name={iface}", "dhcp"])
                _run_cmd(["netsh", "interface", "ip", "set", "dns", f"name={iface}", "dhcp"])
                rc_chk, out_chk = _run_ps(
                    f"(Get-NetIPInterface -InterfaceAlias '{iface}' -AddressFamily IPv4 -ErrorAction SilentlyContinue).Dhcp"
                )
                if rc_chk == 0 and "Enabled" in out_chk:
                    break
                time.sleep(1.0)
            _run_cmd(["ipconfig", "/renew", iface])
            msg = f"{iface} otomatik IP (DHCP) moduna donduruldu ve gecici guvenlik duvari kurallari kaldirildi."
    else:
        _run_cmd(["ip", "addr", "del", f"{TR069_IP}/24", "dev", iface])
        _run_cmd(["ip", "addr", "flush", "dev", iface])
        if saved and saved.get("origin") == "Manual" and saved.get("ip") and saved["ip"] != TR069_IP:
            _run_cmd(["ip", "addr", "add", f"{saved['ip']}/{saved.get('prefix', 24)}", "dev", iface])
        else:
            for dh_cmd in (["nmcli", "device", "reapply", iface], ["dhclient", "-1", iface]):
                if _run_cmd(["which", dh_cmd[0]])[0] == 0:
                    _run_cmd(dh_cmd)
                    break
        msg = f"{iface} gecici {TR069_IP} adresi temizlendi ve normal ayarlara donduruldu."

    STATE.net_applied = False
    STATE.net_saved = None
    if NET_BACKUP_FILE.is_file():
        try:
            NET_BACKUP_FILE.unlink()
        except Exception:
            pass
    STATE.log(msg)
    return msg


def _cleanup_on_exit() -> None:
    if STATE.net_applied or NET_BACKUP_FILE.is_file():
        try:
            restore_network()
        except Exception:
            pass


atexit.register(_cleanup_on_exit)


# ============================================================================
# 3. TP-Link Web Arayuzu Istemcisi (SYS_MODE -> ETH + Reboot)
# ============================================================================
def rsa_encrypt_pkcs1_v15(text: str, nn_hex: str, ee_hex: str) -> str:
    n = int(nn_hex, 16)
    e = int(ee_hex, 16)
    k = (n.bit_length() + 7) // 8
    raw = text.encode("utf-8")
    ps = bytes([0x41] * (k - len(raw) - 3))
    em = b"\x00\x02" + ps + b"\x00" + raw
    return format(pow(int.from_bytes(em, "big"), e, n), "x").zfill(k * 2)


class TpLinkWebClient:
    def __init__(self, host: str = "192.168.1.1") -> None:
        self.host = host
        self.cookies: dict[str, str] = {}
        self.auth_mode = ""  # "rsa" | "v21-b64"

    def req(self, method: str, path: str, body: bytes = b"", headers: dict | None = None) -> tuple[int, str]:
        conn = http.client.HTTPConnection(self.host, 80, timeout=6)
        hdrs = {
            "Host": self.host,
            "Referer": f"http://{self.host}/",
            "Origin": f"http://{self.host}",
            "User-Agent": "Mozilla/5.0",
            "Content-Length": str(len(body)),
        }
        if self.cookies:
            hdrs["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if headers:
            hdrs.update(headers)
        conn.request(method, path, body=body, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read().decode("utf-8", "replace")
        for k, v in resp.getheaders():
            if k.lower() == "set-cookie":
                part = v.split(";", 1)[0]
                if "=" in part:
                    ck, cv = part.split("=", 1)
                    self.cookies[ck.strip()] = cv.strip()
        conn.close()
        return resp.status, data

    def login(self, username: str, password: str) -> None:
        st, parm = self.req("POST", "/cgi/getParm")
        m_n = re.search(r'nn\s*=\s*"([0-9a-fA-F]+)"', parm) if st == 200 else None
        m_e = re.search(r'ee\s*=\s*"([0-9a-fA-F]+)"', parm) if st == 200 else None
        if st == 200 and m_n and m_e:
            self.auth_mode = "rsa"
            u_enc = rsa_encrypt_pkcs1_v15(username, m_n.group(1), m_e.group(1))
            p_b64 = base64.b64encode(password.encode("utf-8")).decode("ascii")
            p_enc = rsa_encrypt_pkcs1_v15(p_b64, m_n.group(1), m_e.group(1))
            st2, res = self.req("POST", f"/cgi/login?UserName={u_enc}&Passwd={p_enc}&Action=1&LoginStatus=1")
            if st2 != 200 or "$.ret=0" not in res:
                st2, res = self.req("POST", f"/cgi/login?UserName={u_enc}&Passwd={p_enc}&Action=1&LoginStatus=0")
            if st2 != 200 or "$.ret=0" not in res:
                raise RuntimeError("Modem girisi basarisiz! Kullanici adi veya Web sifresini kontrol edin.")
            return

        if st not in (200, 404):
            raise RuntimeError(f"Modem arayuzune ulasilamadi (HTTP {st}). Kablonun LAN1'de oldugunu kontrol edin.")

        # 210129 vb. eski stok surumler: /cgi/getParm yok, Base64 + LoginStatus=0
        self.auth_mode = "v21-b64"
        u_b64 = urllib.parse.quote(base64.b64encode(username.encode("utf-8")).decode("ascii"), safe="")
        p_b64 = urllib.parse.quote(base64.b64encode(password.encode("utf-8")).decode("ascii"), safe="")
        st2, res = self.req("POST", f"/cgi/login?UserName={u_b64}&Passwd={p_b64}&Action=1&LoginStatus=0")
        if st2 != 200 or ("$.ret=0" not in res and "[error]0" not in res):
            st2, res = self.req("POST", f"/cgi/login?UserName={u_b64}&Passwd={p_b64}&Action=1&LoginStatus=1")
        if st2 != 200 or ("$.ret=0" not in res and "[error]0" not in res):
            raise RuntimeError("Modem girisi basarisiz (klasik arayuz)! Kullanici adi veya Web sifresini kontrol edin.")

    def cgi(self, act: str, body: str) -> str:
        st, res = self.req("POST", act, body=body.encode("utf-8"), headers={"Content-Type": "text/plain"})
        if st != 200:
            raise RuntimeError(f"Modem komut hatasi ({act}): HTTP {st}")
        return res

    def get_sys_mode(self) -> dict:
        res = self.cgi("/cgi?1", "[SYS_MODE#0,0,0,0,0,0#0,0,0,0,0,0]0,2\r\nmode\r\nautoEnable\r\n")
        has_auto = "[error]0" in res and "autoEnable=" in res
        if not has_auto:
            res = self.cgi("/cgi?1", "[SYS_MODE#0,0,0,0,0,0#0,0,0,0,0,0]0,1\r\nmode\r\n")
        m_mode = re.search(r"^mode=(.*)$", res, re.M)
        m_auto = re.search(r"^autoEnable=(.*)$", res, re.M)
        return {
            "mode": m_mode.group(1).strip() if m_mode else "",
            "autoEnable": m_auto.group(1).strip() if m_auto else ("0" if not has_auto else ""),
            "hasAutoEnable": has_auto,
            "ok": "[error]0" in res,
        }

    def get_ewan_management_info(self) -> dict:
        res = self.cgi(
            "/cgi?5",
            "[WAN_IP_CONN#0,0,0,0,0,0#0,0,0,0,0,0]0,4\r\nname\r\nenable\r\nX_TP_IfName\r\naddressingType\r\n",
        )
        cur_stack = ""
        cur_fields: dict[str, str] = {}
        blocks: list[tuple[str, dict[str, str]]] = []
        for raw_ln in res.replace("\r", "\n").splitlines():
            ln = raw_ln.strip()
            m_hdr = re.match(r"^\[([0-9,]+)\]", ln)
            if m_hdr:
                if cur_stack:
                    blocks.append((cur_stack, cur_fields))
                cur_stack = m_hdr.group(1)
                cur_fields = {}
            elif "=" in ln and cur_stack:
                k, v = ln.split("=", 1)
                cur_fields[k.strip()] = v.strip()
        if cur_stack:
            blocks.append((cur_stack, cur_fields))
        for st_id, fld in blocks:
            if fld.get("name") == "EWAN_MANAGEMENT" and fld.get("X_TP_IfName") == "nas10_2":
                return {"found": True, "stack": st_id, "enable": fld.get("enable", "")}
        found_raw = "name=EWAN_MANAGEMENT" in res and "X_TP_IfName=nas10_2" in res
        return {"found": found_raw, "stack": "", "enable": ""}

    def get_ewan_management_ok(self) -> bool:
        return bool(self.get_ewan_management_info().get("found"))

    def configure_v21_tr069_and_ewan(self, ewan_info: dict | None = None) -> None:
        if ewan_info and ewan_info.get("stack") and ewan_info.get("enable") == "0":
            res_ew = self.cgi(
                "/cgi?2",
                f"[WAN_IP_CONN#{ewan_info['stack']}#0,0,0,0,0,0]0,1\r\nenable=1\r\n",
            )
            if "[error]0" in res_ew:
                STATE.log("EWAN_MANAGEMENT arayuzu etkinlestirildi (enable=1).")
        if self.auth_mode == "v21-b64":
            acs_url = f"http://{TR069_IP}:{TR069_PORT}/acs"
            res_cwmp = self.cgi(
                "/cgi?2",
                "[MANAGEMENT_SERVER#0,0,0,0,0,0#0,0,0,0,0,0]0,5\r\n"
                "enableCWMP=1\r\n"
                "periodicInformEnable=1\r\n"
                "periodicInformInterval=5\r\n"
                f"URL={acs_url}\r\n"
                "X_TP_BoundIfName=Any_WAN\r\n",
            )
            if "[error]0" in res_cwmp:
                STATE.log(f"Klasik surum (210129) icin yerel TR-069 adresi tanimlandi -> {acs_url}")

    def set_eth_mode_and_reboot(self, has_auto_enable: bool = True, ewan_info: dict | None = None) -> None:
        self.configure_v21_tr069_and_ewan(ewan_info)
        if has_auto_enable:
            res = self.cgi("/cgi?2", "[SYS_MODE#0,0,0,0,0,0#0,0,0,0,0,0]0,2\r\nmode=ETH\r\nautoEnable=0\r\n")
        else:
            res = self.cgi("/cgi?2", "[SYS_MODE#0,0,0,0,0,0#0,0,0,0,0,0]0,1\r\nmode=ETH\r\n")
        if "[error]0" not in res:
            raise RuntimeError(f"ETH modu ayarlanamadi: {res.strip()}")
        self.cgi("/cgi?7", "[ACT_REBOOT#0,0,0,0,0,0#0,0,0,0,0,0]0,0\r\n")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().lower()


def _clean_shell_text(raw: str, echo_prefix: str = "") -> str:
    """Telnet kabuk ciktisindan komut yankisi ve prompt satirlarini temizler."""
    lines: list[str] = []
    for ln in raw.replace("\r", "\n").splitlines():
        s = ln.strip()
        if not s:
            continue
        if echo_prefix and s.startswith(echo_prefix):
            continue
        if s in {"~ #", "#"} or s.startswith("~ #"):
            continue
        lines.append(s)
    return "\n".join(lines)


def _parse_mtdinfo_indices(mtdinfo_out: str) -> tuple[int | None, int | None, int | None]:
    """mtdinfo ciktisindan SLOT0_MTD, SLOT1_MTD ve UBI_MTD indekslerini ayiklar."""
    parsed: list[int | None] = []
    for key in ("SLOT0_MTD", "SLOT1_MTD", "UBI_MTD"):
        m = re.search(rf"\b{key}=(-?\d+)", mtdinfo_out)
        if not m:
            parsed.append(None)
            continue
        val = int(m.group(1))
        parsed.append(val if val >= 0 else None)
    return parsed[0], parsed[1], parsed[2]


def _validate_slot1_target(
    slot1_mtd: int | None,
    ubi_mtd: int | None,
    mtd_sizes: dict[int, int],
    img_size: int = 0,
) -> tuple[int, int]:
    """mtdflash icin Slot 1 baslangic (SLOT1_MTD) ve bitisik UBI_MTD duzenini dogrular."""
    if slot1_mtd is None or ubi_mtd is None:
        raise RuntimeError(
            "mtdinfo ciktisindan SLOT1_MTD veya UBI_MTD okunamadi; /proc/mtd yapisi standart disi olabilir."
        )
    if ubi_mtd != slot1_mtd + 1:
        raise RuntimeError(
            f"Slot 1 bolumleri bitisik degil (SLOT1_MTD={slot1_mtd}, UBI_MTD={ubi_mtd})! "
            "mtdflash ardisik mtd duzeni bekler; manuel flash tablosu degismis olabilir."
        )
    if mtd_sizes:
        s1_sz = mtd_sizes.get(slot1_mtd, 0)
        u_sz = mtd_sizes.get(ubi_mtd, 0)
        if s1_sz <= 0 or u_sz <= 0:
            raise RuntimeError(
                f"mtd{slot1_mtd} veya mtd{ubi_mtd} /proc/mtd icinde gorunmuyor."
            )
        if img_size > 0 and img_size > (s1_sz + u_sz):
            raise RuntimeError(
                f"Imaj boyutu ({img_size} B) hedef Slot 1 kapasitesini ({s1_sz + u_sz} B) asiyor!"
            )
    return slot1_mtd, ubi_mtd


def prepare_slot1_clone_files(
    backup_dir: pathlib.Path,
    slot1_mtd: int = 7,
    ubi_mtd: int = 8,
) -> dict:
    """SLAVE modemin Slot 1 (varsayilan mtd7+mtd8) yedeginden Slot 0 (mtd4+mtd5) icin dogrulanmis kopya hazirlar."""
    k_src = backup_dir / f"mtd{slot1_mtd}.bin"
    r_src = backup_dir / f"mtd{ubi_mtd}.bin"
    if not k_src.is_file() or not r_src.is_file():
        raise RuntimeError(
            f"Slot 0 esitleme icin mtd{slot1_mtd}.bin ve mtd{ubi_mtd}.bin yedekleri gerekli (once Adim 3 yedek alin)."
        )

    k_raw = k_src.read_bytes()
    if len(k_raw) < 0x10000 or k_raw[:4] != b"\x03\x00\x00\x03":
        raise RuntimeError(f"mtd{slot1_mtd}.bin gecerli bir TP-Link cekirdek basligi (03000003) icermiyor.")

    r_raw = r_src.read_bytes()
    if len(r_raw) < 0x10000 or r_raw[:4] != b"hsqs":
        raise RuntimeError(f"mtd{ubi_mtd}.bin gecerli bir SquashFS (hsqs) dosya sistemi basligi icermiyor.")

    bytes_used = struct.unpack_from("<Q", r_raw, 0x28)[0]
    if bytes_used <= 4096 or bytes_used > len(r_raw):
        raise RuntimeError(f"mtd{ubi_mtd}.bin SquashFS boyutu gecersiz: {bytes_used} / {len(r_raw)}")

    aligned_4k = (bytes_used + 4095) & ~4095
    padded_128k = (aligned_4k + 0x1FFFF) & ~0x1FFFF
    if padded_128k > len(r_raw):
        padded_128k = len(r_raw)
        aligned_4k = min(aligned_4k, padded_128k)

    r_trimmed = r_raw[:aligned_4k] + (b"\xff" * (padded_128k - aligned_4k))

    clone_dir = backup_dir / "_slot0_clone"
    clone_dir.mkdir(parents=True, exist_ok=True)
    k_out = clone_dir / "slot1_kernel.bin"
    r_out = clone_dir / "slot1_rootfs.bin"
    k_out.write_bytes(k_raw)
    r_out.write_bytes(r_trimmed)

    return {
        "kernel_path": str(k_out),
        "kernel_size": len(k_raw),
        "kernel_sha256": _sha256_bytes(k_raw),
        "rootfs_path": str(r_out),
        "rootfs_bytes_used": bytes_used,
        "rootfs_size": len(r_trimmed),
        "rootfs_sha256": _sha256_bytes(r_trimmed),
    }


# ============================================================================
# 4. TR-069 (Option 43 + DNS + ACS + Dosya/Yedek Sunucusu)
# ============================================================================
class TR069ProvisioningServer:
    def __init__(self) -> None:
        self.stop_evt = threading.Event()
        self.dhcp_thread: threading.Thread | None = None
        self.dns_thread: threading.Thread | None = None
        self.http_thread: threading.Thread | None = None
        self.http80_thread: threading.Thread | None = None
        self.httpd: http.server.ThreadingHTTPServer | None = None
        self.httpd80: http.server.ThreadingHTTPServer | None = None
        self.recv_sock: socket.socket | None = None
        self.send_sock: socket.socket | None = None
        self.dns_sock: socket.socket | None = None

    @staticmethod
    def _parse_dhcp_opts(data: bytes) -> dict[int, bytes]:
        opts: dict[int, bytes] = {}
        i = 240
        while i < len(data):
            op = data[i]
            if op == 255:
                break
            if op == 0:
                i += 1
                continue
            if i + 1 >= len(data):
                break
            ln = data[i + 1]
            opts[op] = data[i + 2 : i + 2 + ln]
            i += 2 + ln
        return opts

    @staticmethod
    def _build_dhcp_reply(req: bytes, msg_type: int) -> bytes:
        pkt = bytearray(236)
        pkt[0] = 2
        pkt[1] = 1
        pkt[2] = 6
        pkt[4:8] = req[4:8]
        pkt[10:12] = req[10:12]
        pkt[16:20] = socket.inet_aton(MODEM_EWAN_IP)
        pkt[20:24] = socket.inet_aton(TR069_IP)
        pkt[28:44] = req[28:44]

        acs_url = f"http://{TR069_IP}:{TR069_PORT}/acs".encode("ascii")
        opts = bytearray(b"\x63\x82\x53\x63")
        opts += bytes([53, 1, msg_type])
        opts += bytes([54, 4]) + socket.inet_aton(TR069_IP)
        opts += bytes([51, 4]) + struct.pack("!I", 3600)
        opts += bytes([1, 4]) + socket.inet_aton(NETMASK)
        opts += bytes([3, 4]) + socket.inet_aton(TR069_IP)
        opts += bytes([6, 4]) + socket.inet_aton(TR069_IP)
        opts += bytes([43, len(acs_url)]) + acs_url
        opts += b"\xff"
        return bytes(pkt) + bytes(opts)

    def _dhcp_loop(self) -> None:
        assert self.recv_sock and self.send_sock
        while not self.stop_evt.is_set():
            try:
                data, _ = self.recv_sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(data) < 240 or data[236:240] != b"\x63\x82\x53\x63":
                continue
            opts = self._parse_dhcp_opts(data)
            mtype = opts.get(53, b"\x00")[0]
            vendor = opts.get(60, b"").decode("latin1", "replace")
            host = opts.get(12, b"").decode("latin1", "replace")
            if "TPLINK" not in vendor and "dslforum" not in vendor and "VC220" not in host:
                continue
            if mtype == 1:
                STATE.log(f"[DHCP] Modem baglanti istedi ({host}) -> IP ({MODEM_EWAN_IP}) ve yonlendirme gonderiliyor")
                self.send_sock.sendto(self._build_dhcp_reply(data, 2), ("255.255.255.255", 68))
            elif mtype == 3:
                STATE.log(f"[DHCP] Modem IP onayladi -> {MODEM_EWAN_IP} atandi")
                self.send_sock.sendto(self._build_dhcp_reply(data, 5), ("255.255.255.255", 68))
                with STATE.lock:
                    STATE.dhcp_ack = True

    @staticmethod
    def _build_dns_reply(req: bytes, answer_ip: str) -> bytes | None:
        if len(req) < 12:
            return None
        txid = req[0:2]
        flags_in = struct.unpack("!H", req[2:4])[0]
        if flags_in & 0x8000:
            return None  # zaten yanit
        qdcount = struct.unpack("!H", req[4:6])[0]
        if qdcount < 1:
            return None
        pos = 12
        qname_parts: list[str] = []
        while pos < len(req):
            ln = req[pos]
            if ln == 0:
                pos += 1
                break
            if (ln & 0xC0) == 0xC0:
                pos += 2
                break
            pos += 1
            if pos + ln > len(req):
                return None
            qname_parts.append(req[pos : pos + ln].decode("ascii", "replace"))
            pos += ln
        if pos + 4 > len(req):
            return None
        qtype, qclass = struct.unpack("!HH", req[pos : pos + 4])
        q_end = pos + 4
        rd_bit = flags_in & 0x0100
        if qtype == 1 and qclass == 1:
            hdr = txid + struct.pack("!HHHHH", 0x8400 | rd_bit, 1, 1, 0, 0)
            rr = b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 30, 4) + socket.inet_aton(answer_ip)
            return hdr + req[12:q_end] + rr
        # AAAA vb. icin NODATA
        hdr = txid + struct.pack("!HHHHH", 0x8400 | rd_bit, 1, 0, 0, 0)
        return hdr + req[12:q_end]

    def _dns_loop(self) -> None:
        assert self.dns_sock
        while not self.stop_evt.is_set():
            try:
                data, addr = self.dns_sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            rep = self._build_dns_reply(data, TR069_IP)
            if rep:
                try:
                    self.dns_sock.sendto(rep, addr)
                    with STATE.lock:
                        if not STATE.dns_hit:
                            STATE.dns_hit = True
                except OSError:
                    pass

    def _build_http_handler(self):
        class UnifiedHandler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):
                return

            def _send_bytes(self, payload: bytes, ctype: str = "application/octet-stream", close: bool = True):
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(payload)))
                if close:
                    self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(payload)

            def _send_file(self, path: pathlib.Path):
                sz = path.stat().st_size
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(sz))
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    with path.open("rb") as f:
                        while True:
                            buf = f.read(65536)
                            if not buf:
                                break
                            self.wfile.write(buf)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_GET(self):
                path = urllib.parse.urlparse(self.path).path
                if path == "/setup.sh":
                    STATE.log("[TR-069] Modem kurulum betigini cekti, gecici erisim kabugu aciliyor...")
                    self._send_bytes(SETUP_SCRIPT)
                    with STATE.lock:
                        STATE.script_fetched = True
                elif path == "/araclar/mtdinfo":
                    self._send_file(ARACLAR_DIR / "mtdinfo")
                elif path == "/araclar/mtdflash":
                    self._send_file(ARACLAR_DIR / "mtdflash")
                elif path == "/imaj/openwrt.bin":
                    self._send_file(IMAJ_PATH)
                elif path in ("/clone/slot1_kernel.bin", "/clone/slot1_rootfs.bin"):
                    if not STATE.backup_dir:
                        self.send_error(404)
                        return
                    fname = "slot1_kernel.bin" if path.endswith("kernel.bin") else "slot1_rootfs.bin"
                    fpath = STATE.backup_dir / "_slot0_clone" / fname
                    if not fpath.is_file():
                        self.send_error(404)
                        return
                    self._send_file(fpath)
                elif path == "/scripts/yedek_al.sh":
                    base_url = f"http://{TR069_IP}:{TR069_PORT}"
                    s1 = STATE.slot1_mtd if STATE.slot1_mtd is not None else 7
                    u1 = STATE.ubi_mtd if STATE.ubi_mtd is not None else 8
                    mtd_list = f"0 1 2 3 4 5 {s1} {u1}" if STATE.boot_slot == "SLAVE" else "0 1 2 3 4 5"
                    script = (
                        "#!/bin/sh\n"
                        "export PATH=/bin:/sbin:/usr/bin:/usr/sbin\n"
                        "trap '' 1\n"
                        "exec </dev/null >/tmp/kk_yedek_wrap.log 2>&1\n"
                        "LOG=/tmp/kk_yedek.log\n"
                        ": > $LOG\n"
                        "rm -f /tmp/kk_yedek.done /tmp/kk_yedek.err\n"
                        f"for i in {mtd_list}; do\n"
                        "  DEV=\"/dev/mtd$i\"\n"
                        "  if [ ! -e \"$DEV\" ]; then\n"
                        f"    [ -x /tmp/mtdflash ] || (wget -q -O /tmp/mtdflash {base_url}/araclar/mtdflash && chmod +x /tmp/mtdflash) || {{ echo HATA_INDIRME_mtdflash > /tmp/kk_yedek.err; exit 1; }}\n"
                        "    DEV=$(/tmp/mtdflash --mknod \"$i\" 2>>$LOG) || { echo HATA_YOK_mtd$i > /tmp/kk_yedek.err; exit 1; }\n"
                        "  fi\n"
                        "  [ -e \"$DEV\" ] || { echo HATA_YOK_mtd$i > /tmp/kk_yedek.err; exit 1; }\n"
                        "  echo \"mtd$i aktariliyor ($DEV)...\" >> $LOG\n"
                        f"  cat \"$DEV\" | curl -s -f --connect-timeout 10 -m 240 -H 'Expect:' -T - {base_url}/backup/mtd$i.bin\n"
                        "  rc=$?\n"
                        "  [ \"$DEV\" != \"/dev/mtd$i\" ] && rm -f \"$DEV\"\n"
                        "  if [ $rc -ne 0 ]; then\n"
                        "    echo \"HATA_CURL_mtd${i}_rc=${rc}\" > /tmp/kk_yedek.err\n"
                        "    exit 1\n"
                        "  fi\n"
                        "  echo \"mtd$i tamamlandi\" >> $LOG\n"
                        "done\n"
                        "echo DONE > /tmp/kk_yedek.done\n"
                    ).encode("ascii")
                    self._send_bytes(script, "text/plain")
                elif path == "/scripts/esitle_slot0.sh":
                    info = STATE.slot0_clone_info
                    if not info:
                        self.send_error(400)
                        return
                    base_url = f"http://{TR069_IP}:{TR069_PORT}"
                    k_sz, k_sha = info["kernel_size"], info["kernel_sha256"]
                    r_sz, r_sha = info["rootfs_size"], info["rootfs_sha256"]
                    s0 = STATE.slot0_mtd if STATE.slot0_mtd is not None else 4
                    script = (
                        "#!/bin/sh\n"
                        "export PATH=/bin:/sbin:/usr/bin:/usr/sbin\n"
                        "trap '' 1\n"
                        "exec </dev/null >/tmp/kk_clone_wrap.log 2>&1\n"
                        "LOG=/tmp/kk_clone.log\n"
                        ": > $LOG\n"
                        "rm -f /tmp/kk_clone.done /tmp/kk_clone.err\n"
                        f"cd /tmp && wget -q -O mtdflash {base_url}/araclar/mtdflash && chmod +x mtdflash || {{ echo HATA_INDIRME > /tmp/kk_clone.err; exit 1; }}\n"
                        f"echo '{k_sha}' > /tmp/want_k.sha\n"
                        f"echo '{r_sha}' > /tmp/want_r.sha\n"
                        "HASH_K=\"\"; HASH_R=\"\"\n"
                        "if command -v openssl >/dev/null 2>&1 || command -v sha256sum >/dev/null 2>&1; then\n"
                        "  HASH_K=/tmp/want_k.sha; HASH_R=/tmp/want_r.sha\n"
                        "fi\n"
                        f"./mtdflash {s0} {base_url}/clone/slot1_kernel.bin {k_sz} $HASH_K >> $LOG 2>&1 || {{ echo HATA_YAZMA_KERNEL > /tmp/kk_clone.err; exit 1; }}\n"
                        f"./mtdflash {s0 + 1} {base_url}/clone/slot1_rootfs.bin {r_sz} $HASH_R >> $LOG 2>&1 || {{ echo HATA_YAZMA_ROOTFS > /tmp/kk_clone.err; exit 1; }}\n"
                        "./mtdflash --set-bootflag 0 >> $LOG 2>&1 || { echo HATA_BOOTFLAG > /tmp/kk_clone.err; exit 1; }\n"
                        "echo DONE > /tmp/kk_clone.done\n"
                    ).encode("ascii")
                    self._send_bytes(script, "text/plain")
                elif path == "/scripts/kur_dualboot.sh":
                    sha, sz = get_image_sha256()
                    try:
                        s1, _ = _validate_slot1_target(STATE.slot1_mtd, STATE.ubi_mtd, STATE.mtd_sizes, sz)
                    except Exception as exc:
                        self.send_error(400, str(exc))
                        return
                    base_url = f"http://{TR069_IP}:{TR069_PORT}"
                    script = (
                        "#!/bin/sh\n"
                        "export PATH=/bin:/sbin:/usr/bin:/usr/sbin\n"
                        "trap '' 1\n"
                        "exec </dev/null >/tmp/kk_kur_wrap.log 2>&1\n"
                        "LOG=/tmp/kk_kur.log\n"
                        ": > $LOG\n"
                        "rm -f /tmp/kk_kur.done /tmp/kk_kur.err\n"
                        f"cd /tmp && wget -q -O mtdflash {base_url}/araclar/mtdflash && chmod +x mtdflash || {{ echo HATA_INDIRME > /tmp/kk_kur.err; exit 1; }}\n"
                        f"echo '{sha}' > /tmp/want.sha\n"
                        "HASH_ARG=\"\"\n"
                        "if command -v openssl >/dev/null 2>&1 || command -v sha256sum >/dev/null 2>&1; then\n"
                        "  HASH_ARG=/tmp/want.sha\n"
                        "fi\n"
                        f"./mtdflash {s1} {base_url}/imaj/openwrt.bin {sz} $HASH_ARG >> $LOG 2>&1 || {{ echo HATA_YAZMA > /tmp/kk_kur.err; exit 1; }}\n"
                        "./mtdflash --set-bootflag 1 >> $LOG 2>&1 || { echo HATA_BOOTFLAG > /tmp/kk_kur.err; exit 1; }\n"
                        "echo DONE > /tmp/kk_kur.done\n"
                    ).encode("ascii")
                    self._send_bytes(script, "text/plain")
                else:
                    self.send_error(404)

            def do_PUT(self):
                path = urllib.parse.urlparse(self.path).path
                if not path.startswith("/backup/"):
                    self.send_error(404)
                    return
                name = pathlib.Path(path).name
                if not re.fullmatch(r"mtd[0-8]\.bin", name) or not STATE.backup_dir:
                    self.send_error(400)
                    return
                STATE.backup_dir.mkdir(parents=True, exist_ok=True)
                out_path = STATE.backup_dir / name
                written = 0
                if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
                    with out_path.open("wb") as f:
                        while True:
                            line = self.rfile.readline()
                            if not line:
                                break
                            sz = int(line.split(b";", 1)[0].strip(), 16)
                            if sz == 0:
                                while self.rfile.readline() not in (b"", b"\r\n", b"\n"):
                                    pass
                                break
                            rem = sz
                            while rem > 0:
                                data = self.rfile.read(min(65536, rem))
                                if not data:
                                    break
                                f.write(data)
                                rem -= len(data)
                                written += len(data)
                            self.rfile.read(2)
                            with STATE.lock:
                                STATE.backup_progress[name] = written
                else:
                    rem = int(self.headers.get("Content-Length", "0"))
                    with out_path.open("wb") as f:
                        while rem > 0:
                            data = self.rfile.read(min(65536, rem))
                            if not data:
                                break
                            f.write(data)
                            rem -= len(data)
                            written += len(data)
                            with STATE.lock:
                                STATE.backup_progress[name] = written
                with STATE.lock:
                    STATE.backup_progress[name] = written
                self._send_bytes(b"", "text/plain")

            def do_POST(self):
                clen = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(clen).decode("utf-8", "replace") if clen > 0 else ""
                m_id = re.search(r"<[^:>]*:ID[^>]*>([^<]+)<", body)
                cwmp_id = m_id.group(1).strip() if m_id else "1"

                if "Inform" in body and "InformResponse" not in body:
                    STATE.log(f"[TR-069] Modem oturum acti (Inform id={cwmp_id})")
                    with STATE.lock:
                        STATE.inform_ok = True
                    resp = (
                        '<?xml version="1.0" encoding="UTF-8"?>\n'
                        '<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" '
                        'xmlns:SOAP-ENC="http://schemas.xmlsoap.org/soap/encoding/" '
                        'xmlns:xsd="http://www.w3.org/2001/XMLSchema" '
                        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
                        'xmlns:cwmp="urn:dslforum-org:cwmp-1-0">\n'
                        "  <SOAP-ENV:Header>\n"
                        f'    <cwmp:ID SOAP-ENV:mustUnderstand="1">{cwmp_id}</cwmp:ID>\n'
                        "  </SOAP-ENV:Header>\n"
                        "  <SOAP-ENV:Body>\n"
                        "    <cwmp:InformResponse><MaxEnvelopes>1</MaxEnvelopes></cwmp:InformResponse>\n"
                        "  </SOAP-ENV:Body>\n"
                        "</SOAP-ENV:Envelope>\n"
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", 'text/xml; charset="utf-8"')
                    self.send_header("Content-Length", str(len(resp)))
                    self.send_header("Set-Cookie", "JSESSIONID=kk26; Path=/")
                    self.end_headers()
                    self.wfile.write(resp)
                elif clen == 0 and not STATE.shell_ready:
                    STATE.log("[TR-069] Modeme gecici erisim betigi gonderiliyor...")
                    with STATE.lock:
                        STATE.download_sent = True
                    script_url = f"http://{TR069_IP}:{TR069_PORT}/setup.sh"
                    resp = (
                        '<?xml version="1.0" encoding="UTF-8"?>\n'
                        '<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" '
                        'xmlns:SOAP-ENC="http://schemas.xmlsoap.org/soap/encoding/" '
                        'xmlns:xsd="http://www.w3.org/2001/XMLSchema" '
                        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
                        'xmlns:cwmp="urn:dslforum-org:cwmp-1-0">\n'
                        "  <SOAP-ENV:Header>\n"
                        '    <cwmp:ID SOAP-ENV:mustUnderstand="1">1</cwmp:ID>\n'
                        "  </SOAP-ENV:Header>\n"
                        "  <SOAP-ENV:Body>\n"
                        "    <cwmp:Download>\n"
                        "      <CommandKey>kk26</CommandKey>\n"
                        "      <FileType>LIFEMOTE</FileType>\n"
                        f"      <URL>{script_url}</URL>\n"
                        "      <Username></Username>\n"
                        "      <Password></Password>\n"
                        f"      <FileSize>{len(SETUP_SCRIPT)}</FileSize>\n"
                        "      <TargetFileName>setup.sh</TargetFileName>\n"
                        "      <DelaySeconds>1</DelaySeconds>\n"
                        "      <SuccessURL></SuccessURL>\n"
                        "      <FailureURL></FailureURL>\n"
                        "    </cwmp:Download>\n"
                        "  </SOAP-ENV:Body>\n"
                        "</SOAP-ENV:Envelope>\n"
                    ).encode("utf-8")
                    self._send_bytes(resp, 'text/xml; charset="utf-8"', close=False)
                elif "DownloadResponse" in body:
                    self.send_response(204)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                elif "TransferComplete" in body:
                    STATE.log("[TR-069] Modem betigi calistirdigini bildirdi.")
                    with STATE.lock:
                        STATE.transfer_complete = True
                    resp = (
                        '<?xml version="1.0" encoding="UTF-8"?>\n'
                        '<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" '
                        'xmlns:cwmp="urn:dslforum-org:cwmp-1-0">\n'
                        "  <SOAP-ENV:Header>\n"
                        f'    <cwmp:ID SOAP-ENV:mustUnderstand="1">{cwmp_id}</cwmp:ID>\n'
                        "  </SOAP-ENV:Header>\n"
                        "  <SOAP-ENV:Body><cwmp:TransferCompleteResponse/></SOAP-ENV:Body>\n"
                        "</SOAP-ENV:Envelope>\n"
                    ).encode("utf-8")
                    self._send_bytes(resp, 'text/xml; charset="utf-8"', close=False)
                else:
                    self.send_response(204)
                    self.send_header("Content-Length", "0")
                    self.end_headers()

        return UnifiedHandler

    def start(self) -> None:
        if STATE.tr069_running:
            return
        self.stop_evt.clear()
        self.recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.recv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.recv_sock.bind(("0.0.0.0", 67))
        self.recv_sock.settimeout(1.0)

        self.send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.send_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.send_sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.send_sock.bind((TR069_IP, 67))

        UnifiedHandler = self._build_http_handler()
        self.httpd = http.server.ThreadingHTTPServer((TR069_IP, TR069_PORT), UnifiedHandler)
        self.dhcp_thread = threading.Thread(target=self._dhcp_loop, daemon=True)
        self.http_thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.dhcp_thread.start()
        self.http_thread.start()

        # 210129 vb. Option 43 desteklemeyen klasik surumler icin yerel DNS (:53) + HTTP (:80)
        try:
            self.dns_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.dns_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.dns_sock.bind((TR069_IP, 53))
            self.dns_sock.settimeout(1.0)
            self.dns_thread = threading.Thread(target=self._dns_loop, daemon=True)
            self.dns_thread.start()
        except OSError as exc:
            self.dns_sock = None
            STATE.log(f"[BILGI] Yerel DNS (53) acilamadi ({exc}); Adim 1 URL yonlendirmesi ile devam edilecek.")

        try:
            self.httpd80 = http.server.ThreadingHTTPServer((TR069_IP, 80), UnifiedHandler)
            self.http80_thread = threading.Thread(target=self.httpd80.serve_forever, daemon=True)
            self.http80_thread.start()
        except OSError as exc:
            self.httpd80 = None
            STATE.log(f"[BILGI] Ek HTTP (80) acilamadi ({exc}); 7547 portu kullanilacak.")

        STATE.tr069_running = True
        STATE.log(f"Yerel TR-069 sunucusu hazir ({TR069_IP}:{TR069_PORT})")

    def stop(self) -> None:
        self.stop_evt.set()
        for srv in (self.httpd, self.httpd80):
            if srv:
                try:
                    srv.shutdown()
                    srv.server_close()
                except Exception:
                    pass
        self.httpd = None
        self.httpd80 = None
        for sk in (self.recv_sock, self.send_sock, self.dns_sock):
            if sk:
                try:
                    sk.close()
                except Exception:
                    pass
        self.recv_sock = None
        self.send_sock = None
        self.dns_sock = None
        STATE.tr069_running = False


TR069_SRV = TR069ProvisioningServer()


# ============================================================================
# 5. Root Kabuk Istemcisi (Telnet 2324) ve Adim Isleyicileri
# ============================================================================
class RootShellClient:
    def __init__(self, host: str = MODEM_EWAN_IP, port: int = SHELL_PORT, timeout: float = 6.0) -> None:
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self._drain(0.6)

    def _drain(self, wait: float = 0.6) -> str:
        buf = b""
        self.sock.settimeout(wait)
        while True:
            try:
                d = self.sock.recv(4096)
                if not d:
                    break
                out = bytearray()
                i = 0
                while i < len(d):
                    if d[i] == 0xFF and i + 2 < len(d):
                        cmd, opt = d[i + 1], d[i + 2]
                        if cmd == 0xFD:
                            self.sock.sendall(bytes([0xFF, 0xFC, opt]))
                        elif cmd == 0xFB:
                            self.sock.sendall(bytes([0xFF, 0xFE, opt]))
                        i += 3
                    else:
                        out.append(d[i])
                        i += 1
                buf += bytes(out)
            except socket.timeout:
                break
        return buf.decode("utf-8", "replace")

    def run(self, cmd: str, wait: float = 1.2) -> str:
        self.sock.sendall((cmd + "\n").encode("utf-8"))
        time.sleep(0.25)
        return self._drain(wait)

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


def _probe_shell_and_mtdinfo(connect_timeout: float = 2.0) -> bool:
    try:
        sh = RootShellClient(timeout=connect_timeout)
    except Exception:
        return False
    try:
        base_url = f"http://{TR069_IP}:{TR069_PORT}"
        sh.run(f"cd /tmp && wget -q -O mtdinfo {base_url}/araclar/mtdinfo", 2.0)
        sh.run("chmod +x /tmp/mtdinfo", 0.5)
        out = sh.run("/tmp/mtdinfo", 1.5)
        proc_mtd = sh.run("cat /proc/mtd", 1.0)
        cmdline_raw = sh.run("cat /proc/cmdline 2>/dev/null", 1.0)
        proc_mtd_clean = _clean_shell_text(proc_mtd, "cat /proc/mtd")
        cmdline_clean = _clean_shell_text(cmdline_raw, "cat /proc/cmdline")
        sizes: dict[int, int] = {}
        for ln in proc_mtd_clean.splitlines():
            m = re.match(r"mtd(\d+):\s+([0-9a-fA-F]+)\s+", ln.strip())
            if m:
                sizes[int(m.group(1))] = int(m.group(2), 16)
        slot0_mtd, slot1_mtd, ubi_mtd = _parse_mtdinfo_indices(out)
        dual_ok = "DUALBOOT_OK=1" in out
        slot = "MASTER" if "BOOT_SLOT=MASTER" in out else ("SLAVE" if "BOOT_SLOT=SLAVE" in out else "UNKNOWN")
        with STATE.lock:
            STATE.shell_ready = True
            STATE.mtdinfo_out = _clean_shell_text(out, "/tmp/mtdinfo")
            STATE.proc_mtd_out = proc_mtd_clean
            STATE.cmdline_out = cmdline_clean
            STATE.mtd_sizes = sizes
            STATE.slot0_mtd = slot0_mtd
            STATE.slot1_mtd = slot1_mtd
            STATE.ubi_mtd = ubi_mtd
            STATE.dualboot_ok = dual_ok
            STATE.boot_slot = slot
        STATE.log(
            f"Modem yonetim kabugu acildi | Uyumluluk={int(dual_ok)} | Aktif Yuva={slot} | "
            f"MTD=(slot0={slot0_mtd}, slot1={slot1_mtd}, ubi={ubi_mtd})"
        )
        if cmdline_clean:
            STATE.log(f"Kernel cmdline: {cmdline_clean}")
        return True
    finally:
        sh.close()


def _ensure_lan_dhcp_if_apipa(iface: str, restore_tr069: bool = False) -> None:
    if not iface:
        return
    adapters = {a["name"]: a for a in list_adapters()}
    info = adapters.get(iface)
    if not info:
        return
    ip = info.get("ip", "")
    if restore_tr069 and (ip == TR069_IP or STATE.net_applied or NET_BACKUP_FILE.is_file()):
        STATE.log(f"{iface} uzerinde gecici {TR069_IP} ayari goruldu; Adim 1 oncesi normal aga donduruluyor...")
        TR069_SRV.stop()
        restore_network(iface)
        time.sleep(2.5)
        return
    if ip.startswith("169.254.") or not ip:
        STATE.log(f"{iface} gecici 169.254/IP yok durumunda; DHCP IP yenileniyor...")
        if os.name == "nt":
            _run_cmd(["ipconfig", "/renew", iface])
        else:
            for dh_cmd in (["nmcli", "device", "reapply", iface], ["dhclient", "-1", iface]):
                if _run_cmd(["which", dh_cmd[0]])[0] == 0:
                    _run_cmd(dh_cmd)
                    break


def check_step1_status(username: str, password: str, iface: str = "") -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.active_job = "check_step1"
            STATE.last_error = ""
        try:
            _ensure_lan_dhcp_if_apipa(iface, restore_tr069=True)
            STATE.log(f"Durum kontrolu: {STATE.modem_ip} uzerinde mevcut mod okunuyor...")
            cli = TpLinkWebClient(STATE.modem_ip)
            cli.login(username, password)
            sm = cli.get_sys_mode()
            ewan_info = cli.get_ewan_management_info()
            with STATE.lock:
                STATE.sys_mode_info = sm
                STATE.fw_profile = cli.auth_mode
                STATE.step1_checked = True
            if not ewan_info.get("found"):
                raise RuntimeError("Bu modemde EWAN_MANAGEMENT profili bulunamadi; surum farkli olabilir.")
            is_eth_ok = sm.get("mode") == "ETH" and (not sm.get("hasAutoEnable") or sm.get("autoEnable") == "0")
            if is_eth_ok:
                cli.configure_v21_tr069_and_ewan(ewan_info)
                with STATE.lock:
                    STATE.eth_mode_ready = True
                STATE.log(f"Adim 1 ZATEN HAZIR (profil={cli.auth_mode}): Modem ETH modunda. Kabloyu 4/WAN portuna takip Adim 2'ye gecebilirsiniz.")
            else:
                with STATE.lock:
                    STATE.eth_mode_ready = False
                STATE.log(f"Adim 1 henuz yapilmamis (profil={cli.auth_mode}, mod={sm.get('mode')}, autoEnable={sm.get('autoEnable')}). '1. Modemi Hazirla & Yeniden Baslat' butonuna basin.")
        except Exception as exc:
            with STATE.lock:
                STATE.last_error = str(exc)
            STATE.log(f"HATA (Durum Kontrolu): {exc}")
        finally:
            with STATE.lock:
                STATE.active_job = ""

    threading.Thread(target=worker, daemon=True).start()


def run_step1_eth_mode(username: str, password: str, iface: str = "") -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.active_job = "step1"
            STATE.last_error = ""
            STATE.eth_mode_ready = False
        try:
            _ensure_lan_dhcp_if_apipa(iface, restore_tr069=True)
            STATE.log(f"Adim 1: {STATE.modem_ip} modem arayuzune giris yapiliyor...")
            cli = TpLinkWebClient(STATE.modem_ip)
            cli.login(username, password)
            sm = cli.get_sys_mode()
            ewan_info = cli.get_ewan_management_info()
            with STATE.lock:
                STATE.sys_mode_info = sm
                STATE.fw_profile = cli.auth_mode
                STATE.step1_checked = True
            STATE.log(f"Modem profili={cli.auth_mode} | calisma modu={sm.get('mode')} (otomatik={sm.get('autoEnable')})")
            if not ewan_info.get("found"):
                raise RuntimeError("Bu modemde EWAN_MANAGEMENT profili bulunamadi; surum farkli olabilir.")
            is_eth_ok = sm.get("mode") == "ETH" and (not sm.get("hasAutoEnable") or sm.get("autoEnable") == "0")
            if is_eth_ok:
                cli.configure_v21_tr069_and_ewan(ewan_info)
                with STATE.lock:
                    STATE.eth_mode_ready = True
                STATE.log("Modem zaten ETH modunda. Kabloyu simdi 4/WAN portuna takip Adim 2 butonuna basabilirsiniz.")
                return
            STATE.log("Modem ETH moduna aliniyor ve yeniden baslatiliyor...")
            cli.set_eth_mode_and_reboot(has_auto_enable=bool(sm.get("hasAutoEnable", True)), ewan_info=ewan_info)
            with STATE.lock:
                STATE.active_job = "wait_eth_reboot"
            STATE.log("Modem yeniden basliyor; tam acilis bekleniyor (~40-70 sn)...")
            time.sleep(15.0)
            t0 = time.time()
            last_renew = 0.0
            while time.time() - t0 < 110:
                now = time.time()
                if now - last_renew >= 8.0:
                    last_renew = now
                    _ensure_lan_dhcp_if_apipa(iface)
                try:
                    c2 = TpLinkWebClient(STATE.modem_ip)
                    c2.login(username, password)
                    sm2 = c2.get_sys_mode()
                    with STATE.lock:
                        STATE.sys_mode_info = sm2
                        STATE.fw_profile = c2.auth_mode
                        STATE.step1_checked = True
                    if sm2.get("mode") == "ETH":
                        with STATE.lock:
                            STATE.eth_mode_ready = True
                        STATE.log("Modem ETH modunda TAM OLARAK ACILDI ve dogrulandi! Simdi kabloyu LAN1'den 4/WAN portuna takip Adim 2'ye basin.")
                        return
                except Exception:
                    pass
                time.sleep(3.0)
            raise TimeoutError("Modem 120 sn icinde yanit vermedi. Isiklari sabitlendiyse 'Durumu Kontrol Et' veya dogrudan Adim 2 ile devam edebilirsiniz.")
        except Exception as exc:
            with STATE.lock:
                STATE.last_error = str(exc)
            STATE.log(f"HATA (Adim 1): {exc}")
        finally:
            with STATE.lock:
                STATE.active_job = ""

    threading.Thread(target=worker, daemon=True).start()


def run_step2_tr069_shell(iface: str) -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.active_job = "step2"
            STATE.last_error = ""
            STATE.selected_iface = iface
            STATE.dhcp_ack = False
            STATE.inform_ok = False
            STATE.download_sent = False
            STATE.script_fetched = False
            STATE.transfer_complete = False
        try:
            apply_temp_network(iface)
            TR069_SRV.start()
            if _probe_shell_and_mtdinfo(1.5):
                return
            STATE.log("4/WAN portundan modem baglantisi bekleniyor (en fazla 150 sn)...")
            STATE.log("Ipucu: Kabloyu yeni taktiysaniz 10 sn bekleyin; ilerlemezse 4/WAN kablosunu cikarip 3 sn bekleyip geri takin.")
            t0 = time.time()
            last_probe = 0.0
            while time.time() - t0 < 150:
                now = time.time()
                if STATE.script_fetched:
                    time.sleep(1.5)
                    if _probe_shell_and_mtdinfo(2.5):
                        return
                elif STATE.dhcp_ack and now - last_probe >= 5.0:
                    last_probe = now
                    if _probe_shell_and_mtdinfo(1.2):
                        return
                time.sleep(0.6)
            raise TimeoutError("150 sn icinde modem yanit vermedi. Kablonun 4/WAN portuna takili oldugundan emin olup kabloyu cikar-tak yapin.")
        except Exception as exc:
            with STATE.lock:
                STATE.last_error = str(exc)
            STATE.log(f"HATA (Adim 2): {exc}")
        finally:
            with STATE.lock:
                STATE.active_job = ""

    threading.Thread(target=worker, daemon=True).start()


def run_step3_backup() -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.active_job = "backup"
            STATE.last_error = ""
            STATE.backup_done = False
            STATE.backup_progress = {}
        try:
            if not STATE.shell_ready:
                raise RuntimeError("Once Adim 2 ile modem erisimini acin.")
            bdir = BASE_DIR / f"yedek_{time.strftime('%Y%m%d_%H%M%S')}"
            bdir.mkdir(parents=True, exist_ok=True)
            with STATE.lock:
                STATE.backup_dir = bdir
            STATE.log(f"Adim 3: Orijinal modem yedegi aliniyor -> {bdir.name}/")
            sh = RootShellClient()
            try:
                base_url = f"http://{TR069_IP}:{TR069_PORT}"
                sh.run(f"wget -q -O /tmp/kk_y.sh {base_url}/scripts/yedek_al.sh", 2.0)
                sh.run("chmod +x /tmp/kk_y.sh && /tmp/kk_y.sh &", 0.6)
                t0 = time.time()
                while time.time() - t0 < 300:
                    chk = sh.run("cat /tmp/kk_yedek.done /tmp/kk_yedek.err 2>/dev/null", 1.0)
                    if "HATA_" in chk:
                        log_tail = sh.run("tail -n 15 /tmp/kk_yedek.log /tmp/kk_yedek_wrap.log 2>/dev/null", 1.0).strip()
                        raise RuntimeError(f"Yedekleme modem tarafinda hata verdi: {chk.strip()}" + (f"\n{log_tail}" if log_tail else ""))
                    if "DONE" in chk:
                        break
                    time.sleep(1.5)
                else:
                    raise TimeoutError("Yedekleme 300 sn icinde tamamlanmadi.")
            finally:
                sh.close()

            s1 = STATE.slot1_mtd if STATE.slot1_mtd is not None else 7
            u1 = STATE.ubi_mtd if STATE.ubi_mtd is not None else 8
            required_mtds = (0, 1, 2, 3, 4, 5, s1, u1) if STATE.boot_slot == "SLAVE" else (0, 1, 2, 3, 4, 5)
            for idx in required_mtds:
                fn = bdir / f"mtd{idx}.bin"
                if not fn.is_file():
                    raise RuntimeError(f"Eksik yedek dosyasi: {fn.name}")
                exp_sz = STATE.mtd_sizes.get(idx, 0)
                got_sz = fn.stat().st_size
                if exp_sz and got_sz != exp_sz:
                    raise RuntimeError(f"{fn.name} boyutu uyusmuyor: beklenen={exp_sz}, alinan={got_sz}")
            diag_text = (
                f"Tarih: {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                f"Aktif Yuva: {STATE.boot_slot}\n"
                f"SLOT0_MTD: {STATE.slot0_mtd}\n"
                f"SLOT1_MTD: {STATE.slot1_mtd}\n"
                f"UBI_MTD: {STATE.ubi_mtd}\n\n"
                f"=== /proc/cmdline ===\n{STATE.cmdline_out}\n\n"
                f"=== /proc/mtd ===\n{STATE.proc_mtd_out}\n\n"
                f"=== mtdinfo ===\n{STATE.mtdinfo_out}\n"
            )
            (bdir / "cihaz_bilgi.txt").write_text(diag_text, encoding="utf-8")
            with STATE.lock:
                STATE.backup_done = True
            if STATE.boot_slot == "SLAVE":
                STATE.log(
                    f"SLAVE tam yedeği alindi ({bdir.name}/: mtd0..5, mtd{s1}, mtd{u1}). "
                    "Modem su an Slot 1'den calistigi icin once 'Adim 3.5 — Slot 0 Esitle ve MASTER Yuvaya Gec' adimini calistirin."
                )
            else:
                STATE.log(f"Yedekleme tamamlandi ve dogrulandi: {bdir.name}/ (Bu klasoru guvenli bir yerde saklayin, paylasmayin.)")
        except Exception as exc:
            with STATE.lock:
                STATE.last_error = str(exc)
            STATE.log(f"HATA (Adim 3): {exc}")
        finally:
            with STATE.lock:
                STATE.active_job = ""

    threading.Thread(target=worker, daemon=True).start()


def run_step3b_clone_slave_to_master() -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.active_job = "clone_slot0"
            STATE.last_error = ""
            STATE.slot0_clone_done = False
        try:
            if not STATE.shell_ready or not STATE.dualboot_ok:
                raise RuntimeError("Once Adim 2 ile modem erisimini acin.")
            if STATE.boot_slot != "SLAVE":
                raise RuntimeError("Modem zaten MASTER (Slot 0) uzerinden calisiyor; Slot 0 esitleme gerekmez.")
            if not STATE.backup_done or not STATE.backup_dir:
                raise RuntimeError("Slot 0 esitleme icin once Adim 3 tam yedeğini (mtd0..5, mtd7, mtd8) alin.")

            s0 = STATE.slot0_mtd if STATE.slot0_mtd is not None else 4
            if STATE.mtd_sizes and ((s0 not in STATE.mtd_sizes) or ((s0 + 1) not in STATE.mtd_sizes)):
                raise RuntimeError(f"Slot 0 bolumleri (mtd{s0}, mtd{s0 + 1}) /proc/mtd icinde dogrulanamadi.")
            s1, u1 = _validate_slot1_target(
                STATE.slot1_mtd if STATE.slot1_mtd is not None else 7,
                STATE.ubi_mtd if STATE.ubi_mtd is not None else 8,
                STATE.mtd_sizes,
            )
            clone_info = prepare_slot1_clone_files(STATE.backup_dir, s1, u1)
            with STATE.lock:
                STATE.slot0_clone_info = clone_info
            STATE.log(
                f"Slot 1 -> Slot 0 esitleme imajlari hazirlandi "
                f"(kernel={clone_info['kernel_size']} B, rootfs={clone_info['rootfs_size']} B)."
            )

            sh = RootShellClient()
            try:
                base_url = f"http://{TR069_IP}:{TR069_PORT}"
                sh.run(f"wget -q -O /tmp/kk_clone.sh {base_url}/scripts/esitle_slot0.sh", 2.0)
                sh.run("chmod +x /tmp/kk_clone.sh && /tmp/kk_clone.sh &", 0.6)
                seen_len = 0
                t0 = time.time()
                while time.time() - t0 < 300:
                    log_txt = sh.run("cat /tmp/kk_clone.log 2>/dev/null", 1.2)
                    if len(log_txt) > seen_len:
                        for ln in log_txt[seen_len:].replace("\r", "\n").splitlines():
                            s_ln = ln.strip()
                            if s_ln and not s_ln.startswith("cat /tmp/kk_clone.log") and not s_ln.startswith("~ #"):
                                STATE.log(f"[MODEM-CLONE] {s_ln}")
                        seen_len = len(log_txt)
                    chk = sh.run("cat /tmp/kk_clone.done /tmp/kk_clone.err 2>/dev/null", 1.0)
                    if "HATA_" in chk:
                        raise RuntimeError(f"Slot 0 esitleme hatasi: {chk.strip()}")
                    if "DONE" in chk:
                        break
                    time.sleep(2.0)
                else:
                    raise TimeoutError("Slot 0 esitleme 300 sn icinde tamamlanmadi.")

                bf = sh.run("/tmp/mtdflash --bootflag", 1.0)
                if "BOOTFLAG=0" not in bf:
                    raise RuntimeError(f"Bootflag 0 olarak ayarlanamadi: {bf.strip()}")

                STATE.log("Slot 0 basariyla guncellendi ve BOOTFLAG=0 yapildi. Modem yeniden baslatiliyor (kabloyu cikarmayin)...")
                with STATE.lock:
                    STATE.shell_ready = False
                    STATE.dhcp_ack = False
                    STATE.inform_ok = False
                    STATE.download_sent = False
                    STATE.script_fetched = False
                    STATE.transfer_complete = False
                sh.run("reboot", 0.5)
            finally:
                sh.close()

            STATE.log("Modem esitlenmis Slot 0 (MASTER) ile acilana kadar bekleniyor (~50-90 sn)...")
            time.sleep(20.0)
            t_wait = time.time()
            last_probe = 0.0
            while time.time() - t_wait < 150:
                now = time.time()
                if STATE.script_fetched:
                    time.sleep(1.5)
                    if _probe_shell_and_mtdinfo(2.5):
                        break
                elif STATE.dhcp_ack and now - last_probe >= 4.0:
                    last_probe = now
                    if _probe_shell_and_mtdinfo(1.5):
                        break
                time.sleep(0.8)
            else:
                raise TimeoutError("Modem MASTER slottan acildiktan sonra 150 sn icinde erisim acilmadi; 4/WAN kablosunu cikar-tak yapip Adim 2'yi deneyin.")

            if STATE.boot_slot != "MASTER":
                raise RuntimeError(f"Beklenen yuva MASTER iken {STATE.boot_slot} gorundu! Loglari kontrol edin.")

            with STATE.lock:
                STATE.slot0_clone_done = True
            STATE.log("TEBRIKLER: Modem artik esitlenmis Slot 0 (MASTER) uzerinden calisiyor! Simdi Adim 4 ile OpenWrt kurabilirsiniz.")
        except Exception as exc:
            with STATE.lock:
                STATE.last_error = str(exc)
            STATE.log(f"HATA (Adim 3.5 Slot 0 Esitleme): {exc}")
        finally:
            with STATE.lock:
                STATE.active_job = ""

    threading.Thread(target=worker, daemon=True).start()


def run_step4_install(skip_backup: bool = False) -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.active_job = "install"
            STATE.last_error = ""
            STATE.install_done = False
            STATE.install_ok = False
            STATE.openwrt_ready = False
        try:
            if not STATE.shell_ready or not STATE.dualboot_ok:
                raise RuntimeError("Once Adim 2 dogrulamasini tamamlayin.")
            if STATE.boot_slot != "MASTER":
                raise RuntimeError(
                    "Modem su an Slot 1 (SLAVE) uzerinden calistigi icin doğrudan Slot 1'e yazilamaz! "
                    "Once Adim 3 yedegini alip 'Adim 3.5 — Slot 0 Esitle ve MASTER Yuvaya Gec' butonunu calistirin."
                )
            if not skip_backup and not STATE.backup_done:
                raise RuntimeError("Guvenlik geregi once Adim 3 ile modem yedeğinizi alin.")
            sha, sz = get_image_sha256()
            s1, u1 = _validate_slot1_target(STATE.slot1_mtd, STATE.ubi_mtd, STATE.mtd_sizes, sz)
            STATE.log(f"Imaj dosyasi dogrulandi ({sz} bayt). OpenWrt ikinci yuvaya yaziliyor (mtd{s1}+mtd{u1})...")
            sh = RootShellClient()
            try:
                base_url = f"http://{TR069_IP}:{TR069_PORT}"
                sh.run(f"wget -q -O /tmp/kk_k.sh {base_url}/scripts/kur_dualboot.sh", 2.0)
                sh.run("chmod +x /tmp/kk_k.sh && /tmp/kk_k.sh &", 0.6)
                seen_len = 0
                t0 = time.time()
                while time.time() - t0 < 240:
                    log_txt = sh.run("cat /tmp/kk_kur.log 2>/dev/null", 1.2)
                    if len(log_txt) > seen_len:
                        for ln in log_txt[seen_len:].replace("\r", "\n").splitlines():
                            s_ln = ln.strip()
                            if s_ln and not s_ln.startswith("cat /tmp/kk_kur.log") and not s_ln.startswith("~ #"):
                                STATE.log(f"[MODEM] {s_ln}")
                        seen_len = len(log_txt)
                    chk = sh.run("cat /tmp/kk_kur.done /tmp/kk_kur.err 2>/dev/null", 1.0)
                    if "HATA_" in chk:
                        raise RuntimeError(f"Yazma sirasinda hata: {chk.strip()}")
                    if "DONE" in chk:
                        break
                    time.sleep(2.0)
                else:
                    raise TimeoutError("Yazma islemi 240 sn icinde tamamlanmadi.")

                bf = sh.run("/tmp/mtdflash --bootflag", 1.0)
                if "BOOTFLAG=1" not in bf:
                    raise RuntimeError(f"Baslangic yuvasi ayarlanamadi: {bf.strip()}")
                STATE.log("Yazma ve dogrulama basarili! Modem OpenWrt ile yeniden baslatiliyor...")
                sh.run("reboot", 0.5)
            finally:
                sh.close()

            target_iface = STATE.selected_iface
            TR069_SRV.stop()
            restore_network(target_iface)
            with STATE.lock:
                STATE.install_done = True
                STATE.install_ok = True
                STATE.active_job = "wait_openwrt"
            STATE.log("Bilgisayar ag ayarlariniz normale donduruldu! Simdi kabloyu 4/WAN'dan cikarip LAN1 portuna takin.")

            t1 = time.time()
            last_renew = 0.0
            while time.time() - t1 < 180:
                now = time.time()
                if now - last_renew >= 8.0:
                    last_renew = now
                    if os.name == "nt" and target_iface:
                        rc_d, out_d = _run_ps(
                            f"(Get-NetIPInterface -InterfaceAlias '{target_iface}' -AddressFamily IPv4 -ErrorAction SilentlyContinue).Dhcp"
                        )
                        if rc_d == 0 and "Disabled" in out_d:
                            restore_network(target_iface)
                    _ensure_lan_dhcp_if_apipa(target_iface)
                try:
                    sk = socket.create_connection(("192.168.1.1", 80), timeout=2.0)
                    sk.close()
                    c = http.client.HTTPConnection("192.168.1.1", 80, timeout=3.0)
                    c.request("GET", "/")
                    r = c.getresponse()
                    b = r.read(1024).decode("utf-8", "replace")
                    c.close()
                    if "LuCI" in b or "OpenWrt" in b:
                        with STATE.lock:
                            STATE.openwrt_ready = True
                        STATE.log("OpenWrt 6.18.39 http://192.168.1.1/ adresinde acildi ve kullanima hazir!")
                        break
                except Exception:
                    pass
                time.sleep(2.5)
        except Exception as exc:
            with STATE.lock:
                STATE.last_error = str(exc)
            STATE.log(f"HATA (Adim 4): {exc}")
        finally:
            with STATE.lock:
                STATE.active_job = ""

    threading.Thread(target=worker, daemon=True).start()


def elevate_self() -> bool:
    if os.name != "nt" or is_admin():
        return False
    script_path = str(pathlib.Path(__file__).resolve())
    args = f'"{script_path}"'
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, str(BASE_DIR), 1)
    return ret > 32


# ============================================================================
# 6. Web Arayuzu (http://127.0.0.1:8080)
# ============================================================================
HTML_PAGE = r"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TP-Link VC220-G3u v2 (Tüm Sürümler) — UART'sız OpenWrt Kurulum Aracı</title>
<style>
  :root {
    color-scheme: dark;
    --bg:#0b1120; --surface:#111827; --card:#172033; --card2:#0f172a;
    --bd:#293548; --tx:#f1f5f9; --mut:#94a3b8;
    --pri:#3b82f6; --ac:#22c55e; --warn:#f59e0b; --err:#ef4444; --btn:#2563eb;
  }
  * { box-sizing:border-box; }
  body {
    margin:0;
    font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
    background:
      radial-gradient(ellipse 80% 45% at 50% -10%, rgba(59,130,246,.16), transparent),
      var(--bg);
    color:var(--tx);
    line-height:1.55;
    font-size:14px;
  }
  .wrap { max-width:960px; margin:24px auto 48px; padding:0 16px; }
  code {
    background:#090f1d; border:1px solid #243044; padding:1px 6px;
    border-radius:5px; font-size:12.5px; color:#e2e8f0;
  }

  .hdr {
    background:linear-gradient(135deg,#172554 0%,#0f172a 68%,#111827 100%);
    border:1px solid #2d3d57;
    border-radius:16px;
    padding:22px 24px 18px;
    margin-bottom:16px;
    box-shadow:0 10px 30px rgba(0,0,0,.28);
  }
  .hdr-top { display:flex; flex-wrap:wrap; align-items:flex-start; justify-content:space-between; gap:12px; }
  .hdr h1 { font-size:21px; margin:0 0 6px; letter-spacing:-.2px; }
  .hdr-ver {
    display:inline-flex; align-items:center; gap:6px;
    padding:4px 11px; border-radius:999px; font-size:12px; font-weight:700;
    color:#93c5fd; background:rgba(59,130,246,.14); border:1px solid rgba(59,130,246,.4);
    white-space:nowrap;
  }
  .sub { color:#cbd5e1; font-size:13.5px; margin:0; line-height:1.55; }
  .sub-mut { color:var(--mut); font-size:13px; margin:0 0 10px; line-height:1.5; }
  .pills { display:flex; flex-wrap:wrap; gap:8px; margin-top:14px; }
  .pill {
    display:inline-flex; align-items:center; gap:6px;
    padding:4px 11px; border-radius:999px; font-size:12px; font-weight:600;
    background:rgba(15,23,42,.88); border:1px solid var(--bd); color:#cbd5e1;
  }
  .pill.ok { border-color:rgba(34,197,94,.45); color:#86efac; background:rgba(22,163,74,.14); }
  .pill.warn { border-color:rgba(245,158,11,.45); color:#fde68a; background:rgba(217,119,6,.14); }

  .stepper { display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-bottom:16px; }
  @media(max-width:760px){ .stepper{ grid-template-columns:repeat(2,1fr); } }
  @media(max-width:480px){ .stepper{ grid-template-columns:1fr; } }
  .st {
    background:var(--card); border:1px solid var(--bd); border-radius:12px;
    padding:10px 12px; display:flex; align-items:center; gap:10px; transition:.2s;
  }
  .st.active { border-color:var(--pri); background:rgba(59,130,246,.1); box-shadow:0 0 0 1px rgba(59,130,246,.18); }
  .st.done { border-color:rgba(34,197,94,.5); background:rgba(34,197,94,.08); }
  .st.warn { border-color:rgba(245,158,11,.55); background:rgba(245,158,11,.1); }
  .st-num {
    width:26px; height:26px; border-radius:999px; display:grid; place-items:center;
    font-weight:700; font-size:12px; background:#243044; color:#cbd5e1; flex-shrink:0;
  }
  .st.active .st-num { background:var(--pri); color:#fff; }
  .st.done .st-num { background:var(--ac); color:#052e16; }
  .st.warn .st-num { background:var(--warn); color:#052e16; }
  .st-title { font-size:12.5px; font-weight:700; }
  .st-sub { font-size:11px; color:var(--mut); }

  .card {
    background:var(--card); border:1px solid var(--bd); border-radius:14px;
    padding:18px 20px; margin-bottom:14px;
    box-shadow:0 4px 18px rgba(0,0,0,.18); transition:.2s;
  }
  .card.active-card { border-color:var(--pri); box-shadow:0 0 0 1px rgba(59,130,246,.22), 0 6px 22px rgba(0,0,0,.25); }
  .card.done-card { border-color:rgba(34,197,94,.42); }
  .card-head { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px; margin-bottom:10px; }
  .card-title { display:flex; align-items:center; gap:10px; margin:0; font-size:16px; font-weight:700; }
  .step {
    background:var(--pri); color:#fff; font-size:11.5px; font-weight:700;
    padding:3px 10px; border-radius:999px; letter-spacing:.2px;
  }
  .step-net { background:#334155; color:#e2e8f0; }
  .step-warn { background:#b45309; color:#fef3c7; }
  .step-ok { background:#16a34a; color:#fff; }
  .step-log { background:#1e293b; color:#93c5fd; border:1px solid #334155; }
  .badge {
    font-size:11.5px; font-weight:700; padding:3px 10px; border-radius:999px;
    border:1px solid var(--bd); color:var(--mut); background:var(--card2);
  }
  .badge.ok { color:#86efac; border-color:rgba(34,197,94,.5); background:rgba(34,197,94,.12); }
  .badge.ready { color:#93c5fd; border-color:rgba(59,130,246,.5); background:rgba(59,130,246,.12); }
  .badge.warn { color:#fde68a; border-color:rgba(245,158,11,.5); background:rgba(217,119,6,.14); }

  .row { display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin:10px 0; }
  .fields { display:grid; grid-template-columns:1fr 1fr 1.6fr; gap:12px; margin:10px 0 12px; }
  @media(max-width:720px){ .fields{ grid-template-columns:1fr; } }
  .fld label { display:block; font-size:12.5px; font-weight:600; color:#cbd5e1; margin-bottom:5px; }
  .pw-wrap { display:flex; gap:6px; }
  label { font-size:13px; color:#cbd5e1; }
  input[type=text], input[type=password], input:not([type]), select {
    background:var(--card2); color:var(--tx); border:1px solid var(--bd);
    border-radius:9px; padding:8px 11px; font-size:13.5px; transition:.15s;
  }
  .fld input { width:100%; }
  select { min-width:340px; max-width:100%; flex:1 1 320px; }
  input:focus, select:focus { outline:none; border-color:var(--pri); box-shadow:0 0 0 2px rgba(59,130,246,.18); }

  button {
    background:var(--btn); color:#fff; border:none; border-radius:9px;
    padding:9px 15px; font-size:13px; font-weight:600; cursor:pointer;
    transition:.15s; display:inline-flex; align-items:center; gap:6px;
  }
  button:hover:not(:disabled) { filter:brightness(1.1); transform:translateY(-1px); }
  button:active:not(:disabled) { transform:translateY(0); }
  button:disabled { opacity:.42; cursor:not-allowed; }
  .btn-ok { background:#16a34a; }
  .btn-warn { background:#b45309; }
  .btn-sec { background:#334155; }
  .btn-mini { padding:8px 12px; font-size:12.5px; white-space:nowrap; }

  .chk-row {
    display:inline-flex; align-items:center; gap:8px; background:var(--card2);
    border:1px solid var(--bd); border-radius:9px; padding:8px 12px;
    font-size:12.5px; color:#cbd5e1; cursor:pointer;
  }
  .chk-row input { accent-color:var(--pri); margin:0; }

  .alert {
    padding:11px 14px; border-radius:10px; font-size:13px; margin:10px 0 0;
    background:rgba(59,130,246,.1); border-left:4px solid var(--pri);
    color:#dbeafe; line-height:1.5;
  }
  .alert.ok { background:rgba(34,197,94,.12); border-color:var(--ac); color:#bbf7d0; }
  .alert.err { background:rgba(239,68,68,.15); border-color:var(--err); color:#fecaca; }
  .alert.warn { background:rgba(245,158,11,.12); border-color:var(--warn); color:#fde68a; }

  pre {
    background:#020617; color:#a7f3d0; border:1px solid #1e293b; border-radius:10px;
    padding:13px; font-size:12px; line-height:1.45; max-height:270px; overflow:auto;
    white-space:pre-wrap; word-break:break-word; margin:10px 0 0;
  }
  details { margin-top:10px; font-size:13px; color:var(--mut); }
  summary { cursor:pointer; color:#cbd5e1; font-weight:600; }

  .bak-wrap { margin-top:10px; display:none; background:var(--card2); border:1px solid var(--bd); border-radius:10px; padding:10px 12px; }
  .bak-bar-bg { height:10px; background:#020617; border-radius:999px; overflow:hidden; border:1px solid #243044; }
  .bak-bar { height:100%; width:0%; background:linear-gradient(90deg,#3b82f6,#22c55e); transition:width .35s ease; }

  .ftr {
    margin-top:18px; padding:14px 18px; border:1px solid var(--bd); border-radius:14px;
    background:var(--card2); display:flex; flex-wrap:wrap; gap:10px 16px;
    align-items:center; justify-content:space-between; font-size:12.5px; color:var(--mut);
  }
  .ftr a { color:#93c5fd; text-decoration:none; font-weight:600; }
  .ftr a:hover { text-decoration:underline; color:#bfdbfe; }
  .ftr-links { display:flex; flex-wrap:wrap; gap:12px; align-items:center; }
</style>
</head>
<body>
<div class="wrap">
  <div class="hdr">
    <div class="hdr-top">
      <div>
        <h1>TP-Link VC220-G3u v2 — UART'sız OpenWrt Kurulum Aracı</h1>
        <p class="sub">Kasa açmadan, yalnızca Ethernet kablosuyla <b>tüm stok sürümlere</b> (<code>210129</code>, <code>230301</code>, <code>241120</code>, <code>260605</code>) OpenWrt 6.18.39 kurar. Orijinal TP-Link yazılımınız silinmez; dilediğiniz zaman tek komutla geri dönebilirsiniz.</p>
      </div>
      <span class="hdr-ver">V3.6.2 · Dual-Boot</span>
    </div>
    <div class="pills" id="pills"></div>
  </div>

  <div class="stepper">
    <div class="st" id="st1"><div class="st-num">1</div><div><div class="st-title">Modemi Hazırla</div><div class="st-sub" id="st1_sub">ETH Modu (LAN1)</div></div></div>
    <div class="st" id="st2"><div class="st-num">2</div><div><div class="st-title">4/WAN Erişimi</div><div class="st-sub" id="st2_sub">TR-069 &amp; mtdinfo</div></div></div>
    <div class="st" id="st3"><div class="st-num">3</div><div><div class="st-title">Tam Yedekleme</div><div class="st-sub" id="st3_sub">mtd0..5 / Slot 0</div></div></div>
    <div class="st" id="st4"><div class="st-num">4</div><div><div class="st-title">OpenWrt Kurulumu</div><div class="st-sub" id="st4_sub">Slot 1 (Dual-Boot)</div></div></div>
  </div>

  <div id="admin_box"></div>
  <div id="banner"></div>

  <div class="card">
    <div class="card-head">
      <h2 class="card-title"><span class="step step-net">Ağ</span> Bağlantısı Seçimi</h2>
      <span class="badge" id="badge_net">Ethernet</span>
    </div>
    <p class="sub-mut" style="margin-bottom:6px">Modeme kablo ile bağlı Ethernet kartını seçin:</p>
    <div class="row" style="margin-top:4px">
      <select id="iface" aria-label="Modeme Kablo ile Bağlı Ethernet Kartı"></select>
      <button class="btn-sec" onclick="loadAdapters()">Listeyi Yenile</button>
      <button id="btn_restore" class="btn-sec" onclick="post('/api/restore_net', {iface:val('iface')})">Ağ Ayarlarını Normale Döndür</button>
    </div>
    <p class="sub-mut" style="margin:6px 0 0"><b>Ağ Ayarlarını Normale Döndür nedir?</b> Normal kurulumda buna basmanız gerekmez; işlem bitince geçici ayarlar otomatik kapatılır. Yalnızca işlemi yarıda bırakırsanız veya Ethernet kartınız geçici <code>10.99.99.1</code> adresinde kalırsa normal otomatik IP'ye (DHCP) dönmek için kullanılır.</p>
    <div class="alert warn">Bilgisayarınızda başka bir internet bağlantısı (örneğin Wi-Fi veya ikinci bir ağ kartı) varsa onu seçmeyin; yalnızca OpenWrt kuracağınız modeme kabloyla bağlı olan kartı seçin.</div>
  </div>

  <div class="card" id="card1">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Adım 1</span> Modemi Hazırlama (Kablo LAN1'deyken)</h2>
      <span class="badge" id="badge1">Bekliyor</span>
    </div>
    <p class="sub-mut">Tarayıcıdan modeminizin ayar sayfasına (örneğin <code>http://192.168.1.1</code>) giriş yaparken kullandığınız <b>mevcut IP adresini, kullanıcı adını ve gerçek giriş şifresini</b> yazıp kontrol edin. Hazır değilse araç 4/WAN portunu aktif hale getirip (~45 sn) yeniden başlatır.</p>
    <div class="fields">
      <div class="fld">
        <label for="modem_ip">Modem Arayüzü IP</label>
        <input id="modem_ip" value="192.168.1.1" title="Değiştirmediyseniz 192.168.1.1 olarak bırakın">
      </div>
      <div class="fld">
        <label for="web_user">Arayüz Kullanıcı Adı</label>
        <input id="web_user" value="admin">
      </div>
      <div class="fld">
        <label for="web_pass">Mevcut Arayüz Şifreniz</label>
        <div class="pw-wrap">
          <input id="web_pass" type="password" value="" placeholder="Modem giriş şifrenizi yazın">
          <button type="button" class="btn-sec btn-mini" onclick="togglePass()">Göster</button>
        </div>
      </div>
    </div>
    <div class="row">
      <button id="btn1_chk" onclick="checkStep1()">Mevcut Durumu Kontrol Et</button>
      <button id="btn1" class="btn-warn" onclick="step1()" disabled>1. Modemi Hazırla &amp; Yeniden Başlat</button>
    </div>
    <div id="step1_status" class="alert"><b>Önemli:</b> Buraya modemin arkasındaki Wi-Fi şifresini değil, <code>http://192.168.1.1</code> arayüzüne girerken kullandığınız <b>mevcut gerçek şifreyi</b> yazın ve önce <b>Mevcut Durumu Kontrol Et</b> butonuna basın (hazır değilse hazırlama butonu aktif olur).</div>
  </div>

  <div class="card" id="card2">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Adım 2</span> Kabloyu 4/WAN Portuna Taşıyıp Erişim Açma</h2>
      <span class="badge" id="badge2">Bekliyor</span>
    </div>
    <div class="alert" style="margin-top:0">Modem yeniden açılınca kabloyu modemin arkasındaki <b>LAN1</b> portundan çıkarıp <b>4/WAN</b> portuna takın. Ardından butona basın; hiçbir komut yazmanıza gerek kalmadan geçici ağ/güvenlik duvarı izni otomatik ayarlanır ve işlem bitiminde otomatik kapatılır.</div>
    <div class="row" style="margin-bottom:0">
      <button id="btn2" onclick="step2()">2. Kabloyu 4/WAN'a Taktım, Erişimi Aç</button>
    </div>
    <details id="manual_cmd_det" style="display:none">
      <summary>Yönetici izni veremediyseniz elle kullanılacak PowerShell komutlarını göster</summary>
      <pre id="manual_cmds"></pre>
    </details>
    <pre id="mtdinfo_box" style="display:none"></pre>
  </div>

  <div class="card" id="card3">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Adım 3</span> Orijinal Modem Yedeğini Bilgisayara Kaydetme</h2>
      <span class="badge" id="badge3">Bekliyor</span>
    </div>
    <p class="sub-mut">Devam etmeden önce modeminizin yedeğini bilgisayarınıza alın (<code>MASTER</code> yuvada <code>mtd0..5</code> ~35.5 MB; <code>SLAVE</code> yuvada ek olarak <code>mtd7..8</code>). Bu yedeği başkalarıyla paylaşmayın.</p>
    <div class="row" style="margin-bottom:0">
      <button id="btn3" onclick="post('/api/step3', {})">3. Yedeği Bilgisayara Kaydet</button>
      <label class="chk-row"><input type="checkbox" id="skip_bak"> Zaten tam yedeğim var (yalnızca MASTER yuvada atla)</label>
    </div>
    <div class="bak-wrap" id="bak_wrap">
      <div class="bak-bar-bg"><div class="bak-bar" id="bak_bar"></div></div>
    </div>
    <div id="bak_info" class="sub-mut" style="margin-top:8px;margin-bottom:0"></div>
  </div>

  <div class="card" id="card_step3b" style="display:none; border-color:var(--warn)">
    <div class="card-head">
      <h2 class="card-title"><span class="step step-warn">Adım 3.5</span> Slot 0 Eşitleme ve Güvenli MASTER Geçişi (SLAVE Modu)</h2>
      <span class="badge warn" id="badge3b">Gerekli</span>
    </div>
    <div id="step3b_info" class="alert warn" style="margin-top:0">Modeminiz şu an <b>2. yuvadan (SLAVE / Slot 1)</b> çalışıyor. Doğrudan kurulum eski ve uyumsuz bir <code>Slot 0</code>'a düşmeye yol açabilir. Bu adım önce aldığınız <code>Slot 1 (mtd7+mtd8)</code> yedeğini doğrulayarak <code>Slot 0 (mtd4+mtd5)</code> üzerine kopyalar, başlangıç yuvasını <b>MASTER (0)</b> yapar ve modemi yeniden başlatır. <b>Kabloyu 4/WAN portundan çıkarmayın!</b></div>
    <div class="row" style="margin-bottom:0">
      <button id="btn3b" class="btn-warn" onclick="step3b()">3.5. Slot 0'ı Eşitle ve MASTER Yuvaya Geç</button>
    </div>
  </div>

  <div class="card" id="card4">
    <div class="card-head">
      <h2 class="card-title"><span class="step step-ok">Adım 4</span> OpenWrt 6.18.39 Kurulumu ve Bitiriş</h2>
      <span class="badge" id="badge4">Bekliyor</span>
    </div>
    <p class="sub-mut">Modem <b>MASTER (Slot 0)</b> konumundayken OpenWrt ikinci yuvaya (<code>Slot 1</code>) kurulur. Kurulum tamamlandığında araç bilgisayarınızın ağ ve güvenlik duvarı ayarlarını otomatik olarak eski haline döndürür; sizden yalnızca kabloyu tekrar <b>LAN1</b> portuna takmanız istenir.</p>
    <div class="row" style="margin-bottom:0">
      <button id="btn4" class="btn-ok" onclick="step4()">4. OpenWrt Kur &amp; Başlat</button>
    </div>
  </div>

  <div class="card">
    <div class="card-head">
      <h2 class="card-title"><span class="step step-log">Günlük</span> İşlem Çıktısı</h2>
      <span class="badge" id="badge_log">Canlı</span>
    </div>
    <pre id="logs"></pre>
  </div>

  <footer class="ftr">
    <div><a href="https://techolay.net/sosyal/" target="_blank" rel="noopener noreferrer">Techolay Topluluğu</a> adına <a href="https://github.com/sarss58" target="_blank" rel="noopener noreferrer">@sarss58</a> tarafından hazırlanmıştır · TP-Link VC220-G3u v2 OpenWrt 6.18.39 (V3.6.2)</div>
    <div class="ftr-links">
      <a href="https://github.com/sarss58/vc220-g3u-v2-openwrt-kolay-kurulum" target="_blank" rel="noopener noreferrer">GitHub: Kolay Kurulum</a>
      <span>·</span>
      <a href="https://github.com/sarss58/vc220-g3u-v2-openwrt-acik-kaynak-derleme" target="_blank" rel="noopener noreferrer">Açık Kaynak Derleme</a>
    </div>
    <div style="flex-basis:100%;font-size:11.5px;line-height:1.45;border-top:1px solid rgba(148,163,184,.18);padding-top:8px;"><b>Sorumluluk Reddi:</b> Bu araç yalnızca eğitim, araştırma ve kullanıcının kendi mülkiyetinde bulunan cihazlarda bireysel kullanım amacıyla "olduğu gibi" (AS-IS) sunulmaktadır. İnternet servis sağlayıcılarına (İSS) ait kiralık/emanet cihazlarda veya garanti kapsamındaki ürünlerde kullanılması önerilmez; donanım arızası, garanti kaybı, veri kaybı veya sözleşmesel/hukuki tüm sorumluluk tamamen kullanıcıya aittir.</div>
  </footer>
</div>

<script>
const val = id => document.getElementById(id).value;
async function post(url, body) {
  const r = await fetch(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  return r.json();
}
async function elevateNow() {
  const res = await post('/api/elevate', {});
  if (res.ok) {
    document.getElementById('admin_box').innerHTML = '<div class="alert ok">Yönetici penceresi açıldı — bu eski pencereyi kapatıp yeni açılan sayfadan devam edebilirsiniz.</div>';
  }
}
async function loadAdapters() {
  const r = await fetch('/api/adapters');
  const d = await r.json();
  const sel = document.getElementById('iface');
  const cur = sel.value;
  sel.innerHTML = '';
  for (const a of d.adapters) {
    const opt = document.createElement('option');
    opt.value = a.name;
    let tag = '';
    if (a.recommended && !a.apipa) tag = ' [ÖNERİLEN — Modem bu kartta]';
    else if (a.apipa) tag = ' [Modem kartı — IP yenilenecek]';
    else if (a.virtual) tag = ' [Sanal Adaptör]';
    else if (a.wan_warning) tag = ' [DİKKAT — Farklı ağ/internet]';
    opt.textContent = `${a.name} (${a.status}) — ${a.ip || 'IP yok'}${tag}`;
    if (!cur && a.recommended) opt.selected = true;
    sel.appendChild(opt);
  }
  if (cur) sel.value = cur;
  updateManualCmds();
}
function updateManualCmds() {
  const ifn = val('iface') || 'Ethernet';
  document.getElementById('manual_cmds').textContent =
`# Kurulum oncesi (Yonetici PowerShell):
netsh interface ip set address name="${ifn}" static 10.99.99.1 255.255.255.0
New-NetFirewallRule -DisplayName "KK-TR069-UDP67" -Direction Inbound -Protocol UDP -LocalPort 67 -Action Allow
New-NetFirewallRule -DisplayName "KK-TR069-UDP53" -Direction Inbound -Protocol UDP -LocalPort 53 -Action Allow
New-NetFirewallRule -DisplayName "KK-TR069-TCP80" -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow
New-NetFirewallRule -DisplayName "KK-TR069-TCP7547" -Direction Inbound -Protocol TCP -LocalPort 7547 -Action Allow

# Kurulum bitince eski haline dondurmek icin (Yonetici PowerShell):
netsh interface ip set address name="${ifn}" dhcp
Remove-NetFirewallRule -DisplayName "KK-TR069-UDP67"
Remove-NetFirewallRule -DisplayName "KK-TR069-UDP53"
Remove-NetFirewallRule -DisplayName "KK-TR069-TCP80"
Remove-NetFirewallRule -DisplayName "KK-TR069-TCP7547"`;
}
document.getElementById('iface').addEventListener('change', updateManualCmds);
function togglePass() {
  const el = document.getElementById('web_pass');
  el.type = (el.type === 'password') ? 'text' : 'password';
}
function checkStep1() {
  if (!val('web_pass')) { alert('Lütfen önce "Mevcut Arayüz Şifreniz" kutusuna modem giriş şifrenizi yazın.'); return; }
  post('/api/check_step1', {modem_ip: val('modem_ip'), user: val('web_user'), pass: val('web_pass'), iface: val('iface')});
}
function step1() {
  if (!val('web_pass')) { alert('Lütfen önce "Mevcut Arayüz Şifreniz" kutusuna modem giriş şifrenizi yazın.'); return; }
  post('/api/step1', {modem_ip: val('modem_ip'), user: val('web_user'), pass: val('web_pass'), iface: val('iface')});
}
function step2() { post('/api/step2', {iface: val('iface')}); }
function step3b() { post('/api/step3b', {}); }
function step4() { post('/api/step4', {skip_backup: document.getElementById('skip_bak').checked}); }

function setStepUI(num, state, subText, badgeText) {
  const st = document.getElementById('st' + num);
  const sub = document.getElementById('st' + num + '_sub');
  const card = document.getElementById('card' + num);
  const badge = document.getElementById('badge' + num);
  if (st) {
    st.className = 'st' + (state ? ' ' + state : '');
    const n = st.querySelector('.st-num');
    if (n) n.textContent = (state === 'done') ? '✓' : String(num);
  }
  if (sub && subText) sub.textContent = subText;
  if (card) {
    card.className = 'card' + (state === 'active' ? ' active-card' : state === 'done' ? ' done-card' : '');
  }
  if (badge && badgeText) {
    badge.textContent = badgeText;
    badge.className = 'badge' + (state === 'done' ? ' ok' : state === 'active' ? ' ready' : state === 'warn' ? ' warn' : '');
  }
}

async function refresh() {
  const r = await fetch('/api/state');
  const s = await r.json();
  const busy = !!s.active_job;

  document.getElementById('pills').innerHTML = [
    `<span class="pill ${s.is_admin?'ok':'warn'}">${s.is_admin?'Yönetici İzni: Açık (Tam Otomatik)':'Yönetici İzni: Kapalı'}</span>`,
    `<span class="pill ${s.eth_mode_ready?'ok':''}">Adım 1 (ETH): ${s.eth_mode_ready?'Hazır':'Bekliyor'}</span>`,
    `<span class="pill ${s.net_applied?'warn':''}">Geçici Ağ: ${s.net_applied?'Açık (10.99.99.1)':'Normal'}</span>`,
    `<span class="pill ${s.shell_ready?'ok':''}">Adım 2 (Erişim): ${s.shell_ready?'Açık':'Bekliyor'}</span>`,
    s.boot_slot ? `<span class="pill ${s.boot_slot==='MASTER'?'ok':'warn'}">Aktif Yuva: ${s.boot_slot}</span>` : '',
    `<span class="pill ${s.backup_done?'ok':''}">Adım 3 (Yedek): ${s.backup_done?'Kaydedildi':'Bekliyor'}</span>`,
    `<span class="pill ${s.openwrt_ready?'ok':''}">Adım 4 (OpenWrt): ${s.openwrt_ready?'Hazır!':'Bekliyor'}</span>`
  ].join('');

  const ab = document.getElementById('admin_box');
  const mcd = document.getElementById('manual_cmd_det');
  if (!s.is_admin && s.os_name === 'nt') {
    ab.innerHTML = `<div class="alert warn"><b>Tam otomatik mod için yönetici izni gerekiyor.</b> Program yönetici olarak açılmadığı için geçici IP/güvenlik duvarı ayarını kendisi yapamaz. Aşağıdaki butona basıp onaylayın (veya <code>BASLAT.bat</code> dosyasına sağ tıklayıp <b>Yönetici olarak çalıştır</b> deyin):<div class="row" style="margin-bottom:0"><button class="btn-warn" onclick="elevateNow()">Yönetici Yetkisiyle Yeniden Başlat</button></div></div>`;
    mcd.style.display = 'block';
  } else if (!s.is_admin) {
    ab.innerHTML = `<div class="alert warn">Lütfen Linux'ta aracı <code>sudo ./baslat.sh</code> komutuyla çalıştırın.</div>`;
  } else {
    ab.innerHTML = '';
    mcd.style.display = 'none';
  }

  let ban = '';
  if (s.last_error) ban = `<div class="alert err">${s.last_error}</div>`;
  else if (s.active_job === 'wait_eth_reboot') ban = `<div class="alert warn">⏳ Modem <b>ETH</b> modunda yeniden başlatılıyor (~45–60 sn). Tam açılış otomatik yakalanacak; kabloyu henüz çıkarmayın...</div>`;
  else if (s.active_job === 'clone_slot0') ban = `<div class="alert warn">⏳ <b>Adım 3.5:</b> Slot 1 yazılımı <b>Slot 0 (MASTER)</b> üzerine eşitleniyor ve modem 4/WAN üzerinde yeniden başlatılıyor... Kabloyu çıkarmayın!</div>`;
  else if (s.eth_mode_ready && !s.shell_ready && !s.slot0_clone_done) ban = `<div class="alert ok">✅ Modem <b>ETH</b> modunda açıldı ve hazır! Şimdi kabloyu <b>LAN1</b>'den çıkarıp <b>4/WAN</b> portuna takın ve <b>Adım 2</b> butonuna basın.</div>`;
  else if (s.boot_slot === 'SLAVE' && s.shell_ready) ban = `<div class="alert warn">⚠️ Modem şu an <b>SLAVE (Slot 1)</b> yuvasından çalışıyor. Önce <b>Adım 3</b> ile yedeği alın, ardından açılan <b>Adım 3.5</b> ile Slot 0'ı eşitleyip MASTER yuvaya geçin.</div>`;
  else if (s.active_job === 'wait_openwrt') ban = `<div class="alert warn">Kurulum tamamlandı ve bilgisayarınızın ağ ayarları normale döndürüldü! Şimdi kabloyu 4/WAN portundan çıkarıp <b>LAN1</b> portuna takın — <code>http://192.168.1.1</code> bekleniyor...</div>`;
  else if (s.openwrt_ready) ban = `<div class="alert ok">OpenWrt 6.18.39 açıldı! <a href="http://192.168.1.1" target="_blank" style="color:#86efac">http://192.168.1.1</a> (kullanıcı: <b>root</b>, ilk girişte şifre boş).</div>`;
  document.getElementById('banner').innerHTML = ban;

  const b1 = document.getElementById('btn1');
  const b1c = document.getElementById('btn1_chk');
  if (b1c) {
    b1c.disabled = busy;
    b1c.className = s.eth_mode_ready ? 'btn-ok' : '';
  }
  b1.disabled = busy || !s.step1_checked || s.eth_mode_ready;
  const s1box = document.getElementById('step1_status');
  if (s1box && s.sys_mode_info && s.sys_mode_info.mode) {
    if (s.eth_mode_ready) {
      s1box.className = 'alert ok';
      s1box.innerHTML = `✅ <b>Adım 1 Hazır (Modem ETH Modunda):</b> Hazırlama işlemine gerek yok. Doğrudan kabloyu <b>4/WAN</b> portuna takıp Adım 2'ye geçebilirsiniz.`;
    } else {
      s1box.className = 'alert warn';
      s1box.innerHTML = `⏳ <b>Adım 1 Henüz Hazır Değil (Mevcut Mod: ${s.sys_mode_info.mode}):</b> Şimdi aktifleşen <b>1. Modemi Hazırla &amp; Yeniden Başlat</b> butonuna basın.`;
    }
  }
  const card3b = document.getElementById('card_step3b');
  const btn3b = document.getElementById('btn3b');
  const isSlave = (s.boot_slot === 'SLAVE');
  if (card3b) {
    card3b.style.display = (isSlave || s.slot0_clone_done || s.active_job === 'clone_slot0') ? 'block' : 'none';
  }
  if (btn3b) {
    btn3b.disabled = busy || !s.shell_ready || !s.backup_done || !isSlave;
  }
  const s3bInfo = document.getElementById('step3b_info');
  if (s3bInfo && s.slot0_clone_done && s.boot_slot === 'MASTER') {
    s3bInfo.className = 'alert ok';
    s3bInfo.innerHTML = '✅ <b>Slot 0 (MASTER) Eşitlemesi Tamamlandı:</b> Modem artık güvenli MASTER yuvadan çalışıyor. Şimdi doğrudan <b>Adım 4</b> ile OpenWrt kurabilirsiniz.';
  }
  document.getElementById('btn2').disabled = busy || !s.is_admin;
  document.getElementById('btn3').disabled = busy || !s.shell_ready;
  const br = document.getElementById('btn_restore');
  if (br) br.className = s.net_applied ? 'btn-warn' : 'btn-sec';
  const bnet = document.getElementById('badge_net');
  if (bnet) {
    bnet.textContent = s.net_applied ? 'Geçici: 10.99.99.1' : 'Normal (DHCP)';
    bnet.className = 'badge' + (s.net_applied ? ' warn' : ' ok');
  }
  const skipEl = document.getElementById('skip_bak');
  if (skipEl) {
    if (isSlave) skipEl.checked = false;
    skipEl.disabled = busy || isSlave;
  }
  const skip = skipEl ? skipEl.checked : false;
  const isMaster = (s.boot_slot === 'MASTER');
  document.getElementById('btn4').disabled = busy || !s.dualboot_ok || !isMaster || (!s.backup_done && !skip);

  setStepUI(1,
    s.eth_mode_ready ? 'done' : (s.active_job === 'wait_eth_reboot' ? 'warn' : 'active'),
    s.eth_mode_ready ? 'ETH Modu Hazır' : (s.active_job === 'wait_eth_reboot' ? 'Yeniden başlatılıyor...' : 'ETH Modu (LAN1)'),
    s.eth_mode_ready ? 'Hazır' : (s.active_job === 'wait_eth_reboot' ? 'Bekleniyor' : 'Başlangıç')
  );
  setStepUI(2,
    s.shell_ready ? 'done' : (s.eth_mode_ready ? 'active' : ''),
    s.shell_ready ? (s.boot_slot ? `Erişim Açık (${s.boot_slot})` : 'Erişim Açık') : 'TR-069 & mtdinfo',
    s.shell_ready ? 'Açık' : (s.eth_mode_ready ? 'Sıradaki Adım' : 'Bekliyor')
  );
  setStepUI(3,
    s.backup_done ? 'done' : (s.shell_ready ? (isSlave ? 'warn' : 'active') : ''),
    s.backup_done ? 'Tamamlandı' : (isSlave ? 'SLAVE Yedeği Gerekli' : 'mtd0..5 / Slot 0'),
    s.backup_done ? 'Kaydedildi' : (s.shell_ready ? 'Hazır' : 'Bekliyor')
  );
  setStepUI(4,
    s.openwrt_ready ? 'done' : ((s.dualboot_ok && isMaster && (s.backup_done || skip)) ? 'active' : ''),
    s.openwrt_ready ? 'Kurulum Tamamlandı!' : (s.active_job === 'wait_openwrt' ? 'LAN1 bekleniyor...' : 'Slot 1 (Dual-Boot)'),
    s.openwrt_ready ? 'Tamamlandı' : ((s.dualboot_ok && isMaster && (s.backup_done || skip)) ? 'Kuruluma Hazır' : 'Bekliyor')
  );
  const b3b = document.getElementById('badge3b');
  if (b3b) {
    if (s.slot0_clone_done && isMaster) { b3b.textContent = 'MASTER Hazır'; b3b.className = 'badge ok'; }
    else if (s.active_job === 'clone_slot0') { b3b.textContent = 'Eşitleniyor...'; b3b.className = 'badge warn'; }
    else { b3b.textContent = 'Gerekli'; b3b.className = 'badge warn'; }
  }

  const mb = document.getElementById('mtdinfo_box');
  if (s.mtdinfo_out) { mb.style.display = 'block'; mb.textContent = s.mtdinfo_out; }

  const p = Object.entries(s.backup_progress || {}).map(([k,v]) => `${k}: ${(v/1048576).toFixed(2)} MB`).join(' | ');
  const bakDoneBytes = Object.values(s.backup_progress || {}).reduce((a,b) => a + (Number(b)||0), 0);
  const bakWrap = document.getElementById('bak_wrap');
  const bakBar = document.getElementById('bak_bar');
  if (bakWrap && bakBar) {
    if (s.backup_done || bakDoneBytes > 0) {
      bakWrap.style.display = 'block';
      const targetBytes = isSlave ? 39321600 : 37224448;
      const pct = s.backup_done ? 100 : Math.min(99, Math.round((bakDoneBytes / targetBytes) * 100));
      bakBar.style.width = pct + '%';
    } else {
      bakWrap.style.display = 'none';
    }
  }
  document.getElementById('bak_info').textContent = s.backup_dir ? `${s.backup_dir} (${p || 'hazırlanıyor...'})` : '';

  const blog = document.getElementById('badge_log');
  if (blog) {
    blog.textContent = busy ? `Çalışıyor: ${s.active_job}` : 'Canlı';
    blog.className = 'badge' + (busy ? ' ready' : '');
  }

  const lb = document.getElementById('logs');
  lb.textContent = (s.logs || []).join('\n');
  lb.scrollTop = lb.scrollHeight;
}
loadAdapters();
refresh();
setInterval(refresh, 1000);
</script>
</body>
</html>
"""


class UIHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _json(self, obj: dict, code: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif path == "/api/state":
            self._json(STATE.snapshot())
        elif path == "/api/adapters":
            self._json({"adapters": list_adapters()})
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        clen = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(clen).decode("utf-8")) if clen > 0 else {}
        if path == "/api/check_step1":
            STATE.modem_ip = (body.get("modem_ip") or "192.168.1.1").strip()
            check_step1_status(
                (body.get("user") or "admin").strip(),
                body.get("pass") or "",
                (body.get("iface") or "").strip(),
            )
            self._json({"ok": True})
        elif path == "/api/step1":
            STATE.modem_ip = (body.get("modem_ip") or "192.168.1.1").strip()
            run_step1_eth_mode(
                (body.get("user") or "admin").strip(),
                body.get("pass") or "",
                (body.get("iface") or "").strip(),
            )
            self._json({"ok": True})
        elif path == "/api/step2":
            run_step2_tr069_shell((body.get("iface") or "").strip())
            self._json({"ok": True})
        elif path == "/api/step3":
            run_step3_backup()
            self._json({"ok": True})
        elif path == "/api/step3b":
            run_step3b_clone_slave_to_master()
            self._json({"ok": True})
        elif path == "/api/step4":
            run_step4_install(bool(body.get("skip_backup", False)))
            self._json({"ok": True})
        elif path == "/api/restore_net":
            TR069_SRV.stop()
            msg = restore_network((body.get("iface") or "").strip())
            self._json({"ok": True, "msg": msg})
        elif path == "/api/elevate":
            ok = elevate_self()
            self._json({"ok": ok})
            if ok:
                threading.Timer(0.8, lambda: os._exit(0)).start()
        else:
            self.send_error(404)


def main() -> int:
    try:
        sha, sz = get_image_sha256()
        STATE.log(f"Imaj hazir: {IMAJ_PATH.name} ({sz} bayt, sha256={sha[:12]}...)")
    except Exception as exc:
        STATE.log(f"UYARI: {exc}")

    if NET_BACKUP_FILE.is_file():
        STATE.log("Onceki oturumdan kalan ag ayari tespit edildi; ustteki 'Ag Ayarlarini Normale Dondur' butonunu kullanabilirsiniz.")

    def _sig_handler(signum, frame):
        TR069_SRV.stop()
        _cleanup_on_exit()
        sys.exit(0)

    signal.signal(signal.SIGINT, _sig_handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _sig_handler)

    try:
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", UI_PORT), UIHandler)
    except OSError:
        STATE.log(f"Port {UI_PORT} zaten kullaniliyor (eski pencere aciksa kapatip tekrar deneyin).")
        return 1
    url = f"http://127.0.0.1:{UI_PORT}"
    STATE.log(f"Web arayuzu acik: {url}")
    threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    finally:
        TR069_SRV.stop()
        _cleanup_on_exit()
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
