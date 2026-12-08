#!/usr/bin/env python3
"""TP-Link VC220-G3u v2 Topluluk Tek-Tık OpenWrt 6.18.39 Kurulum Aracı.

Özellikler:
- Sıfır dış bağımlılık (yalnızca Python 3 standart kütüphanesi; Windows & Linux uyumlu)
- Dahili saf-Python DES-ECB + TP-Link LZS/MD5 config çözücü/paketleyici
- 3 katmanlı sürüm ve brick koruması (TR-069 260605 otomatik engeli)
- Yerleşik Web Arayüzü (:8080), HTTP dosya sunucusu (:8090) ve PUT yedek alıcı (:8097)
- Dual-Boot (Önerilen, stok yazılımı korur) ve Klasik kurulum seçenekleri
"""

from __future__ import annotations

import argparse
import hashlib
import html
import http.server
import json
import os
import pathlib
import re
import socket
import socketserver
import sys
import threading
import time
import urllib.parse
import webbrowser
from email.parser import BytesParser
from email.policy import default as email_default
from struct import pack_into, unpack_from

BASE_DIR = pathlib.Path(__file__).resolve().parent
ARACLAR_DIR = BASE_DIR / "araclar"
IMAJ_DIR = BASE_DIR / "imaj"
IMAJ_PATH = IMAJ_DIR / "openwrt-vc220-g3u-v2-6.18.39-topluluk.bin"
SHA_PATH = IMAJ_DIR / "SHA256SUMS"

VC220_DES_KEY = b"\x40\xec\xc4\x3a\xca\x0a\x1d\xfe"
MAX_CONF_XML = 0x40000
KERNEL_SPLIT_OFF = 0x420000  # 4.325.376 B (tplink-v2-header + kernel)

VERIFIED_SW_CODES = {"241120", "230301"}
BLOCKED_SW_CODES = {"260605"}

EXPECTED_MTD_SIZES = {
    0: ("boot", 0x0020000),
    1: ("romfile", 0x0080000),
    2: ("config", 0x0100000),
    3: ("radio", 0x0040000),
    4: ("kernel", 0x0200000),
    5: ("rootfs", 0x2000000),
    6: ("ker_rofs", 0x2200000),
}


# ============================================================================
# 1. Saf-Python FIPS 46-3 DES-ECB (OpenSSL / pycryptodomex gerektirmez)
# ============================================================================
_IP = (
    58, 50, 42, 34, 26, 18, 10, 2, 60, 52, 44, 36, 28, 20, 12, 4,
    62, 54, 46, 38, 30, 22, 14, 6, 64, 56, 48, 40, 32, 24, 16, 8,
    57, 49, 41, 33, 25, 17, 9, 1, 59, 51, 43, 35, 27, 19, 11, 3,
    61, 53, 45, 37, 29, 21, 13, 5, 63, 55, 47, 39, 31, 23, 15, 7,
)
_FP = (
    40, 8, 48, 16, 56, 24, 64, 32, 39, 7, 47, 15, 55, 23, 63, 31,
    38, 6, 46, 14, 54, 22, 62, 30, 37, 5, 45, 13, 53, 21, 61, 29,
    36, 4, 44, 12, 52, 20, 60, 28, 35, 3, 43, 11, 51, 19, 59, 27,
    34, 2, 42, 10, 50, 18, 58, 26, 33, 1, 41, 9, 49, 17, 57, 25,
)
_E = (
    32, 1, 2, 3, 4, 5, 4, 5, 6, 7, 8, 9, 8, 9, 10, 11,
    12, 13, 12, 13, 14, 15, 16, 17, 16, 17, 18, 19, 20, 21, 20, 21,
    22, 23, 24, 25, 24, 25, 26, 27, 28, 29, 28, 29, 30, 31, 32, 1,
)
_P = (
    16, 7, 20, 21, 29, 12, 28, 17, 1, 15, 23, 26, 5, 18, 31, 10,
    2, 8, 24, 14, 32, 27, 3, 9, 19, 13, 30, 6, 22, 11, 4, 25,
)
_PC1 = (
    57, 49, 41, 33, 25, 17, 9, 1, 58, 50, 42, 34, 26, 18,
    10, 2, 59, 51, 43, 35, 27, 19, 11, 3, 60, 52, 44, 36,
    63, 55, 47, 39, 31, 23, 15, 7, 62, 54, 46, 38, 30, 22,
    14, 6, 61, 53, 45, 37, 29, 21, 13, 5, 28, 20, 12, 4,
)
_PC2 = (
    14, 17, 11, 24, 1, 5, 3, 28, 15, 6, 21, 10,
    23, 19, 12, 4, 26, 8, 16, 7, 27, 20, 13, 2,
    41, 52, 31, 37, 47, 55, 30, 40, 51, 45, 33, 48,
    44, 49, 39, 56, 34, 53, 46, 42, 50, 36, 29, 32,
)
_SHIFTS = (1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1)
_SBOX = (
    (14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7,
     0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8,
     4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0,
     15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13),
    (15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10,
     3, 13, 4, 7, 15, 2, 8, 14, 12, 0, 1, 10, 6, 9, 11, 5,
     0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15,
     13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9),
    (10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8,
     13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1,
     13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7,
     1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12),
    (7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15,
     13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9,
     10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4,
     3, 15, 0, 6, 10, 1, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14),
    (2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9,
     14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6,
     4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14,
     11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3),
    (12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11,
     10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8,
     9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6,
     4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13),
    (4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1,
     13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6,
     1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2,
     6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12),
    (13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7,
     1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2,
     7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8,
     2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11),
)


def _permute(val: int, src_bits: int, table: tuple[int, ...]) -> int:
    res = 0
    for pos in table:
        res = (res << 1) | ((val >> (src_bits - pos)) & 1)
    return res


def _des_subkeys(key8: bytes) -> list[int]:
    k64 = int.from_bytes(key8, "big")
    k56 = _permute(k64, 64, _PC1)
    c = (k56 >> 28) & 0xFFFFFFF
    d = k56 & 0xFFFFFFF
    keys: list[int] = []
    for sh in _SHIFTS:
        c = ((c << sh) | (c >> (28 - sh))) & 0xFFFFFFF
        d = ((d << sh) | (d >> (28 - sh))) & 0xFFFFFFF
        keys.append(_permute((c << 28) | d, 56, _PC2))
    return keys


_VC220_SUBKEYS_ENC = _des_subkeys(VC220_DES_KEY)
_VC220_SUBKEYS_DEC = list(reversed(_VC220_SUBKEYS_ENC))


def _des_feistel(r: int, subkey: int) -> int:
    expanded = _permute(r, 32, _E) ^ subkey
    s_out = 0
    for i in range(8):
        chunk = (expanded >> (42 - 6 * i)) & 0x3F
        row = ((chunk & 0x20) >> 4) | (chunk & 1)
        col = (chunk >> 1) & 0xF
        s_out = (s_out << 4) | _SBOX[i][(row << 4) | col]
    return _permute(s_out, 32, _P)


def des_ecb_crypt(data: bytes, encrypt: bool) -> bytes:
    """Harici OpenSSL/kütüphane olmadan saf Python ile DES-ECB şifreleme/çözme."""
    if len(data) & 7:
        raise ValueError("DES-ECB veri uzunluğu 8'in katı olmalıdır.")
    subkeys = _VC220_SUBKEYS_ENC if encrypt else _VC220_SUBKEYS_DEC
    out = bytearray(len(data))
    for off in range(0, len(data), 8):
        block = int.from_bytes(data[off : off + 8], "big")
        perm = _permute(block, 64, _IP)
        l = (perm >> 32) & 0xFFFFFFFF
        r = perm & 0xFFFFFFFF
        for sk in subkeys:
            l, r = r, l ^ _des_feistel(r, sk)
        final = _permute((r << 32) | l, 64, _FP)
        out[off : off + 8] = final.to_bytes(8, "big")
    return bytes(out)


# ============================================================================
# 2. TP-Link LZS Sıkıştırma / Açma ve conf.bin Sürüm Koruma Katmanı
# ============================================================================
def compress_lzs(src: bytes) -> tuple[int, bytes]:
    if not src or src[-1] != 0:
        src += b"\0"
    size = len(src)
    buffer_countdown = size
    hash_table = [0] * 0x2000
    dst = bytearray(max(0x8000, size + 0x2000))
    block16_countdown = 0x10
    block16_dict_bits = 0
    d_pb = 5
    d_p = 7

    def put_bit(bit: int) -> None:
        nonlocal block16_countdown, block16_dict_bits, d_p, d_pb
        if block16_countdown:
            block16_countdown -= 1
        else:
            pack_into("H", dst, d_pb, block16_dict_bits)
            d_pb = d_p
            d_p += 2
            block16_countdown = 0xF
        block16_dict_bits = (bit + (block16_dict_bits << 1)) & 0xFFFF

    def put_dict_ld(bits: int) -> None:
        ldb = bits >> 1
        while True:
            lb = (ldb - 1) & ldb
            if not lb:
                break
            ldb = lb
        put_bit(int((ldb & bits) > 0))
        ldb >>= 1
        while ldb:
            put_bit(1)
            put_bit(int((ldb & bits) > 0))
            ldb >>= 1
        put_bit(0)

    def hash_key(offset: int) -> int:
        b = src[offset : offset + 4]
        return ((b[0] ^ b[3]) ^ (b[2] << 5) ^ (b[1] << 3)) & 0x1FFF

    pack_into(">I", dst, 0, size)
    dst[4] = src[0]
    buffer_countdown -= 1
    s_p = 1
    s_ph = 0

    while buffer_countdown > 4:
        while s_ph < s_p:
            hash_table[hash_key(s_ph)] = s_ph
            s_ph += 1
        hit = hash_table[hash_key(s_p)]
        count = 0
        if hit:
            while src[hit + count] == src[s_p + count]:
                count += 1
                if count == buffer_countdown:
                    break
            if count >= 4 or count == buffer_countdown:
                rel = s_p - hit - 1
                put_bit(1)
                put_dict_ld(count - 2)
                put_dict_ld((rel >> 8) + 2)
                dst[d_p] = rel & 0xFF
                d_p += 1
                buffer_countdown -= count
                s_p += count
                continue
        put_bit(0)
        dst[d_p] = src[s_p]
        s_p += 1
        d_p += 1
        buffer_countdown -= 1

    while buffer_countdown:
        put_bit(0)
        dst[d_p] = src[s_p]
        s_p += 1
        d_p += 1
        buffer_countdown -= 1

    pack_into("H", dst, d_pb, (block16_dict_bits << block16_countdown) & 0xFFFF)
    return d_p, bytes(dst[:d_p])


