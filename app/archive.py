"""Arhive ZIP și RAR în chat: se desfac pe server, omul alege fișierele, iar cele alese devin atașamente obișnuite.

Arhiva nu se păstrează. Până la alegere, conținutul stă în _primire/arh_<id>, cu nume neutre (0001.pdf), deci numele din arhivă nu
ajung niciodată căi pe disc. RAR se desface cu libarchive, care vine cu Windows, într-un proces separat, supravegheat (unrar).
"""
import ctypes.util
import json
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
import zipfile
import zlib
from collections import Counter
from pathlib import Path, PurePosixPath

from . import attach, docs
from .config import BASE_DIR
from .docs import DocError, NotFound

EXT = {".zip", ".rar"}
GB = 1024 ** 3
MAX_FILE, MAX_TOTAL, MAX_ITEMS = 2 * GB, 5 * GB, 3000
RAR_SECONDS, KEEP = 600, 2 * 3600
_MAGIC = {".zip": (b"PK\x03\x04", b"PK\x05\x06"), ".rar": (b"Rar!\x1a\x07",)}
_JUNK = {"thumbs.db", "desktop.ini", ".ds_store"}
_pick = threading.Lock()


def _inbox() -> Path:
    return docs.FILES_DIR / "_primire"


def check(name: str, size: int) -> tuple:
    name = docs.clean_name(name, "Numele fișierului", 160)
    ext = os.path.splitext(name)[1].lower()
    if ext not in EXT:
        raise DocError(f"„{name}” nu e o arhivă ZIP sau RAR.")
    if size > MAX_FILE:
        raise DocError(f"„{name}” depășește limita de {MAX_FILE // GB} GB pentru arhive.")
    _inbox().mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(_inbox()).free < size + docs.MIN_FREE:
        raise DocError("Nu este destul loc pe discul documentelor pentru această arhivă.")
    for old in _inbox().glob("arh_*"):                       # alegeri abandonate
        if time.time() - old.stat().st_mtime > KEEP:
            shutil.rmtree(old, ignore_errors=True)
    return name, ext, MAX_FILE


def _room(size: int):
    if size > MAX_TOTAL:
        raise DocError(f"Arhiva desfăcută depășește {MAX_TOTAL // GB} GB. Trimite doar fișierele de care ai nevoie.")
    if shutil.disk_usage(_inbox()).free < size + docs.MIN_FREE:
        raise DocError("Nu este destul loc pe discul documentelor ca să desfac arhiva.")


def _zip_name(i: zipfile.ZipInfo) -> str:
    """Fără semnul UTF-8, numele e în codul vechi al Windows-ului românesc (852) sau UTF-8 nedeclarat."""
    n = i.filename
    if not i.flag_bits & 0x800:
        raw = n.encode("cp437", "replace")
        try:
            n = raw.decode("utf-8")
        except UnicodeDecodeError:
            n = raw.decode("cp852", "replace")
    return n.replace("\\", "/")


def _junk(path: str) -> bool:
    p = PurePosixPath(path)
    return "__MACOSX" in p.parts or p.name.lower() in _JUNK or p.name.startswith(("~$", "._"))


def _zip(src: Path, to: Path) -> list:
    out = []
    try:
        with zipfile.ZipFile(src) as z:
            items = [i for i in z.infolist() if not i.is_dir()]
            if len(items) > MAX_ITEMS:
                raise DocError(f"Arhiva are peste {MAX_ITEMS} de fișiere.")
            if any(i.flag_bits & 1 for i in items):
                raise DocError(LOCKED)
            items = [(i, _zip_name(i)) for i in items]
            wanted = [(i, n) for i, n in items if not _junk(n)]
            _room(sum(i.file_size for i, n in wanted if _ext(n)))
            for k, (i, n) in enumerate(wanted):
                f = ""
                if _ext(n):
                    f = f"{k:04d}{_ext(n)}"
                    with z.open(i) as a, open(to / f, "xb") as b:      # zipfile se oprește la mărimea declarată și verifică suma
                        shutil.copyfileobj(a, b, 1024 ** 2)
                out.append({"path": n, "size": i.file_size, "file": f})
    except NotImplementedError:
        raise DocError("Arhiva folosește o compresie pe care nu o pot citi. Refă-o ca ZIP obișnuit.") from None
    except (zipfile.BadZipFile, EOFError, OSError, ValueError, RuntimeError) as e:
        if isinstance(e, DocError):
            raise
        raise DocError("Arhiva e stricată sau incompletă.") from None
    return out


def _lib() -> str:
    if os.name == "nt":
        p = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "archiveint.dll"
        return str(p) if p.is_file() else ""
    return ctypes.util.find_library("archive") or ""


