"""Copia de siguranță a Hub-ului: conturi, conversații, documente, șabloane, setări, certificatul firmei.

Pe disc, secretele (2FA, parola copiilor) sunt criptate cu cheia acestui Windows (DPAPI), deci o simplă copiere a dosarului nu mai
folosește la nimic după o reinstalare. Aici sunt decriptate, puse într-o arhivă criptată cu parola aleasă (sealed) și, la restaurare,
criptate din nou cu cheia Windows-ului curent.

Fiecare copie e completă. După scriere e recitită de pe disc și comparată fișier cu fișier; abia apoi primește numele final și se
șterg cele vechi. Restaurarea pregătește totul alături, verifică, apoi schimbă dosarele prin redenumire: ori reușește întreagă, ori
rămâne ce era. Un jurnal pe disc permite revenirea și dacă serverul se oprește la mijloc.
"""
import hashlib
import io
import json
import ntpath
import os
import re
import secrets
import shutil
import socket
import sqlite3
import threading
import time
import traceback
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

from . import attach, auth, docindex, docs, jobs, sealed, secretbox, winfiles
from . import config as conf_mod
from .config import BASE_DIR, CONFIG, CONFIG_FILE, DATA_DIR, IS_WINDOWS, USERS_FILE, VERSION, load_config, read_json, save_config, update_json

HISTORY_FILE = DATA_DIR / "backup_history.json"      # citit și de Server Manager, pentru alerte
JOURNAL = DATA_DIR / "restaurare_in_curs.json"
WORK, ASIDE = "_restaurare", "inainte_de_restaurare"
NAME_RE = re.compile(r"aihub_\d{4}-\d\d-\d\d_\d{6}\.hubsafe")
PART_RE = re.compile(r"aihub_\d{4}-\d\d-\d\d_\d{6}\.partial")
MIN_PASS, FORMAT = 12, 1
MB, GB = 1024 ** 2, 1024 ** 3
SPARE = 512 * MB
# ce nu intră în copie: jurnale, fișiere de lucru, starea scrisă de sau pentru Server Manager
SKIP = {WORK, ASIDE, JOURNAL.name, HISTORY_FILE.name, "stare_documente.json", "public.json", "cache", "crash.log"}
_DB_SIDE = ("-journal", "-wal", "-shm")
# ce rămâne de pe serverul actual: altfel Hub-ul ar putea ajunge la o adresă la care nu mai intri sau fără dosarul documentelor
KEEP = ["host", "port", "tls", "cert_file", "key_file", "secure_cookies", "docs_dir"]
STORED = {".pdf", ".docx", ".jpg", ".jpeg", ".png", ".webp", ".zip", ".xlsx"}         # deja comprimate
RETRIES, RETRY_AFTER = 3, 3600

_lock = threading.Lock()
_state = {"running": False, "what": "", "step": "", "done": 0, "total": 0}
gate = {"closed": "", "active": 0}                    # cererile în lucru, numărate în main; „closed” le oprește pe cele noi
after_restore: list = []                              # ce mai are de făcut main (certificatul HTTPS)


class BackupError(ValueError):
    pass


# ============================================================ setări
def cfg() -> dict:
    return {"enabled": False, "dest": "", "time": "02:30", "keep": 14, "passphrase": "", "nas_user": "", "nas_password": "", "changed": 0,
            **(CONFIG.get("backup") or {})}


def _path(dest: str) -> str:
    d = str(dest or "").strip().strip('"')
    if not d:
        raise BackupError("Alege dosarul în care se salvează copiile.")
    if IS_WINDOWS:
        d = ntpath.normpath(d.replace("/", "\\"))
        if d.startswith("\\\\") and not winfiles.share_root(d):
            raise BackupError(r"Calea de rețea se scrie \\nas\partajare\dosar.")
        if not (d.startswith("\\\\") or re.match(r"[A-Za-z]:\\", d)):
            raise BackupError(r"Scrie calea întreagă, de ex. E:\Copii Hub sau \\nas\copii\hub.")
        bad = d[2:]
        if re.search(r'[<>:"|?*\x00-\x1f]', bad):
            raise BackupError("Calea conține caractere nepermise.")
    else:
        d = os.path.normpath(d)
        if not os.path.isabs(d):
            raise BackupError("Scrie calea întreagă a dosarului.")
    return d


def clean_dest(dest: str) -> str:
    d = _path(dest)
    p = Path(d)
    if not winfiles.share_root(d):
        for own in (BASE_DIR, DATA_DIR, docs.FILES_DIR):
            if _inside(p, own):
                raise BackupError("Copiile nu pot sta în dosarele Hub-ului: s-ar pierde odată cu ele.")
    return d


def _inside(p: Path, own: Path) -> bool:
    a, b = (os.path.normcase(os.path.realpath(x)) for x in (p, own))
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