def uncompress_lzs(src: bytes) -> bytes:
    block16_countdown = 0
    block16_dict_bits = 0
    s_p = 4

    def get_bit() -> int:
        nonlocal block16_countdown, block16_dict_bits, s_p
        if block16_countdown:
            block16_countdown -= 1
        else:
            block16_dict_bits = unpack_from("H", src, s_p)[0]
            s_p += 2
            block16_countdown = 0xF
        block16_dict_bits <<= 1
        return 1 if block16_dict_bits & 0x10000 else 0

    def get_dict_ld() -> int:
        bits = 1
        while True:
            bits = (bits << 1) + get_bit()
            if not get_bit():
                break
        return bits

    size = unpack_from(">I", src, 0)[0]
    if size > MAX_CONF_XML:
        raise ValueError(f"Beklenmeyen açık XML boyutu: {size}")
    dst = bytearray(size)
    dst[0] = src[s_p]
    s_p += 1
    d_p = 1

    while d_p < size:
        if get_bit():
            num_chars = get_dict_ld() + 2
            msb = (get_dict_ld() - 2) << 8
            lsb = src[s_p]
            s_p += 1
            offset = d_p - (lsb + 1 + msb)
            for _ in range(num_chars):
                dst[d_p] = dst[offset]
                d_p += 1
                offset += 1
        else:
            dst[d_p] = src[s_p]
            s_p += 1
            d_p += 1
    return bytes(dst)


def decode_conf(raw_bin: bytes) -> str:
    if len(raw_bin) < 24 or (len(raw_bin) & 7):
        raise ValueError("Geçersiz conf.bin dosya boyutu.")
    dec = des_ecb_crypt(raw_bin, encrypt=False)
    if not any(dec[:16] == hashlib.md5(dec[16 : len(dec) - i]).digest() for i in range(8)):
        raise ValueError(
            "MD5 doğrulaması başarısız! Dosya bozuk olabilir veya cihaz uyumsuz TR-069 (260605+) şifrelemesi kullanıyor olabilir."
        )
    xml_bytes = uncompress_lzs(dec[16:])
    return xml_bytes.rstrip(b"\x00").decode("utf-8", errors="replace")


def encode_conf(xml_text: str) -> bytes:
    raw = xml_text.encode("utf-8") + b"\x00"
    size, comp = compress_lzs(raw)
    digest = hashlib.md5(comp[:size]).digest()
    payload = digest + comp
    if len(payload) & 7:
        payload += b"\0" * (8 - (len(payload) & 7))
    return des_ecb_crypt(payload, encrypt=True)


def _extract_xml_val(xml_text: str, tag: str) -> str:
    m = re.search(rf'<{tag}\s+val=(?:"([^"]*)"|([^\s/>]+))\s*/>', xml_text)
    if not m:
        return ""
    return (m.group(1) if m.group(1) is not None else m.group(2)).strip()


def analyze_conf_compatibility(xml_text: str) -> dict:
    """conf.bin içindeki donanım ve yazılım sürümünü denetler (260605 engelli)."""
    hw = _extract_xml_val(xml_text, "HardwareVersion")
    sw = _extract_xml_val(xml_text, "SoftwareVersion")
    serial = _extract_xml_val(xml_text, "SerialNumber")

    m_code = re.search(r"_(\d{6})\b", sw)
    sw_code = m_code.group(1) if m_code else ""

    hw_ok = ("VC220-G3u v2" in hw) and ("00000001" in hw)
    if not hw_ok:
        return {
            "status": "blocked",
            "allowed": False,
            "hw": hw or "(bulunamadı)",
            "sw": sw or "(bulunamadı)",
            "sw_code": sw_code,
            "serial": serial,
            "reason": f"Uyumsuz donanım sürümü: '{hw}'. Yalnızca 'VC220-G3u v2 00000001' desteklenir.",
        }

    if sw_code in BLOCKED_SW_CODES or (sw_code.isdigit() and int(sw_code) >= 260000) or "260605" in sw:
        return {
            "status": "blocked",
            "allowed": False,
            "hw": hw,
            "sw": sw,
            "sw_code": sw_code,
            "serial": serial,
            "reason": (
                f"ENGELLENDİ: Modeminiz TR-069 ile güncellenmiş yeni sürüme ('{sw}') sahip. "
                "Bu sürümün yapısı henüz çözülmediği için brick riskine karşı işlem durduruldu!"
            ),
        }

    if sw_code in VERIFIED_SW_CODES:
        return {
            "status": "verified",
            "allowed": True,
            "hw": hw,
            "sw": sw,
            "sw_code": sw_code,
            "serial": serial,
            "reason": f"Tam uyumlu ve doğrulanmış yazılım sürümü ({sw}).",
        }

    return {
        "status": "caution",
        "allowed": True,
        "hw": hw,
        "sw": sw or "(belirsiz)",
        "sw_code": sw_code,
        "serial": serial,
        "reason": (
            f"Dikkat: '{sw}' sürümü eski aralıkta görünüyor ancak birebir test listesinde değil. "
            "Shell açıldıktan sonra bölüm tablosu ayrıca kontrol edilecektir."
        ),
    }


def patch_xml_root_and_shell(xml_text: str) -> str:
    if "<X_TP_IsManufacture" in xml_text:
        xml_text = re.sub(
            r"<X_TP_IsManufacture\s+val=[^\s/>]+\s*/>",
            "<X_TP_IsManufacture val=1 />",
            xml_text,
        )
    else:
        xml_text, n = re.subn(
            r"(\n\s*</DeviceInfo>)",
            "\n      <X_TP_IsManufacture val=1 />\\1",
            xml_text,
            count=1,
        )
        if n != 1:
            raise ValueError("<DeviceInfo> bloğu bulunamadı.")

    if "<EnableCWMP" in xml_text:
        xml_text = re.sub(
            r"<EnableCWMP\s+val=[^\s/>]+\s*/>",
            "<EnableCWMP val=0 />",
            xml_text,
        )
    else:
        xml_text, n = re.subn(
            r"<ManagementServer>\s*</ManagementServer>",
            "<ManagementServer>\n      <EnableCWMP val=0 />\n    </ManagementServer>",
            xml_text,
            count=1,
        )
        if n == 0:
            xml_text, n = re.subn(
                r"(\n\s*</ManagementServer>)",
                "\n      <EnableCWMP val=0 />\\1",
                xml_text,
                count=1,
            )
        if n != 1:
            raise ValueError("<ManagementServer> bloğu bulunamadı.")

    user1_block = (
        "<User instance=1 >\n"
        "          <Level val=3 />\n"
        "          <Username val=admin_test />\n"
        "          <Password val=admin_test />\n"
        "          <RemoteAccessCapable val=1 />\n"
        "          <Allowed_LA_Protocols val=HTTP,HTTPS,TELNET />\n"
        "          <Allowed_RA_Protocols val=HTTP,HTTPS,TELNET />\n"
        "        </User>"
    )
    xml_text, n = re.subn(
        r"<User instance=1\s*>.*?</User>",
        user1_block,
        xml_text,
        count=1,
        flags=re.S,
    )
    if n != 1:
        raise ValueError("<User instance=1 > bloğu bulunamadı.")

    if "<LocalAccess>" not in xml_text:
        local_access = (
            "\n        <LocalAccess>\n"
            "          <Port val=80,443,23,22 />\n"
            "          <Protocol val=HTTP,HTTPS,TELNET,SSH />\n"
            "        </LocalAccess>"
        )
        xml_text, n = re.subn(
            r"(\n\s*</UserInterface>)",
            local_access + "\\1",
            xml_text,
            count=1,
        )
        if n != 1:
            raise ValueError("<UserInterface> bloğu bulunamadı.")

    return xml_text


# ============================================================================
# 3. Ağ Yardımcıları & Saf-Socket Telnet İstemcisi
# ============================================================================
def detect_host_ip(modem_ip: str = "192.168.1.1") -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((modem_ip, 80))
        return s.getsockname()[0]
    except OSError:
        return "192.168.1.100"
    finally:
        s.close()


