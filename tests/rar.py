"""Scrie un RAR5 fără compresie, doar pentru teste: programul care face RAR nu e liber."""
import struct
import zlib


def _v(n: int) -> bytes:
    out = b""
    while n > 127:
        out, n = out + bytes([n & 127 | 128]), n >> 7
    return out + bytes([n])


def _head(body: bytes) -> bytes:
    b = _v(len(body)) + body
    return struct.pack("<I", zlib.crc32(b)) + b


def rar(files: dict) -> bytes:
    out = b"Rar!\x1a\x07\x01\x00" + _head(_v(1) + _v(0) + _v(0))
    for name, data in files.items():
        n = name.encode()
        out += _head(_v(2) + _v(2) + _v(len(data)) + _v(4) + _v(len(data)) + _v(32) + struct.pack("<I", zlib.crc32(data)) + _v(0) + _v(0) + _v(len(n)) + n) + data
    return out + _head(_v(5) + _v(0) + _v(0))