def source(d: dict, clean=None) -> dict:
    """Unde sunt copiile: ce s-a scris în formular sau, unde lipsește, ce e în setări. Parola NAS salvată nu pleacă spre alt server."""
    c = cfg()
    dest = (clean or clean_dest)(d.get("dest") or c["dest"])
    user, pw = str(d.get("nas_user", c["nas_user"]) or "").strip()[:200], str(d.get("nas_password") or "")[:500]
    root = winfiles.share_root(dest)
    if not root or not user:
        return {"dest": dest, "nas_user": "", "nas_password": ""}
    if not pw and user == c["nas_user"] and _server(root) == _server(winfiles.share_root(c["dest"])):
        pw = c["nas_password"]
    if not pw:
        raise BackupError("Scrie parola contului de pe NAS.")
    return {"dest": dest, "nas_user": user, "nas_password": pw}


def _server(root: str) -> str:
    return root[2:].split("\\")[0].lower() if root else ""


def save_cfg(d: dict) -> dict:
    """Salvează doar după ce a scris, recitit și șters un fișier de probă în dosarul ales, cu drepturile serviciului."""
    c = cfg()
    at = str(d.get("time", c["time"]))
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
        raise BackupError("Ora trebuie în format HH:MM.")
    try:
        keep = int(d.get("keep", c["keep"]))
    except (TypeError, ValueError):
        keep = 0
    if not 1 <= keep <= 365:
        raise BackupError("Numărul de copii păstrate trebuie să fie între 1 și 365.")
    pw = str(d.get("passphrase") or "")
    if pw and len(pw) < MIN_PASS:
        raise BackupError(f"Parola copiilor trebuie să aibă minim {MIN_PASS} caractere.")
    if not (pw or c["passphrase"]):
        raise BackupError("Alege o parolă pentru copii: fără ea nu pot fi criptate.")
    src = source(d)
    probe(src)
    new = {**c, **src, "enabled": d.get("enabled", c["enabled"]) is True, "time": at, "keep": keep, "passphrase": pw or c["passphrase"]}
    if (new["enabled"], new["time"]) != (c["enabled"], c["time"]) or not c["changed"]:
        new["changed"] = time.time()              # o oră deja trecută azi nu pornește o copie pe loc
    full = load_config()
    full["backup"] = new
    save_config(full)
    CONFIG.update(full)
    return new


# ============================================================ destinația
def _why(e: OSError, dest: str) -> str:
    """Eroarea Windows, pe înțelesul celui care o repară."""
    code, net = getattr(e, "winerror", None) or 0, winfiles.share_root(dest)
    if code in (86, 1326, 1331, 1330, 1909, 2202):
        return "NAS-ul nu acceptă utilizatorul sau parola scrisă."
    if code in (51, 53, 64, 67, 1203, 1231, 1232, 121):
        return f"Nu găsesc {net or dest} în rețea: verifică numele sau IP-ul, partajarea și dacă NAS-ul e pornit."
    if code == 1219:
        return f"Serverul e deja conectat la {net} cu alt cont. Folosește același cont sau scrie IP-ul în locul numelui."
    if code in (1240, 1272, 384):
        return "NAS-ul cere un mod de conectare pe care Windows îl refuză (acces ca invitat sau SMB vechi). Folosește un cont cu parolă și SMB 2 sau 3."
    if isinstance(e, PermissionError) or code == 5:
        if net:
            return (f"Hub-ul nu are drept de scriere în {dest}. Rulează ca LOCAL SERVICE, care în rețea nu are cont: scrie un utilizator și o parolă "
                    "de pe NAS, cu drept de scriere în acest dosar.")
        return (f"Hub-ul nu are drept de scriere în {dest}. Rulează ca LOCAL SERVICE; pe server, în PowerShell ca Administrator: "
                f'icacls "{dest}" /grant "*S-1-5-19:(OI)(CI)M"')
    if isinstance(e, FileNotFoundError) or code in (2, 3, 21, 15):
        drive = ntpath.splitdrive(dest)[0] if IS_WINDOWS and not net else ""
        if drive and not os.path.exists(drive + "\\"):
            return rf"Discul {drive} nu există pentru Hub. O unitate de rețea mapată nu se vede din serviciu: scrie calea \\nas\partajare."
        return f"Dosarul {dest} nu există sau discul lipsește."
    if getattr(e, "errno", 0) == 28 or code == 112:
        return f"Nu mai este loc în {dest}."
    return f"{dest}: {e}"


def probe(src: dict):
    dest = Path(src["dest"])
    try:
        with winfiles.connected(**_net(src)):
            dest.mkdir(parents=True, exist_ok=True)
            a, b, data = dest / f"proba_{secrets.token_hex(4)}.tmp", dest / f"proba_{secrets.token_hex(4)}.tmp", secrets.token_bytes(64)
            try:
                with open(a, "xb") as f:
                    f.write(data)
                    os.fsync(f.fileno())
                os.replace(a, b)
                if b.read_bytes() != data:
                    raise BackupError(f"Ce s-a scris în {dest} nu se recitește la fel.")
            finally:
                for p in (a, b):
                    if p.exists():
                        p.unlink()
    except OSError as e:
        raise BackupError(_why(e, src["dest"])) from None


def _net(src: dict) -> dict:
    return {"path": src["dest"], "user": src["nas_user"], "password": src["nas_password"]}