class TelnetShell:
    """Python 3.13+ uyumlu, telnetlib bağımlılığı olmayan hafif Telnet istemcisi."""

    def __init__(self, host: str, port: int = 23, timeout: float = 6.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.sock: socket.socket | None = None

    def _read_chunk(self, wait_sec: float = 0.8) -> str:
        assert self.sock is not None
        self.sock.settimeout(wait_sec)
        buf = bytearray()
        try:
            while True:
                data = self.sock.recv(4096)
                if not data:
                    break
                i = 0
                while i < len(data):
                    if data[i] == 255 and i + 2 < len(data):
                        cmd, opt = data[i + 1], data[i + 2]
                        if cmd == 253:  # DO -> WONT
                            self.sock.sendall(bytes((255, 252, opt)))
                        elif cmd == 251:  # WILL -> DONT
                            self.sock.sendall(bytes((255, 254, opt)))
                        i += 3
                    else:
                        buf.append(data[i])
                        i += 1
                if len(data) < 4096:
                    self.sock.settimeout(0.15)
        except socket.timeout:
            pass
        return buf.decode("utf-8", errors="replace")

    def _wait_until(self, patterns: tuple[str, ...], max_sec: float = 5.0) -> str:
        deadline = time.time() + max_sec
        acc = ""
        while time.time() < deadline:
            chunk = self._read_chunk(0.5)
            if chunk:
                acc += chunk
                low = acc.lower()
                if any(p in low for p in patterns):
                    return acc
        return acc

    def connect(self, creds: list[tuple[str, str]]) -> str:
        last_err = "Giriş yapılamadı"
        for user, pwd in creds:
            self.close()
            self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
            banner = self._wait_until(("login:", "username:", "#", ">"), 4.0)
            low = banner.lower()
            if "login:" in low or "username:" in low:
                self.sock.sendall((user + "\r\n").encode())
                p_out = self._wait_until(("password:", "#", ">"), 3.0)
                if "password:" in p_out.lower():
                    self.sock.sendall((pwd + "\r\n").encode())
                    after = self._wait_until(("#", "$", ">", "incorrect", "failed", "login:"), 3.5)
                else:
                    after = p_out
            else:
                after = banner

            alow = after.lower()
            if "incorrect" in alow or "failed" in alow or "login:" in alow:
                last_err = f"Kimlik reddedildi ({user})"
                continue

            # TP-Link CLI ('TP-Link>' veya '>') gelirse 'sh' ile BusyBox kabuğuna geç
            stripped = after.strip()
            if stripped.endswith(">") and not stripped.endswith("#"):
                self.sock.sendall(b"sh\r\n")
                sh_out = self._wait_until(("#", "$", "busybox"), 2.5)
                after += sh_out

            # Gerçek Unix shell doğrulaması
            self.sock.sendall(b"echo __KK_READY__\r\n")
            chk = self._wait_until(("__kk_ready__",), 2.5)
            if "__KK_READY__" in chk:
                return banner + after
            last_err = "Kabuk istemi (#) doğrulanamadı"
        self.close()
        raise RuntimeError(last_err)

    def run(self, cmd: str, wait_sec: float = 4.0) -> str:
        assert self.sock is not None
        marker = f"__KK_END_{int(time.time() * 1000) % 100000}__"
        self.sock.sendall(f"{cmd}; echo {marker}\r\n".encode())
        deadline = time.time() + wait_sec
        acc = ""
        while time.time() < deadline:
            chunk = self._read_chunk(0.4)
            if chunk:
                acc += chunk
                if marker in acc:
                    break
        lines = []
        for l in acc.splitlines():
            if marker in l or cmd in l:
                continue
            lines.append(l)
        return "\n".join(lines).strip()

    def close(self) -> None:
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


# ============================================================================
# 4. Küresel Durum Yönetimi
# ============================================================================
class AppState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.modem_ip = "192.168.1.1"
        self.host_ip = detect_host_ip(self.modem_ip)
        self.telnet_user = "admin"
        self.telnet_pass = "admin"

        self.conf_info: dict | None = None
        self.patched_conf: bytes | None = None

        self.live_checked = False
        self.live_ok = False
        self.live_blocked_reason = ""
        self.live_info: dict = {}

        self.backup_dir: pathlib.Path | None = None
        self.backup_verified = False
        self.backup_progress: dict[str, int] = {}

        self.install_running = False
        self.install_done = False
        self.install_ok = False
        self.install_logs: list[str] = []

    def add_log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        with self.lock:
            self.install_logs.append(f"[{ts}] {msg}")
            if len(self.install_logs) > 300:
                self.install_logs = self.install_logs[-300:]

    def snapshot(self) -> dict:
        with self.lock:
            imaj_ok = IMAJ_PATH.is_file()
            imaj_size = IMAJ_PATH.stat().st_size if imaj_ok else 0
            return {
                "modem_ip": self.modem_ip,
                "host_ip": self.host_ip,
                "imaj_ok": imaj_ok,
                "imaj_size": imaj_size,
                "imaj_sha256": get_image_hashes()["full"],
                "conf_info": self.conf_info,
                "has_patched_conf": self.patched_conf is not None,
                "live_checked": self.live_checked,
                "live_ok": self.live_ok,
                "live_blocked_reason": self.live_blocked_reason,
                "live_info": self.live_info,
                "backup_dir": str(self.backup_dir) if self.backup_dir else "",
                "backup_verified": self.backup_verified,
                "backup_progress": dict(self.backup_progress),
                "install_running": self.install_running,
                "install_done": self.install_done,
                "install_ok": self.install_ok,
                "install_logs": list(self.install_logs),
            }


STATE = AppState()
_HASH_CACHE: dict[str, str] | None = None
_HASH_LOCK = threading.Lock()


def get_image_hashes() -> dict[str, str]:
    global _HASH_CACHE
    with _HASH_LOCK:
        if _HASH_CACHE is not None:
            return _HASH_CACHE
        if not IMAJ_PATH.is_file():
            return {"full": "", "kernel": "", "ubi": ""}
        data = IMAJ_PATH.read_bytes()
        _HASH_CACHE = {
            "full": hashlib.sha256(data).hexdigest(),
            "kernel": hashlib.sha256(data[:KERNEL_SPLIT_OFF]).hexdigest(),
            "ubi": hashlib.sha256(data[KERNEL_SPLIT_OFF:]).hexdigest(),
        }
        return _HASH_CACHE


def build_telnet_creds() -> list[tuple[str, str]]:
    creds = [
        (STATE.telnet_user, STATE.telnet_pass),
        ("admin", "admin"),
        ("admin_test", "admin_test"),
        ("admin_test", "admin"),
    ]
    seen = set()
    uniq = []
    for c in creds:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


# ============================================================================
# 5. HTTP Dosya Sunucusu (:8090) & Chunked PUT Yedek Alıcı (:8097)
# ============================================================================
class DeviceFileHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def _send_bytes(self, payload: bytes, ctype: str = "application/octet-stream") -> None:
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_file(self, path: pathlib.Path, start: int = 0, end: int | None = None) -> None:
        if not path.is_file():
            self.send_error(404)
            return
        total = path.stat().st_size
        if end is None or end > total:
            end = total
        length = max(0, end - start)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.end_headers()
        with path.open("rb") as f:
            f.seek(start)
            rem = length
            while rem > 0:
                chunk = f.read(min(131072, rem))
                if not chunk:
                    break
                self.wfile.write(chunk)
                rem -= len(chunk)

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        hashes = get_image_hashes()
        base_url = f"http://{STATE.host_ip}:8090"

        if path == "/araclar/mtdinfo":
            self._send_file(ARACLAR_DIR / "mtdinfo")
        elif path == "/araclar/mtdflash":
            self._send_file(ARACLAR_DIR / "mtdflash")
        elif path == "/imaj/openwrt.bin":
            self._send_file(IMAJ_PATH)
        elif path == "/imaj/kernel_part.bin":
            self._send_file(IMAJ_PATH, 0, KERNEL_SPLIT_OFF)
        elif path == "/imaj/ubi_part.bin":
            self._send_file(IMAJ_PATH, KERNEL_SPLIT_OFF, None)
        elif path == "/imaj/stok_geri.bin":
            bdir = STATE.backup_dir
            if not bdir or not (bdir / "mtd4.bin").is_file() or not (bdir / "mtd5.bin").is_file():
                self.send_error(404)
                return
            total = (bdir / "mtd4.bin").stat().st_size + (bdir / "mtd5.bin").stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(total))
            self.end_headers()
            for fn in ("mtd4.bin", "mtd5.bin"):
                with (bdir / fn).open("rb") as f:
                    while True:
                        buf = f.read(131072)
                        if not buf:
                            break
                        self.wfile.write(buf)
        elif path == "/scripts/yedek_al.sh":
            script = (
                "#!/bin/sh\n"
                f"PUT_URL=http://{STATE.host_ip}:8097\n"
                "LOG=/tmp/kk_yedek.log\n"
                ": > $LOG\n"
                "rm -f /tmp/kk_yedek.done /tmp/kk_yedek.err\n"
                "for i in 0 1 2 3 4 5 6; do\n"
                "  [ -e /dev/mtd$i ] || { echo HATA_YOK_mtd$i > /tmp/kk_yedek.err; exit 1; }\n"
                "  echo \"mtd$i gonderiliyor...\" >> $LOG\n"
                "  cat /dev/mtd$i | curl -s -f -H 'Expect:' -T - $PUT_URL/mtd$i.bin || { echo HATA_CURL_mtd$i > /tmp/kk_yedek.err; exit 1; }\n"
                "  echo \"mtd$i tamam\" >> $LOG\n"
                "done\n"
                "echo DONE > /tmp/kk_yedek.done\n"
            ).encode()
            self._send_bytes(script, "text/plain")
        elif path == "/scripts/kur_dualboot.sh":
            sz = IMAJ_PATH.stat().st_size
            script = (
                "#!/bin/sh\n"
                "LOG=/tmp/kk_kur.log\n"
                ": > $LOG\n"
                "rm -f /tmp/kk_kur.done /tmp/kk_kur.err\n"
                f"cd /tmp && wget -q -O mtdflash {base_url}/araclar/mtdflash && chmod +x mtdflash || {{ echo HATA_INDIRME > /tmp/kk_kur.err; exit 1; }}\n"
                f"echo '{hashes['full']}' > /tmp/want.sha\n"
                f"./mtdflash 7 {base_url}/imaj/openwrt.bin {sz} /tmp/want.sha >> $LOG 2>&1 || {{ echo HATA_YAZMA > /tmp/kk_kur.err; exit 1; }}\n"
                "./mtdflash --set-bootflag 1 >> $LOG 2>&1 || { echo HATA_BOOTFLAG > /tmp/kk_kur.err; exit 1; }\n"
                "echo DONE > /tmp/kk_kur.done\n"
            ).encode()
            self._send_bytes(script, "text/plain")
        elif path == "/scripts/kur_klasik.sh":
            full_sz = IMAJ_PATH.stat().st_size
            ubi_sz = full_sz - KERNEL_SPLIT_OFF
            script = (
                "#!/bin/sh\n"
                "LOG=/tmp/kk_kur.log\n"
                ": > $LOG\n"
                "rm -f /tmp/kk_kur.done /tmp/kk_kur.err\n"
                f"cd /tmp && wget -q -O mtdflash {base_url}/araclar/mtdflash && chmod +x mtdflash || {{ echo HATA_INDIRME > /tmp/kk_kur.err; exit 1; }}\n"
                f"echo '{hashes['kernel']}' > /tmp/kern.sha\n"
                f"./mtdflash 4 {base_url}/imaj/kernel_part.bin {KERNEL_SPLIT_OFF} /tmp/kern.sha >> $LOG 2>&1 || {{ echo HATA_KERNEL_YAZMA > /tmp/kk_kur.err; exit 1; }}\n"
                f"echo '{hashes['ubi']}' > /tmp/ubi.sha\n"
                f"./mtdflash --skip 0x220000 8 {base_url}/imaj/ubi_part.bin {ubi_sz} /tmp/ubi.sha >> $LOG 2>&1 || {{ echo HATA_UBI_YAZMA > /tmp/kk_kur.err; exit 1; }}\n"
                "./mtdflash --set-bootflag 0 >> $LOG 2>&1 || { echo HATA_BOOTFLAG > /tmp/kk_kur.err; exit 1; }\n"
                "echo DONE > /tmp/kk_kur.done\n"
            ).encode()
            self._send_bytes(script, "text/plain")
        elif path == "/scripts/don_klasik.sh":
            bdir = STATE.backup_dir
            if not bdir or not (bdir / "mtd4.bin").is_file() or not (bdir / "mtd5.bin").is_file():
                self.send_error(404)
                return
            h = hashlib.sha256()
            for fn in ("mtd4.bin", "mtd5.bin"):
                h.update((bdir / fn).read_bytes())
            total = (bdir / "mtd4.bin").stat().st_size + (bdir / "mtd5.bin").stat().st_size
            script = (
                "#!/bin/sh\n"
                "LOG=/tmp/kk_kur.log\n"
                ": > $LOG\n"
                "rm -f /tmp/kk_kur.done /tmp/kk_kur.err\n"
                f"cd /tmp && wget -q -O mtdflash {base_url}/araclar/mtdflash && chmod +x mtdflash || {{ echo HATA_INDIRME > /tmp/kk_kur.err; exit 1; }}\n"
                f"echo '{h.hexdigest()}' > /tmp/stok.sha\n"
                f"./mtdflash 4 {base_url}/imaj/stok_geri.bin {total} /tmp/stok.sha >> $LOG 2>&1 || {{ echo HATA_GERI_YAZMA > /tmp/kk_kur.err; exit 1; }}\n"
                "./mtdflash --set-bootflag 0 >> $LOG 2>&1 || { echo HATA_BOOTFLAG > /tmp/kk_kur.err; exit 1; }\n"
                "echo DONE > /tmp/kk_kur.done\n"
            ).encode()
            self._send_bytes(script, "text/plain")
        else:
            self.send_error(404)


class BackupPutHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def do_PUT(self) -> None:
        name = pathlib.Path(urllib.parse.urlparse(self.path).path).name
        if not re.fullmatch(r"mtd\d+\.bin", name):
            self.send_error(400)
            return
        bdir = STATE.backup_dir
        if not bdir:
            self.send_error(400)
            return
        bdir.mkdir(parents=True, exist_ok=True)
        out_path = bdir / name
        written = 0

        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            with out_path.open("wb") as f:
                while True:
                    line = self.rfile.readline()
                    if not line:
                        break
                    sz = int(line.split(b";", 1)[0].strip(), 16)
                    if sz == 0:
                        while True:
                            trailer = self.rfile.readline()
                            if trailer in (b"", b"\r\n", b"\n"):
                                break
                        break
                    rem = sz
                    while rem > 0:
                        data = self.rfile.read(min(65536, rem))
                        if not data:
                            break
                        f.write(data)
                        rem -= len(data)
                        written += len(data)
                    self.rfile.read(2)  # CRLF
                    with STATE.lock:
                        STATE.backup_progress[name] = written
        else:
            clen = int(self.headers.get("Content-Length", "0"))
            with out_path.open("wb") as f:
                rem = clen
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
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


# ============================================================================
# 6. Canlı Modem İşlemleri (Kontrol, Yedekleme, Kurulum, Geri Dönüş)
# ============================================================================
def run_live_check() -> dict:
    ts = TelnetShell(STATE.modem_ip)
    try:
        ts.connect(build_telnet_creds())
        proc_ver = ts.run("cat /proc/version", 3.0)
        proc_mtd = ts.run("cat /proc/mtd", 3.0)
        mac_raw = ts.run("cat /sys/class/net/br0/address 2>/dev/null || cat /sys/class/net/eth0/address 2>/dev/null", 3.0)
        sw_hint = ts.run("cat /etc/*version* /tmp/*ver* 2>/dev/null | head -n 20", 3.0)

        base_url = f"http://{STATE.host_ip}:8090"
        mtdinfo_out = ts.run(
            f"cd /tmp && wget -q -O mtdinfo {base_url}/araclar/mtdinfo && chmod +x mtdinfo && ./mtdinfo",
            6.0,
        )
    finally:
        ts.close()

    mac = re.search(r"([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5})", mac_raw)
    mac_tag = mac.group(1).replace(":", "").upper() if mac else "BILINMEYEN"

    dualboot_ok = "DUALBOOT_OK=1" in mtdinfo_out
    klasik_ok = "KLASIK_OK=1" in mtdinfo_out

    # Sürüm & MTD güvenlik kontrolü
    blocked = ""
    combined_ver = proc_ver + "\n" + sw_hint
    if "260605" in combined_ver or "2026" in proc_ver:
        blocked = "ENGELLENDİ: Canlı modemde 260605 / 2026 TR-069 sürümü algılandı!"
    elif "2.6.36" not in proc_ver:
        blocked = f"ENGELLENDİ: Beklenmeyen stok çekirdek sürümü ({proc_ver})."
    elif not dualboot_ok:
        blocked = "ENGELLENDİ: /proc/mtd bölüm tablosu beklenen VC220-G3u v2 Dual-Boot düzeniyle eşleşmiyor."

    # mtd0..6 boyut kontrolü
    for idx, (pname, psz) in EXPECTED_MTD_SIZES.items():
        if not re.search(rf'mtd{idx}:\s+{psz:08x}\s+', proc_mtd, re.I):
            blocked = f"ENGELLENDİ: mtd{idx} ({pname}) boyutu beklenen 0x{psz:x} ile eşleşmiyor!"
            break

    with STATE.lock:
        STATE.live_checked = True
        STATE.live_ok = (blocked == "")
        STATE.live_blocked_reason = blocked
        STATE.backup_dir = BASE_DIR / f"yedek_{mac_tag}"
        STATE.live_info = {
            "mac": mac.group(1) if mac else "Bilinmiyor",
            "proc_version": proc_ver,
            "proc_mtd": proc_mtd,
            "mtdinfo": mtdinfo_out,
            "dualboot_ok": dualboot_ok,
            "klasik_ok": klasik_ok,
        }
        # Eğer diskte zaten eksiksiz yedek varsa otomatik doğrula
        STATE.backup_verified = verify_backup_dir(STATE.backup_dir)
    return STATE.snapshot()


def verify_backup_dir(bdir: pathlib.Path | None) -> bool:
    if not bdir or not bdir.is_dir():
        return False
    for idx, (_, psz) in EXPECTED_MTD_SIZES.items():
        f = bdir / f"mtd{idx}.bin"
        if not f.is_file() or f.stat().st_size != psz:
            return False
    # Ek doğrulama: mtd5 squashfs sihirli başlığı & mtd2 bootflag baytı
    with (bdir / "mtd5.bin").open("rb") as f:
        if f.read(4) != b"hsqs":
            return False
    with (bdir / "mtd2.bin").open("rb") as f:
        f.seek(0x80000)
        bf = f.read(1)
        if bf not in (b"0", b"1"):
            return False
    return True


def _run_background_job(script_name: str, done_flag: str, err_flag: str, log_file: str, title: str) -> bool:
    base_url = f"http://{STATE.host_ip}:8090"
    STATE.add_log(f"{title} başlatılıyor...")
    ts = TelnetShell(STATE.modem_ip)
    try:
        ts.connect(build_telnet_creds())
        ts.run(
            f"wget -q -O /tmp/{script_name} {base_url}/scripts/{script_name} && chmod +x /tmp/{script_name} && sh /tmp/{script_name} >/tmp/kk_wrap.log 2>&1 &",
            4.0,
        )
    finally:
        ts.close()

    # 12 sn Telnet oturum kesilmesine takılmadan 2 sn aralıklarla kısa yoklama yap
    last_len = 0
    for _ in range(180):  # max 6 dk
        time.sleep(2.0)
        ts2 = TelnetShell(STATE.modem_ip)
        try:
            ts2.connect(build_telnet_creds())
            res = ts2.run(
                f"cat {log_file} 2>/dev/null; [ -f {done_flag} ] && echo __DONE__; [ -f {err_flag} ] && cat {err_flag} && echo __ERR__",
                4.0,
            )
        except Exception:
            continue
        finally:
            ts2.close()

        lines = [l for l in res.splitlines() if l not in ("__DONE__", "__ERR__") and not l.startswith("HATA_")]
        if len(lines) > last_len:
            for l in lines[last_len:]:
                STATE.add_log(l)
            last_len = len(lines)
        if "__ERR__" in res:
            STATE.add_log("HATA oluştu, işlem durduruldu.")
            return False
        if "__DONE__" in res:
            STATE.add_log(f"{title} başarıyla tamamlandı.")
            return True
    STATE.add_log("Zaman aşımı!")
    return False


def start_backup_thread() -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.install_running = True
            STATE.install_done = False
            STATE.install_ok = False
            STATE.backup_progress = {}
        ok = _run_background_job("yedek_al.sh", "/tmp/kk_yedek.done", "/tmp/kk_yedek.err", "/tmp/kk_yedek.log", "Tam MTD Yedekleme")
        verified = verify_backup_dir(STATE.backup_dir) if ok else False
        with STATE.lock:
            STATE.backup_verified = verified
            STATE.install_running = False
            STATE.install_done = True
            STATE.install_ok = verified
        if verified:
            STATE.add_log(f"Yedek doğrulandı (7/7 bölüm, squashfs & bootflag sağlam): {STATE.backup_dir}")
        else:
            STATE.add_log("UYARI: Yedek boyut veya başlık doğrulaması tamamlanamadı!")

    threading.Thread(target=worker, daemon=True).start()


def start_install_thread(mode: str) -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.install_running = True
            STATE.install_done = False
            STATE.install_ok = False

        if not STATE.live_ok or not STATE.backup_verified:
            STATE.add_log("ENGEL: Canlı kontrol ve tam yedek doğrulaması olmadan kurulum yapılamaz!")
            with STATE.lock:
                STATE.install_running = False
                STATE.install_done = True
                STATE.install_ok = False
            return

        script = "kur_dualboot.sh" if mode == "dualboot" else "kur_klasik.sh"
        title = "Dual-Boot OpenWrt Kurulumu (tclinux_2)" if mode == "dualboot" else "Klasik OpenWrt Kurulumu (Slot 0)"
        ok = _run_background_job(script, "/tmp/kk_kur.done", "/tmp/kk_kur.err", "/tmp/kk_kur.log", title)
        if ok:
            STATE.add_log("Modem yeniden başlatılıyor (reboot)... 60-90 saniye içinde http://192.168.1.1 açılacaktır.")
            try:
                ts = TelnetShell(STATE.modem_ip)
                ts.connect(build_telnet_creds())
                ts.run("reboot", 2.0)
                ts.close()
            except Exception:
                pass
        with STATE.lock:
            STATE.install_running = False
            STATE.install_done = True
            STATE.install_ok = ok

    threading.Thread(target=worker, daemon=True).start()


