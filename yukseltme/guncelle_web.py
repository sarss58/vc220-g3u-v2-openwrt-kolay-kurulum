#!/usr/bin/env python3
"""
TP-Link VC220-G3u v2 - Eski OpenWrt Surumlerinden Guvenli Yukseltme Web Araci

Ilk topluluk OpenWrt surumlerinde (09.12.2026 vb.) /lib/upgrade/platform.sh
dosyasi ham 03000003 / UBI imaj kontrolunu desteklemedigi icin LuCI arayuzunde
"Image check failed" hatasi gorulur. Bu arac sifir harici paketle yerel bir
web arayuzu acar; ayarlari yedekler, platform.sh dosyasini gunceller, imaji
sysupgrade -T ile dogrular ve ayarlari koruyarak kalici yukseltme yapar.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import http.server
import ipaddress
import json
import os
import pathlib
import re
import shutil
import socketserver
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from typing import Any

BASE_DIR = pathlib.Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parent
IMAJ_PATH = REPO_DIR / "imaj" / "openwrt-vc220-g3u-v2-6.18.39-topluluk.bin"
SHA256SUMS_PATH = REPO_DIR / "imaj" / "SHA256SUMS"
PLATFORM_PATH = BASE_DIR / "platform.sh"
BACKUP_DIR = REPO_DIR / "yedek_ayarlar"

VALID_HOST_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
RAW_IMAGE_MAGIC = b"\x03\x00\x00\x03"
DEFAULT_MODEM_IP = "192.168.1.1"
REBOOT_TIMEOUT_SEC = 210
MIN_TMP_MB = 18.0


def find_ssh_binary() -> str:
    """Sistemdeki OpenSSH istemcisini (ssh) guvenli sekilde bulur."""
    found = shutil.which("ssh")
    if found:
        return found
    if os.name == "nt":
        win_dir = os.environ.get("SystemRoot", r"C:\Windows")
        for sub in (
            r"System32\OpenSSH\ssh.exe",
            r"Sysnative\OpenSSH\ssh.exe",
            r"Program Files\OpenSSH\ssh.exe",
        ):
            cand = pathlib.Path(win_dir) / sub if ":" not in sub else pathlib.Path(sub)
            if cand.is_file():
                return str(cand)
        pf_cand = pathlib.Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "OpenSSH" / "ssh.exe"
        if pf_cand.is_file():
            return str(pf_cand)
    return ""


def validate_host(raw_host: str) -> str:
    """Kullanicinin girdigi IP/alan adini komut enjeksiyonuna karsi dogrular."""
    host = (raw_host or "").strip()
    if not host:
        raise ValueError("Modem IP adresi boş bırakılamaz.")
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        if VALID_HOST_RE.match(host) and not host.startswith("-"):
            return host
    raise ValueError("Geçersiz IP adresi veya sunucu adı girdiniz.")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_expected_image_sha256() -> str:
    """imaj/SHA256SUMS varsa beklenen imaj SHA-256 degerini okur."""
    if not SHA256SUMS_PATH.is_file():
        return ""
    try:
        for line in SHA256SUMS_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.strip().split()
            if len(parts) >= 2 and parts[1].endswith(IMAJ_PATH.name):
                if re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
                    return parts[0].lower()
    except OSError:
        pass
    return ""


class UpgradeState:
    """Web arayuzu ve arka plan is parcaciklari icin eszamanli durum tutar."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.ssh_path: str = find_ssh_binary()
        self.imaj_ok: bool = False
        self.imaj_err: str = ""
        self.imaj_size: int = 0
        self.imaj_sha: str = ""
        self.imaj_expected_sha: str = ""
        self.platform_ok: bool = False
        self.platform_sha: str = ""

        self.modem_ip: str = DEFAULT_MODEM_IP
        self.connected: bool = False
        self.board_name: str = ""
        self.model: str = ""
        self.kernel: str = ""
        self.revision: str = ""
        self.platform_status: str = "unknown"  # unknown | needs_update | up_to_date | missing
        self.remote_platform_sha: str = ""
        self.free_tmp_mb: float = 0.0
        self.boot_flag: str = ""
        self.tclinux_ro: bool = False

        self.backup_ok: bool = False
        self.backup_name: str = ""
        self.backup_rel: str = ""
        self.backup_size: int = 0

        self.phase: str = "idle"  # idle | checking | backing_up | upgrading | waiting_reboot | done | error
        self.progress: int = 0
        self.wait_msg: str = ""
        self.error_msg: str = ""
        self.modem_ready_url: str = ""
        self.logs: list[str] = []

    def log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        with self.lock:
            self.logs.append(line)
            if len(self.logs) > 300:
                self.logs = self.logs[-300:]

    def refresh_local_files(self) -> None:
        ssh_bin = find_ssh_binary()
        imaj_ok = False
        imaj_err = ""
        imaj_size = 0
        imaj_sha = ""
        expected_sha = load_expected_image_sha256()
        platform_ok = False
        platform_sha = ""

        if PLATFORM_PATH.is_file():
            raw_plat = PLATFORM_PATH.read_bytes().replace(b"\r\n", b"\n")
            platform_sha = hashlib.sha256(raw_plat).hexdigest()
            platform_ok = b"tplink,vc220-g3u-v2" in raw_plat and len(raw_plat) > 500
        if not IMAJ_PATH.is_file():
            imaj_err = f"Hedef imaj dosyası bulunamadı: {IMAJ_PATH}"
        else:
            imaj_size = IMAJ_PATH.stat().st_size
            with IMAJ_PATH.open("rb") as f:
                magic = f.read(4)
            if imaj_size < 6 * 1024 * 1024:
                imaj_err = f"İmaj dosyası beklenenden küçük ({imaj_size} B)."
            elif magic != RAW_IMAGE_MAGIC:
                imaj_err = "İmaj başlığı (03000003) geçersiz veya dosya bozuk."
            else:
                imaj_sha = sha256_file(IMAJ_PATH)
                if expected_sha and imaj_sha != expected_sha:
                    imaj_err = (
                        f"İmaj SHA-256 SHA256SUMS ile uyuşmuyor ({imaj_sha[:12]} != {expected_sha[:12]})."
                    )
                else:
                    imaj_ok = True

        with self.lock:
            self.ssh_path = ssh_bin
            self.imaj_ok = imaj_ok
            self.imaj_err = imaj_err
            self.imaj_size = imaj_size
            self.imaj_sha = imaj_sha
            self.imaj_expected_sha = expected_sha
            self.platform_ok = platform_ok
            self.platform_sha = platform_sha

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "ssh_ok": bool(self.ssh_path),
                "ssh_path": self.ssh_path,
                "imaj_ok": self.imaj_ok,
                "imaj_err": self.imaj_err,
                "imaj_name": IMAJ_PATH.name,
                "imaj_size": self.imaj_size,
                "imaj_sha": self.imaj_sha,
                "platform_ok": self.platform_ok,
                "platform_sha": self.platform_sha,
                "modem_ip": self.modem_ip,
                "connected": self.connected,
                "board_name": self.board_name,
                "model": self.model,
                "kernel": self.kernel,
                "revision": self.revision,
                "platform_status": self.platform_status,
                "remote_platform_sha": self.remote_platform_sha,
                "free_tmp_mb": self.free_tmp_mb,
                "boot_flag": self.boot_flag,
                "tclinux_ro": self.tclinux_ro,
                "backup_ok": self.backup_ok,
                "backup_name": self.backup_name,
                "backup_rel": self.backup_rel,
                "backup_size": self.backup_size,
                "phase": self.phase,
                "progress": self.progress,
                "wait_msg": self.wait_msg,
                "error_msg": self.error_msg,
                "modem_ready_url": self.modem_ready_url,
                "logs": list(self.logs),
            }