def _list(dest: Path) -> list[dict]:
    out = []
    for p in dest.iterdir():
        if NAME_RE.fullmatch(p.name) and p.is_file():
            out.append({"name": p.name, "size": p.stat().st_size,
                        "created": datetime.strptime(p.name[6:23], "%Y-%m-%d_%H%M%S").isoformat()})
    return sorted(out, key=lambda x: x["name"], reverse=True)


def browse(d: dict) -> dict:
    """Dosarele din calea dată, așa cum le vede serviciul; fără cale, discurile serverului. new = dosar de creat acolo."""
    if not str(d.get("dest") or "").strip():
        return {"path": "", "parent": None, "folders": winfiles.drives(), "copies": 0}
    src = source(d, _path)
    here, new = src["dest"], str(d.get("new") or "").strip()
    if new and (re.search(r'[<>:"/\\|?*\x00-\x1f]', new) or new.endswith(".") or len(new) > 100):
        raise BackupError("Numele dosarului nu e valid.")
    try:
        with winfiles.connected(**_net(src)):
            if new:
                here = os.path.join(here, new)
                os.mkdir(here)
            folders, n = [], 0
            with os.scandir(here) as it:
                for e in it:
                    try:
                        if e.is_dir() and not winfiles.hidden(e):
                            folders.append({"name": e.name, "path": e.path, "label": ""})
                        elif NAME_RE.fullmatch(e.name):
                            n += 1
                    except OSError:
                        continue
    except FileExistsError:
        raise BackupError(f"Dosarul „{new}” există deja.") from None
    except OSError as e:
        if isinstance(e, PermissionError) and not new and not winfiles.share_root(here):
            raise BackupError(f"Windows nu lasă Hub-ul (contul LOCAL SERVICE) să deschidă {here}.") from None
        raise BackupError(_why(e, src["dest"])) from None
    up = os.path.dirname(here)
    top = up == here or here.rstrip("\\").lower() == winfiles.share_root(here).lower() != ""
    return {"path": here, "parent": "" if top else up, "folders": sorted(folders, key=lambda x: x["name"].lower())[:1000], "copies": n}


def copies(d: dict) -> dict:
    src = source(d)
    try:
        with winfiles.connected(**_net(src)):
            rows, free = _list(Path(src["dest"])), shutil.disk_usage(src["dest"]).free
    except OSError as e:
        raise BackupError(_why(e, src["dest"])) from None
    return {"copies": rows, "free": free, "same_disk": _same_disk(src["dest"])}


def _same_disk(dest: str) -> bool:
    try:
        return any(os.stat(dest).st_dev == os.stat(p).st_dev for p in (DATA_DIR, docs.ROOT))
    except OSError:
        return False


# ============================================================ istoric și stare
def history() -> list:
    h = read_json(HISTORY_FILE, [])
    return h if isinstance(h, list) else []


def _log(entry: dict):
    """Adaugă rularea sau o actualizează pe aceeași (după id)."""
    update_json(HISTORY_FILE, [], lambda h: ([entry] + [x for x in h if x.get("id") != entry["id"]])[:200])


def _entry(kind: str, trigger: str, user: str) -> dict:
    return {"id": secrets.token_hex(6), "kind": kind, "trigger": trigger, "user": user, "ts": time.time(),
            "time": datetime.now().isoformat(timespec="seconds"), "status": "running", "error": "", "file": "", "size": 0, "note": ""}


def alert() -> str:
    """Ce trebuie să vadă administratorii: ultima copie a eșuat sau nu s-a mai făcut de mult."""
    c, h = cfg(), [x for x in history() if x.get("kind") == "copie"]
    last = next((x for x in h if x["status"] != "running"), None)
    if last and last["status"] == "error" and (c["enabled"] or time.time() - last["ts"] < 7 * 86400):
        return f"Copia de siguranță din {datetime.fromtimestamp(last['ts']):%d.%m, %H:%M} a eșuat: {last['error']}"
    if c["enabled"]:
        ok = next((x["ts"] for x in h if x["status"] == "ok"), 0)
        if time.time() - max(ok, c["changed"]) > 49 * 3600:
            return "Nu s-a mai făcut nicio copie de siguranță " + (f"din {datetime.fromtimestamp(ok):%d.%m.%Y}." if ok else "de când e pornită.")
    return ""


def status() -> dict:
    c = cfg()
    saved = {"has_passphrase": bool(c.pop("passphrase")), "has_nas_password": bool(c.pop("nas_password"))}       # parolele nu ajung în browser
    h = history()
    return {"cfg": {**c, **saved}, "state": dict(_state), "history": h[:15], "alert": alert(),
            "last_ok": next((x for x in h if x.get("kind") == "copie" and x["status"] == "ok"), None),
            "aside": any((r / ASIDE).is_dir() for r in {DATA_DIR, docs.ROOT})}


def _say(step: str, done: int = 0, total: int = 0):
    _state.update(step=step, done=done, total=total)


def _begin(what: str):
    with _lock:
        if _state["running"]:
            raise BackupError(f"Rulează deja o {_state['what']}; încearcă după ce se termină.")
        _state.update(running=True, what=what, step="Pornesc", done=0, total=0)


