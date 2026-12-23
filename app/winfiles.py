"""Fișiere pe Windows, pentru copia de siguranță: conectarea la un NAS cu cont propriu și citirea fără să blocheze ștergerea.

Hub-ul rulează ca LOCAL SERVICE, cont care în rețea se prezintă anonim. Un NAS îl refuză de obicei, așa că partajarea se
deschide cu utilizatorul și parola ei, doar cât ține copia.
"""
import ctypes
import os
import re
from contextlib import contextmanager
from pathlib import Path

IS_WINDOWS = os.name == "nt"
_UNC = re.compile(r"\\\\([^\\/?.*:|<>\"][^\\/?*:|<>\"]*)\\([^\\/?*:|<>\"]+)")


def share_root(path: str) -> str:
    r"""\\nas\copii\hub → \\nas\copii; „” dacă nu e o cale de rețea."""
    m = _UNC.match(str(path).replace("/", "\\"))
    return m.group(0) if m else ""


class _NetResource(ctypes.Structure):
    _fields_ = [("dwScope", ctypes.c_uint32), ("dwType", ctypes.c_uint32), ("dwDisplayType", ctypes.c_uint32), ("dwUsage", ctypes.c_uint32),
                ("lpLocalName", ctypes.c_wchar_p), ("lpRemoteName", ctypes.c_wchar_p), ("lpComment", ctypes.c_wchar_p), ("lpProvider", ctypes.c_wchar_p)]


@contextmanager
def connected(path: str, user: str = "", password: str = ""):
    root = share_root(path)
    if not (IS_WINDOWS and root and user):
        yield
        return
    mpr = ctypes.WinDLL("mpr")
    res = _NetResource(dwType=1, lpRemoteName=root)

    def add():
        return mpr.WNetAddConnection2W(ctypes.byref(res), ctypes.c_wchar_p(password), ctypes.c_wchar_p(user), 4)       # 4 = nu se ține minte
    err = add()
    if err == 1219:                                  # rămasă deschisă cu alt cont
        mpr.WNetCancelConnection2W(ctypes.c_wchar_p(root), 0, True)
        err = add()
    if err:
        e = OSError(f"Windows, codul {err}")
        e.winerror = err
        raise e
    try:
        yield
    finally:
        mpr.WNetCancelConnection2W(ctypes.c_wchar_p(root), 0, True)


def open_shared(path: Path):
    """Citire care lasă fișierul să fie șters sau înlocuit între timp; altfel, cât se copiază un document, nu l-ar putea șterge nimeni."""
    if not IS_WINDOWS:
        return open(path, "rb")
    import msvcrt
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    h = k.CreateFileW(str(path), 0x80000000, 7, None, 3, 0x08000000, None)       # citire; partajare completă; doar existent; secvențial
    if h in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    return os.fdopen(msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY), "rb")


def drives() -> list[dict]:
    """Discurile pe care le vede serviciul, cu eticheta și spațiul liber."""
    if not IS_WINDOWS:
        return [{"name": "/", "path": "/", "label": ""}]
    import shutil
    k, out = ctypes.WinDLL("kernel32"), []
    k.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
    mask = k.GetLogicalDrives()
    for i in range(26):
        root = f"{chr(65 + i)}:\\"
        if not mask >> i & 1 or k.GetDriveTypeW(root) not in (2, 3, 4):        # detașabil, fix, rețea; fără DVD
            continue
        try:
            free = f"{shutil.disk_usage(root).free / 1024 ** 3:.0f} GB liberi"
        except OSError:
            continue                                 # cititor de carduri gol
        name = ctypes.create_unicode_buffer(261)
        k.GetVolumeInformationW(ctypes.c_wchar_p(root), name, 261, None, None, None, None, 0)
        out.append({"name": root, "path": root, "label": ", ".join(x for x in (name.value, free) if x)})
    return out


def hidden(e: os.DirEntry) -> bool:
    if not IS_WINDOWS:
        return e.name.startswith(".")
    return e.name.startswith("$") or bool(e.stat(follow_symlinks=False).st_file_attributes & 6)       # ascuns sau de sistem
