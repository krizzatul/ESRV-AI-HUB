"""Fișierul criptat al copiei de siguranță (.hubsafe), scris și citit pe bucăți, deci fără limită de mărime.

MAGIC (8) + sare (16) + verificator (16), apoi bucăți de 4 MB criptate AES-256-GCM. Cheia vine din parolă (scrypt) și e alta
la fiecare copie. Numărul bucății și semnul de sfârșit intră în nonce, iar antetul e autentificat odată cu fiecare bucată: o
bucată modificată, mutată, lipsă sau un fișier tăiat nu se mai deschide. Verificatorul deosebește parola greșită de un fișier stricat.
"""
import hmac
import io
import os
import secrets

MAGIC = b"HUBSAFE1"
HEAD, CHUNK, TAG = 40, 4 * 1024 ** 2, 16


class SealError(ValueError):
    pass


class BadPassword(SealError):
    pass


def _keys(passphrase: str, salt: bytes) -> tuple:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    k = Scrypt(salt=salt, length=48, n=2 ** 17, r=8, p=1).derive(passphrase.encode())
    return AESGCM(k[:32]), k[32:]


def _nonce(i: int, last: bool) -> bytes:
    return i.to_bytes(11, "big") + bytes([last])


class Writer(io.RawIOBase):
    """Ce se scrie aici ajunge criptat în raw. close() scrie ultima bucată; raw rămâne deschis."""

    def __init__(self, raw, passphrase: str):
        salt = secrets.token_bytes(16)
        self._gcm, check = _keys(passphrase, salt)
        self._head = MAGIC + salt + check
        self._raw, self._buf, self._i = raw, bytearray(), 0
        raw.write(self._head)

    def writable(self):
        return True

    def write(self, b):
        self._buf += b
        while len(self._buf) > CHUNK:            # strict mai mare: ultima bucată se scrie doar la close
            self._emit(CHUNK, False)
        return len(b)

    def _emit(self, n: int, last: bool):
        self._raw.write(self._gcm.encrypt(_nonce(self._i, last), bytes(self._buf[:n]), self._head))
        del self._buf[:n]
        self._i += 1

    def close(self):
        if not self.closed:
            self._emit(len(self._buf), True)
        super().close()

    def abandon(self):
        """La eroare: fără semnul de sfârșit, fișierul rămâne vizibil incomplet."""
        super().close()


class Reader(io.RawIOBase):
    def __init__(self, raw, passphrase: str):
        self._raw, self._pos, self._have = raw, 0, (-1, b"")
        size = raw.seek(0, os.SEEK_END)
        raw.seek(0)
        self._head = raw.read(HEAD)
        if not self._head.startswith(MAGIC) or size < HEAD + TAG:
            raise SealError("Fișierul nu e o copie eSurvey AI Hub sau e incomplet.")
        self._gcm, check = _keys(passphrase, self._head[8:24])
        if not hmac.compare_digest(check, self._head[24:]):
            raise BadPassword("Parola copiei e greșită.")
        body = size - HEAD
        self._n = -(-body // (CHUNK + TAG))
        if body - (self._n - 1) * (CHUNK + TAG) < TAG:
            raise SealError("Copia e tăiată sau stricată.")
        self._size = body - self._n * TAG
        self._chunk(self._n - 1)                 # semnul de sfârșit e acolo: fișierul e întreg

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self._pos

    def seek(self, off, whence=os.SEEK_SET):
        self._pos = max(0, off + (0 if whence == os.SEEK_SET else self._pos if whence == os.SEEK_CUR else self._size))
        return self._pos

    def _chunk(self, i: int) -> bytes:
        from cryptography.exceptions import InvalidTag
        if self._have[0] != i:
            self._raw.seek(HEAD + i * (CHUNK + TAG))
            try:
                self._have = (i, self._gcm.decrypt(_nonce(i, i == self._n - 1), self._raw.read(CHUNK + TAG), self._head))
            except (InvalidTag, ValueError):
                raise SealError("Copia e tăiată sau stricată.") from None
        return self._have[1]

    def readinto(self, b):
        if self._pos >= self._size:
            return 0
        i, at = divmod(self._pos, CHUNK)
        part = self._chunk(i)[at:at + len(b)]
        b[:len(part)] = part
        self._pos += len(part)
        return len(part)
