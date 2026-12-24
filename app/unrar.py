"""Desface un RAR, într-un proces separat: python -m app.unrar <bibliotecă> <arhivă> <dosar>.

Folosește biblioteca libarchive (pe Windows, archiveint.dll din sistem). tar.exe, care stă pe ea, sare peste numele cu ș, ț, ă.
Fișierele se scriu ca 0.bin, 1.bin…; numele din arhivă ajung doar în cuprins, nu devin căi pe disc.
"""
import ctypes
import json
import sys
from pathlib import Path


def main(lib: str, src: str, out: str) -> int:
    L = ctypes.CDLL(lib)
    P, S = ctypes.c_void_p, ctypes.c_char_p
    for name, res, args in (("archive_read_new", P, []), ("archive_read_support_filter_all", ctypes.c_int, [P]), ("archive_read_support_format_rar", ctypes.c_int, [P]),
                            ("archive_read_support_format_rar5", ctypes.c_int, [P]), ("archive_read_open_filename_w", ctypes.c_int, [P, ctypes.c_wchar_p, ctypes.c_size_t]),
                            ("archive_read_open_filename", ctypes.c_int, [P, S, ctypes.c_size_t]),
                            ("archive_read_next_header", ctypes.c_int, [P, ctypes.POINTER(P)]), ("archive_entry_pathname_utf8", S, [P]), ("archive_entry_hardlink_utf8", S, [P]),
                            ("archive_entry_filetype", ctypes.c_uint, [P]), ("archive_read_data", ctypes.c_ssize_t, [P, P, ctypes.c_size_t]), ("archive_error_string", S, [P])):
        f = getattr(L, name)
        f.restype, f.argtypes = res, args
    a, e, buf = L.archive_read_new(), P(), ctypes.create_string_buffer(1024 ** 2)

    def bad():
        print("libarchive:", (L.archive_error_string(a) or b"").decode("utf-8", "replace"), file=sys.stderr)
        return 1
    L.archive_read_support_filter_all(a)
    L.archive_read_support_format_rar(a)
    L.archive_read_support_format_rar5(a)
    if (L.archive_read_open_filename_w(a, src, 65536) if sys.platform == "win32" else L.archive_read_open_filename(a, src.encode(), 65536)) != 0:
        return bad()
    n = 0
    while True:
        r = L.archive_read_next_header(a, ctypes.byref(e))
        if r == 1:                                            # sfârșitul arhivei
            return 0
        if r < -20:                                           # -20 = avertisment
            return bad()
        name = L.archive_entry_pathname_utf8(e)
        if L.archive_entry_filetype(e) & 0o170000 != 0o100000 or L.archive_entry_hardlink_utf8(e):
            continue                                          # dosare și legături; copiile din RAR5 le pune la loc archive.py
        if not name:
            print("nume ilizibil", file=sys.stderr)
            return 1
        with open(Path(out) / f"{n}.bin", "xb") as f:
            while (k := L.archive_read_data(a, buf, len(buf))) > 0:
                f.write(memoryview(buf)[:k])
        if k < 0:
            return bad()
        print(json.dumps({"n": n, "path": name.decode("utf-8", "replace").replace("\\", "/")}), flush=True)
        n += 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