def _size(d: Path) -> tuple:
    n = size = 0
    for base, _, files in os.walk(d):
        for f in files:
            n += 1
            try:
                size += os.lstat(os.path.join(base, f)).st_size
            except OSError:
                pass
    return n, size


LOCKED = "Arhiva are parolă. Desfă-o la tine și refă-o fără parolă."
BROKEN = "Arhiva RAR e stricată sau incompletă."


def _rar_toc(src: Path) -> tuple:
    """[(mărime, sumă CRC32)] și {copie: original}. libarchive nu semnalează mereu un RAR tăiat sau o sumă greșită, deci verificăm noi."""
    end = src.stat().st_size
    with open(src, "rb") as f:
        try:
            if f.read(7)[6:] == b"\x00":
                return _toc4(f, end)
            f.read(1)
            return _toc5(f, end)
        except (IndexError, struct.error):
            raise DocError(BROKEN) from None


def _toc5(f, end: int) -> tuple:
    out, copies = [], {}
    while True:
        crc = struct.unpack("<I", f.read(4))[0]
        raw = f.read(3)                                       # mărimea antetului: cel mult 2 MB
        size, at = _vint(raw, 0)
        head = raw + f.read(max(0, at + size - 3))
        if len(head) < at + size or zlib.crc32(head[:at + size]) != crc:
            raise DocError(BROKEN)
        f.seek(at + size - len(head), 1)
        h = head[:at + size]
        kind, at = _vint(h, at)
        flags, at = _vint(h, at)
        extra, at = _vint(h, at) if flags & 1 else (0, at)
        data, at = _vint(h, at) if flags & 2 else (0, at)
        if kind == 4:
            raise DocError(LOCKED)
        if kind == 1 and _vint(h, at)[0] & 1 or flags & 0x18:
            raise DocError("Arhiva RAR e în mai multe volume. Desfă-o la tine și trimite-o ca ZIP.")
        if kind == 5:
            return out, copies
        if kind == 2:
            what, at = _vint(h, at)
            unpacked, at = _vint(h, at)
            _, at = _vint(h, at)
            at += 4 if what & 2 else 0
            sum_ = struct.unpack("<I", h[at:at + 4])[0] if what & 4 else None
            _, y = _vint(h, at + (4 if what & 4 else 0))      # compresia
            _, y = _vint(h, y)                                # sistemul
            n, y = _vint(h, y)
            name = h[y:y + n].decode("utf-8", "replace").replace("\\", "/")
            link, x = False, len(h) - extra
            while x < len(h):                                 # înregistrări: 1 = criptat, 5 = legătură
                n, y = _vint(h, x)
                rec, z = _vint(h, y)
                if rec == 1:
                    raise DocError(LOCKED)
                if rec == 5:
                    link = True
                    how, z = _vint(h, z)
                    _, z = _vint(h, z)
                    k, z = _vint(h, z)
                    if how in (4, 5):                         # legătură sau copie a unui fișier din aceeași arhivă
                        copies[name] = h[z:z + k].decode("utf-8", "replace").replace("\\", "/")
                x = y + n
            if not what & 1 and not link:
                out.append((None if what & 8 else unpacked, sum_))
        if f.tell() + data > end:
            raise DocError(BROKEN)
        f.seek(data, 1)


def _vint(b: bytes, at: int) -> tuple:
    v = 0
    for i in range(10):
        c = b[at + i]
        v |= (c & 127) << 7 * i
        if c < 128:
            return v, at + i + 1
    raise IndexError


def _toc4(f, end: int) -> tuple:
    out = []
    while f.tell() < end:
        crc, kind, flags, size = struct.unpack("<HBHH", f.read(7))
        body = f.read(max(0, size - 7))
        if size < 7 or len(body) < size - 7:
            raise DocError(BROKEN)
        if kind == 0x7B:
            break
        data = struct.unpack("<I", body[:4])[0] if flags & 0x8000 or kind == 0x74 else 0
        if kind == 0x73 and flags & 0x80 or kind == 0x74 and flags & 4:
            raise DocError(LOCKED)
        if kind == 0x73 and flags & 1:
            raise DocError("Arhiva RAR e în mai multe volume. Desfă-o la tine și trimite-o ca ZIP.")
        if kind == 0x74:
            if zlib.crc32(struct.pack("<BHH", kind, flags, size) + body) & 0xFFFF != crc:
                raise DocError(BROKEN)
            unpacked, _, sum_ = struct.unpack("<IBI", body[4:13])
            attr = struct.unpack("<I", body[21:25])[0]
            if flags & 0x100:
                hi, hu = struct.unpack("<II", body[25:33])
                data, unpacked = data | hi << 32, unpacked | hu << 32
            if flags & 0xE0 != 0xE0 and not (body[8] == 3 and attr >> 12 & 15 == 10):      # nu dosar, nu legătură Unix
                out.append((unpacked, sum_))
        if f.tell() + data > end:
            raise DocError(BROKEN)
        f.seek(data, 1)
    return out, {}


