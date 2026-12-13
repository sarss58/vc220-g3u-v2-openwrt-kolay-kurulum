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
import datetime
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
CLASSIC_DES_KEY = b"\x47\x8d\xa5\x0b\xf9\xe3\xd2\xcf"
MAX_CONF_XML = 0x40000
KERNEL_SPLIT_OFF = 0x420000  # 4.325.376 B (tplink-v2-header + kernel)
MIN_SUPPORTED_SW_CODE = 230301
SLOT0_MIN_UNIX_TS = 1672531200  # 2023-01-01 00:00:00 UTC

VERIFIED_SW_CODES = {"241120", "230301"}
BLOCKED_SW_CODES = {"260605", "210129"}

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


_DES_SUBKEY_CACHE: dict[bytes, tuple[list[int], list[int]]] = {}


def _get_des_subkeys(key8: bytes) -> tuple[list[int], list[int]]:
    cached = _DES_SUBKEY_CACHE.get(key8)
    if cached is None:
        enc = _des_subkeys(key8)
        cached = (enc, list(reversed(enc)))
        _DES_SUBKEY_CACHE[key8] = cached
    return cached


_get_des_subkeys(VC220_DES_KEY)
_get_des_subkeys(CLASSIC_DES_KEY)


def _des_feistel(r: int, subkey: int) -> int:
    expanded = _permute(r, 32, _E) ^ subkey
    s_out = 0
    for i in range(8):
        chunk = (expanded >> (42 - 6 * i)) & 0x3F
        row = ((chunk & 0x20) >> 4) | (chunk & 1)
        col = (chunk >> 1) & 0xF
        s_out = (s_out << 4) | _SBOX[i][(row << 4) | col]
    return _permute(s_out, 32, _P)


def des_ecb_crypt(data: bytes, encrypt: bool, key: bytes = VC220_DES_KEY) -> bytes:
    """Harici OpenSSL/kütüphane olmadan saf Python ile DES-ECB şifreleme/çözme."""
    if len(data) & 7:
        raise ValueError("DES-ECB veri uzunluğu 8'in katı olmalıdır.")
    enc_keys, dec_keys = _get_des_subkeys(key)
    subkeys = enc_keys if encrypt else dec_keys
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


def decode_conf_with_key(raw_bin: bytes) -> tuple[str, bytes]:
    """conf.bin dosyasını bilinen VC220 ve klasik TP-Link DES anahtarlarıyla çözer."""
    if len(raw_bin) < 24 or (len(raw_bin) & 7):
        raise ValueError("Geçersiz conf.bin dosya boyutu.")
    for key in (VC220_DES_KEY, CLASSIC_DES_KEY):
        dec = des_ecb_crypt(raw_bin, encrypt=False, key=key)
        if any(dec[:16] == hashlib.md5(dec[16 : len(dec) - i]).digest() for i in range(8)):
            xml_bytes = uncompress_lzs(dec[16:])
            return xml_bytes.rstrip(b"\x00").decode("utf-8", errors="replace"), key
    raise ValueError(
        "MD5 doğrulaması başarısız! Dosya bozuk olabilir veya cihaz uyumsuz TR-069 (260605+) şifrelemesi kullanıyor olabilir."
    )


def decode_conf(raw_bin: bytes) -> str:
    xml_text, _ = decode_conf_with_key(raw_bin)
    return xml_text


def encode_conf(xml_text: str, key: bytes = VC220_DES_KEY) -> bytes:
    raw = xml_text.encode("utf-8") + b"\x00"
    size, comp = compress_lzs(raw)
    digest = hashlib.md5(comp[:size]).digest()
    payload = digest + comp
    if len(payload) & 7:
        payload += b"\0" * (8 - (len(payload) & 7))
    return des_ecb_crypt(payload, encrypt=True, key=key)


def _extract_xml_val(xml_text: str, tag: str) -> str:
    m = re.search(rf'<{tag}\s+val=(?:"([^"]*)"|([^\s/>]+))\s*/>', xml_text)
    if not m:
        return ""
    return (m.group(1) if m.group(1) is not None else m.group(2)).strip()