STATE = UpgradeState()


def _create_askpass_helper(tmp_dir: pathlib.Path) -> pathlib.Path:
    """SSH sifresini AGY_PW ortam degiskeninden okuyan gecici askpass yardimcisi uretir."""
    py_exe = os.path.abspath(sys.executable)
    if os.name == "nt":
        helper = tmp_dir / "askpass.cmd"
        helper.write_text(
            f'@"{py_exe}" -c "import os,sys; sys.stdout.write(os.environ.get(\'AGY_PW\',\'\')+chr(10))"\r\n',
            encoding="ascii",
        )
        return helper
    helper = tmp_dir / "askpass.sh"
    helper.write_text(
        f'#!/bin/sh\nexec "{py_exe}" -c "import os,sys; sys.stdout.write(os.environ.get(\'AGY_PW\',\'\')+chr(10))"\n',
        encoding="utf-8",
    )
    os.chmod(helper, 0o700)
    return helper


def run_ssh(
    host: str,
    password: str,
    remote_cmd: str,
    stdin_bytes: bytes | None = None,
    timeout: int = 30,
) -> subprocess.CompletedProcess[bytes]:
    """
    OpenSSH uzerinden kullanici sifresiyle (bos veya ozel sifre) komut calistirir.
    Kullanicinin ana known_hosts dosyasini degistirmez ve parolayi diske yazmaz.
    """
    ssh_bin = find_ssh_binary()
    if not ssh_bin:
        raise RuntimeError("OpenSSH istemcisi (ssh) bulunamadı.")

    null_hosts = "NUL" if os.name == "nt" else "/dev/null"
    tmp_ctx = tempfile.TemporaryDirectory(prefix="vc220_ssh_")
    try:
        tmp_dir = pathlib.Path(tmp_ctx.name)
        if os.name != "nt":
            os.chmod(tmp_dir, 0o700)
        askpass = _create_askpass_helper(tmp_dir)

        env = os.environ.copy()
        env["SSH_ASKPASS"] = str(askpass)
        env["SSH_ASKPASS_REQUIRE"] = "force"
        env["DISPLAY"] = "1"
        env["AGY_PW"] = password

        cmd = [
            ssh_bin,
            "-o", "StrictHostKeyChecking=no",
            "-o", f"UserKnownHostsFile={null_hosts}",
            "-o", "PubkeyAuthentication=no",
            "-o", "NumberOfPasswordPrompts=1",
            "-o", "ConnectTimeout=6",
            "-o", "ServerAliveInterval=5",
            "-o", "ServerAliveCountMax=3",
            f"root@{host}",
            remote_cmd,
        ]

        kwargs: dict[str, Any] = {
            "env": env,
            "timeout": timeout,
            "capture_output": True,
        }
        if stdin_bytes is None:
            kwargs["stdin"] = subprocess.DEVNULL
        else:
            kwargs["input"] = stdin_bytes

        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        else:
            kwargs["start_new_session"] = True

        return subprocess.run(cmd, **kwargs)
    finally:
        tmp_ctx.cleanup()


def format_ssh_error(proc: subprocess.CompletedProcess[bytes], host: str) -> str:
    err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
    low = err.lower()
    if "permission denied" in low:
        return (
            "Modem root şifresini kabul etmedi. Şifre koymadıysanız kutuyu boş bırakın; "
            "özel şifre koyduysanız LuCI giriş şifrenizi yazın."
        )
    if "connection refused" in low:
        return (
            f"{host} adresinde SSH (22. port) kapalı veya reddedildi. "
            "LuCI > Sistem > Yönetim > SSH Erişimi kısmından Dropbear'ın etkin olduğunu doğrulayın."
        )
    if "timed out" in low or "no route" in low or "unreachable" in low or "could not resolve" in low:
        return f"{host} adresindeki modeme ulaşılamıyor. IP adresini ve Ethernet/Wi-Fi bağlantınızı kontrol edin."
    last_line = err.splitlines()[-1] if err else f"SSH çıkış kodu: {proc.returncode}"
    return f"SSH bağlantı hatası: {last_line}"


def check_modem(ip: str, password: str) -> dict[str, Any]:
    STATE.refresh_local_files()
    host = validate_host(ip)
    with STATE.lock:
        if STATE.phase in ("backing_up", "upgrading", "waiting_reboot"):
            raise RuntimeError("Şu anda devam eden bir yedekleme veya yükseltme işlemi var.")
        if STATE.modem_ip != host:
            STATE.backup_ok = False
            STATE.backup_name = ""
            STATE.backup_rel = ""
            STATE.backup_size = 0
        STATE.modem_ip = host
        STATE.phase = "checking"
        STATE.error_msg = ""
        STATE.wait_msg = "Modeme SSH ile bağlanılıyor ve sistem durumu okunuyor..."

    STATE.log(f"Modem kontrol ediliyor: root@{host}")

    probe_sh = (
        "ubus call system board 2>/dev/null || echo '{}'; "
        "echo '---MARK---'; "
        "sha256sum /lib/upgrade/platform.sh 2>/dev/null | awk '{print $1}' || echo 'MISSING'; "
        "echo '---MARK---'; "
        "df -k /tmp 2>/dev/null | awk 'NR==2{print $4}'; "
        "echo '---MARK---'; "
        "cat /etc/openwrt_version 2>/dev/null || true; "
        "echo '---MARK---'; "
        "cfg=$(grep '\"config\"' /proc/mtd | cut -d: -f1); "
        "[ -n \"$cfg\" ] && dd if=\"/dev/$cfg\" bs=1 skip=524288 count=1 2>/dev/null | hexdump -v -e '1/1 \"%02x\"' || echo ''; "
        "echo ''; "
        "tc1=$(grep '\"tclinux\"' /proc/mtd | cut -d: -f1); "
        "[ -n \"$tc1\" ] && [ -r \"/sys/class/mtd/$tc1/flags\" ] && cat \"/sys/class/mtd/$tc1/flags\" || echo '0x0'"
    )
    proc = run_ssh(host, password, probe_sh, timeout=15)
    if proc.returncode != 0:
        msg = format_ssh_error(proc, host)
        with STATE.lock:
            STATE.connected = False
            STATE.phase = "error"
            STATE.error_msg = msg
        STATE.log(f"HATA: {msg}")
        raise RuntimeError(msg)

    out = proc.stdout.decode("utf-8", errors="replace")
    parts = [p.strip() for p in out.split("---MARK---")]
    board_json: dict[str, Any] = {}
    try:
        board_json = json.loads(parts[0]) if parts and parts[0] else {}
    except json.JSONDecodeError:
        board_json = {}

    board_name = str(board_json.get("board_name", "")).strip()
    model = str(board_json.get("model", "")).strip()
    kernel = str(board_json.get("kernel", "")).strip()
    release = board_json.get("release") if isinstance(board_json.get("release"), dict) else {}
    revision = str(release.get("revision", "")).strip()
    if not revision and len(parts) > 3 and parts[3]:
        revision = parts[3].splitlines()[0].strip()

    remote_plat_sha = parts[1].splitlines()[0].strip().lower() if len(parts) > 1 and parts[1] else "missing"
    free_tmp_kb = 0
    if len(parts) > 2 and parts[2]:
        try:
            free_tmp_kb = int(parts[2].splitlines()[0].strip())
        except ValueError:
            free_tmp_kb = 0
    free_tmp_mb = round(free_tmp_kb / 1024.0, 1)

    boot_flag = ""
    tclinux_ro = False
    if len(parts) > 4 and parts[4]:
        meta_lines = [x.strip() for x in parts[4].splitlines() if x.strip()]
        if meta_lines:
            if meta_lines[0] == "30":
                boot_flag = "0"
            elif meta_lines[0] == "31":
                boot_flag = "1"
        if len(meta_lines) > 1:
            try:
                tc_flags = int(meta_lines[1], 16)
                tclinux_ro = (tc_flags & 0x400) == 0
            except ValueError:
                tclinux_ro = False

    if board_name and board_name != "tplink,vc220-g3u-v2":
        msg = f"Bağlanan cihaz VC220-G3u v2 değil ({board_name} / {model}). Güvenlik için işlem durduruldu."
        with STATE.lock:
            STATE.connected = False
            STATE.phase = "error"
            STATE.error_msg = msg
        STATE.log(f"HATA: {msg}")
        raise RuntimeError(msg)

    local_plat_sha = STATE.platform_sha
    if remote_plat_sha in ("", "missing"):
        plat_status = "missing"
    elif local_plat_sha and remote_plat_sha == local_plat_sha:
        plat_status = "up_to_date"
    else:
        plat_status = "needs_update"

    with STATE.lock:
        STATE.connected = True
        STATE.board_name = board_name or "tplink,vc220-g3u-v2"
        STATE.model = model or "TP-Link VC220-G3u v2"
        STATE.kernel = kernel or "?"
        STATE.revision = revision or "?"
        STATE.remote_platform_sha = remote_plat_sha
        STATE.platform_status = plat_status
        STATE.free_tmp_mb = free_tmp_mb
        STATE.boot_flag = boot_flag
        STATE.tclinux_ro = tclinux_ro
        STATE.phase = "idle"
        STATE.wait_msg = ""
        STATE.error_msg = ""

    STATE.log(
        f"Bağlandı: {STATE.model} | Çekirdek: {STATE.kernel} | Sürüm: {STATE.revision} | "
        f"/tmp boş: {free_tmp_mb:.1f} MB | boot_flag={boot_flag or '?'} | "
        f"tclinux_ro={tclinux_ro} | platform.sh: {plat_status}"
    )
    return STATE.snapshot()