def switch_back_to_stock(mode: str) -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.install_running = True
            STATE.install_done = False
            STATE.install_ok = False
        base_url = f"http://{STATE.host_ip}:8090"
        try:
            if mode == "dualboot_flag":
                STATE.add_log("Boot flag '0' (Stok TP-Link) olarak ayarlanıyor...")
                ts = TelnetShell(STATE.modem_ip)
                ts.connect(build_telnet_creds())
                out = ts.run(f"cd /tmp && wget -q -O mtdflash {base_url}/araclar/mtdflash && chmod +x mtdflash && ./mtdflash --set-bootflag 0", 8.0)
                STATE.add_log(out)
                ts.run("reboot", 2.0)
                ts.close()
                ok = "dogrulandi" in out or "zaten" in out
            else:
                ok = _run_background_job(
                    "don_klasik.sh",
                    "/tmp/kk_kur.done",
                    "/tmp/kk_kur.err",
                    "/tmp/kk_kur.log",
                    "Stok TP-Link (mtd4+mtd5) Geri Yükleme",
                )
                if ok:
                    STATE.add_log("Stok yazılım geri yüklendi. Modem yeniden başlatılıyor...")
                    ts = TelnetShell(STATE.modem_ip)
                    ts.connect(build_telnet_creds())
                    ts.run("reboot", 2.0)
                    ts.close()
            with STATE.lock:
                STATE.install_ok = ok
        except Exception as exc:
            STATE.add_log(f"HATA: {exc}")
            with STATE.lock:
                STATE.install_ok = False
        finally:
            with STATE.lock:
                STATE.install_running = False
                STATE.install_done = True

    threading.Thread(target=worker, daemon=True).start()