def _end():
    with _lock:
        _state.update(running=False, what="", step="", done=0, total=0)


# ============================================================ adunarea datelor
def _strict(path: Path):
    """JSON citit strict: un fișier stricat oprește copia, nu intră în ea ca fiind gol."""
    try:
        with conf_mod._lock:
            raw = path.read_text(encoding="utf-8-sig")
        d = json.loads(raw)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise BackupError(f"Nu pot citi {path.name}: {e}") from None
    if not isinstance(d, dict):
        raise BackupError(f"{path.name} e stricat.")
    return d


def _reveal(v, what: str):
    out = secretbox.reveal(v)
    if v and not out:
        raise BackupError(f"Nu pot decripta {what}; copia ar fi incompletă. Setează din nou acel secret.")
    return out


def _plain() -> tuple[dict, dict]:
    """Setările și conturile cu secretele decriptate. Rămân doar în memorie și în arhiva criptată."""
    conf, users = _strict(CONFIG_FILE), _strict(USERS_FILE)
    if not users:
        raise BackupError("Nu am găsit conturile Hub-ului (users.json).")
    names = {"token": "tokenul de actualizare", "passphrase": "parola copiilor", "nas_password": "parola NAS"}
    for p in secretbox.CONFIG_SECRETS:
        secretbox._walk(conf, p, lambda v, p=p: _reveal(v, names.get(p[-1], ".".join(p))))
    for name, u in users.items():
        if isinstance(u, dict) and u.get("totp"):
            u["totp"] = _reveal(u["totp"], f"codul 2FA al contului {name}")
    return conf, users


def _dump(d) -> bytes:
    return json.dumps(d, ensure_ascii=False, indent=2).encode()


def _is_docs(name: str) -> bool:
    return name in ("documente", "documente.db", *("documente.db" + s for s in _DB_SIDE))


def _skip(name: str) -> bool:
    """Numele de pe primul nivel din data care nu intră în copie. Ce nu e aici intră, ca un fișier nou al Hub-ului să nu fie uitat."""
    return name in SKIP or _is_docs(name) or name.endswith(".tmp") or name.startswith("tmp") \
        or (".log" in name and name != "audit.log")


def _tree(base: Path):
    for d, dirs, files in os.walk(base):
        dirs.sort()
        for f in sorted(files):
            p = Path(d) / f
            if not p.is_symlink():
                yield p


def _data_files() -> list:
    out = []
    for p in sorted(DATA_DIR.iterdir()):
        if _skip(p.name) or p.is_symlink() or p.name in (CONFIG_FILE.name, USERS_FILE.name):
            continue
        out += [(f"data/{f.relative_to(DATA_DIR).as_posix()}", f) for f in ([p] if p.is_file() else _tree(p)) if f.suffix != ".tmp"]
    return out


def _doc_files() -> list:
    return [(f"docs/documente/{f.relative_to(docs.FILES_DIR).as_posix()}", f) for f in _tree(docs.FILES_DIR)
            if f.relative_to(docs.FILES_DIR).parts[0] != "_primire"]


def _check_db(p: Path):
    con = sqlite3.connect(p)
    try:
        r = con.execute("PRAGMA quick_check(1)").fetchone()[0]
    except sqlite3.Error as e:
        r = str(e)
    finally:
        con.close()
    if r != "ok":
        raise BackupError(f"Baza documentelor e stricată: {r}")


def _snapshot(to: Path) -> dict:
    """Copie coerentă a bazei folosite chiar acum. Întoarce documentele din ea: {cale: nume}."""
    with docs.db() as con:                           # creează baza dacă lipsește
        dst = sqlite3.connect(to)
        try:
            con.backup(dst)
            with dst:                                # ce era în lucru se reia după restaurare
                dst.execute("UPDATE documente SET status = 'asteptare' WHERE status = 'procesare'")
                dst.execute("UPDATE atasamente SET status = 'asteptare' WHERE status = 'procesare'")
            rows = {f"docs/documente/{c}/{i}{e}": n for c, i, e, n in dst.execute("SELECT cid, id, ext, name FROM documente")}
        finally:
            dst.close()
    _check_db(to)
    return rows


# ============================================================ scriere și verificare
def _add(z: zipfile.ZipFile, name: str, f, files: dict, tick):
    info = zipfile.ZipInfo(name, time.localtime()[:6])
    info.compress_type = zipfile.ZIP_STORED if PurePosixPath(name).suffix.lower() in STORED else zipfile.ZIP_DEFLATED
    h, size = hashlib.sha256(), 0
    with z.open(info, "w", force_zip64=True) as out:
        while part := f.read(MB):
            h.update(part)
            size += len(part)
            out.write(part)
            tick(len(part))
    files[name] = [size, h.hexdigest()]


def _ticker(step: str, total: int):
    _say(step, 0, total)

    def tick(n: int):
        _state["done"] = min(_state["done"] + n, total)
    return tick


def _size(p: Path) -> int:
    try:
        return p.stat().st_size
    except FileNotFoundError:
        return 0