def analyze_conf_compatibility(xml_text: str, conf_key: bytes = VC220_DES_KEY) -> dict:
    """conf.bin içindeki donanım ve yazılım sürümünü denetler (260605 ve klasik 210129 engelli)."""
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

    if conf_key == CLASSIC_DES_KEY or "210129" in sw or (sw_code.isdigit() and int(sw_code) < MIN_SUPPORTED_SW_CODE):
        return {
            "status": "blocked",
            "allowed": False,
            "hw": hw,
            "sw": sw or "(eski klasik sürüm)",
            "sw_code": sw_code,
            "serial": serial,
            "reason": (
                f"ENGELLENDİ: '{sw or '210129'}' eski / klasik şifreli sürüm şu an desteklenmiyor. "
                "Bu sürümde fabrika test yaması web arayüzünü ve fiziksel tuşları kilitleyebildiği için işlem "
                "güvenliğiniz adına durduruldu (desteklenen sürümler: 230301 ve 241120)."
            ),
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

    def _send_paced(self, data: bytes, chunk_size: int = 8, delay_sec: float = 0.05) -> None:
        """TP-Link stok telnetd pty RX tamponunun taşmasını önlemek için veriyi küçük parçalarla gönderir."""
        assert self.sock is not None
        for i in range(0, len(data), chunk_size):
            self.sock.sendall(data[i : i + chunk_size])
            if i + chunk_size < len(data):
                time.sleep(delay_sec)

    def _probe_unix_shell(self) -> tuple[bool, str]:
        """Yankıya aldanmadan gerçek BusyBox/Linux shell erişimini doğrular."""
        assert self.sock is not None
        self._send_paced(b"echo '__KK_'READY'__'\r\n")
        chk = self._wait_until(("__kk_ready__", "command not found"), 2.0)
        return ("__KK_READY__" in chk), chk

    @staticmethod
    def _raise_if_locked_out(text: str) -> None:
        low = text.lower()
        if "try again after" in low or "authorization failed after" in low:
            raise RuntimeError(
                "Modem çoklu hatalı giriş nedeniyle geçici 600 sn koruma kilidine girdi. "
                "Modemi güç tuşundan kapatıp açarak kilidi hemen sıfırlayabilirsiniz."
            )

    def connect(self, creds: list[tuple[str, str]]) -> str:
        last_err = "Giriş yapılamadı"
        for user, pwd in creds:
            for _attempt in range(2):
                self.close()
                try:
                    self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
                    banner = self._wait_until(("login:", "username:", "#", ">", "try again after"), 4.0)
                    self._raise_if_locked_out(banner)
                    low = banner.lower()
                    if "login:" in low or "username:" in low:
                        self._send_paced((user + "\r\n").encode())
                        p_out = self._wait_until(("password:", "#", ">", "try again after"), 3.0)
                        self._raise_if_locked_out(p_out)
                        if "password:" in p_out.lower():
                            self._send_paced((pwd + "\r\n").encode())
                            after = self._wait_until(
                                ("#", "$", ">", "incorrect", "failed", "login:", "username:", "try again after"),
                                3.5,
                            )
                        else:
                            after = p_out
                    else:
                        after = banner

                    self._raise_if_locked_out(after)
                    alow = after.lower()
                    if "incorrect" in alow or "failed" in alow or "login:" in alow or "username:" in alow:
                        last_err = f"Kimlik reddedildi ({user})"
                        break

                    # TP-Link CLI ('TP-Link(conf)#' veya 'TP-Link>') gelirse önce gerçek shell testi yap,
                    # değilse TP-Link 'shell' komutu (ve gerekirse 'enable' / 'sh') ile BusyBox kabuğuna geç.
                    ok, probe_out = self._probe_unix_shell()
                    extra = probe_out
                    if not ok:
                        cli_cmds = ("shell", "sh") if "conf" in after.lower() or "#" in after else ("enable", "shell", "sh")
                        for cmd in cli_cmds:
                            self._send_paced((cmd + "\r\n").encode())
                            step_out = self._wait_until(("#", "$", "username:", "login:", "not found"), 2.5)
                            extra += step_out
                            if "username:" in step_out.lower() or "login:" in step_out.lower():
                                break
                            ok, probe_out = self._probe_unix_shell()
                            extra += probe_out
                            if ok:
                                break
                    if ok:
                        self._read_chunk(0.1)
                        return banner + after + extra
                    last_err = f"Kabuk istemi (BusyBox sh) doğrulanamadı ({user})"
                    break
                except OSError as exc:
                    last_err = f"Bağlantı kesildi ({exc})"
                    time.sleep(0.4)
        self.close()
        raise RuntimeError(last_err)

    def run(self, cmd: str, wait_sec: float = 4.0) -> str:
        assert self.sock is not None
        token = f"{int(time.time() * 1000) % 100000}"
        s_mark = f"__KK_S_{token}__"
        e_mark = f"__KK_E_{token}__"
        # Telnet pty 80 sütun ve tek-satır tampon sınırını aşmamak için ayrı satırlarda + paced gönder
        self._send_paced(f"echo '__KK_S_'{token}'__'\r\n".encode())
        self._wait_until((s_mark.lower(),), 1.5)
        self._send_paced(f"{cmd}\r\n".encode())
        time.sleep(0.05)
        self._send_paced(f"echo '__KK_E_'{token}'__'\r\n".encode())
        deadline = time.time() + wait_sec
        acc = ""
        while time.time() < deadline:
            chunk = self._read_chunk(0.4)
            if chunk:
                acc += chunk
                if e_mark in acc:
                    break
        body = acc.split(s_mark, 1)[1] if s_mark in acc else acc
        if e_mark in body:
            body = body.split(e_mark, 1)[0]
        # Yankıyı (80-sütun satır kırılması dahil) yalnızca cmd başından tüketerek temizle;
        # böylece __DONE__, __ERR__ gibi çıktılar asla yankı sanılıp silinmez.
        cleaned = []
        rest = cmd.strip()
        for ln in body.replace("\r", "").splitlines():
            st = ln.strip()
            if not st or "__KK_S_" in st or "__KK_E_" in st:
                continue
            st_np = re.sub(r"^(?:~|/[a-zA-Z0-9_/-]*)\s*[#$]\s*", "", st).strip()
            if not st_np or st_np in ("#", "$"):
                continue
            if rest and rest.startswith(st_np):
                rest = rest[len(st_np):].lstrip()
                continue
            rest = ""
            cleaned.append(ln)
        return "\n".join(cleaned).strip()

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
        self.active_job = ""  # "", "backup", "install", "restore", "wait_master", "wait_openwrt"
        self.job_started_at = 0.0
        self.wait_msg = ""
        self.openwrt_ready_url = ""
        self.install_logs: list[str] = []

    def add_log(self, msg: str) -> None:
        if not msg:
            return
        ts = time.strftime("%H:%M:%S")
        with self.lock:
            self.install_logs.append(f"[{ts}] {msg}")
            if len(self.install_logs) > 300:
                self.install_logs = self.install_logs[-300:]

    def snapshot(self) -> dict:
        with self.lock:
            imaj_ok = IMAJ_PATH.is_file()
            imaj_size = IMAJ_PATH.stat().st_size if imaj_ok else 0
            elapsed = round(time.time() - self.job_started_at, 1) if (self.install_running and self.job_started_at) else 0.0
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
                "active_job": self.active_job,
                "job_elapsed": elapsed,
                "wait_msg": self.wait_msg,
                "openwrt_ready_url": self.openwrt_ready_url,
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
                "trap '' 1\n"
                "exec </dev/null >/tmp/kk_wrap.log 2>&1\n"
                f"PUT_URL=http://{STATE.host_ip}:8097\n"
                "LOG=/tmp/kk_yedek.log\n"
                ": > $LOG\n"
                "rm -f /tmp/kk_yedek.done /tmp/kk_yedek.err\n"
                "echo \"Yedekleme basladi -> $PUT_URL\" >> $LOG\n"
                "for i in 0 1 2 3 4 5 6; do\n"
                "  [ -e /dev/mtd$i ] || { echo HATA_YOK_mtd$i > /tmp/kk_yedek.err; exit 1; }\n"
                "  echo \"mtd$i aktariliyor...\" >> $LOG\n"
                "  cat /dev/mtd$i | curl -s -f --connect-timeout 10 -m 240 -H 'Expect:' -T - $PUT_URL/mtd$i.bin\n"
                "  rc=$?\n"
                "  if [ $rc -ne 0 ]; then\n"
                "    echo \"HATA_CURL_mtd${i}_rc=${rc} ($PUT_URL erisilemiyor veya zaman asimi)\" > /tmp/kk_yedek.err\n"
                "    exit 1\n"
                "  fi\n"
                "  echo \"mtd$i tamamlandi\" >> $LOG\n"
                "done\n"
                "echo DONE > /tmp/kk_yedek.done\n"
            ).encode()
            self._send_bytes(script, "text/plain")
        elif path == "/scripts/kur_dualboot.sh":
            sz = IMAJ_PATH.stat().st_size
            script = (
                "#!/bin/sh\n"
                "trap '' 1\n"
                "exec </dev/null >/tmp/kk_wrap.log 2>&1\n"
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
                "trap '' 1\n"
                "exec </dev/null >/tmp/kk_wrap.log 2>&1\n"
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
                "trap '' 1\n"
                "exec </dev/null >/tmp/kk_wrap.log 2>&1\n"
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
def parse_slot0_squashfs_info(slot0_hex: str) -> dict:
    """`hexdump -C -n 16 /dev/mtd5` çıktısından SquashFS geçerliliğini ve derleme tarihini çözer."""
    hex_bytes: list[int] = []
    for ln in slot0_hex.splitlines():
        m = re.match(r"^\s*[0-9a-fA-F]{4,8}\s+((?:[0-9a-fA-F]{2}\s+){1,16})", ln)
        if not m:
            continue
        for tok in m.group(1).split():
            if len(hex_bytes) < 16:
                hex_bytes.append(int(tok, 16))
    if len(hex_bytes) < 12:
        return {"valid": False, "mkfs_time": 0, "date_str": "", "is_old_slot0": False}
    raw = bytes(hex_bytes[:16])
    if raw[:4] != b"hsqs":
        return {"valid": False, "mkfs_time": 0, "date_str": "", "is_old_slot0": False}
    mkfs_time = unpack_from("<I", raw, 8)[0]
    try:
        dt = datetime.datetime.fromtimestamp(mkfs_time, datetime.timezone.utc)
        date_str = dt.strftime("%Y-%m-%d")
    except (OSError, OverflowError, ValueError):
        date_str = ""
    is_old = mkfs_time < SLOT0_MIN_UNIX_TS
    return {"valid": True, "mkfs_time": mkfs_time, "date_str": date_str, "is_old_slot0": is_old}


def run_live_check() -> dict:
    ts = TelnetShell(STATE.modem_ip)
    try:
        ts.connect(build_telnet_creds())
        proc_ver = ts.run("cat /proc/version", 3.0)
        proc_mtd = ts.run("cat /proc/mtd", 3.0)
        mac_raw = ts.run("cat /sys/class/net/br0/address 2>/dev/null || cat /sys/class/net/eth0/address 2>/dev/null", 3.0)
        sw_hint = ts.run("cat /etc/*version* /tmp/*ver* 2>/dev/null | head -n 20", 3.0)

        base_url = f"http://{STATE.host_ip}:8090"
        dl_res = ts.run(
            f"cd /tmp && wget -q -O mtdinfo {base_url}/araclar/mtdinfo && chmod +x mtdinfo && echo __DL_OK__ || echo __DL_FAIL__",
            8.0,
        )
        mtdinfo_dl_ok = "__DL_OK__" in dl_res
        mtdinfo_out = ts.run("cd /tmp && ./mtdinfo", 5.0) if mtdinfo_dl_ok else ""
        slot0_hex = ts.run("hexdump -C -n 16 /dev/mtd5 2>/dev/null", 3.0)
    finally:
        ts.close()

    mac = re.search(r"([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5})", mac_raw)
    mac_tag = mac.group(1).replace(":", "").upper() if mac else "BILINMEYEN"

    dualboot_ok = "DUALBOOT_OK=1" in mtdinfo_out
    klasik_ok = "KLASIK_OK=1" in mtdinfo_out
    boot_slot = "SLAVE" if "BOOT_SLOT=SLAVE" in mtdinfo_out else ("MASTER" if "BOOT_SLOT=MASTER" in mtdinfo_out else "UNKNOWN")
    slot0_info = parse_slot0_squashfs_info(slot0_hex)
    slot0_valid = bool(slot0_info["valid"])
    slot0_old = bool(slot0_info["is_old_slot0"])

    # Sürüm & MTD güvenlik kontrolü
    blocked = ""
    combined_ver = proc_ver + "\n" + sw_hint
    if "Command not found:" in proc_mtd or "Command not found:" in proc_ver:
        blocked = "ENGELLENDİ: Modemde Linux kabuğuna (sh) geçilemedi — yalnızca TP-Link CLI yanıtı alındı. Adım 1 (conf_root_shell.bin) işlemini tekrar uygulayın."
    elif "260605" in combined_ver or "2026" in proc_ver:
        blocked = "ENGELLENDİ: Canlı modemde 260605 / 2026 TR-069 sürümü algılandı!"
    elif "210129" in combined_ver or " 2021" in proc_ver:
        blocked = "ENGELLENDİ: Canlı modemde desteklenmeyen eski 210129 / 2021 sürümü algılandı!"
    elif "2.6.36" not in proc_ver:
        blocked = f"ENGELLENDİ: Beklenmeyen stok çekirdek sürümü ({proc_ver})."
    elif not mtdinfo_dl_ok:
        blocked = (
            f"ENGELLENDİ: Modem PC'deki {base_url}/araclar/mtdinfo adresine erişemedi! "
            "Bilgisayarda Wi-Fi ve VPN'i kapatın, Windows Güvenlik Duvarı'nda 8090/8097 portlarına izin verin "
            "ve Gelişmiş Ağ Ayarları'ndan PC IP adresinin Ethernet kartı IP'niz (192.168.1.x) olduğunu doğrulayın."
        )
    elif not dualboot_ok:
        blocked = "ENGELLENDİ: /proc/mtd bölüm tablosu beklenen VC220-G3u v2 Dual-Boot düzeniyle eşleşmiyor."
    elif boot_slot == "SLAVE" and not slot0_valid:
        blocked = "ENGELLENDİ: Modem 2. Slottan (SLAVE) çalışıyor ve Slot 0 (mtd5) geçerli sistem içermiyor."

    # mtd0..6 boyut kontrolü
    if not blocked:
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
            "host_url": base_url,
            "mtdinfo_dl_ok": mtdinfo_dl_ok,
            "proc_version": proc_ver,
            "proc_mtd": proc_mtd,
            "mtdinfo": mtdinfo_out,
            "dualboot_ok": dualboot_ok,
            "klasik_ok": klasik_ok,
            "boot_slot": boot_slot,
            "slot0_valid": slot0_valid,
            "slot0_date": slot0_info["date_str"],
            "slot0_old": slot0_old,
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
        ts.run(f"rm -f {done_flag} {err_flag} {log_file} /tmp/kk_wrap.log", 4.0)
        dl_out = ts.run(
            f"wget -q -O /tmp/{script_name} {base_url}/scripts/{script_name} && echo __DL_OK__",
            8.0,
        )
        if "__DL_OK__" not in dl_out:
            STATE.add_log(
                f"HATA: Modem PC'den ({base_url}) {script_name} dosyasını indiremedi! "
                "Windows Güvenlik Duvarı (8090/8097) veya PC IP ayarını kontrol edin."
            )
            return False
        ts.run(f"chmod +x /tmp/{script_name}", 4.0)
        ts.run(f"/tmp/{script_name} &", 4.0)
        time.sleep(1.0)
        boot_chk = ts.run(f"cat {log_file} /tmp/kk_wrap.log 2>/dev/null", 4.0)
        boot_lines = [l.strip() for l in boot_chk.splitlines() if l.strip()]
        for l in boot_lines:
            STATE.add_log(l)
    finally:
        ts.close()

    # 12 sn Telnet oturum kesilmesine takılmadan 2 sn aralıklarla kısa yoklama yap (max 6 dk duvar saati)
    last_len = len(boot_lines)
    empty_polls = 0
    deadline = time.time() + 360.0
    while time.time() < deadline:
        time.sleep(2.0)
        ts2 = TelnetShell(STATE.modem_ip)
        try:
            ts2.connect(build_telnet_creds())
            log_res = ts2.run(f"cat {log_file} 2>/dev/null", 4.0)
            flag_res = ts2.run(f"[ -f {done_flag} ] && echo __DONE__; [ -f {err_flag} ] && cat {err_flag} && echo __ERR__", 4.0)
        except Exception:
            continue
        finally:
            ts2.close()

        log_res = log_res.replace("\r", "\n")
        lines = [l.strip() for l in log_res.splitlines() if l.strip()]
        if len(lines) > last_len:
            for l in lines[last_len:]:
                STATE.add_log(l)
            last_len = len(lines)
        if "__ERR__" in flag_res:
            for l in flag_res.splitlines():
                if l.strip() and l.strip() != "__ERR__":
                    STATE.add_log(l.strip())
            STATE.add_log("HATA oluştu, işlem durduruldu. Windows Güvenlik Duvarı'nda 8090/8097 portlarına izin verildiğinden emin olun.")
            return False
        if "__DONE__" in flag_res:
            STATE.add_log(f"{title} başarıyla tamamlandı.")
            return True
        if last_len == 0:
            empty_polls += 1
            if empty_polls in (4, 12):
                STATE.add_log("Modemden henüz ilerleme satırı gelmedi, bağlantı kontrol ediliyor...")
    STATE.add_log("Zaman aşımı! Modem PC'ye bağlanamıyor olabilir (8090/8097 portları ve PC IP kontrolü).")
    return False


def start_backup_thread() -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.install_running = True
            STATE.install_done = False
            STATE.install_ok = False
            STATE.active_job = "backup"
            STATE.job_started_at = time.time()
            STATE.backup_progress = {}
            bdir = STATE.backup_dir
        if bdir:
            bdir.mkdir(parents=True, exist_ok=True)
        ok = _run_background_job("yedek_al.sh", "/tmp/kk_yedek.done", "/tmp/kk_yedek.err", "/tmp/kk_yedek.log", "Tam MTD Yedekleme")
        verified = verify_backup_dir(STATE.backup_dir) if ok else False
        with STATE.lock:
            STATE.backup_verified = verified
            STATE.install_running = False
            STATE.install_done = True
            STATE.install_ok = verified
            STATE.active_job = ""
        if verified:
            STATE.add_log(f"Yedek doğrulandı (7/7 bölüm, squashfs & bootflag sağlam): {STATE.backup_dir}")
        else:
            STATE.add_log("UYARI: Yedek boyut veya başlık doğrulaması tamamlanamadı!")

    threading.Thread(target=worker, daemon=True).start()


def wait_for_tcp(host: str, ports: tuple[int, ...], min_wait: float = 18.0, max_wait: float = 130.0) -> int | None:
    """Modem reboot sonrası kapanıp yeniden açılana kadar bekler; ilk açılan portu döndürür."""
    time.sleep(min_wait)
    deadline = time.time() + max(10.0, max_wait - min_wait)
    while time.time() < deadline:
        for port in ports:
            try:
                with socket.create_connection((host, port), timeout=1.5):
                    return port
            except OSError:
                pass
        time.sleep(2.5)
    return None


def switch_to_master_slot() -> dict:
    """BOOT_SLOT=SLAVE iken kurulum öncesi modemi güvenli Slot 0 (MASTER) üzerinden yeniden başlatır ve açılışı otomatik yakalar."""
    if not STATE.live_ok or not STATE.live_info.get("slot0_valid"):
        raise RuntimeError("Slot 0 (mtd5) doğrulanmadığı için geçiş yapılamaz.")
    if not STATE.backup_verified:
        raise RuntimeError("Slot 0 (MASTER) geçişi yapmadan önce Adım 3 tam modem yedeğini almanız gerekir.")
    if STATE.live_info.get("slot0_old"):
        d = STATE.live_info.get("slot0_date") or "2023 öncesi"
        raise RuntimeError(
            f"Slot 0 (mtd5) içinde eski tarihli ({d}, ör. 210129) yazılım tespit edildi; "
            "mtd2 ayar şifreleme çakışması riskine karşı Slot 0 geçişi güvenlik gereği engellendi."
        )
    base_url = f"http://{STATE.host_ip}:8090"
    ts = TelnetShell(STATE.modem_ip)
    try:
        ts.connect(build_telnet_creds())
        out = ts.run(
            f"cd /tmp && wget -q -O mtdflash {base_url}/araclar/mtdflash && chmod +x mtdflash && ./mtdflash --set-bootflag 0",
            8.0,
        )
        if "dogrulandi" not in out and "zaten" not in out:
            raise RuntimeError(f"Bootflag 0 ayarlanamadı: {out}")
        try:
            ts.run("reboot", 2.0)
        except OSError:
            pass
    finally:
        ts.close()
    with STATE.lock:
        STATE.live_checked = False
        STATE.live_ok = False
        STATE.live_info = {}
        STATE.install_running = True
        STATE.active_job = "wait_master"
        STATE.job_started_at = time.time()
        STATE.wait_msg = "Modem Slot 0 (MASTER) ile yeniden başlatılıyor (~45-70 sn); açılış otomatik algılanıp tekrar kontrol edilecek..."
    STATE.add_log("Bootflag '0' (Slot 0 / MASTER) ayarlandı, modem yeniden başlatıldı. Açılış otomatik bekleniyor...")

    def watch_master() -> None:
        try:
            port = wait_for_tcp(STATE.modem_ip, (23, 80), min_wait=18.0, max_wait=130.0)
            if port == 23:
                time.sleep(2.0)
                run_live_check()
                STATE.add_log("Modem Slot 0 (MASTER) açılışı otomatik yakalandı ve doğrulandı.")
            elif port == 80:
                # Web açık ama Telnet kapalıysa bir süre daha Telnet bekle, olmazsa bildir
                p23 = wait_for_tcp(STATE.modem_ip, (23,), min_wait=2.0, max_wait=15.0)
                if p23 == 23:
                    run_live_check()
                    STATE.add_log("Modem Slot 0 (MASTER) açılışı otomatik yakalandı ve doğrulandı.")
                else:
                    with STATE.lock:
                        STATE.live_checked = True
                        STATE.live_ok = False
                        STATE.live_blocked_reason = "Modem Slot 0'da açıldı ancak Telnet erişimi kapalı — Adım 1 (conf_root_shell.bin) işlemini bu slotta uygulayın."
            else:
                with STATE.lock:
                    STATE.live_checked = True
                    STATE.live_ok = False
                    STATE.live_blocked_reason = "Modem yeniden açılış zaman aşımına uğradı; ışıklar sabitlenince Adım 2 butonuna basın."
        except Exception as exc:
            with STATE.lock:
                STATE.live_checked = True
                STATE.live_ok = False
                STATE.live_blocked_reason = f"Otomatik kontrol hatası: {exc}"
        finally:
            with STATE.lock:
                STATE.install_running = False
                STATE.active_job = ""
                STATE.wait_msg = ""

    threading.Thread(target=watch_master, daemon=True).start()
    return STATE.snapshot()


def start_install_thread(mode: str) -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.install_running = True
            STATE.install_done = False
            STATE.install_ok = False
            STATE.active_job = "install"
            STATE.job_started_at = time.time()
            STATE.openwrt_ready_url = ""
            STATE.wait_msg = ""

        if not STATE.live_ok or not STATE.backup_verified:
            STATE.add_log("ENGEL: Canlı kontrol ve tam yedek doğrulaması olmadan kurulum yapılamaz!")
            with STATE.lock:
                STATE.install_running = False
                STATE.install_done = True
                STATE.install_ok = False
                STATE.active_job = ""
            return

        if STATE.live_info.get("boot_slot") == "SLAVE":
            STATE.add_log("ENGEL: Modem şu an 2. Slottan (SLAVE / mtd8) çalıştığı için kurulum güvenlik gereği durduruldu! Önce Adım 2'den Slot 0 (MASTER) geçişini yapın.")
            with STATE.lock:
                STATE.install_running = False
                STATE.install_done = True
                STATE.install_ok = False
                STATE.active_job = ""
            return

        script = "kur_dualboot.sh" if mode == "dualboot" else "kur_klasik.sh"
        title = "Dual-Boot OpenWrt Kurulumu (tclinux_2)" if mode == "dualboot" else "Klasik OpenWrt Kurulumu (Slot 0)"
        ok = _run_background_job(script, "/tmp/kk_kur.done", "/tmp/kk_kur.err", "/tmp/kk_kur.log", title)
        if ok:
            STATE.add_log("Modem OpenWrt ile yeniden başlatılıyor (reboot)... Açılış otomatik bekleniyor (~60-90 sn)...")
            try:
                ts = TelnetShell(STATE.modem_ip)
                ts.connect(build_telnet_creds())
                ts.run("reboot", 2.0)
                ts.close()
            except Exception:
                pass
            with STATE.lock:
                STATE.active_job = "wait_openwrt"
                STATE.wait_msg = "Modem OpenWrt 6.18.39 ile yeniden başlatılıyor (~60-90 sn); açılış otomatik algılanıyor..."
            port = wait_for_tcp("192.168.1.1", (80, 22), min_wait=22.0, max_wait=140.0)
            if port is not None:
                with STATE.lock:
                    STATE.openwrt_ready_url = "http://192.168.1.1/"
                STATE.add_log("🎉 OpenWrt 6.18.39 açıldı ve http://192.168.1.1/ hazır!")
            else:
                STATE.add_log("Modem yeniden başlatıldı; http://192.168.1.1 adresini tarayıcıda kontrol edebilirsiniz.")
        with STATE.lock:
            STATE.install_running = False
            STATE.install_done = True
            STATE.install_ok = ok
            STATE.active_job = ""
            STATE.wait_msg = ""

    threading.Thread(target=worker, daemon=True).start()


def switch_back_to_stock(mode: str) -> None:
    def worker() -> None:
        with STATE.lock:
            STATE.install_running = True
            STATE.install_done = False
            STATE.install_ok = False
            STATE.active_job = "restore"
            STATE.job_started_at = time.time()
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
                STATE.active_job = ""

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
  .pitem.active{border-color:rgba(59,130,246,.55);color:#bfdbfe;background:rgba(59,130,246,.1)}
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
      <p>Kasa açmadan ve lehim yapmadan kurulum • PPE HWNAT &amp; 4-Port DSA • 2.4G/5G Wi-Fi • Kalıcı sysupgrade • Windows &amp; Linux</p>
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
        <h3>⛔ Engellenen Sürümler (TR-069 &amp; Eski Klasik)</h3>
        <p>Sürümünüz <b>VC220-G3u-v2.0_260605</b> veya <b>210129</b> (230301 öncesi) ise şifreleme/ayar yapısı farklı olduğu için araç güvenliğiniz adına işlemi otomatik engeller.</p>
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
      <button id="btn_live" onclick="checkLive()">Modeme Bağlan ve Uyumluluğu Kontrol Et</button>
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
    <details id="backup_log_details" style="display:none">
      <summary>Yedekleme İlerleme Günlüğü (Canlı Takip)</summary>
      <pre id="backup_logs">Yedekleme günlüğü bekleniyor...</pre>
    </details>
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

    <div id="slave_warn"></div>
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
      <li>Wi-Fi için: İlk açılışta güvenlik gereği 2.4 GHz (<code>MT7603E</code>) ve 5 GHz (<code>MT7663</code>) radyoları kapalı gelebilir. <b>Ağ → Kablosuz (Wireless)</b> menüsünden Wi-Fi adını, şifresini ve ülke kodunu (<b>TR</b>) seçip her iki bandı da etkinleştirin.</li>
      <li>Performans &amp; Portlar: Donanımsal PPE (HWNAT) ilk açılıştan itibaren açıktır; arka 4 portun tamamı (<code>lan1</code>, <code>lan2</code>, <code>lan3</code>, <code>wan</code>) DSA ile ayrı ayrı yönetilebilir ve ilerideki güncellemeler doğrudan <code>sysupgrade</code> ile yapılabilir.</li>
    </ol>
  </div>
</div>

<script>
let initFilled = false;
let refreshing = false;
let prevConfSig = '';
let prevLiveSig = '';
let prevBackupSig = '';
let prevBannerSig = '';
let backupLogAutoOpened = false;
let installLogAutoOpened = false;
const PART_META = [
  ['mtd0.bin', 'mtd0 · Önyükleyici (Bootloader)', 0x0020000],
  ['mtd1.bin', 'mtd1 · Seri No / MAC / Fabrika', 0x0080000],
  ['mtd2.bin', 'mtd2 · Sistem Ayarları (romfile)', 0x0100000],
  ['mtd3.bin', 'mtd3 · Wi-Fi Kalibrasyon (EEPROM)', 0x0040000],
  ['mtd4.bin', 'mtd4 · Stok TP-Link Sistem 1', 0x0200000],
  ['mtd5.bin', 'mtd5 · Stok TP-Link Sistem 2', 0x2000000],
  ['mtd6.bin', 'mtd6 · Yedek Kullanıcı Alanı', 0x2200000]
];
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
  const btn = document.getElementById('btn_live');
  if (btn) btn.disabled = true;
  prevLiveSig = '';
  document.getElementById('live_res').innerHTML = '<div class="alert warn">Modeme bağlanılıyor ve sürüm/hafıza doğrulaması yapılıyor, lütfen bekleyin...</div>';
  try {
    const res = await api('/api/live_check', {method:'POST'});
    if (res.error) document.getElementById('live_res').innerHTML = `<div class="alert err">${esc(res.error)}</div>`;
    await refresh();
  } catch (e) {
    document.getElementById('live_res').innerHTML = `<div class="alert err">Bağlantı hatası: ${esc(e.message)}</div>`;
  } finally {
    if (btn) btn.disabled = false;
  }
}
async function switchToMaster() {
  if (!confirm('Modem Slot 0 (MASTER) açılışına geçirilip yeniden başlatılsın mı? (~60 sn sürer, açılış otomatik algılanacaktır)')) return;
  const btn = document.getElementById('btn_switch_master');
  if (btn) btn.disabled = true;
  try {
    const res = await api('/api/switch_master', {method:'POST'});
    if (res.error) {
      alert(res.error);
      if (btn) btn.disabled = false;
    } else {
      prevLiveSig = '';
    }
    await refresh();
  } catch (e) {
    alert('Hata: ' + e.message);
    if (btn) btn.disabled = false;
  }
}
async function startBackup() {
  backupLogAutoOpened = false;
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
  installLogAutoOpened = false;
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
  installLogAutoOpened = false;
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

  // Step 1 (yalnızca veri değiştiğinde DOM güncelle)
  let step1Blocked = false;
  if (s.conf_info) {
    const c = s.conf_info;
    const cls = c.status === 'verified' ? 'ok' : (c.status === 'caution' ? 'warn' : 'err');
    step1Blocked = (c.status === 'blocked');
    const confSig = JSON.stringify([c, s.has_patched_conf]);
    if (confSig !== prevConfSig) {
      prevConfSig = confSig;
      document.getElementById('conf_res').innerHTML =
        `<div class="alert ${cls}"><b>${esc(c.reason)}</b><br><span class="small">Donanım: ${esc(c.hw)} • Yazılım Sürümü: ${esc(c.sw)}</span></div>`;
    }
    document.getElementById('dl_conf').style.display = s.has_patched_conf ? 'inline-flex' : 'none';
    document.getElementById('conf_hint').style.display = s.has_patched_conf ? 'block' : 'none';
  }

  // Step 2 (<details> kapanmaması için yalnızca içerik değişince DOM güncelle)
  const waitingMaster = s.install_running && s.active_job === 'wait_master';
  const isSlave = s.live_ok && s.live_info && s.live_info.boot_slot === 'SLAVE';
  const slot0Old = !!(s.live_info && s.live_info.slot0_old);
  const slot0Date = (s.live_info && s.live_info.slot0_date) ? s.live_info.slot0_date : 'bilinmiyor';
  const liveSig = JSON.stringify([waitingMaster, waitingMaster ? Math.floor(s.job_elapsed || 0) : 0, s.live_checked, s.live_ok, s.live_blocked_reason, s.live_info, s.backup_verified]);
  if ((s.live_checked || waitingMaster) && liveSig !== prevLiveSig) {
    prevLiveSig = liveSig;
    if (waitingMaster) {
      const elTxt = s.job_elapsed ? ` (Geçen süre: ${Math.round(s.job_elapsed)} sn)` : '';
      document.getElementById('live_res').innerHTML =
        `<div class="alert info">⏳ <b>${esc(s.wait_msg || 'Modem Slot 0 (MASTER) ile yeniden başlatılıyor...')}</b>${elTxt}<br><span class="small">Modem açıldığı anda otomatik olarak bağlanıp doğrulama yenilenecektir; hiçbir yere basmanıza gerek yoktur.</span></div>`;
    } else if (s.live_ok) {
      const slotTxt = s.live_info.boot_slot === 'SLAVE'
        ? '⚠️ 2. Slot (SLAVE)'
        : (s.live_info.boot_slot === 'MASTER' ? '✅ 1. Slot (MASTER)' : 'Bilinmiyor');
      let slaveAlert = '';
      if (isSlave) {
        if (slot0Old) {
          slaveAlert = `<div class="alert err" style="margin-top:10px">
            <b>⛔ Güvenlik Engeli — Slot 0 İçinde Eski Yazılım (${esc(slot0Date)}):</b> Modem 2. Slottan (SLAVE) çalışıyor ancak 1. Slotta (<code>mtd5</code>) 2023 öncesi (ör. <code>210129</code>) eski yazılım tespit edildi. Slot 0'a geçilirse <code>mtd2</code> ayar şifresi uyuşmayacağı için modem erişimi kilitlenebilir; bu yüzden otomatik Slot 0 geçişi güvenlik gereği engellendi. (Adım 3'te tam yedeğinizi yine alabilirsiniz.)
          </div>`;
        } else if (!s.backup_verified) {
          slaveAlert = `<div class="alert warn" style="margin-top:10px">
            <b>⚠️ Önemli — Modem 2. Slottan (SLAVE / mtd8) Çalışıyor:</b> Slot 0'a (<code>mtd4+mtd5</code>, tarih: <code>${esc(slot0Date)}</code>) geçmeden önce güvenlik gereği aşağıdan <b>Adım 3 (Tam Yedek)</b> işlemini tamamlayın; yedek doğrulandığında Slot 0 geçiş butonu açılacaktır.<br>
            <div class="row" style="margin-bottom:0"><button id="btn_switch_master" class="btn-warn" disabled>🔒 Önce Adım 3 Tam Yedeğini Alın</button></div>
          </div>`;
        } else {
          slaveAlert = `<div class="alert warn" style="margin-top:10px">
            <b>⚠️ Önemli — Modem 2. Slottan (SLAVE / mtd8) Çalışıyor:</b> Yedek doğrulandı; Slot 0 (<code>mtd4+mtd5</code>, tarih: <code>${esc(slot0Date)}</code>) uyumlu görünüyor. OpenWrt kurmadan önce modemi 1. Slota (<b>MASTER</b>) geçirin (~60 sn bekleyin).<br>
            <div class="row" style="margin-bottom:0"><button id="btn_switch_master" class="btn-warn" onclick="switchToMaster()">🔄 Slot 0 (MASTER) Geçişi Yap &amp; Yeniden Başlat</button></div>
          </div>`;
        }
      }
      document.getElementById('live_res').innerHTML =
        `<div class="alert ok">
          <b>✅ Canlı doğrulama başarılı!</b> Modem uyumlu ve yedekleme için hazır.
          <div class="chips">
            <span class="chip"><b>MAC:</b> ${esc(s.live_info.mac)}</span>
            <span class="chip"><b>Dual-Boot (Çift Sistem):</b> ${s.live_info.dualboot_ok ? '✅ Destekliyor' : '⚠️ Yok (Klasik önerilir)'}</span>
            <span class="chip"><b>Aktif Slot:</b> ${slotTxt}</span>
          </div>
          ${slaveAlert}
          <details style="margin-top:10px">
            <summary>Teknik Bellek Tablosunu Göster (İleri Düzey)</summary>
            <pre>${esc(s.live_info.mtdinfo)}</pre>
          </details>
        </div>`;
    } else {
      const dbgText = [
        s.live_info.host_url ? `Dosya Sunucusu: ${s.live_info.host_url}` : '',
        s.live_info.proc_version || '',
        s.live_info.proc_mtd ? `--- /proc/mtd ---\n${s.live_info.proc_mtd}` : '',
        s.live_info.mtdinfo ? `--- mtdinfo ---\n${s.live_info.mtdinfo}` : ''
      ].filter(Boolean).join('\n\n');
      document.getElementById('live_res').innerHTML =
        `<div class="alert err">
          <b>❌ Doğrulama Engellendi:</b> ${esc(s.live_blocked_reason)}
          <details style="margin-top:8px">
            <summary>Teknik Hata Ayrıntıları</summary>
            <pre>${esc(dbgText)}</pre>
          </details>
        </div>`;
    }
  }

  // Buttons enable/disable
  const busy = s.install_running;
  const backupRunning = busy && s.active_job === 'backup';
  const waitOpenWrt = busy && s.active_job === 'wait_openwrt';
  const installRunning = busy && (s.active_job === 'install' || s.active_job === 'restore');
  const btnLive = document.getElementById('btn_live');
  if (btnLive) btnLive.disabled = busy;
  document.getElementById('btn_backup').disabled = !s.live_ok || busy;
  const btnSw = document.getElementById('btn_switch_master');
  if (btnSw) btnSw.disabled = !s.backup_verified || slot0Old || busy;
  document.getElementById('btn_install').disabled = !(s.live_ok && s.backup_verified && s.imaj_ok && !isSlave) || busy;
  document.getElementById('btn_restore_db').disabled = !s.live_ok || busy;
  document.getElementById('btn_restore_kl').disabled = !(s.live_ok && s.backup_verified) || busy;
  document.getElementById('slave_warn').innerHTML = isSlave
    ? (slot0Old
      ? `<div class="alert err"><b>⛔ Güvenlik Kilidi:</b> Modem 2. Slottan (SLAVE / <code>mtd8</code>) çalışıyor ancak Slot 0 (<code>mtd5</code>) içinde eski tarihli (${esc(slot0Date)}) yazılım bulunduğu için Slot 0 geçişi ve kurulum engellendi.</div>`
      : `<div class="alert warn"><b>🔒 Güvenlik Kilidi:</b> Modem şu an 2. Slottan (SLAVE / <code>mtd8</code>) çalıştığı için kurulum butonu kilitlidir. Önce Adım 3 yedeğini alın, ardından yukarıdaki <b>Adım 2</b> içinden <b>"Slot 0 (MASTER) Geçişi Yap"</b> butonuna basın (~60 sn).</div>`)
    : '';

  // Step 3 Canlı Yedek İlerleme Takibi
  const prog = s.backup_progress || {};
  const doneBytes = PART_META.reduce((acc, [k]) => acc + (Number(prog[k]) || 0), 0);
  const pct = s.backup_verified ? 100 : Math.min(99, Math.round((doneBytes / TOTAL_BACKUP_BYTES) * 100));
  const backupFailed = !busy && !s.backup_verified && s.install_done && !s.install_ok && (s.install_logs || []).some(l => l.includes('Yedekleme') || l.includes('HATA'));
  const backupSig = JSON.stringify([s.backup_verified, backupRunning, backupFailed, prog, s.backup_dir, Math.floor(s.job_elapsed || 0)]);
  if (backupSig !== prevBackupSig) {
    prevBackupSig = backupSig;
    let btxt = '';
    if (s.backup_verified) {
      btxt = `<div class="alert ok">✅ Tam modem yedeği doğrulandı ve güvenle kaydedildi: <code>${esc(s.backup_dir)}</code></div>`;
    } else if (backupRunning) {
      const elTxt = s.job_elapsed ? ` • Geçen süre: ${Math.round(s.job_elapsed)} sn` : '';
      btxt = `<div class="alert info">⏳ Yedekleme sürüyor (${pct}% • ${(doneBytes/1048576).toFixed(2)} / 69.88 MB${elTxt})... Lütfen modemin elektriğini kesmeyin.</div>`;
    } else if (backupFailed) {
      btxt = `<div class="alert err">⚠️ Yedekleme tamamlanamadı. Aşağıdaki <b>Yedekleme İlerleme Günlüğü</b> kutusunu inceleyip (özellikle 8090/8097 güvenlik duvarı veya PC IP ayarını) tekrar deneyin.</div>`;
    } else {
      btxt = `<div class="alert warn">Henüz yedek alınmadı. Adım 2 tamamlandıktan sonra yukarıdaki butona basın.</div>`;
    }
    if (backupRunning || s.backup_verified || Object.keys(prog).length > 0) {
      const items = PART_META.map(([k, label, expected]) => {
        const cur = s.backup_verified ? expected : (Number(prog[k]) || 0);
        const isDone = cur >= expected;
        const isActive = !isDone && cur > 0;
        const cls = isDone ? 'done' : (isActive ? 'active' : '');
        const st = isDone
          ? `${(cur/1048576).toFixed(2)} MB ✓`
          : (isActive ? `${(cur/1048576).toFixed(2)} / ${(expected/1048576).toFixed(2)} MB` : `Bekliyor (${(expected/1048576).toFixed(2)} MB)`);
        return `<div class="pitem ${cls}"><span>${esc(label)}</span><b>${st}</b></div>`;
      }).join('');
      btxt += `<div class="pwrap">
        <div style="display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:6px">
          <span>Yedek İlerlemesi (7 Bölüm)</span><b>%${pct} (${(doneBytes/1048576).toFixed(2)} / 69.88 MB)</b>
        </div>
        <div class="pbar-bg"><div class="pbar-fill" style="width:${pct}%"></div></div>
        <div class="pgrid">${items}</div>
      </div>`;
    }
    document.getElementById('backup_res').innerHTML = btxt;
  }

  const bLogDet = document.getElementById('backup_log_details');
  const bLogPre = document.getElementById('backup_logs');
  const hasBackupLogs = backupRunning || backupFailed || s.backup_verified || (s.install_logs && s.install_logs.length > 0);
  if (hasBackupLogs) {
    bLogDet.style.display = 'block';
    if (backupRunning && !backupLogAutoOpened) {
      bLogDet.open = true;
      backupLogAutoOpened = true;
    }
    bLogPre.textContent = (s.install_logs && s.install_logs.length) ? s.install_logs.join('\n') : 'Yedekleme başlatılıyor...';
    bLogPre.scrollTop = bLogPre.scrollHeight;
  } else {
    bLogDet.style.display = 'none';
  }

  // Step 4 banner & logs (yalnızca kurulum/geri dönüş/openwrt açılış işlemlerinde)
  const ib = document.getElementById('install_banner');
  const finishedInstall = !busy && s.backup_verified && s.install_done && s.active_job === '' && (s.install_logs || []).some(l => l.includes('Kurulum') || l.includes('Geri Yükleme') || l.includes('Boot flag'));
  const bannerKey = waitOpenWrt
    ? `wait_ow:${Math.floor(s.job_elapsed || 0)}`
    : (installRunning ? 'run' : (finishedInstall ? (s.install_ok ? `ok:${s.openwrt_ready_url || ''}` : 'err') : 'idle'));
  const bannerState = waitOpenWrt ? 'wait_ow' : (installRunning ? 'run' : (finishedInstall ? (s.install_ok ? 'ok' : 'err') : 'idle'));
  if (bannerKey !== prevBannerSig) {
    prevBannerSig = bannerKey;
    if (bannerState === 'run') {
      ib.innerHTML = '<div class="alert warn">⏳ Kurulum / Geri yükleme sürüyor... Lütfen modemin elektriğini kesmeyin ve tarayıcıyı kapatmayın.</div>';
      if (!installLogAutoOpened) {
        document.getElementById('log_details').open = true;
        installLogAutoOpened = true;
      }
    } else if (bannerState === 'wait_ow') {
      const elTxt = s.job_elapsed ? ` (Geçen süre: ${Math.round(s.job_elapsed)} sn)` : '';
      ib.innerHTML = `<div class="alert info">⏳ <b>${esc(s.wait_msg || 'Modem OpenWrt ile yeniden başlatılıyor...')}</b>${elTxt}<br><span class="small"><code>http://192.168.1.1</code> açıldığı anda otomatik olarak yakalanacaktır.</span></div>`;
    } else if (bannerState === 'ok') {
      const openBtn = s.openwrt_ready_url
        ? `<div class="row" style="margin-bottom:0"><a class="btn btn-ok" href="${esc(s.openwrt_ready_url)}" target="_blank" rel="noopener">🌐 OpenWrt Arayüzünü Aç (192.168.1.1)</a></div>`
        : '';
      ib.innerHTML = `<div class="alert ok">🎉 ${s.openwrt_ready_url ? '<b>OpenWrt 6.18.39 açıldı ve hazır!</b>' : 'İşlem başarıyla tamamlandı! Modem yeniden başlıyor (~90 sn).'} Aşağıdaki <b>Kurulum Sonrası Rehberi</b> uygulayabilirsiniz.${openBtn}</div>`;
    } else if (bannerState === 'err') {
      ib.innerHTML = '<div class="alert err">⚠️ İşlem hata ile durdu. Ayrıntı için aşağıdaki Teknik Kurulum Günlüğü bölümünü inceleyin.</div>';
      document.getElementById('log_details').open = true;
    } else {
      ib.innerHTML = '';
    }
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
  const step4Done = !!(bannerState === 'ok');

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
                xml, conf_key = decode_conf_with_key(raw_bin)
                info = analyze_conf_compatibility(xml, conf_key)
                patched_bin = None
                if info["allowed"]:
                    patched_xml = patch_xml_root_and_shell(xml)
                    patched_bin = encode_conf(patched_xml, key=conf_key)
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
        elif path == "/api/switch_master":
            try:
                snap = switch_to_master_slot()
                self._json(snap)
            except Exception as exc:
                self._json({"error": f"Slot 0 geçiş hatası: {exc}"}, 500)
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
        xml, conf_key = decode_conf_with_key(args.check_conf.read_bytes())
        info = analyze_conf_compatibility(xml, conf_key)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0 if info["allowed"] else 2

    if args.patch_conf:
        in_p, out_p = pathlib.Path(args.patch_conf[0]), pathlib.Path(args.patch_conf[1])
        xml, conf_key = decode_conf_with_key(in_p.read_bytes())
        info = analyze_conf_compatibility(xml, conf_key)
        if not info["allowed"]:
            print(info["reason"], file=sys.stderr)
            return 2
        patched = patch_xml_root_and_shell(xml)
        blob = encode_conf(patched, key=conf_key)
        if decode_conf(blob) != patched:
            raise RuntimeError("Doğrulama hatası")
        out_p.write_bytes(blob)
        print(f"OK: {out_p} ({len(blob)} B) | {info['sw']}")
        return 0

    start_servers(ui_port=args.ui_port, open_browser=not args.no_browser)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