def create_backup(ip: str, password: str) -> dict[str, Any]:
    STATE.refresh_local_files()
    host = validate_host(ip)
    with STATE.lock:
        if STATE.phase in ("backing_up", "upgrading", "waiting_reboot"):
            raise RuntimeError("Devam eden başka bir işlem varken yedek alınamaz.")
        STATE.phase = "backing_up"
        STATE.error_msg = ""
        STATE.wait_msg = "Modem ayarları sysupgrade -b ile yedekleniyor..."

    STATE.log("Ayar yedeği alınıyor (sysupgrade -b -)...")
    try:
        proc = run_ssh(host, password, "sysupgrade -b -", timeout=45)
        if proc.returncode != 0 or len(proc.stdout) < 200:
            msg = format_ssh_error(proc, host) if proc.returncode != 0 else "Modemden gelen yedek verisi boş görünüyor."
            raise RuntimeError(msg)

        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        fname = f"openwrt-ayar-yedek-{stamp}.tar.gz"
        out_path = BACKUP_DIR / fname
        out_path.write_bytes(proc.stdout)

        # Arşivin açılabilir ve dolu olduğunu doğrula
        has_config = False
        with tarfile.open(out_path, "r:gz") as tf:
            names = tf.getnames()
            if not names:
                raise RuntimeError("Yedek arşivi boş çıktı.")
            has_config = any(n.lstrip("./").startswith("etc/") for n in names)
        if not has_config:
            raise RuntimeError("Yedek arşivi içinde /etc ayar dosyaları doğrulanamadı.")

        size = out_path.stat().st_size
        rel = f"yedek_ayarlar/{fname}"
        with STATE.lock:
            STATE.backup_ok = True
            STATE.backup_name = fname
            STATE.backup_rel = rel
            STATE.backup_size = size
            STATE.phase = "idle"
            STATE.wait_msg = ""
        STATE.log(f"Ayar yedeği doğrulandı ve kaydedildi: {rel} ({size} bayt)")
        return STATE.snapshot()
    except Exception as exc:
        msg = str(exc)
        with STATE.lock:
            STATE.phase = "error"
            STATE.error_msg = msg
        STATE.log(f"Yedekleme HATASI: {msg}")
        raise