def _write(part: Path, passphrase: str) -> tuple[dict, str]:
    """Scrie arhiva criptată. Întoarce (cuprinsul, observații)."""
    conf, users = _plain()
    if docs.check():
        raise BackupError(docs.problem or docs.closed)
    inbox = docs.FILES_DIR / "_primire"
    inbox.mkdir(exist_ok=True)
    snap = inbox / f"copie_{secrets.token_hex(6)}"
    files: dict = {}
    try:
        _say("Copiez baza documentelor")
        rows = _snapshot(snap)                       # baza înaintea fișierelor: un document încărcat între timp e doar un fișier în plus
        todo = _data_files() + [("docs/documente.db", snap)] + _doc_files()
        total = sum(_size(p) for _, p in todo)
        free = shutil.disk_usage(part.parent).free
        if free < total + SPARE:
            raise BackupError(f"Nu e destul loc pentru copie: sunt {free / GB:.1f} GB liberi și trebuie până la {(total + SPARE) / GB:.1f} GB.")
        tick, chats = _ticker("Scriu copia", total), 0
        with open(part, "xb") as raw:
            w = sealed.Writer(raw, passphrase)
            try:
                with zipfile.ZipFile(w, "w") as z:
                    for name, d in (("data/config.json", conf), ("data/users.json", users)):
                        _add(z, name, io.BytesIO(_dump(d)), files, lambda n: None)
                    for name, p in todo:
                        try:
                            if name.endswith(".json") and name.startswith("data/"):       # sub lacăt: altfel, pe Windows, o salvare simultană ar da greș
                                with conf_mod._lock:
                                    b = p.read_bytes()
                                chats += len(json.loads(b)) if name.startswith("data/chats/") else 0
                                f = io.BytesIO(b)
                            else:
                                f = winfiles.open_shared(p)
                        except FileNotFoundError:
                            continue                 # șters chiar acum
                        except (OSError, ValueError) as e:
                            raise BackupError(f"Nu pot citi {name}: {e}") from None
                        with f:
                            _add(z, name, f, files, tick)
                    man = {"format": FORMAT, "app": "eSurvey AI Hub", "hub_version": VERSION, "host": socket.gethostname(),
                           "created": datetime.now().isoformat(timespec="seconds"),
                           "accounts": {u: v.get("role", "utilizator") for u, v in sorted(users.items())}, "chats": chats, "docs": len(rows), "files": files}
                    z.writestr("manifest.json", _dump(man))
                w.close()
            except BaseException:
                w.abandon()
                raise
            raw.flush()
            os.fsync(raw.fileno())
    finally:
        snap.unlink(missing_ok=True)
    lost = [n for k, n in rows.items() if k not in files]
    if lost:                                         # șterse în timpul copierii sau chiar lipsă de pe disc?
        with docs.db() as con:
            now = {f"docs/documente/{r['cid']}/{r['id']}{r['ext']}" for r in con.execute("SELECT cid, id, ext FROM documente")}
        lost = [n for k, n in rows.items() if k not in files and k in now]
    return man, f"{len(lost)} documente nu mai au fișierul pe disc: {', '.join(lost[:5])}{'…' if len(lost) > 5 else ''}" if lost else ""


@contextmanager
def _open(path: Path, passphrase: str):
    """Arhiva deschisă, cu cuprinsul verificat ca formă."""
    try:
        with open(path, "rb") as raw, io.BufferedReader(sealed.Reader(raw, passphrase), MB) as r, zipfile.ZipFile(r) as z:
            man = json.loads(z.read("manifest.json"))
            if man.get("format") != FORMAT:
                raise BackupError("Copia e făcută de o versiune mai nouă a Hub-ului. Actualizează întâi Hub-ul.")
            if sorted(z.namelist()) != sorted([*man["files"], "manifest.json"]):
                raise BackupError("Copia e incompletă: fișierele din ea nu corespund cuprinsului.")
            yield z, man
    except (zipfile.BadZipFile, KeyError, TypeError, AttributeError, json.JSONDecodeError):
        raise BackupError("Copia e stricată.") from None
    except sealed.SealError as e:
        raise BackupError(str(e)) from None


def _pull(z: zipfile.ZipFile, name: str, want: list, tick, out=None):
    """Citește un fișier din arhivă și îl compară cu suma din cuprins; îl scrie în out, dacă e dat."""
    h, size = hashlib.sha256(), 0
    with z.open(name) as f:
        while part := f.read(MB):
            h.update(part)
            size += len(part)
            tick(len(part))
            if out:
                out.write(part)
    if [size, h.hexdigest()] != want:
        raise BackupError(f"Verificarea a eșuat: {name} diferă de original.")


def _verify(part: Path, passphrase: str, man: dict):
    """Recitește tot fișierul de pe disc, cu parola: abia atunci copia e considerată bună."""
    with _open(part, passphrase) as (z, got):
        if got != man:
            raise BackupError("Verificarea a eșuat: cuprinsul recitit diferă.")
        tick = _ticker("Verific copia", sum(s for s, _ in man["files"].values()))
        for name, want in man["files"].items():
            _pull(z, name, want, tick)