def _crc(p: Path) -> int:
    c = 0
    with open(p, "rb") as f:
        while part := f.read(1024 ** 2):
            c = zlib.crc32(part, c)
    return c


def _whole(toc: list, files: list) -> bool:
    """Fiecare fișier din cuprins se regăsește pe disc, cu mărimea și suma lui."""
    have = Counter((p.stat().st_size, _crc(p)) for p in files)
    for size, sum_ in sorted(toc, key=lambda x: (x[0] is None, x[1] is None)):
        k = next((k for k in have if have[k] and size in (None, k[0]) and sum_ in (None, k[1])), None)
        if k is None:
            return False
        have[k] -= 1
    return True


def _rar(src: Path, to: Path) -> list:
    lib = _lib()
    if not lib:
        raise DocError("Pe acest server nu se pot desface arhive RAR. Trimite-o ca ZIP.")
    toc, copies = _rar_toc(src)
    if len(toc) + len(copies) > MAX_ITEMS:
        raise DocError(f"Arhiva are peste {MAX_ITEMS} de fișiere.")
    _room(sum(s or 0 for s, _ in toc))
    raw = to / "rar"
    raw.mkdir()
    with open(to / "nume.txt", "wb") as names, open(to / "erori.txt", "wb") as err:
        p = subprocess.Popen([sys.executable, "-m", "app.unrar", lib, str(src), str(raw)], cwd=BASE_DIR, stdin=subprocess.DEVNULL, stdout=names, stderr=err,
                             env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        end, why = time.time() + RAR_SECONDS, ""
        while p.poll() is None and not why:
            time.sleep(0.2)
            n, size = _size(raw)
            if time.time() > end:
                why = "Desfacerea arhivei a durat prea mult și a fost oprită."
            elif n > MAX_ITEMS or size > MAX_TOTAL or shutil.disk_usage(raw).free < docs.MIN_FREE:
                why = "Arhiva desfăcută e prea mare. Trimite doar fișierele de care ai nevoie."
        if why:
            p.kill()
        p.wait()
    if why:
        raise DocError(why)
    if p.returncode or not _whole(toc, list(raw.iterdir())):
        print("unrar:", p.returncode, (to / "erori.txt").read_text(encoding="utf-8", errors="replace")[-1500:])
        raise DocError("Arhiva RAR nu a putut fi desfăcută complet: e stricată sau folosește o compresie neobișnuită. Refă-o ca ZIP.")
    at = {d["path"]: raw / f"{d['n']}.bin" for d in map(json.loads, (to / "nume.txt").read_text(encoding="utf-8").splitlines())}
    for k, (name, first) in enumerate(copies.items()):
        if first in at:
            _room(at[first].stat().st_size)
            shutil.copyfile(at[first], raw / f"c{k}.bin")
            at[name] = raw / f"c{k}.bin"
    out = []
    for rel, p in at.items():
        if not _junk(rel):
            out.append({"path": rel, "size": p.stat().st_size, "file": ""})
            if e := _ext(rel):
                out[-1]["file"] = f"{len(out):04d}{e}"
                os.replace(p, to / out[-1]["file"])
    shutil.rmtree(raw, ignore_errors=True)
    return out


def _ext(name: str) -> str:
    e = os.path.splitext(name)[1].lower()
    return e if attach.limit_for(e)[0] else ""


def _suggest(files: list):
    """Bifate din start: documentele și planurile, fără poze și fără a doua variantă cu același nume (ex. dosarul „Semnate”)."""
    seen: set = set()
    good = [f for f in files if not f["why"]]
    for f in sorted(good, key=lambda f: (attach.kind(_ext(f["path"])) not in ("document", "plan"), f["path"].count("/"), f["path"].lower())):
        name = PurePosixPath(f["path"]).name.lower()
        f["pick"] = len(seen) < attach.MAX_IN_CHAT and name not in seen and (len(good) <= attach.MAX_IN_CHAT or attach.kind(_ext(name)) in ("document", "plan"))
        if f["pick"]:
            seen.add(name)


def workdir() -> Path:
    to = _inbox() / f"arh_{docs._new_id()}"                       # același prefix: dacă Hub-ul se oprește la mijloc, îl șterge curățenia din check()
    to.mkdir(parents=True)
    return to


def unpack(src: Path, to: Path, name: str) -> tuple:
    """(fișierele desfăcute în `to`, {cale: „AAAA-LL-ZZ OO:MM”}). RAR nu dă datele."""
    ext = src.suffix.lower()
    with open(src, "rb") as f:
        if not f.read(8).startswith(_MAGIC[ext]):
            raise DocError(f"„{name}” nu e o arhivă {ext[1:].upper()} sau e stricată.")
    files, dates = (_zip if ext == ".zip" else _rar)(src, to), {}
    if ext == ".zip":
        with zipfile.ZipFile(src) as z:
            dates = {_zip_name(i): "{:04d}-{:02d}-{:02d} {:02d}:{:02d}".format(*i.date_time[:5]) for i in z.infolist()}
    return files, dates


def open_(user: str, name: str, ext: str, tmp: Path) -> dict:
    with open(tmp, "rb") as f:
        if not f.read(8).startswith(_MAGIC[ext]):
            raise DocError(f"„{name}” nu e o arhivă {ext[1:].upper()} sau e stricată.")
    aid = docs._new_id()
    to = _inbox() / f"arh_{aid}"
    to.mkdir()
    try:
        files = (_zip if ext == ".zip" else _rar)(tmp, to)
        root = {PurePosixPath(f["path"]).parts[0] for f in files if "/" in f["path"]}
        if len(root) == 1 and all("/" in f["path"] for f in files):       # dosarul care cuprinde tot nu spune nimic
            for f in files:
                f["path"] = f["path"].split("/", 1)[1]
        for f in files:
            f["path"], f["why"], f["pick"] = f["path"][-300:], "" if f["file"] else "tip neacceptat", False
            if f["file"]:
                try:
                    attach.check(PurePosixPath(f["path"]).name, f["size"])
                    f["why"] = "" if f["size"] else "gol"
                except DocError as e:
                    f["why"] = str(e).split("”", 1)[-1].lstrip(": ") if str(e).startswith("„") else str(e)
        if not any(not f["why"] for f in files):
            raise DocError(f"„{name}” nu conține niciun fișier pe care să-l pot citi.")
        files.sort(key=lambda f: tuple(x.lower() for x in f["path"].rpartition("/")[::2]))
        _suggest(files)
        (to / "cuprins.json").write_text(json.dumps({"user": user, "name": name, "files": files}, ensure_ascii=False), encoding="utf-8")
    except BaseException:
        shutil.rmtree(to, ignore_errors=True)
        raise
    return {"id": aid, "name": name, "files": [{k: f[k] for k in ("path", "size", "why", "pick")} for f in files]}


def _load(user: str, aid: str) -> tuple:
    to = _inbox() / f"arh_{aid}"
    if docs._ID_RE.fullmatch(str(aid or "")):
        try:
            d = json.loads((to / "cuprins.json").read_text(encoding="utf-8"))
            if d["user"] == user:
                return to, d
        except (OSError, ValueError):
            pass
    raise NotFound("Arhiva nu mai e pe server; atașeaz-o din nou.")


def take(user: str, aid: str, picks) -> list[dict]:
    """Fișierele alese devin atașamente. Restul se șterg imediat."""
    with _pick:
        to, d = _load(user, aid)
        if not isinstance(picks, list) or not picks or not all(type(i) is int and 0 <= i < len(d["files"]) and not d["files"][i]["why"] for i in picks):
            raise DocError("Alege cel puțin un fișier.")
        picks = sorted(set(picks))
        if len(picks) > attach.MAX_IN_CHAT:
            raise DocError(f"Cel mult {attach.MAX_IN_CHAT} fișiere odată.")
        (to / "cuprins.json").unlink()                        # a doua apăsare nu le mai ia o dată
    names = [PurePosixPath(d["files"][i]["path"]).name for i in picks]
    out = []
    try:
        for i, name in zip(picks, names):
            f = d["files"][i]
            parent = PurePosixPath(f["path"]).parent.name
            if [n.lower() for n in names].count(name.lower()) > 1 and parent:
                name = f"{parent} - {name}"                   # „PAD.pdf” și „Semnate - PAD.pdf”
            ext = _ext(name)
            try:
                name = attach.check(name, f["size"])[0]
                out.append(attach.add(user, name, ext, to / f["file"]))
            except DocError as e:
                out.append({"name": name, "error": str(e)})
    finally:
        shutil.rmtree(to, ignore_errors=True)
    return out


def drop(user: str, aid: str):
    shutil.rmtree(_load(user, aid)[0], ignore_errors=True)