def _query_ubus_board_http(ip: str, timeout: float = 3.0) -> dict[str, Any] | None:
    """Proxy'leri devre disi birakarak modemdeki LuCI erisimini kontrol eder."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = f"http://{ip}/cgi-bin/luci"
    try:
        req = urllib.request.Request(url, method="GET")
        with opener.open(req, timeout=timeout) as resp:
            if resp.status in (200, 301, 302, 401, 403):
                return {"luci_status": resp.status}
    except urllib.error.HTTPError as exc:
        if exc.code in (200, 301, 302, 401, 403):
            return {"luci_status": exc.code}
        return None
    except Exception:
        return None
    return None


def _run_upgrade_worker(host: str, password: str, preserve_config: bool) -> None:
    try:
        with STATE.lock:
            STATE.phase = "upgrading"
            STATE.progress = 5
            STATE.error_msg = ""
            STATE.modem_ready_url = ""
            STATE.wait_msg = "Ön kontroller yapılıyor..."

        if not STATE.imaj_ok or not STATE.platform_ok:
            raise RuntimeError("Yerel imaj veya platform.sh dosyası doğrulanamadı.")

        if not STATE.connected:
            check_modem(host, password)
            with STATE.lock:
                STATE.phase = "upgrading"

        if STATE.free_tmp_mb and STATE.free_tmp_mb < MIN_TMP_MB:
            raise RuntimeError(
                f"Modem /tmp belleğinde yeterli boş alan yok ({STATE.free_tmp_mb:.1f} MB < {MIN_TMP_MB:.0f} MB). "
                "Modemi bir kez yeniden başlatıp tekrar deneyin."
            )

        # Kullanici henuz yedek almadiysa yukseltme oncesi zorunlu olarak otomatik al
        if not STATE.backup_ok:
            with STATE.lock:
                STATE.progress = 12
                STATE.wait_msg = "Yükseltme öncesi otomatik ayar yedeği alınıyor..."
            STATE.log("Önlem: Yedek henüz alınmadığı için otomatik ayar yedeği alınıyor...")
            proc_bk = run_ssh(host, password, "sysupgrade -b -", timeout=45)
            if proc_bk.returncode != 0 or len(proc_bk.stdout) < 200:
                raise RuntimeError("Otomatik yedekleme başarısız olduğu için yükseltme başlatılmadı.")
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            fname = f"openwrt-ayar-yedek-{datetime.now().strftime('%Y%m%d-%H%M%S')}.tar.gz"
            out_path = BACKUP_DIR / fname
            out_path.write_bytes(proc_bk.stdout)
            with tarfile.open(out_path, "r:gz") as tf:
                if not tf.getnames():
                    raise RuntimeError("Otomatik yedek arşivi boş.")
            with STATE.lock:
                STATE.backup_ok = True
                STATE.backup_name = fname
                STATE.backup_rel = f"yedek_ayarlar/{fname}"
                STATE.backup_size = out_path.stat().st_size
                STATE.phase = "upgrading"
            STATE.log(f"Otomatik yedek alındı ve doğrulandı: {STATE.backup_rel}")

        # 1. platform.sh kontrolu ve guncellemesi
        with STATE.lock:
            STATE.progress = 22
            STATE.wait_msg = "Yükseltme betiği (platform.sh) kontrol ediliyor..."

        plat_bytes = PLATFORM_PATH.read_bytes().replace(b"\r\n", b"\n")
        local_plat_sha = hashlib.sha256(plat_bytes).hexdigest()
        proc_chk = run_ssh(
            host,
            password,
            "sha256sum /lib/upgrade/platform.sh 2>/dev/null | awk '{print $1}'",
            timeout=15,
        )
        if proc_chk.returncode != 0:
            raise RuntimeError(format_ssh_error(proc_chk, host))
        remote_plat = proc_chk.stdout.decode("utf-8", errors="replace").strip().lower()

        if remote_plat != local_plat_sha:
            STATE.log("Eski platform.sh tespit edildi -> modeme güvenli yeni sürüm yazılıyor...")
            with STATE.lock:
                STATE.wait_msg = "Yeni /lib/upgrade/platform.sh modeme aktarılıyor..."
            up_cmd = (
                "cat > /tmp/platform.sh.new && "
                "chmod 755 /tmp/platform.sh.new && "
                "mv /tmp/platform.sh.new /lib/upgrade/platform.sh && "
                "sha256sum /lib/upgrade/platform.sh | awk '{print $1}'"
            )
            proc_plat = run_ssh(host, password, up_cmd, stdin_bytes=plat_bytes, timeout=25)
            if proc_plat.returncode != 0:
                raise RuntimeError("platform.sh modeme yazılamadı: " + format_ssh_error(proc_plat, host))
            written_sha = proc_plat.stdout.decode("utf-8", errors="replace").strip().lower()
            if written_sha != local_plat_sha:
                raise RuntimeError(
                    f"platform.sh bütünlük doğrulaması başarısız ({written_sha[:12]} != {local_plat_sha[:12]})."
                )
            with STATE.lock:
                STATE.platform_status = "up_to_date"
                STATE.remote_platform_sha = written_sha
            STATE.log(f"/lib/upgrade/platform.sh güncellendi ve doğrulandı ({written_sha[:12]}...).")
        else:
            STATE.log(f"Modemdeki platform.sh zaten güncel ({local_plat_sha[:12]}...).")

        # 2. Imaji modemin /tmp/firmware.bin konumuna gonder ve SHA-256 dogrula
        with STATE.lock:
            STATE.progress = 38
            STATE.wait_msg = "Yeni OpenWrt 6.18.39 imajı modemin RAM alanına gönderiliyor (~11.5 MB)..."
        STATE.log(f"İmaj yükleniyor: {IMAJ_PATH.name} -> /tmp/firmware.bin")

        imaj_bytes = IMAJ_PATH.read_bytes()
        expected_imaj_sha = hashlib.sha256(imaj_bytes).hexdigest()
        proc_fw = run_ssh(
            host,
            password,
            "cat > /tmp/firmware.bin && sha256sum /tmp/firmware.bin | awk '{print $1}'",
            stdin_bytes=imaj_bytes,
            timeout=120,
        )
        if proc_fw.returncode != 0:
            raise RuntimeError("İmaj modeme aktarılamadı: " + format_ssh_error(proc_fw, host))
        remote_imaj_sha = proc_fw.stdout.decode("utf-8", errors="replace").strip().lower()
        if remote_imaj_sha != expected_imaj_sha:
            run_ssh(host, password, "rm -f /tmp/firmware.bin", timeout=10)
            raise RuntimeError(
                f"Modeme aktarılan imajın SHA-256 özeti uyuşmuyor ({remote_imaj_sha[:12]} != {expected_imaj_sha[:12]})."
            )
        STATE.log(f"Modemdeki /tmp/firmware.bin SHA-256 doğrulandı ({remote_imaj_sha[:12]}...).")

        # 3. sysupgrade -T ile tam platform ve metadata dogrulamasi
        with STATE.lock:
            STATE.progress = 55
            STATE.wait_msg = "Modem üzerinde sysupgrade -T uyumluluk testi çalıştırılıyor..."
        STATE.log("Çalıştırılıyor: sysupgrade -T /tmp/firmware.bin")
        proc_test = run_ssh(host, password, "sysupgrade -T /tmp/firmware.bin 2>&1", timeout=45)
        test_out = proc_test.stdout.decode("utf-8", errors="replace").strip()
        if proc_test.returncode != 0:
            run_ssh(host, password, "rm -f /tmp/firmware.bin", timeout=10)
            raise RuntimeError(f"sysupgrade -T doğrulaması reddedildi (flasha dokunulmadı): {test_out or proc_test.returncode}")
        STATE.log("sysupgrade -T doğrulaması BAŞARILI (RC=0).")

        # 4. Kalici sysupgrade baslat
        flag_str = "" if preserve_config else "-n "
        mode_desc = "Ayarlar KORUNARAK" if preserve_config else "Temiz kurulum (-n) ile"
        with STATE.lock:
            STATE.progress = 68
            STATE.wait_msg = f"Kalıcı flashlama başlatılıyor ({mode_desc})... Elektrik ve kabloyu kesmeyin!"
        STATE.log(f"Başlatılıyor ({mode_desc}): sysupgrade {flag_str}/tmp/firmware.bin")

        # sysupgrade arka plana alinmadan once ciktilari loglamak icin dogrudan calistirilir;
        # stage2'ye gecerken Dropbear'i kapattigi icin 255/0 donmesi normaldir.
        try:
            proc_up = run_ssh(
                host,
                password,
                f"sysupgrade {flag_str}/tmp/firmware.bin 2>&1",
                timeout=90,
            )
            up_txt = (proc_up.stdout or b"").decode("utf-8", errors="replace").strip()
            for line in up_txt.splitlines():
                if line.strip():
                    STATE.log(f"[modem] {line.strip()}")
        except subprocess.TimeoutExpired:
            STATE.log("Modem yeniden başlatma aşamasına geçti (SSH bağlantısı kapatıldı).")

        # 5. Yeniden baslama takibi
        with STATE.lock:
            STATE.phase = "waiting_reboot"
            STATE.progress = 75
            STATE.wait_msg = "Modem yeni yazılımı flashlayıp yeniden başlatıyor (yaklaşık 2 - 2.5 dakika)..."
        STATE.log("Modem yazma ve yeniden başlatma sürecinde, dönüş bekleniyor...")

        start_wait = time.time()
        saw_down = False
        reopened = False
        while time.time() - start_wait < REBOOT_TIMEOUT_SEC:
            elapsed = int(time.time() - start_wait)
            probe = _query_ubus_board_http(host, timeout=2.5)
            if probe is None:
                saw_down = True
            else:
                # Modem yeniden baslamadan onceki ilk ~20 saniyelik kisa yaniti gec
                if saw_down or elapsed >= 25:
                    reopened = True
                    break
            pct = min(96, 75 + int((elapsed / 160.0) * 21))
            with STATE.lock:
                STATE.progress = pct
                STATE.wait_msg = f"Modemin yeni yazılımla açılması bekleniyor... ({elapsed} sn)"
            time.sleep(3)

        if reopened:
            ready_url = f"http://{host}/"
            with STATE.lock:
                STATE.phase = "done"
                STATE.progress = 100
                STATE.wait_msg = "Yükseltme tamamlandı! Modem yeni OpenWrt 6.18.39 sürümüyle açıldı."
                STATE.modem_ready_url = ready_url
                STATE.connected = False
            STATE.log(f"BAŞARILI: Modem yeniden açıldı ve LuCI yanıt veriyor -> {ready_url}")
        else:
            with STATE.lock:
                STATE.phase = "done"
                STATE.progress = 98
                STATE.wait_msg = (
                    f"Flashlama komutu gönderildi ancak {REBOOT_TIMEOUT_SEC} sn içinde {host} üzerinden LuCI yanıtı alınamadı. "
                    "Modem farklı bir LAN IP'ye geçmiş olabilir veya eski sürüm çekirdeği flashlama sonrası yeniden başlatmada (reboot -f) takılı kalmış olabilir: "
                    "toplam ~3 dakika bekledikten sonra modemin fişini çekip tekrar takın; yeni OpenWrt 6.18.39 sürümüyle ayarlarınız korunarak açılacaktır."
                )
                STATE.modem_ready_url = f"http://{host}/"
            STATE.log(
                f"UYARI: {REBOOT_TIMEOUT_SEC} sn içinde {host} LuCI yanıtı gelmedi. Eski sürümde reboot -f takıldıysa fiş çek-tak ile yeni sürümden açılır."
            )
    except Exception as exc:
        msg = str(exc)
        with STATE.lock:
            STATE.phase = "error"
            STATE.error_msg = msg
        STATE.log(f"YÜKSELTME HATASI: {msg}")


def start_upgrade_thread(ip: str, password: str, preserve_config: bool) -> None:
    host = validate_host(ip)
    with STATE.lock:
        if STATE.phase in ("checking", "backing_up", "upgrading", "waiting_reboot"):
            raise RuntimeError("Zaten devam eden bir işlem var.")
        STATE.modem_ip = host
    t = threading.Thread(
        target=_run_upgrade_worker,
        args=(host, password, preserve_config),
        daemon=True,
    )
    t.start()


INDEX_HTML = r"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TP-Link VC220-G3u v2 — Eski Sürümlerden Güvenli Yükseltme Aracı</title>
<style>
  :root{
    --bg:#0b1120; --surface:#111827; --card:#172033; --card2:#0f172a;
    --muted:#94a3b8; --text:#f1f5f9; --border:#293548;
    --pri:#3b82f6; --ok:#22c55e; --warn:#f59e0b; --err:#ef4444;
  }
  *{box-sizing:border-box}
  body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--text);line-height:1.55;font-size:14px}
  .wrap{max-width:920px;margin:22px auto 48px;padding:0 16px}
  code{background:#090f1d;border:1px solid #243044;padding:1px 6px;border-radius:5px;font-size:12.5px;color:#e2e8f0}

  .hdr{background:linear-gradient(135deg,#172554 0%,#0f172a 65%,#111827 100%);border:1px solid #2d3d57;border-radius:16px;padding:22px 24px;margin-bottom:16px;display:flex;flex-wrap:wrap;gap:14px;align-items:center;justify-content:space-between}
  .hdr h1{margin:0 0 6px;font-size:21px;letter-spacing:-.2px}
  .hdr p{margin:0;color:#cbd5e1;font-size:13.5px}
  .pills{display:flex;flex-wrap:wrap;gap:8px}
  .pill{display:inline-flex;align-items:center;gap:6px;padding:5px 11px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid var(--border);background:rgba(15,23,42,.85)}
  .pill.ok{border-color:rgba(34,197,94,.45);color:#86efac;background:rgba(22,163,74,.14)}
  .pill.warn{border-color:rgba(245,158,11,.45);color:#fde68a;background:rgba(217,119,6,.14)}
  .pill.err{border-color:rgba(239,68,68,.5);color:#fca5a5;background:rgba(220,38,38,.16)}

  .stepper{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-bottom:16px}
  @media(max-width:720px){.stepper{grid-template-columns:1fr}}
  .st{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:10px 12px;display:flex;align-items:center;gap:10px}
  .st.active{border-color:var(--pri);background:rgba(59,130,246,.1)}
  .st.done{border-color:rgba(34,197,94,.5);background:rgba(34,197,94,.08)}
  .st.blocked{border-color:rgba(239,68,68,.55);background:rgba(239,68,68,.1)}
  .st-num{width:26px;height:26px;border-radius:999px;display:grid;place-items:center;font-weight:700;font-size:12px;background:#243044;color:#cbd5e1;flex-shrink:0}
  .st.active .st-num{background:var(--pri);color:#fff}
  .st.done .st-num{background:var(--ok);color:#052e16}
  .st.blocked .st-num{background:var(--err);color:#fff}
  .st-title{font-size:12.5px;font-weight:700}
  .st-sub{font-size:11px;color:var(--muted)}

  .card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:18px 20px;margin-bottom:14px}
  .card.active-card{border-color:#3b82f6;box-shadow:0 0 0 1px rgba(59,130,246,.2)}
  .card-head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:10px}
  .card-title{display:flex;align-items:center;gap:10px;margin:0;font-size:16.5px;font-weight:700}
  .step{background:var(--pri);color:#fff;font-size:12px;font-weight:700;padding:3px 10px;border-radius:999px}
  .badge{font-size:11.5px;font-weight:700;padding:3px 10px;border-radius:999px;border:1px solid var(--border);color:var(--muted);background:var(--card2)}
  .badge.wait{color:#cbd5e1;border-color:#334155}
  .badge.ready{color:#93c5fd;border-color:rgba(59,130,246,.5);background:rgba(59,130,246,.12)}
  .badge.ok{color:#86efac;border-color:rgba(34,197,94,.5);background:rgba(34,197,94,.12)}
  .badge.err{color:#fca5a5;border-color:rgba(239,68,68,.5);background:rgba(239,68,68,.15)}

  .why{background:rgba(59,130,246,.08);border:1px solid rgba(59,130,246,.24);border-radius:10px;padding:12px 14px;margin:8px 0 14px;font-size:13.2px;color:#dbeafe}
  .why b{color:#93c5fd}
  .alert{padding:11px 14px;border-radius:10px;margin:10px 0;font-size:13.5px;border-left:4px solid}
  .ok{background:rgba(34,197,94,.12);border-color:var(--ok);color:#bbf7d0}
  .warn{background:rgba(245,158,11,.12);border-color:var(--warn);color:#fde68a}
  .err{background:rgba(239,68,68,.15);border-color:var(--err);color:#fecaca}
  .info{background:rgba(59,130,246,.12);border-color:var(--pri);color:#bfdbfe}

  .fields{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:10px 0}
  @media(max-width:640px){.fields{grid-template-columns:1fr}}
  .fld label{display:block;font-size:12.5px;font-weight:600;color:#cbd5e1;margin-bottom:5px}
  .fld small{display:block;font-size:11.5px;color:var(--muted);margin-top:4px}
  .pw-wrap{display:flex;gap:6px}
  input[type=text],input[type=password]{width:100%;background:var(--card2);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:9px 12px;font-size:13.5px}
  input:focus{outline:none;border-color:var(--pri)}
  .row{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:10px 0}
  button,.btn{background:var(--pri);color:#fff;border:none;border-radius:9px;padding:10px 16px;font-size:13.5px;font-weight:600;cursor:pointer;text-decoration:none;display:inline-flex;align-items:center;gap:6px;transition:.15s}
  button:hover:not(:disabled),.btn:hover{filter:brightness(1.08)}
  button:disabled{opacity:.42;cursor:not-allowed}
  .btn-ok{background:#16a34a} .btn-sec{background:#475569} .btn-mini{padding:8px 11px;font-size:12.5px}

  .chk-row{display:flex;align-items:flex-start;gap:9px;background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:10px 12px;margin:8px 0 12px;font-size:13px;cursor:pointer}
  .chk-row input{margin-top:3px;accent-color:var(--pri)}

  .pwrap{background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:10px 12px;margin-top:10px}
  .pbar-bg{height:12px;background:#020617;border-radius:999px;overflow:hidden;border:1px solid #243044}
  .pbar{height:100%;width:0%;background:linear-gradient(90deg,#3b82f6,#22c55e);transition:width .4s ease}
  .pmeta{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);margin-top:6px}

  pre{background:#020617;color:#a7f3d0;padding:13px;border-radius:10px;border:1px solid #1e293b;max-height:290px;overflow:auto;font-size:12px;line-height:1.45;margin:8px 0 0;white-space:pre-wrap;word-break:break-word}
  .ftr{margin-top:18px;padding:14px 18px;border:1px solid var(--border);border-radius:14px;background:var(--card2);display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center;justify-content:space-between;font-size:12.5px;color:var(--muted)}
  .ftr a{color:#93c5fd;text-decoration:none;font-weight:600}
  .ftr a:hover{text-decoration:underline;color:#bfdbfe}
  .ftr-links{display:flex;flex-wrap:wrap;gap:12px;align-items:center}
</style>
</head>
<body>
<div class="wrap">
  <div class="hdr">
    <div>
      <h1>VC220-G3u v2 — Güvenli Sürüm Yükseltme Aracı</h1>
      <p>Eski OpenWrt (09.12 / 10.12) sürümlerindeki <code>Image check failed</code> engelini ayarsız ve şifresiz kalıcı olarak aşar</p>
    </div>
    <div class="pills">
      <span id="pill_imaj" class="pill warn">İmaj kontrol ediliyor</span>
      <span id="pill_ssh" class="pill warn">SSH kontrol ediliyor</span>
      <span id="pill_modem" class="pill warn">Modem bekleniyor</span>
    </div>
  </div>

  <div id="banner_err"></div>

  <div class="why">
    <b>Neden doğrudan LuCI'den yüklenemiyor?</b> İlk topluluk sürümlerindeki <code>/lib/upgrade/platform.sh</code> dosyası ham <code>03000003</code> / UBI imaj formatını henüz tanımadığı için LuCI <b>"Image check failed"</b> uyarısı verir.
    <br><br>
    <b>Dikkat:</b> LuCI'de <u>"Zorla yükseltme" seçeneğini kesinlikle işaretlemeyin</u> (eski sürüm çekirdeği atlayabilir). Bu araç önce tüm ayarlarınızı yedekler, ardından <code>platform.sh</code> dosyasını güncelleyip yeni <b>OpenWrt 6.18.39</b> imajını <code>sysupgrade -T</code> doğrulamasıyla kurar. Bu işlemden sonraki tüm güncellemeleri artık doğrudan LuCI'den yapabileceksiniz.
  </div>

  <div class="stepper">
    <div class="st active" id="st1"><div class="st-num">1</div><div><div class="st-title">Modeme Bağlan</div><div class="st-sub">IP, şifre ve sürüm kontrolü</div></div></div>
    <div class="st" id="st2"><div class="st-num">2</div><div><div class="st-title">Ayarları Yedekle</div><div class="st-sub">PPPoE &amp; Wi-Fi güvencesi</div></div></div>
    <div class="st" id="st3"><div class="st-num">3</div><div><div class="st-title">Yükselt &amp; Doğrula</div><div class="st-sub">platform.sh + OpenWrt 6.18.39</div></div></div>
  </div>

  <div class="card active-card" id="card1">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Adım 1</span> Modeme Bağlan ve Durumu Kontrol Et</h2>
      <span class="badge ready" id="badge1">Hazır</span>
    </div>
    <div class="fields">
      <div class="fld">
        <label for="modem_ip">Modem IP Adresi</label>
        <input type="text" id="modem_ip" value="192.168.1.1" placeholder="192.168.1.1">
        <small>Ana modem için genelde <code>192.168.1.1</code>; ikinci/AP modem kullanıyorsanız kendi IP adresini yazın.</small>
      </div>
      <div class="fld">
        <label for="modem_pw">Root Şifresi (LuCI Şifresi)</label>
        <div class="pw-wrap">
          <input type="password" id="modem_pw" placeholder="Şifre koymadıysanız boş bırakın">
          <button type="button" class="btn-sec btn-mini" onclick="togglePw()" title="Şifreyi göster/gizle">Göster</button>
        </div>
        <small>Modeme şifre belirlemediyseniz bu kutuyu boş bırakmanız yeterlidir. Şifreniz diske kaydedilmez.</small>
      </div>
    </div>
    <div class="row">
      <button id="btn_check" onclick="doCheck()">Modeme Bağlan ve Kontrol Et</button>
    </div>
    <div id="res_check"></div>
  </div>

  <div class="card" id="card2">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Adım 2</span> Mevcut Modem Ayarlarını Yedekle</h2>
      <span class="badge wait" id="badge2">Önce Adım 1</span>
    </div>
    <p style="margin:0 0 8px;color:#cbd5e1">PPPoE internet kullanıcı adınız, Wi-Fi ayarlarınız, LAN IP adresiniz ve tüm yapılandırmanız yükseltme öncesi <code>yedek_ayarlar/</code> klasörüne indirilir ve arşiv bütünlüğü doğrulanır.</p>
    <label class="chk-row">
      <input type="checkbox" id="preserve_cfg" checked>
      <span><b>Mevcut ayarlarımı yeni sürüme taşı (Önerilen)</b><br><span style="color:#94a3b8;font-size:12px">İşaretli kaldığında PPPoE, Wi-Fi, şifre ve SQM ayarlarınız korunur. Sadece sıfırdan temiz kurulum istiyorsanız işareti kaldırın.</span></span>
    </label>
    <div class="row">
      <button id="btn_backup" onclick="doBackup()" disabled>1. Ayar Yedeğini Al ve Doğrula</button>
      <a id="btn_dl_backup" class="btn btn-sec" style="display:none" href="#">Yedeği İndir (.tar.gz)</a>
    </div>
    <div id="res_backup"></div>
  </div>

  <div class="card" id="card3">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Adım 3</span> Güncel İmajı Yükle ve Yeniden Başlat</h2>
      <span class="badge wait" id="badge3">Yedek bekleniyor</span>
    </div>
    <div id="imaj_info" class="alert info">İmaj bilgileri yükleniyor...</div>
    <div class="row">
      <button id="btn_upgrade" class="btn-ok" onclick="doUpgrade()" disabled>2. Güvenli Yükseltmeyi Başlat</button>
      <a id="btn_open_modem" class="btn" style="display:none" target="_blank" rel="noopener">Modem Arayüzünü Aç</a>
    </div>
    <div id="res_upgrade"></div>
    <div class="pwrap" id="pwrap" style="display:none">
      <div class="pbar-bg"><div class="pbar" id="pbar"></div></div>
      <div class="pmeta"><span id="pmsg">Hazırlanıyor...</span><span id="ppct">0%</span></div>
    </div>
  </div>

  <div class="card">
    <div class="card-head">
      <h2 class="card-title">İşlem Günlüğü</h2>
      <span class="badge wait" id="poll_badge">Canlı</span>
    </div>
    <pre id="logs">Araç başlatıldı. Adım 1'den modem IP adresini kontrol edip bağlanabilirsiniz.</pre>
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
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let busyLocal = false;

function togglePw() {
  const inp = $('modem_pw');
  inp.type = (inp.type === 'password') ? 'text' : 'password';
}

async function apiPost(path, body) {
  const r = await fetch(path, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body || {})
  });
  const data = await r.json();
  if (!r.ok || data.error) throw new Error(data.error || ('HTTP ' + r.status));
  return data;
}

async function doCheck() {
  busyLocal = true;
  $('res_check').innerHTML = '<div class="alert info">Modeme bağlanılıyor ve sürüm bilgileri kontrol ediliyor...</div>';
  try {
    const s = await apiPost('/api/check', {
      ip: $('modem_ip').value.trim(),
      password: $('modem_pw').value
    });
    render(s);
  } catch (e) {
    $('res_check').innerHTML = `<div class="alert err">${esc(e.message)}</div>`;
  } finally {
    busyLocal = false;
  }
}

async function doBackup() {
  busyLocal = true;
  $('res_backup').innerHTML = '<div class="alert info">Ayar yedeği alınıyor (sysupgrade -b)...</div>';
  try {
    const s = await apiPost('/api/backup', {
      ip: $('modem_ip').value.trim(),
      password: $('modem_pw').value
    });
    render(s);
  } catch (e) {
    $('res_backup').innerHTML = `<div class="alert err">${esc(e.message)}</div>`;
  } finally {
    busyLocal = false;
  }
}

async function doUpgrade() {
  const preserve = $('preserve_cfg').checked;
  const warnText = preserve
    ? 'Mevcut ayarlarınız KORUNARAK yükseltme başlatılacak. İşlem (~2.5 dk) bitene kadar modemin elektriğini ve ağ kablosunu kesmeyin. Devam edilsin mi?'
    : 'UYARI: "Mevcut ayarlarımı taşı" işaretini kaldırdınız! Modem FABRİKA AYARLARIYLA (-n) yeni sürüme geçecek. Devam edilsin mi?';
  if (!confirm(warnText)) return;
  try {
    await apiPost('/api/upgrade', {
      ip: $('modem_ip').value.trim(),
      password: $('modem_pw').value,
      preserve_config: preserve
    });
    await refreshState();
  } catch (e) {
    $('res_upgrade').innerHTML = `<div class="alert err">${esc(e.message)}</div>`;
  }
}

function render(s) {
  // Ust etiketler
  const pi = $('pill_imaj');
  if (s.imaj_ok) {
    pi.className = 'pill ok';
    pi.textContent = `İmaj Hazır (${(s.imaj_size/1048576).toFixed(2)} MiB)`;
  } else {
    pi.className = 'pill err';
    pi.textContent = 'İmaj Hatası';
  }

  const ps = $('pill_ssh');
  ps.className = s.ssh_ok ? 'pill ok' : 'pill err';
  ps.textContent = s.ssh_ok ? 'OpenSSH Hazır' : 'OpenSSH Eksik';

  const pm = $('pill_modem');
  if (s.phase === 'waiting_reboot') {
    pm.className = 'pill warn'; pm.textContent = 'Yeniden Başlatılıyor';
  } else if (s.phase === 'done') {
    pm.className = 'pill ok'; pm.textContent = 'Yükseltme Tamamlandı';
  } else if (s.connected) {
    pm.className = 'pill ok'; pm.textContent = `Bağlı: ${s.modem_ip}`;
  } else {
    pm.className = 'pill warn'; pm.textContent = 'Modem Bekleniyor';
  }

  // Genel yerel dosya uyarisi
  const errs = [];
  if (!s.imaj_ok) errs.push(s.imaj_err || 'Hedef imaj doğrulanamadı.');
  if (!s.platform_ok) errs.push('yukseltme/platform.sh dosyası bulunamadı veya eksik.');
  if (!s.ssh_ok) errs.push('Sistemde OpenSSH (ssh) bulunamadı. Windows İsteğe Bağlı Özelliklerden OpenSSH Client kurun veya GUNCELLE.bat kullanın.');
  $('banner_err').innerHTML = errs.length
    ? `<div class="alert err"><b>Ön Koşul Hatası:</b><br>${errs.map(esc).join('<br>')}</div>`
    : '';

  // Imaj bilgi kutusu
  $('imaj_info').innerHTML = s.imaj_ok
    ? `<b>Hedef Dosya:</b> <code>imaj/${esc(s.imaj_name)}</code> (${(s.imaj_size/1048576).toFixed(2)} MiB)<br><b>SHA-256:</b> <code>${esc(s.imaj_sha)}</code>`
    : `<b>İmaj Hazır Değil:</b> ${esc(s.imaj_err)}`;
  $('imaj_info').className = 'alert ' + (s.imaj_ok ? 'info' : 'err');

  const isBusy = ['checking','backing_up','upgrading','waiting_reboot'].includes(s.phase) || busyLocal;
  const sysReady = s.imaj_ok && s.platform_ok && s.ssh_ok;

  // Adim durumlari
  $('st1').className = 'st ' + (s.connected ? 'done' : 'active');
  $('st2').className = 'st ' + (s.backup_ok ? 'done' : (s.connected ? 'active' : ''));
  $('st3').className = 'st ' + (s.phase === 'done' ? 'done' : (s.phase === 'error' ? 'blocked' : (s.backup_ok ? 'active' : '')));

  $('badge1').className = 'badge ' + (s.connected ? 'ok' : 'ready');
  $('badge1').textContent = s.connected ? 'Bağlandı' : 'Hazır';
  $('badge2').className = 'badge ' + (s.backup_ok ? 'ok' : (s.connected ? 'ready' : 'wait'));
  $('badge2').textContent = s.backup_ok ? 'Yedek Hazır' : (s.connected ? 'Yedeklenebilir' : 'Önce Adım 1');
  $('badge3').className = 'badge ' + (s.phase === 'done' ? 'ok' : (s.phase === 'error' ? 'err' : (s.backup_ok ? 'ready' : 'wait')));
  $('badge3').textContent = s.phase === 'done' ? 'Tamamlandı' : (s.phase === 'error' ? 'Hata' : (s.backup_ok ? 'Başlatmaya Hazır' : 'Yedek Bekleniyor'));

  $('btn_check').disabled = isBusy || !sysReady;
  $('btn_backup').disabled = isBusy || !s.connected || !sysReady;
  $('btn_upgrade').disabled = isBusy || !s.connected || !s.backup_ok || !sysReady;

  if (s.connected) {
    let platMsg = '';
    if (s.platform_status === 'needs_update' || s.platform_status === 'missing') {
      platMsg = '<br><b>Yükseltme Denetleyici (<code>platform.sh</code>):</b> Eski sürüm tespit edildi — Adım 3\'te otomatik güncellenecek.';
    } else if (s.platform_status === 'up_to_date') {
      platMsg = '<br><b>Yükseltme Denetleyici (<code>platform.sh</code>):</b> Zaten güncel. İsterseniz buradan tek tıkla yeniden yazabilir veya LuCI\'den yükleyebilirsiniz.';
    }
    let bootMsg = '';
    if (s.boot_flag === '0') {
      bootMsg = s.tclinux_ro
        ? '<br><b>Kurulum Tipi:</b> Klasik Kurulum (<code>boot_flag=0</code>, <code>tclinux</code> salt okunur) — Adım 3\'te güvenli olarak yazılabilir <code>tclinux_2</code> yuvasına geçilip <code>boot_flag=1</code> yapılacak; ayarlarınız korunur.'
        : '<br><b>Kurulum Tipi:</b> Klasik Kurulum (<code>boot_flag=0</code>).';
    } else if (s.boot_flag === '1') {
      bootMsg = '<br><b>Kurulum Tipi:</b> Dual-Boot (<code>boot_flag=1</code>, <code>tclinux_2</code> yazılabilir).';
    }
    const lowRam = (s.free_tmp_mb > 0 && s.free_tmp_mb < 18)
      ? `<br><span style="color:#fca5a5"><b>Uyarı:</b> /tmp boş alanı düşük (${s.free_tmp_mb} MB). Yükseltme öncesi modemi yeniden başlatmanız önerilir.</span>`
      : '';
    $('res_check').innerHTML = `<div class="alert ok"><b>Modem Doğrulandı:</b> ${esc(s.model)} (<code>${esc(s.board_name)}</code>) | Çekirdek: <code>${esc(s.kernel)}</code> | Sürüm: <code>${esc(s.revision)}</code> | /tmp boş: <b>${s.free_tmp_mb} MB</b>${bootMsg}${platMsg}${lowRam}</div>`;
  }

  if (s.backup_ok) {
    $('res_backup').innerHTML = `<div class="alert ok"><b>Yedek Doğrulandı:</b> <code>${esc(s.backup_rel)}</code> (${s.backup_size} bayt)</div>`;
    const dl = $('btn_dl_backup');
    dl.href = '/api/download_backup?file=' + encodeURIComponent(s.backup_name);
    dl.style.display = 'inline-flex';
  }

  if (['upgrading','waiting_reboot','done','error'].includes(s.phase)) {
    $('pwrap').style.display = (s.phase === 'error' && s.progress === 0) ? 'none' : 'block';
    $('pbar').style.width = `${s.progress || 0}%`;
    $('ppct').textContent = `${s.progress || 0}%`;
    $('pmsg').textContent = s.wait_msg || '';
  }

  if (s.phase === 'error' && s.error_msg) {
    $('res_upgrade').innerHTML = `<div class="alert err"><b>Hata:</b> ${esc(s.error_msg)}</div>`;
  } else if (s.phase === 'done') {
    $('res_upgrade').innerHTML = `<div class="alert ok"><b>İşlem Tamamlandı:</b> ${esc(s.wait_msg)}</div>`;
    if (s.modem_ready_url) {
      const om = $('btn_open_modem');
      om.href = s.modem_ready_url;
      om.style.display = 'inline-flex';
    }
  } else if (s.phase === 'upgrading' || s.phase === 'waiting_reboot') {
    $('res_upgrade').innerHTML = `<div class="alert warn"><b>Lütfen modemin fişini çekmeyin ve ağ kablosunu çıkarmayın:</b> ${esc(s.wait_msg)}</div>`;
  } else {
    $('res_upgrade').innerHTML = '';
  }

  const logEl = $('logs');
  if (s.logs && s.logs.length) {
    const atBottom = (logEl.scrollTop + logEl.clientHeight + 24 >= logEl.scrollHeight);
    logEl.textContent = s.logs.join('\n');
    if (atBottom) logEl.scrollTop = logEl.scrollHeight;
  }
}

async function refreshState() {
  try {
    const r = await fetch('/api/state', {cache:'no-store'});
    if (!r.ok) return;
    const s = await r.json();
    render(s);
    $('poll_badge').className = 'badge ok';
    $('poll_badge').textContent = 'Canlı';
  } catch (e) {
    $('poll_badge').className = 'badge err';
    $('poll_badge').textContent = 'Sunucu Kapalı';
  }
}

refreshState();
setInterval(refreshState, 1500);
</script>
</body>
</html>
"""


class WebUiHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _json(self, obj: Any, status: int = 200) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            data = INDEX_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if parsed.path == "/api/state":
            STATE.refresh_local_files()
            self._json(STATE.snapshot())
            return

        if parsed.path == "/api/download_backup":
            qs = urllib.parse.parse_qs(parsed.query)
            fname = pathlib.Path(qs.get("file", [""])[0]).name
            target = (BACKUP_DIR / fname).resolve()
            if not fname or not target.is_file() or target.parent != BACKUP_DIR.resolve():
                self.send_error(404)
                return
            blob = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/gzip")
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)
            return

        self.send_error(404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        try:
            clen = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(clen) if clen > 0 else b"{}"
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            self._json({"error": "Geçersiz JSON isteği."}, 400)
            return

        ip = str(body.get("ip", DEFAULT_MODEM_IP))
        pw = str(body.get("password", ""))
        try:
            if parsed.path == "/api/check":
                snap = check_modem(ip, pw)
                self._json(snap)
            elif parsed.path == "/api/backup":
                snap = create_backup(ip, pw)
                self._json(snap)
            elif parsed.path == "/api/upgrade":
                preserve = bool(body.get("preserve_config", True))
                start_upgrade_thread(ip, pw, preserve)
                self._json({"ok": True, **STATE.snapshot()})
            else:
                self.send_error(404)
        except Exception as exc:
            self._json({"error": str(exc)}, 400)


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = (os.name != "nt")


def bind_ui_server(preferred_port: int) -> tuple[ThreadingHTTPServer, int]:
    """Istenen port mesgulse otomatik bos bir yerel port secer."""
    ports = [preferred_port] + list(range(8086, 8096)) + [0]
    last_err: OSError | None = None
    for port in ports:
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), WebUiHandler)
            actual_port = srv.server_address[1]
            return srv, actual_port
        except OSError as exc:
            last_err = exc
    raise last_err or RuntimeError("Yerel web sunucusu başlatılamadı.")


def main() -> int:
    parser = argparse.ArgumentParser(description="VC220-G3u v2 Eski Surumlerden Guvenli Yukseltme Web Araci")
    parser.add_argument("--no-browser", action="store_true", help="Tarayıcıyı otomatik açma")
    parser.add_argument("--ui-port", type=int, default=8085, help="Yerel web arayüzü portu (varsayılan: 8085)")
    args = parser.parse_args()

    STATE.refresh_local_files()
    srv, actual_port = bind_ui_server(args.ui_port)
    url = f"http://127.0.0.1:{actual_port}/"

    print("============================================================")
    print(" VC220-G3u v2 Guvenli Surum Yukseltme Web Araci")
    print(f" Web Arayuzu : {url}")
    print(f" Hedef Imaj  : {IMAJ_PATH.name} ({'HAZIR' if STATE.imaj_ok else 'EKSIK'})")
    print(" Kapatmak icin bu pencereden Ctrl+C tuslarina basin.")
    print("============================================================")

    if not args.no_browser:
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nKapatiliyor...")
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