def _copy(entry: dict):
    c = cfg()
    if not c["passphrase"]:
        raise BackupError("Nu este setată parola copiilor sau nu mai poate fi decriptată. Scrie-o din nou.")
    dest = Path(clean_dest(c["dest"]))
    try:
        with winfiles.connected(**_net(c)):
            _say("Verific dosarul copiilor")
            for old in list(dest.iterdir()):         # resturi de la o copie întreruptă; dosarul lipsă nu se creează, poate lipsește discul
                if PART_RE.fullmatch(old.name) and time.time() - old.stat().st_mtime > 86400:
                    old.unlink(missing_ok=True)
            target = dest / f"aihub_{datetime.now():%Y-%m-%d_%H%M%S}.hubsafe"
            part = target.with_suffix(".partial")
            try:
                man, note = _write(part, c["passphrase"])
                _verify(part, c["passphrase"], man)
                os.replace(part, target)
            except BaseException:
                try:
                    part.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            entry.update(file=target.name, size=target.stat().st_size, files=len(man["files"]), chats=man["chats"], docs=man["docs"], note=note)
            try:
                for old in _list(dest)[c["keep"]:]:
                    (dest / old["name"]).unlink(missing_ok=True)
            except OSError as e:
                entry["note"] = "; ".join(x for x in (note, f"copiile vechi nu au putut fi șterse: {e}") if x)
    except OSError as e:
        raise BackupError(_why(e, c["dest"])) from None


def _job(entry: dict, fn):
    """Rulează fn și scrie rezultatul în istoric, orice s-ar întâmpla."""
    t, ip = time.time(), entry.pop("ip", "")
    try:
        _log(entry)
        fn(entry)
        entry["status"] = "ok"
    except Exception as e:  # noqa: BLE001 — orice motiv trebuie să ajungă în istoric
        if not isinstance(e, BackupError):
            traceback.print_exc()
        entry.update(status="error", error=str(e)[:600] or type(e).__name__)
    entry["duration"] = round(time.time() - t, 1)
    try:
        _log(entry)
        auth.audit(entry["user"] or "sistem", "copie de siguranță" if entry["kind"] == "copie" else "restaurare",
                   entry["error"] or entry["file"], ip, ok=entry["status"] == "ok")
    except OSError:
        traceback.print_exc()
    finally:
        _end()
    return entry


def run(trigger: str = "programat", user: str = "") -> dict:
    _begin("copie")
    return _job(_entry("copie", trigger, user), _copy)


def start(user: str):
    if not cfg()["dest"] or not cfg()["passphrase"]:
        raise BackupError("Alege întâi dosarul și parola copiilor și salvează.")
    _begin("copie")
    threading.Thread(target=_job, args=(_entry("copie", "manual", user), _copy), daemon=True, name="copie").start()


# ============================================================ restaurare
def _newer(v: str) -> bool:
    def key(x):
        return [int(n) for n in re.findall(r"\d+", x)[:3]]
    return key(v) > key(VERSION)


def _safe(name: str) -> bool:
    p = PurePosixPath(name)
    return len(p.parts) > 1 and not p.is_absolute() and not any(x in ("..", ".") or x.endswith((" ", ".")) for x in p.parts) \
        and not re.search(r'[\\:<>"|?*\x00-\x1f]', name) and (p.parts[0] == "data" and not _skip(p.parts[1]) or p.parts[0] == "docs" and p.parts[1] in ("documente", "documente.db"))


def _picked(d: dict) -> tuple:
    name = str(d.get("name") or "")
    if not NAME_RE.fullmatch(name):
        raise BackupError("Nume de copie invalid.")
    pw = str(d.get("passphrase") or "") or cfg()["passphrase"]
    if not pw:
        raise BackupError("Scrie parola copiei.")
    return source(d), name, pw


def _sound(man: dict):
    if _newer(str(man.get("hub_version", ""))):
        raise BackupError(f"Copia e făcută cu Hub {man['hub_version']}, iar aici e {VERSION}. Actualizează întâi Hub-ul.")
    if not all(_safe(n) for n in man["files"]) or not {"data/config.json", "data/users.json", "docs/documente.db"} <= set(man["files"]):
        raise BackupError("Copia nu conține datele așteptate.")
    if "admin" not in man["accounts"].values():
        raise BackupError("Copia nu conține niciun cont de administrator.")


def inspect(d: dict) -> dict:
    src, name, pw = _picked(d)
    try:
        with winfiles.connected(**_net(src)), _open(Path(src["dest"]) / name, pw) as (_, man):
            _sound(man)
            return {**{k: man[k] for k in ("hub_version", "host", "created", "accounts", "chats", "docs")}, "size": sum(s for s, _ in man["files"].values())}
    except OSError as e:
        raise BackupError(_why(e, src["dest"])) from None


def start_restore(d: dict, user: str, ip: str = ""):
    src, name, pw = _picked(d)
    inspect(d)                                       # parola greșită sau copia nepotrivită se văd imediat
    _begin("restaurare")
    entry = {**_entry("restaurare", "manual", user), "file": name, "ip": ip}
    threading.Thread(target=_job, args=(entry, lambda e: _restore(src, name, pw)), daemon=True, name="restaurare").start()