# ============================================================================
# 7. Yerel Web Arayüzü (:8080)
# ============================================================================
INDEX_HTML = r"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>TP-Link VC220-G3u v2 — Topluluk OpenWrt 6.18.39 Kurulum Aracı</title>
<style>
  :root {
    --bg:#0b1120; --surface:#111827; --card:#172033; --card2:#0f172a;
    --muted:#94a3b8; --text:#f1f5f9; --border:#293548;
    --pri:#3b82f6; --pri-hi:#2563eb;
    --ok:#22c55e; --warn:#f59e0b; --err:#ef4444;
  }
  *{box-sizing:border-box}
  body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--text);line-height:1.55;font-size:14px}
  .wrap{max-width:940px;margin:22px auto 48px;padding:0 16px}
  code{background:#090f1d;border:1px solid #243044;padding:1px 6px;border-radius:5px;font-size:12.5px;color:#e2e8f0}

  /* Header */
  .hdr{background:linear-gradient(135deg,#172554 0%,#0f172a 65%,#111827 100%);border:1px solid #2d3d57;border-radius:16px;padding:22px 24px;margin-bottom:16px;display:flex;flex-wrap:wrap;gap:14px;align-items:center;justify-content:space-between}
  .hdr h1{margin:0 0 6px;font-size:21px;letter-spacing:-.2px}
  .hdr p{margin:0;color:#cbd5e1;font-size:13.5px}
  .pills{display:flex;flex-wrap:wrap;gap:8px}
  .pill{display:inline-flex;align-items:center;gap:6px;padding:5px 11px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid var(--border);background:rgba(15,23,42,.8)}
  .pill.ok{border-color:rgba(34,197,94,.45);color:#86efac;background:rgba(22,163,74,.14)}
  .pill.warn{border-color:rgba(245,158,11,.45);color:#fde68a;background:rgba(217,119,6,.14)}
  .pill.err{border-color:rgba(239,68,68,.5);color:#fca5a5;background:rgba(220,38,38,.16)}

  /* 4-Step Progress Bar */
  .stepper{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:16px}
  @media(max-width:720px){.stepper{grid-template-columns:repeat(2,1fr)}}
  .st{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:10px 12px;display:flex;align-items:center;gap:10px;transition:.2s}
  .st.active{border-color:var(--pri);background:rgba(59,130,246,.1)}
  .st.done{border-color:rgba(34,197,94,.5);background:rgba(34,197,94,.08)}
  .st.blocked{border-color:rgba(239,68,68,.55);background:rgba(239,68,68,.1)}
  .st-num{width:26px;height:26px;border-radius:999px;display:grid;place-items:center;font-weight:700;font-size:12px;background:#243044;color:#cbd5e1;flex-shrink:0}
  .st.active .st-num{background:var(--pri);color:#fff}
  .st.done .st-num{background:var(--ok);color:#052e16}
  .st.blocked .st-num{background:var(--err);color:#fff}
  .st-title{font-size:12.5px;font-weight:700;line-height:1.25}
  .st-sub{font-size:11px;color:var(--muted)}

  /* Cards */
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

  /* Plain-language explainer & guide boxes */
  .why{background:rgba(59,130,246,.08);border:1px solid rgba(59,130,246,.22);border-radius:10px;padding:10px 13px;margin:8px 0 12px;font-size:13px;color:#dbeafe}
  .why b{color:#93c5fd}
  .mini-steps{margin:8px 0 12px;padding-left:18px;color:#cbd5e1;font-size:13px}
  .mini-steps li{margin:4px 0}

  /* Grid helpers */
  .grid2{display:grid;grid-template-columns:1fr 1fr;gap:12px}
  @media(max-width:720px){.grid2{grid-template-columns:1fr}}
  .compat-box{border-radius:10px;padding:12px 14px;border:1px solid}
  .compat-ok{background:rgba(34,197,94,.08);border-color:rgba(34,197,94,.35)}
  .compat-no{background:rgba(239,68,68,.09);border-color:rgba(239,68,68,.35)}
  .compat-box h3{margin:0 0 6px;font-size:13.5px}
  .compat-box p{margin:0;font-size:12.5px;color:#cbd5e1}

  .checklist{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:12px}
  @media(max-width:720px){.checklist{grid-template-columns:1fr}}
  .chk{background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:10px 12px;font-size:12.5px;color:#cbd5e1}
  .chk strong{display:block;color:var(--text);margin-bottom:3px;font-size:13px}

  /* Alerts */
  .alert{padding:11px 14px;border-radius:10px;margin:10px 0;font-size:13.5px;border-left:4px solid}
  .ok{background:rgba(34,197,94,.12);border-color:var(--ok);color:#bbf7d0}
  .warn{background:rgba(245,158,11,.12);border-color:var(--warn);color:#fde68a}
  .err{background:rgba(239,68,68,.15);border-color:var(--err);color:#fecaca}
  .info{background:rgba(59,130,246,.12);border-color:var(--pri);color:#bfdbfe}

  /* Controls */
  .row{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:10px 0}
  input[type=text],input[type=password],input[type=file]{background:var(--card2);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:8px 12px;font-size:13.5px}
  button,.btn{background:var(--pri);color:#fff;border:none;border-radius:9px;padding:10px 16px;font-size:13.5px;font-weight:600;cursor:pointer;text-decoration:none;display:inline-flex;align-items:center;gap:6px;transition:.15s}
  button:hover:not(:disabled),.btn:hover{filter:brightness(1.08)}
  button:disabled{opacity:.42;cursor:not-allowed}
  .btn-ok{background:#16a34a} .btn-warn{background:#d97706} .btn-err{background:#dc2626} .btn-sec{background:#475569}

  /* Progress bar */
  .pwrap{background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:10px 12px;margin-top:10px}
  .pbar-bg{height:12px;background:#020617;border-radius:999px;overflow:hidden;border:1px solid #243044}
  .pbar-fill{height:100%;width:0%;background:linear-gradient(90deg,#3b82f6,#22c55e);transition:width .35s ease}
  .pgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(195px,1fr));gap:6px;margin-top:10px}
  .pitem{background:#090f1d;border:1px solid #223047;border-radius:8px;padding:6px 9px;font-size:12px;display:flex;justify-content:space-between;gap:8px}
  .pitem.done{border-color:rgba(34,197,94,.4);color:#bbf7d0}

  /* Info chips */
  .chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}
  .chip{background:var(--card2);border:1px solid var(--border);border-radius:8px;padding:6px 10px;font-size:12.5px}

  /* Radio options */
  label.radio{display:block;border:1px solid var(--border);border-radius:12px;padding:13px 14px;margin:9px 0;cursor:pointer;background:var(--card2);transition:.15s}
  label.radio:hover{border-color:var(--pri)}
  label.radio.selected{border-color:var(--pri);background:rgba(59,130,246,.08)}
  .rec-tag{background:#16a34a;color:#fff;font-size:11px;font-weight:700;padding:2px 8px;border-radius:999px;margin-left:6px}
  .opt-desc{display:block;margin-top:5px;font-size:12.5px;color:#cbd5e1}

  /* Collapsible details & logs */
  details{background:var(--card2);border:1px solid var(--border);border-radius:10px;padding:9px 13px;margin-top:10px}
  summary{cursor:pointer;font-weight:600;font-size:13px;color:#cbd5e1;user-select:none}
  details[open] summary{margin-bottom:10px}
  pre{background:#020617;border:1px solid var(--border);border-radius:8px;padding:11px;font-size:12px;max-height:240px;overflow:auto;white-space:pre-wrap;color:#cbd5e1;margin:8px 0 0}
  .small{font-size:12.5px;color:var(--muted)}
</style>
</head>
<body>
<div class="wrap">
  <div class="hdr">
    <div>
      <h1>TP-Link VC220-G3u v2 — Topluluk OpenWrt 6.18.39 Kurulum Aracı</h1>
      <p>Kasa açmadan ve lehim yapmadan kurulum • Otomatik sürüm koruması • Zorunlu tam yedek • Windows &amp; Linux</p>
    </div>
    <div class="pills">
      <span id="pill_imaj" class="pill warn">İmaj kontrol ediliyor...</span>
      <span id="pill_net" class="pill">Modem: 192.168.1.1</span>
    </div>
  </div>

  <div id="conn_warn" class="alert err" style="display:none;margin-bottom:14px"></div>

  <div class="stepper">
    <div id="st1" class="st active"><div class="st-num">1</div><div><div class="st-title">Erişim Anahtarı</div><div class="st-sub">conf.bin incele &amp; aç</div></div></div>
    <div id="st2" class="st"><div class="st-num">2</div><div><div class="st-title">Modem Kontrolü</div><div class="st-sub">Sürüm &amp; hafıza onayı</div></div></div>
    <div id="st3" class="st"><div class="st-num">3</div><div><div class="st-title">Tam Yedek Alma</div><div class="st-sub">Orijinal yazılımı sakla</div></div></div>
    <div id="st4" class="st"><div class="st-num">4</div><div><div class="st-title">OpenWrt Kurulumu</div><div class="st-sub">Kur &amp; interneti aç</div></div></div>
  </div>

  <div class="card">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Bilgi</span> Başlamadan Önce Kontrol Edin</h2>
      <span class="badge ready">Güvenlik Kalkanı Aktif</span>
    </div>
    <div class="grid2">
      <div class="compat-box compat-ok">
        <h3>✅ Uyumlu Bilinen Sürümler</h3>
        <p>Modem arayüzünde <em>Yazılım Versiyonu</em> <b>241120</b> veya <b>230301</b> ile biten VC220-G3u v2 modemler sorunsuz kurulur.</p>
      </div>
      <div class="compat-box compat-no">
        <h3>⛔ Engellenen Sürüm (TR-069 Güncellemeli)</h3>
        <p>Sürümünüz <b>VC220-G3u-v2.0_260605</b> ise şifreleme yapısı farklı olduğu için araç güvenliğiniz adına işlemi otomatik engeller.</p>
      </div>
    </div>
    <div class="checklist">
      <div class="chk"><strong>1. Kablo Bağlantısı</strong>Bilgisayarı modemin sarı LAN portlarından birine kabloyla bağlayın (Wi-Fi kullanmayın).</div>
      <div class="chk"><strong>2. İnternet Bilgileriniz</strong>Kurulumdan sonra girebilmek için ISS (Türk Telekom vb.) PPPoE kullanıcı adı ve şifrenizi not alın.</div>
      <div class="chk"><strong>3. Kesintisiz Elektrik</strong>Kurulum sırasında (~1-2 dk) modemin fişini çekmeyin ve bilgisayarı uyku moduna almayın.</div>
    </div>
    <details>
      <summary>Gelişmiş Ağ ve Bağlantı Ayarları (Çoğu kullanıcının değiştirmesine gerek yoktur)</summary>
      <p class="small" style="margin:0 0 8px">Modeminizin IP adresi <code>192.168.1.1</code> ise bu alanlara dokunmanıza gerek yoktur. Arka plandaki güvenli geçici dosya aktarımı için PC IP adresiniz otomatik algılanır.</p>
      <div class="row">
        <label class="small">Modem IP:<br><input type="text" id="modem_ip" value="192.168.1.1" size="14"></label>
        <label class="small">Bu PC'nin IP'si:<br><input type="text" id="host_ip" value="" size="14"></label>
        <label class="small">Modem Konsol Kullanıcısı:<br><input type="text" id="t_user" value="admin" size="10"></label>
        <label class="small">Şifre:<br><input type="password" id="t_pass" value="admin" size="10"></label>
        <button class="btn-sec" style="margin-top:16px" onclick="saveNet()">Ayarları Kaydet</button>
      </div>
      <div id="imaj_box" class="small">İmaj kontrol ediliyor...</div>
    </details>
  </div>

  <div id="card1" class="card active-card">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Adım 1</span> Yönetim Erişimi Aç (conf.bin) ve Sürüm Doğrula</h2>
      <span id="badge1" class="badge ready">Sıradaki Adım</span>
    </div>
    <div class="why"><b>Neden yapıyoruz?</b> Orijinal TP-Link yazılımı dışarıdan yeni sistem yüklenmesine kapalıdır. Bu adım, kendi modeminizin ayar yedeği (<code>conf.bin</code>) içine sadece geçici bir yönetim anahtarı ekler; modeminizin kendi kimlik veya internet ayarlarına kalıcı zarar vermez.</div>
    <ol class="mini-steps">
      <li>Modem arayüzünü açın (<code>http://192.168.1.1</code>) → <b>Sistem Araçları → Yedekle ve Geri Yükle</b> sayfasından <b>Yedekle</b>'ye basıp <code>conf.bin</code> dosyasını bilgisayara indirin.</li>
      <li>Aşağıdan indirdiğiniz <code>conf.bin</code> dosyasını seçin ve mavi butona tıklayın.</li>
      <li>Araç sürümünüzü onayladıktan sonra çıkan yeşil butonla <code>conf_root_shell.bin</code> dosyasını indirin, ardından modem arayüzündeki aynı sayfadan <b>Geri Yükle</b> ile modeme yükleyin. Modem ~60 saniyede yeniden açılır.</li>
    </ol>
    <div class="row">
      <input type="file" id="conf_file" accept=".bin">
      <button onclick="uploadConf()">conf.bin Kontrol Et &amp; Erişim Aç</button>
      <a id="dl_conf" class="btn btn-ok" style="display:none" href="/api/download_conf">⬇ conf_root_shell.bin İndir</a>
    </div>
    <div id="conf_res"></div>
    <div id="conf_hint" class="alert info" style="display:none">
      <b>Şimdi ne yapmalısınız?</b> İndirdiğiniz <b>conf_root_shell.bin</b> dosyasını modem arayüzünden <em>Yedekle ve Geri Yükle → Geri Yükle</em> ile modeme yükleyin. Modem yeniden açılıp ışıklar sabitlenince (~60 sn) aşağıdaki <b>Adım 2</b> butonuna basın.
    </div>
  </div>

  <div id="card2" class="card">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Adım 2</span> Canlı Modem Bağlantısı ve Hafıza Kontrolü</h2>
      <span id="badge2" class="badge wait">Adım 1 Sonrası</span>
    </div>
    <div class="why"><b>Neden yapıyoruz?</b> Araç bu aşamada modeme bağlanır ama <b>hiçbir değişiklik yapmaz</b>. Cihazın gerçekten uyumlu VC220-G3u v2 olduğunu, hafıza bölümlerinin sağlıklı bulunduğunu ve TR-069 (<code>260605</code>) engeline takılmadığını doğrular.</div>
    <div class="row">
      <button onclick="checkLive()">Modeme Bağlan ve Uyumluluğu Kontrol Et</button>
    </div>
    <div id="live_res"></div>
  </div>

  <div id="card3" class="card">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Adım 3</span> Zorunlu Tam Modem Yedeği Al (~1 Dakika)</h2>
      <span id="badge3" class="badge wait">Adım 2 Kilitli</span>
    </div>
    <div class="why"><b>Neden yapıyoruz?</b> Olası bir sorunda modeminizi fabrikadan çıktığı ilk günkü haline döndürebilmeniz için orijinal yazılımı, MAC adresinizi ve fabrika Wi-Fi kalibrasyon verilerini bilgisayarınıza birebir kopyalar. Bu yedek tamamlanmadan kurulum butonu güvenlik gereği açılmaz.</div>
    <div class="row">
      <button id="btn_backup" onclick="startBackup()" disabled>Tam Yedeği Bilgisayara Al (~70 MB)</button>
    </div>
    <div id="backup_res"></div>
  </div>

  <div id="card4" class="card">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Adım 4</span> OpenWrt 6.18.39 Kurulumu</h2>
      <span id="badge4" class="badge wait">Yedek Bekleniyor</span>
    </div>
    <div class="why"><b>Neden iki seçenek var?</b> Modeminizin içinde yazılım için iki ayrı alan bulunur. Çoğu kullanıcı için <b>Seçenek A (Çift Sistem)</b> en güvenli yoldur çünkü eski TP-Link yazılımı olduğu gibi durur.</div>

    <label class="radio selected" id="lbl_dualboot">
      <input type="radio" name="mode" value="dualboot" checked onchange="syncMode()">
      <b>Seçenek A: Çift Sistemli Kurulum — Dual-Boot</b><span class="rec-tag">ÖNERİLEN</span>
      <span class="opt-desc">OpenWrt ikinci yedek alana (<code>tclinux_2</code>) kurulur; orijinal TP-Link yazılımınız (<code>mtd4</code>) <b>hiç silinmeden saklanır</b>. Memnun kalmazsanız tek tıkla eski sisteme geri geçebilirsiniz.</span>
    </label>
    <label class="radio" id="lbl_klasik">
      <input type="radio" name="mode" value="klasik" onchange="syncMode()">
      <b>Seçenek B: Klasik Kurulum (Tek Sistem / Ana Bölüm)</b>
      <span class="opt-desc">OpenWrt doğrudan ana TP-Link alanının (<code>mtd4+mtd5</code> / <code>UBI</code>) üzerine kurulur. Eski yazılıma dönmek istediğinizde Adım 3'te alınan tam yedek geri yazılır.</span>
    </label>

    <div class="row">
      <button id="btn_install" class="btn-ok" onclick="startInstall()" disabled>🚀 OpenWrt 6.18.39 Kurulumunu Başlat</button>
    </div>
    <div id="install_banner"></div>

    <details id="log_details">
      <summary>Teknik Kurulum Günlüğü (İşlem sırasında açıp canlı takip edebilirsiniz)</summary>
      <pre id="logs">Henüz bir kurulum veya geri dönüş işlemi başlatılmadı...</pre>
    </details>

    <details>
      <summary>Acil Durum / Eski TP-Link Yazılımına Geri Dönüş (Yalnızca eski sisteme dönmek isterseniz)</summary>
      <p class="small" style="margin:0 0 8px">OpenWrt'yi kaldırmak ve orijinal TP-Link arayüzüne geri dönmek için kullandığınız kuruluma göre aşağıdaki uygun butonu kullanın. (Modem hâlâ OpenWrt veya Telnet erişilebilir durumdaysa çalışır.)</p>
      <div class="row">
        <button id="btn_restore_db" class="btn-warn" onclick="restoreStock('dualboot_flag')" disabled>Stok Yazılıma Dön (Dual-Boot Açılışına Geç)</button>
        <button id="btn_restore_kl" class="btn-err" onclick="restoreStock('klasik_bin')" disabled>Tam Yedeği Geri Yükle (Klasik Dönüş)</button>
      </div>
    </details>
  </div>

  <div id="post_card" class="card">
    <div class="card-head">
      <h2 class="card-title"><span class="step">Sonrası</span> Kurulum Bittiğinde İlk Giriş ve İnternet Ayarı</h2>
      <span class="badge ready">Rehber</span>
    </div>
    <ol class="mini-steps">
      <li>Kurulum bitti uyarısından sonra modem kendi kendine yeniden başlar; ışıkların oturması için <b>~90 saniye</b> bekleyin.</li>
      <li>Tarayıcıdan <code>http://192.168.1.1</code> adresini açın. Kullanıcı adı: <b><code>root</code></b>, Şifre: <b>boş bırakıp Enter'a basın</b>. (İlk girişte mutlaka yeni bir yönetici şifresi koyun.)</li>
      <li>İnternet için: <b>Ağ (Network) → Arayüzler (Interfaces) → WAN → Düzenle</b> sayfasından internet sağlayıcınızın verdiği <b>PPPoE kullanıcı adı ve şifresini</b> yazıp Kaydet &amp; Uygula'ya basın.</li>
      <li>Wi-Fi için: İlk açılışta güvenlik gereği kablosuz ağ kapalı gelebilir. <b>Ağ → Kablosuz (Wireless)</b> menüsünden Wi-Fi adını, şifresini ve ülke kodunu (<b>TR</b>) seçip etkinleştirin.</li>
    </ol>
  </div>
</div>

<script>
let initFilled = false;
let refreshing = false;
const PART_LABELS = {
  'mtd0.bin': 'Önyükleyici (Bootloader)',
  'mtd1.bin': 'Seri No / MAC / Fabrika',
  'mtd2.bin': 'Sistem Ayarları (romfile)',
  'mtd3.bin': 'Wi-Fi Kalibrasyon (EEPROM)',
  'mtd4.bin': 'Stok TP-Link Sistem 1',
  'mtd5.bin': 'Stok TP-Link Sistem 2',
  'mtd6.bin': 'Yedek Kullanıcı Alanı'
};
const TOTAL_BACKUP_BYTES = 73269248;

function esc(v) {
  return String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function syncMode() {
  const m = document.querySelector('input[name="mode"]:checked').value;
  document.getElementById('lbl_dualboot').classList.toggle('selected', m === 'dualboot');
  document.getElementById('lbl_klasik').classList.toggle('selected', m === 'klasik');
}
async function api(url, opts) {
  const fetchOpts = Object.assign({cache: 'no-store'}, opts || {});
  const r = await fetch(url, fetchOpts);
  let data = null;
  try {
    data = await r.json();
  } catch (e) {
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    throw e;
  }
  return data;
}
function showConnErr(on, msg) {
  const el = document.getElementById('conn_warn');
  if (!el) return;
  if (!on) {
    el.style.display = 'none';
    el.innerHTML = '';
    return;
  }
  el.style.display = 'block';
  el.innerHTML = `<b>⚠️ Yerel araç sunucusuna ulaşılamıyor:</b> ${esc(msg || 'Bağlantı kesildi.')}<br><span class="small"><code>BASLAT.bat</code> / <code>baslat.sh</code> siyah konsol penceresi kapandıysa yeniden başlatıp birkaç saniye bekleyin.</span>`;
}
async function saveNet() {
  try {
    await api('/api/config', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({
      modem_ip: document.getElementById('modem_ip').value,
      host_ip: document.getElementById('host_ip').value,
      t_user: document.getElementById('t_user').value,
      t_pass: document.getElementById('t_pass').value,
    })});
    await refresh();
  } catch (e) {
    showConnErr(true, e.message);
  }
}
async function uploadConf() {
  const f = document.getElementById('conf_file').files[0];
  if (!f) { alert('Önce modemden indirdiğiniz conf.bin dosyasını seçin.'); return; }
  const fd = new FormData(); fd.append('file', f);
  try {
    const res = await api('/api/upload_conf', {method:'POST', body:fd});
    if (res.error) {
      document.getElementById('conf_res').innerHTML = `<div class="alert err">${esc(res.error)}</div>`;
    }
    await refresh();
  } catch (e) {
    document.getElementById('conf_res').innerHTML = `<div class="alert err">Sunucu hatası: ${esc(e.message)}</div>`;
  }
}
async function checkLive() {
  document.getElementById('live_res').innerHTML = '<div class="alert warn">Modeme bağlanılıyor ve sürüm/hafıza doğrulaması yapılıyor, lütfen bekleyin...</div>';
  try {
    const res = await api('/api/live_check', {method:'POST'});
    if (res.error) document.getElementById('live_res').innerHTML = `<div class="alert err">${esc(res.error)}</div>`;
    await refresh();
  } catch (e) {
    document.getElementById('live_res').innerHTML = `<div class="alert err">Bağlantı hatası: ${esc(e.message)}</div>`;
  }
}
async function startBackup() {
  try {
    await api('/api/backup', {method:'POST'});
    await refresh();
  } catch (e) {
    showConnErr(true, e.message);
  }
}
async function startInstall() {
  const mode = document.querySelector('input[name="mode"]:checked').value;
  if (!confirm('OpenWrt kurulumu başlatılsın mı? İşlem bitene kadar (~1-2 dakika) modemin elektriğini ve ağ kablosunu kesmeyin.')) return;
  document.getElementById('log_details').open = true;
  try {
    await api('/api/install', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({mode})});
    await refresh();
  } catch (e) {
    showConnErr(true, e.message);
  }
}
async function restoreStock(mode) {
  if (!confirm('Orijinal TP-Link yazılımına geri dönüş başlatılsın mı?')) return;
  document.getElementById('log_details').open = true;
  try {
    await api('/api/restore', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({mode})});
    await refresh();
  } catch (e) {
    showConnErr(true, e.message);
  }
}
function setStepState(id, state) {
  const el = document.getElementById(id);
  el.classList.remove('active','done','blocked');
  if (state) el.classList.add(state);
}
function setBadge(id, cls, text) {
  const el = document.getElementById(id);
  el.className = 'badge ' + cls;
  el.textContent = text;
}
async function refresh() {
  if (refreshing) return;
  refreshing = true;
  let s;
  try {
    s = await api('/api/state');
    showConnErr(false);
  } catch (e) {
    showConnErr(true, e && e.message ? e.message : 'Bağlantı sağlanamadı');
    refreshing = false;
    return;
  }
  try {
  if (!initFilled) {
    document.getElementById('modem_ip').value = s.modem_ip;
    document.getElementById('host_ip').value = s.host_ip;
    initFilled = true;
  }

  // Header pills + image status
  const pImaj = document.getElementById('pill_imaj');
  pImaj.className = 'pill ' + (s.imaj_ok ? 'ok' : 'err');
  pImaj.textContent = s.imaj_ok
    ? `✅ Kurulum İmajı Hazır (${(s.imaj_size/1048576).toFixed(2)} MB)`
    : '❌ OpenWrt İmajı Bulunamadı';
  document.getElementById('pill_net').textContent = `Modem: ${s.modem_ip} • PC: ${s.host_ip || 'Otomatik'}`;
  document.getElementById('imaj_box').innerHTML = s.imaj_ok
    ? `✅ Hazır İmaj: <b>${(s.imaj_size/1048576).toFixed(2)} MB</b> | Bütünlük (SHA256): <code>${esc(s.imaj_sha256.slice(0,16))}...</code>`
    : '❌ <code>imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin</code> bulunamadı!';

  // Step 1
  let step1Blocked = false;
  if (s.conf_info) {
    const c = s.conf_info;
    const cls = c.status === 'verified' ? 'ok' : (c.status === 'caution' ? 'warn' : 'err');
    step1Blocked = (c.status === 'blocked');
    document.getElementById('conf_res').innerHTML =
      `<div class="alert ${cls}"><b>${esc(c.reason)}</b><br><span class="small">Donanım: ${esc(c.hw)} • Yazılım Sürümü: ${esc(c.sw)}</span></div>`;
    document.getElementById('dl_conf').style.display = s.has_patched_conf ? 'inline-flex' : 'none';
    document.getElementById('conf_hint').style.display = s.has_patched_conf ? 'block' : 'none';
  }

  // Step 2
  if (s.live_checked) {
    if (s.live_ok) {
      document.getElementById('live_res').innerHTML =
        `<div class="alert ok">
          <b>✅ Canlı doğrulama başarılı!</b> Modem uyumlu ve kurulum için hazır.
          <div class="chips">
            <span class="chip"><b>MAC:</b> ${esc(s.live_info.mac)}</span>
            <span class="chip"><b>Dual-Boot (Çift Sistem):</b> ${s.live_info.dualboot_ok ? '✅ Destekliyor' : '⚠️ Yok (Klasik önerilir)'}</span>
          </div>
          <details style="margin-top:10px">
            <summary>Teknik Bellek Tablosunu Göster (İleri Düzey)</summary>
            <pre>${esc(s.live_info.mtdinfo)}</pre>
          </details>
        </div>`;
    } else {
      document.getElementById('live_res').innerHTML =
        `<div class="alert err">
          <b>❌ Doğrulama Engellendi:</b> ${esc(s.live_blocked_reason)}
          <details style="margin-top:8px">
            <summary>Teknik Hata Ayrıntıları</summary>
            <pre>${esc(s.live_info.proc_version || '')}\n${esc(s.live_info.mtdinfo || '')}</pre>
          </details>
        </div>`;
    }
  }

  // Buttons enable/disable
  const busy = s.install_running;
  document.getElementById('btn_backup').disabled = !s.live_ok || busy;
  document.getElementById('btn_install').disabled = !(s.live_ok && s.backup_verified && s.imaj_ok) || busy;
  document.getElementById('btn_restore_db').disabled = !s.live_ok || busy;
  document.getElementById('btn_restore_kl').disabled = !(s.live_ok && s.backup_verified) || busy;

  // Step 3 Backup progress bar
  const entries = Object.entries(s.backup_progress || {});
  const doneBytes = entries.reduce((acc, [, v]) => acc + (Number(v) || 0), 0);
  const pct = s.backup_verified ? 100 : Math.min(99, Math.round((doneBytes / TOTAL_BACKUP_BYTES) * 100));
  let btxt = s.backup_verified
    ? `<div class="alert ok">✅ Tam modem yedeği doğrulandı ve güvenle kaydedildi: <code>${esc(s.backup_dir)}</code></div>`
    : (entries.length
        ? `<div class="alert info">⏳ Yedekleme sürüyor (${pct}% • ${(doneBytes/1048576).toFixed(2)} / 69.88 MB)...</div>`
        : `<div class="alert warn">Henüz yedek alınmadı. Adım 2 tamamlandıktan sonra yukarıdaki butona basın.</div>`);
  if (entries.length || s.backup_verified) {
    const items = entries.map(([k, v]) => {
      const label = PART_LABELS[k] || k;
      return `<div class="pitem ${s.backup_verified ? 'done' : ''}"><span>${esc(label)}</span><b>${(v/1048576).toFixed(2)} MB</b></div>`;
    }).join('');
    btxt += `<div class="pwrap">
      <div style="display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:6px">
        <span>Yedek İlerlemesi</span><b>%${pct} (${(doneBytes/1048576).toFixed(2)} MB)</b>
      </div>
      <div class="pbar-bg"><div class="pbar-fill" style="width:${pct}%"></div></div>
      ${items ? `<div class="pgrid">${items}</div>` : ''}
    </div>`;
  }
  document.getElementById('backup_res').innerHTML = btxt;

  // Step 4 banner & logs
  const ib = document.getElementById('install_banner');
  if (busy) {
    ib.innerHTML = '<div class="alert warn">⏳ İşlem sürüyor... Lütfen modemin elektriğini kesmeyin ve tarayıcıyı kapatmayın.</div>';
    document.getElementById('log_details').open = true;
  } else if (s.install_done) {
    ib.innerHTML = s.install_ok
      ? '<div class="alert ok">🎉 İşlem başarıyla tamamlandı! Modem yeniden başlıyor (~90 sn). Aşağıdaki <b>Kurulum Sonrası Rehberi</b> uygulayabilirsiniz.</div>'
      : '<div class="alert err">⚠️ İşlem hata ile durdu. Ayrıntı için aşağıdaki Teknik Kurulum Günlüğü bölümünü inceleyin.</div>';
    if (!s.install_ok) document.getElementById('log_details').open = true;
  } else {
    ib.innerHTML = '';
  }

  if (s.install_logs.length) {
    const pre = document.getElementById('logs');
    pre.textContent = s.install_logs.join('\n');
    pre.scrollTop = pre.scrollHeight;
  }

  // Stepper + card highlights & badges
  const step1Done = !!s.has_patched_conf || s.live_ok;
  const step2Done = !!s.live_ok;
  const step3Done = !!s.backup_verified;
  const step4Done = !!(s.install_done && s.install_ok);

  setStepState('st1', step1Blocked ? 'blocked' : (step1Done ? 'done' : 'active'));
  setStepState('st2', (s.live_checked && !s.live_ok) ? 'blocked' : (step2Done ? 'done' : (step1Done ? 'active' : '')));
  setStepState('st3', step3Done ? 'done' : (step2Done ? 'active' : ''));
  setStepState('st4', (s.install_done && !s.install_ok) ? 'blocked' : (step4Done ? 'done' : (step3Done ? 'active' : '')));

  setBadge('badge1', step1Blocked ? 'err' : (step1Done ? 'ok' : 'ready'), step1Blocked ? 'Uyumsuz Sürüm' : (step1Done ? 'Hazırlandı' : 'Sıradaki Adım'));
  setBadge('badge2', (s.live_checked && !s.live_ok) ? 'err' : (step2Done ? 'ok' : (step1Done ? 'ready' : 'wait')), (s.live_checked && !s.live_ok) ? 'Engellendi' : (step2Done ? 'Doğrulandı' : (step1Done ? 'Sıradaki Adım' : 'Adım 1 Sonrası')));
  setBadge('badge3', step3Done ? 'ok' : (step2Done ? 'ready' : 'wait'), step3Done ? 'Yedek Tamam' : (step2Done ? 'Sıradaki Adım' : 'Adım 2 Kilitli'));
  setBadge('badge4', step4Done ? 'ok' : (step3Done ? 'ready' : 'wait'), step4Done ? 'Kuruldu' : (step3Done ? 'Kuruluma Hazır' : 'Yedek Bekleniyor'));

  document.getElementById('card1').classList.toggle('active-card', !step1Done);
  document.getElementById('card2').classList.toggle('active-card', step1Done && !step2Done);
  document.getElementById('card3').classList.toggle('active-card', step2Done && !step3Done);
  document.getElementById('card4').classList.toggle('active-card', step3Done && !step4Done);
  document.getElementById('post_card').classList.toggle('active-card', step4Done);
  } finally {
    refreshing = false;
  }
}
setInterval(refresh, 2000);
refresh();
</script>
</body>
</html>
"""


class WebUiHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def _json(self, obj: dict, code: int = 200) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            data = INDEX_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif path == "/api/state":
            self._json(STATE.snapshot())
        elif path == "/api/download_conf":
            with STATE.lock:
                blob = STATE.patched_conf
            if not blob:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="conf_root_shell.bin"')
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/config":
            clen = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(clen).decode("utf-8"))
            with STATE.lock:
                STATE.modem_ip = body.get("modem_ip", STATE.modem_ip).strip() or "192.168.1.1"
                STATE.host_ip = body.get("host_ip", "").strip() or detect_host_ip(STATE.modem_ip)
                STATE.telnet_user = body.get("t_user", "admin").strip() or "admin"
                STATE.telnet_pass = body.get("t_pass", "admin")
            self._json({"ok": True})
        elif path == "/api/upload_conf":
            clen = int(self.headers.get("Content-Length", "0"))
            if clen <= 0 or clen > 2 * 1024 * 1024:
                self._json({"error": "Geçersiz dosya boyutu."}, 400)
                return
            ctype = self.headers.get("Content-Type", "")
            raw_body = self.rfile.read(clen)
            raw_bin = b""
            if "multipart/form-data" in ctype:
                msg = BytesParser(policy=email_default).parsebytes(
                    f"Content-Type: {ctype}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin1") + raw_body
                )
                if msg.is_multipart():
                    for part in msg.iter_parts():
                        if part.get_param("name", header="content-disposition") == "file":
                            raw_bin = part.get_payload(decode=True) or b""
                            break
            else:
                raw_bin = raw_body
            if not raw_bin:
                self._json({"error": "Dosya bulunamadı."}, 400)
                return
            try:
                xml = decode_conf(raw_bin)
                info = analyze_conf_compatibility(xml)
                patched_bin = None
                if info["allowed"]:
                    patched_xml = patch_xml_root_and_shell(xml)
                    patched_bin = encode_conf(patched_xml)
                    if decode_conf(patched_bin) != patched_xml:
                        raise RuntimeError("conf_root_shell.bin doğrulama eşleşmedi!")
                with STATE.lock:
                    STATE.conf_info = info
                    STATE.patched_conf = patched_bin
                self._json({"ok": True, "info": info})
            except Exception as exc:
                with STATE.lock:
                    STATE.conf_info = {
                        "status": "blocked",
                        "allowed": False,
                        "hw": "-",
                        "sw": "-",
                        "reason": str(exc),
                    }
                    STATE.patched_conf = None
                self._json({"error": html.escape(str(exc))}, 400)
        elif path == "/api/live_check":
            try:
                snap = run_live_check()
                self._json(snap)
            except Exception as exc:
                self._json({"error": f"Telnet/Bağlantı hatası: {exc}"}, 500)
        elif path == "/api/backup":
            start_backup_thread()
            self._json({"ok": True})
        elif path == "/api/install":
            clen = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(clen).decode("utf-8"))
            mode = body.get("mode", "dualboot")
            start_install_thread(mode)
            self._json({"ok": True})
        elif path == "/api/restore":
            clen = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(clen).decode("utf-8"))
            switch_back_to_stock(body.get("mode", "dualboot_flag"))
            self._json({"ok": True})
        else:
            self.send_error(404)


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = (os.name != "nt")
    request_queue_size = 64


def start_servers(ui_port: int = 8080, open_browser: bool = True) -> None:
    get_image_hashes()
    srv_files = ThreadingHTTPServer(("0.0.0.0", 8090), DeviceFileHandler)
    srv_put = ThreadingHTTPServer(("0.0.0.0", 8097), BackupPutHandler)
    srv_ui = ThreadingHTTPServer(("127.0.0.1", ui_port), WebUiHandler)

    threading.Thread(target=srv_files.serve_forever, daemon=True).start()
    threading.Thread(target=srv_put.serve_forever, daemon=True).start()

    url = f"http://127.0.0.1:{ui_port}/"
    print("============================================================")
    print(" VC220-G3u v2 Topluluk OpenWrt 6.18.39 Kurulum Aracı")
    print(f" Web Arayüzü : {url}")
    print(f" PC Ağ IP'si : {STATE.host_ip} (Dosya:8090 | Yedek:8097)")
    print(" Kapatmak için Ctrl+C tuşlarına basın.")
    print("============================================================")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv_ui.serve_forever()
    except KeyboardInterrupt:
        print("\nKapatılıyor...")


def main() -> int:
    parser = argparse.ArgumentParser(description="VC220-G3u v2 Topluluk OpenWrt Kurulum Aracı")
    parser.add_argument("--no-browser", action="store_true", help="Tarayıcıyı otomatik açma")
    parser.add_argument("--ui-port", type=int, default=8080, help="Yerel web arayüzü portu")
    parser.add_argument("--check-conf", type=pathlib.Path, help="conf.bin sürüm ve shell uyumluluğunu komut satırından doğrula")
    parser.add_argument("--patch-conf", nargs=2, metavar=("IN_BIN", "OUT_BIN"), help="Komut satırından conf_root_shell.bin üret")
    args = parser.parse_args()

    if args.check_conf:
        xml = decode_conf(args.check_conf.read_bytes())
        info = analyze_conf_compatibility(xml)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0 if info["allowed"] else 2

    if args.patch_conf:
        in_p, out_p = pathlib.Path(args.patch_conf[0]), pathlib.Path(args.patch_conf[1])
        xml = decode_conf(in_p.read_bytes())
        info = analyze_conf_compatibility(xml)
        if not info["allowed"]:
            print(info["reason"], file=sys.stderr)
            return 2
        patched = patch_xml_root_and_shell(xml)
        blob = encode_conf(patched)
        if decode_conf(blob) != patched:
            raise RuntimeError("Doğrulama hatası")
        out_p.write_bytes(blob)
        print(f"OK: {out_p} ({len(blob)} B) | {info['sw']}")
        return 0

    start_servers(ui_port=args.ui_port, open_browser=not args.no_browser)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