def _rm(p: Path):
    if p.is_dir():
        shutil.rmtree(p)
    else:
        p.unlink(missing_ok=True)


def _move(a: Path, b: Path):
    """Redenumire cu răbdare: pe Windows, un fișier deschis undeva (o descărcare, antivirusul) o blochează câteva clipe."""
    end = time.time() + 20
    b.parent.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            return os.rename(a, b)
        except PermissionError:
            if time.time() > end:
                raise
            time.sleep(0.25)


def _sync(p: Path, data: bytes):
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def _stage(src: dict, name: str, pw: str) -> dict:
    """Despachetează și verifică totul în _restaurare, lângă datele actuale. Întoarce {rădăcină: dosar pregătit}."""
    at = {"data": DATA_DIR / WORK / "data", "docs": docs.ROOT / WORK / "docs"}
    for p in at.values():
        shutil.rmtree(p.parent, ignore_errors=True)
    with winfiles.connected(**_net(src)), _open(Path(src["dest"]) / name, pw) as (z, man):
        _sound(man)
        need = {"data": 0, "docs": 0}
        for n, (size, _) in man["files"].items():
            need[n.split("/")[0]] += size
        for k, root in (("data", DATA_DIR), ("docs", docs.ROOT)):
            want = (sum(need.values()) if _same(DATA_DIR, docs.ROOT) else need[k]) + SPARE
            if shutil.disk_usage(root).free < want:
                raise BackupError(f"Nu e destul loc pe discul cu {root}: trebuie {want / GB:.1f} GB liberi.")
        tick = _ticker("Citesc și verific copia", sum(need.values()))
        for n, want in man["files"].items():
            root, _, rel = n.partition("/")
            to = at[root] / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            with open(to, "xb") as f:
                _pull(z, n, want, tick, f)
    _check_db(at["docs"] / "documente.db")
    (at["docs"] / "documente" / "_primire").mkdir(parents=True, exist_ok=True)
    return at


def _same(a: Path, b: Path) -> bool:
    return os.stat(a).st_dev == os.stat(b).st_dev


def _adapt(data: Path):
    """Setările și conturile din copie, potrivite cu serverul de acum: adresa și dosarele lui, secretele criptate cu cheia lui."""
    conf, users = (json.loads((data / n).read_text(encoding="utf-8")) for n in ("config.json", "users.json"))
    if not isinstance(conf, dict) or not isinstance(users, dict) or not any(isinstance(u, dict) and u.get("role") == "admin" for u in users.values()):
        raise BackupError("Setările sau conturile din copie sunt stricate.")
    conf = {k: v for k, v in conf.items() if k not in KEEP}
    conf.update({k: CONFIG[k] for k in KEEP if k in CONFIG})
    mine = cfg()
    if mine["dest"] and mine["passphrase"]:          # copiile deja configurate aici merg mai departe la fel
        conf["backup"] = mine
    _sync(data / "config.json", _dump(secretbox.config_for_disk(conf)))
    _sync(data / "users.json", _dump(secretbox.users_for_disk(users)))
    if (data / "audit.log").exists():                # jurnalul de aici continuă; cel din copie stă lângă el
        os.replace(data / "audit.log", data / "audit_din_copie.log")


def _plan(at: dict) -> list:
    """Ce se schimbă cu ce: exact ce ar intra într-o copie. Conversațiile de aici care nu sunt în copie nu rămân amestecate cu cele din ea."""
    ops = []
    for root, new in ((DATA_DIR, at["data"]), (docs.ROOT, at["docs"])):
        mine = (lambda n: not _skip(n) and n != "audit.log") if new is at["data"] else _is_docs
        names = {p.name for p in root.iterdir() if mine(p.name)} | {p.name for p in new.iterdir()}
        ops += [{"cur": str(root / n), "old": str(root / ASIDE / n), "new": str(new / n), "had": (root / n).exists(), "has": (new / n).exists()}
                for n in sorted(names)]
    return ops


def _undo(op: dict):
    cur, old, new = Path(op["cur"]), Path(op["old"]), Path(op["new"])
    if not cur.parent.is_dir():
        raise OSError(f"{cur.parent} nu e disponibil")
    if op["had"]:
        if old.exists():
            _rm(cur)
            _move(old, cur)
    elif op["has"] and not new.exists():
        _rm(cur)


def _rollback(ops: list):
    left = []
    for op in reversed(ops):
        try:
            _undo(op)
        except OSError:
            traceback.print_exc()
            left.insert(0, op)
    if left:
        _sync(JOURNAL, _dump(left))
        raise BackupError("Restaurarea a eșuat și revenirea la datele dinainte nu e completă. Repornește Hub-ul ca să o termine; datele vechi sunt în "
                          f"dosarul {ASIDE}.")
    JOURNAL.unlink(missing_ok=True)


def _quiet():
    """Oprește cererile noi și așteaptă să se termine tot ce scrie în date."""
    gate["closed"] = "Se restaurează o copie de siguranță. Hub-ul revine în câteva minute."
    time.sleep(0.5)
    _wait(lambda: gate["active"] > 0)
    docs.closed = gate["closed"]
    jobs.drop_all()
    for p in list(attach._procs.values()):
        p.kill()
    _wait(lambda: attach._procs)


def _wait(busy):
    end = time.time() + 45
    while busy():
        if time.time() > end:
            raise BackupError("Hub-ul e folosit chiar acum (se încarcă fișiere). Datele nu s-au schimbat; încearcă după ce termină colegii.")
        time.sleep(0.2)


def _restore(src: dict, name: str, pw: str):
    if docs.check():
        raise BackupError(docs.problem or docs.closed)
    roots = {DATA_DIR, docs.ROOT}
    try:
        try:
            at = _stage(src, name, pw)
        except OSError as e:
            raise BackupError(_why(e, src["dest"])) from None
        _say("Înlocuiesc datele")
        _quiet()
        _adapt(at["data"])                           # abia acum: setările schimbate în timpul citirii copiei contează și ele
        for r in roots:
            if (r / ASIDE).exists():
                shutil.rmtree(r / ASIDE)
        ops = _plan(at)
        with conf_mod._lock:
            _sync(JOURNAL, _dump(ops))
            try:
                for op in ops:
                    if op["had"]:
                        _move(Path(op["cur"]), Path(op["old"]))
                    if op["has"]:
                        _move(Path(op["new"]), Path(op["cur"]))
                JOURNAL.unlink()                     # de aici datele noi sunt cele bune
            except OSError as e:
                _rollback(ops)
                raise BackupError(f"Datele nu au putut fi înlocuite; au rămas cele dinainte. Motiv: {e}") from None
        reload_config()
        auth.clear_sessions()
        for fn in after_restore:
            try:
                fn()
            except Exception:  # noqa: BLE001 — datele sunt deja restaurate; certificatul se reface la repornire
                traceback.print_exc()
    finally:
        for r in roots:
            shutil.rmtree(r / WORK, ignore_errors=True)
        docs._ready.clear()
        docs.closed = _pending()
        docs.check()
        docindex._last.update(ready=False)
        docindex.recheck()
        gate["closed"] = ""


def reload_config():
    new = load_config()
    for k in [k for k in CONFIG if k not in new]:
        CONFIG.pop(k)
    CONFIG.update(new)


def _pending() -> str:
    return "O restaurare întreruptă nu s-a putut anula complet. Verifică discul documentelor și repornește Hub-ul." if JOURNAL.exists() else ""


def recover():
    """La pornire: o restaurare întreruptă de oprirea serverului se anulează, iar o copie întreruptă apare ca eșuată."""
    if JOURNAL.exists():
        try:
            _rollback(json.loads(JOURNAL.read_text(encoding="utf-8")))
        except ValueError as e:                      # include jurnalul stricat
            print("Restaurare întreruptă:", e)
        reload_config()
        docs.closed = _pending()
    if DATA_DIR.is_dir() and not JOURNAL.exists():
        for r in {DATA_DIR, docs.ROOT}:
            shutil.rmtree(r / WORK, ignore_errors=True)
    if any(x.get("status") == "running" for x in history()):
        update_json(HISTORY_FILE, [], lambda h: [{**x, "status": "error", "error": "Întreruptă: Hub-ul sau serverul s-a oprit între timp."
                                                  + (" Au rămas datele dinainte." if x.get("kind") == "restaurare" else "")}
                                                 if x.get("status") == "running" else x for x in h])


def delete_aside():
    _begin("ștergere")
    try:
        for r in {DATA_DIR, docs.ROOT}:
            if (r / ASIDE).exists():
                shutil.rmtree(r / ASIDE)
    except OSError as e:
        raise BackupError(f"Nu am putut șterge tot: {e}") from None
    finally:
        _end()


# ============================================================ planificator
def due(now: datetime) -> bool:
    """Mai e de făcut copia zilei? O oră la care serverul era oprit se recuperează; un eșec se reia de cel mult două ori, din oră în oră."""
    c = cfg()
    if not c["enabled"]:
        return False
    slot = now.replace(hour=int(c["time"][:2]), minute=int(c["time"][3:]), second=0, microsecond=0)
    if slot > now:
        slot -= timedelta(days=1)
    if slot.timestamp() < c["changed"]:
        return False
    since = [h for h in history() if h.get("kind") == "copie" and h["ts"] >= slot.timestamp()]
    tries = [h for h in since if h["trigger"] == "programat"]
    return not any(h["status"] == "ok" for h in since) and len(tries) < RETRIES and (not tries or now.timestamp() - tries[0]["ts"] >= RETRY_AFTER)


def start_scheduler():
    def loop():
        time.sleep(120)                              # după pornirea serverului, discurile și rețeaua au nevoie de timp
        while True:
            try:
                if due(datetime.now()) and not _state["running"]:
                    run()
            except Exception:  # noqa: BLE001 — planificatorul nu are voie să moară
                traceback.print_exc()
            time.sleep(20)
    threading.Thread(target=loop, daemon=True, name="copii").start()
