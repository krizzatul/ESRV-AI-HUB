"""Documentele firmei: colecții, dosare, fișiere și drepturi (baza documente.db și dosarul documente, în data sau docs_dir).

Drepturi pe colecție: proprietarul și administratorii o gestionează; ceilalți primesc „citire” sau „scriere” (pot adăuga
documente), individual sau pentru toți („*”). Orice funcție care primește un utilizator verifică dreptul aici, nu în rute.
Colecția fără drept de citire apare ca inexistentă.
"""
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from . import auth
from .config import CONFIG, DATA_DIR, write_json

ROOT = Path(CONFIG.get("docs_dir") or DATA_DIR)
DB_FILE = ROOT / "documente.db"
FILES_DIR = ROOT / "documente"
STATE_FILE = DATA_DIR / "stare_documente.json"      # pentru Server Manager: se poate lucra în dosarul ales?
problem = ""                                        # de ce nu sunt disponibile documentele (ex. discul lipsește)
closed = ""                                         # cât se restaurează o copie, nimeni nu atinge baza
MAX_FILE = 200 * 1024 * 1024
MIN_FREE = 2 * 1024 ** 3
IMG_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
EXT = {".pdf", ".docx", ".txt", ".md", ".csv", ".rtf", ".html", ".htm"} | IMG_EXT
RIGHTS = {"citire": 1, "scriere": 2}
MANAGE = 3
_ID_RE = re.compile(r"[0-9a-f]{12}")
_BAD = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')
_ready: set = set()
_init_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS colectii (id TEXT PRIMARY KEY, name TEXT NOT NULL, descr TEXT NOT NULL DEFAULT '',
  owner TEXT NOT NULL, created REAL NOT NULL, rev INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS drepturi (cid TEXT NOT NULL REFERENCES colectii(id) ON DELETE CASCADE, user TEXT NOT NULL,
  level TEXT NOT NULL, PRIMARY KEY (cid, user));
CREATE TABLE IF NOT EXISTS dosare (cid TEXT NOT NULL REFERENCES colectii(id) ON DELETE CASCADE, path TEXT NOT NULL,
  PRIMARY KEY (cid, path));
CREATE TABLE IF NOT EXISTS documente (id TEXT PRIMARY KEY, cid TEXT NOT NULL REFERENCES colectii(id) ON DELETE CASCADE,
  folder TEXT NOT NULL DEFAULT '', name TEXT NOT NULL, ext TEXT NOT NULL, size INTEGER NOT NULL, sha TEXT NOT NULL,
  user TEXT NOT NULL, created REAL NOT NULL, status TEXT NOT NULL DEFAULT 'asteptare', note TEXT NOT NULL DEFAULT '',
  pages INTEGER NOT NULL DEFAULT 0, chunks INTEGER NOT NULL DEFAULT 0, old INTEGER NOT NULL DEFAULT 0,
  retry INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, extracted INTEGER NOT NULL DEFAULT 0,
  model TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS doc_cid ON documente(cid);
CREATE INDEX IF NOT EXISTS doc_status ON documente(status);
CREATE TABLE IF NOT EXISTS pagini (did TEXT NOT NULL REFERENCES documente(id) ON DELETE CASCADE, page INTEGER NOT NULL,
  text TEXT NOT NULL, ocr TEXT NOT NULL DEFAULT '', PRIMARY KEY (did, page));
CREATE TABLE IF NOT EXISTS fragmente (id INTEGER PRIMARY KEY, did TEXT NOT NULL REFERENCES documente(id) ON DELETE CASCADE,
  page INTEGER, label TEXT NOT NULL DEFAULT '', art REAL, text TEXT NOT NULL, vec BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS frag_did ON fragmente(did);
CREATE VIRTUAL TABLE IF NOT EXISTS cuvinte USING fts5(t, tokenize='unicode61');
CREATE TABLE IF NOT EXISTS atasamente (id TEXT PRIMARY KEY, user TEXT NOT NULL, name TEXT NOT NULL, ext TEXT NOT NULL,
  size INTEGER NOT NULL, created REAL NOT NULL, status TEXT NOT NULL DEFAULT 'asteptare', note TEXT NOT NULL DEFAULT '');
CREATE TRIGGER IF NOT EXISTS frag_del AFTER DELETE ON fragmente BEGIN DELETE FROM cuvinte WHERE rowid = old.id; END;
"""


class DocError(ValueError):
    pass


class NotFound(DocError):
    pass


class Forbidden(DocError):
    pass


@contextmanager
def db():
    """O conexiune pe operație; confirmă la ieșire, anulează la eroare."""
    if closed or problem:
        raise DocError(closed or problem)
    path = str(DB_FILE)
    con = sqlite3.connect(path, timeout=30)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA recursive_triggers = ON")
        if path not in _ready:
            with _init_lock:
                con.executescript(SCHEMA)
                _ready.add(path)
        with con:
            yield con
    finally:
        con.close()


def check() -> str:
    """Verifică dosarul documentelor (există, se poate scrie, baza se deschide). Nu îl creează: dacă lipsește discul,
    Hub-ul nu trebuie să o ia de la zero cu o bază goală. Restul Hub-ului merge și fără documente."""
    global problem
    if closed:
        return closed
    problem = ""
    try:
        if not ROOT.is_dir():
            raise OSError("dosarul nu există sau discul lipsește")
        FILES_DIR.mkdir(exist_ok=True)
        probe = FILES_DIR / ("_" + secrets.token_hex(4))
        probe.write_bytes(b"x")
        probe.unlink()
        with db() as con:
            con.execute("SELECT count(*) FROM documente").fetchone()
    except (OSError, sqlite3.Error) as e:
        problem = f"Documentele nu sunt disponibile acum ({ROOT}): {e}"
    try:
        write_json(STATE_FILE, {"dir": str(ROOT), "ok": not problem, "error": problem, "time": time.time()})
    except OSError:
        pass
    return problem


def _new_id() -> str:
    return secrets.token_hex(6)


def clean_name(name: str, what: str = "Numele", limit: int = 120) -> str:
    n = _BAD.sub(" ", str(name or ""))
    n = re.sub(r"\s+", " ", n).strip(" .")
    if not n:
        raise DocError(f"{what} lipsește sau nu e valid.")
    return n[:limit].strip(" .")


def clean_folder(path: str) -> str:
    """„2026/Tuzla” — cel mult 6 niveluri; e doar o etichetă în bază, nu un dosar pe disc."""
    parts = [p for p in str(path or "").replace("\\", "/").split("/") if p.strip(" .")]
    if len(parts) > 6:
        raise DocError("Dosarele pot avea cel mult 6 niveluri.")
    return "/".join(clean_name(p, "Numele dosarului", 60) for p in parts)


# ============================================================ drepturi
def _level(con, cid: str, user: str) -> int:
    c = con.execute("SELECT owner FROM colectii WHERE id = ?", (cid,)).fetchone()
    if not c:
        return 0
    if c["owner"] == user or auth.role_of(user) == "admin":
        return MANAGE
    rows = con.execute("SELECT level FROM drepturi WHERE cid = ? AND user IN (?, '*')", (cid, user)).fetchall()
    return max((RIGHTS.get(r["level"], 0) for r in rows), default=0)


def _need(con, cid: str, user: str, level: int):
    have = _level(con, cid, user) if _ID_RE.fullmatch(str(cid or "")) else 0
    if have < 1:
        raise NotFound("Colecția nu există sau nu ai acces la ea.")
    if have < level:
        raise Forbidden("Nu ai dreptul să adaugi sau să modifici documente în această colecție." if level == 2
                        else "Doar proprietarul colecției sau un administrator poate face asta.")


def _doc(con, did: str, user: str, level: int):
    d = con.execute("SELECT * FROM documente WHERE id = ?", (did,)).fetchone() if _ID_RE.fullmatch(str(did or "")) else None
    if not d:
        raise NotFound("Documentul nu există.")
    try:
        _need(con, d["cid"], user, level)
    except NotFound:
        raise NotFound("Documentul nu există.") from None
    return d


def readable(user: str, cids: list) -> list:
    """Doar colecțiile pe care utilizatorul le poate citi; una fără drept oprește cererea."""
    out = []
    with db() as con:
        for c in dict.fromkeys(str(x) for x in (cids or [])[:50]):
            _need(con, c, user, 1)
            out.append(c)
    return out


def _bump(con, cid: str):
    con.execute("UPDATE colectii SET rev = rev + 1 WHERE id = ?", (cid,))


# ============================================================ colecții
def collections(user: str) -> list[dict]:
    with db() as con:
        out = []
        for c in con.execute("SELECT * FROM colectii ORDER BY name COLLATE NOCASE").fetchall():
            lv = _level(con, c["id"], user)
            if not lv:
                continue
            n = con.execute("SELECT count(*) n, coalesce(sum(size), 0) size, coalesce(sum(status = 'gata'), 0) ready, "
                            "coalesce(sum(status = 'eroare'), 0) bad, coalesce(sum(status IN ('asteptare', 'procesare')), 0) work "
                            "FROM documente WHERE cid = ?", (c["id"],)).fetchone()
            acc = {r["user"]: r["level"] for r in con.execute("SELECT user, level FROM drepturi WHERE cid = ?", (c["id"],))}
            out.append({"id": c["id"], "name": c["name"], "descr": c["descr"], "owner": c["owner"], "docs": n["n"], "size": n["size"],
                        "ready": n["ready"], "errors": n["bad"], "working": n["work"], "can_write": lv >= 2, "can_manage": lv >= MANAGE,
                        "shared": bool(acc), "access": acc if lv >= MANAGE else {}})
        return out


def _clean_access(access, owner: str) -> dict:
    if not isinstance(access, dict):
        raise DocError("Drepturi invalide.")
    users, out = auth.get_users(), {}
    for u, lv in access.items():
        if not lv or u == owner:
            continue
        if lv not in RIGHTS or (u != "*" and u not in users):
            raise DocError("Drepturi invalide.")
        out[u] = lv
    return out


def save_collection(user: str, d: dict) -> str:
    name, descr = clean_name(d.get("name"), "Numele colecției", 80), str(d.get("descr") or "").strip()[:500]
    cid = d.get("id")
    with db() as con:
        if cid:
            _need(con, cid, user, MANAGE)
        if con.execute("SELECT 1 FROM colectii WHERE lower(name) = lower(?) AND id <> ? AND owner = ?", (name, cid or "", user)).fetchone():
            raise DocError("Ai deja o colecție cu acest nume.")
        if cid:
            owner = con.execute("SELECT owner FROM colectii WHERE id = ?", (cid,)).fetchone()["owner"]
            con.execute("UPDATE colectii SET name = ?, descr = ? WHERE id = ?", (name, descr, cid))
        else:
            cid, owner = _new_id(), user
            con.execute("INSERT INTO colectii (id, name, descr, owner, created) VALUES (?, ?, ?, ?, ?)", (cid, name, descr, user, time.time()))
        if "access" in d:
            acc = _clean_access(d["access"], owner)
            con.execute("DELETE FROM drepturi WHERE cid = ?", (cid,))
            con.executemany("INSERT INTO drepturi VALUES (?, ?, ?)", [(cid, u, lv) for u, lv in acc.items()])
    return cid


def delete_collection(user: str, cid: str) -> str:
    with db() as con:
        _need(con, cid, user, MANAGE)
        name = con.execute("SELECT name FROM colectii WHERE id = ?", (cid,)).fetchone()["name"]
        con.execute("DELETE FROM colectii WHERE id = ?", (cid,))
    shutil.rmtree(FILES_DIR / cid, ignore_errors=True)
    return name


def user_deleted(user: str, new_owner: str):
    """Contul șters nu mai are drepturi (un cont nou cu același nume nu le moștenește); colecțiile lui trec la administrator."""
    with db() as con:
        con.execute("DELETE FROM drepturi WHERE user = ?", (user,))
        con.execute("UPDATE colectii SET owner = ? WHERE owner = ?", (new_owner, user))


# ============================================================ dosare și documente
def listing(user: str, cid: str) -> dict:
    with db() as con:
        _need(con, cid, user, 1)
        rows = con.execute("SELECT id, folder, name, ext, size, user, created, status, note, pages, chunks, old FROM documente "
                           "WHERE cid = ? ORDER BY name COLLATE NOCASE, created DESC", (cid,)).fetchall()
        folders = {r["path"] for r in con.execute("SELECT path FROM dosare WHERE cid = ?", (cid,))}
    for p in {r["folder"] for r in rows} | folders:
        while p:                               # și dosarele părinte
            folders.add(p)
            p = p.rpartition("/")[0]
    return {"docs": [dict(r) for r in rows], "folders": sorted(folders, key=str.lower)}


def add_folder(user: str, cid: str, path: str) -> str:
    path = clean_folder(path)
    if not path:
        raise DocError("Scrie numele dosarului.")
    with db() as con:
        _need(con, cid, user, 2)
        con.execute("INSERT OR IGNORE INTO dosare VALUES (?, ?)", (cid, path))
    return path


def _in_folder(path: str) -> tuple:
    esc = path.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return path, esc + "/%"


def delete_folder(user: str, cid: str, path: str) -> int:
    path = clean_folder(path)
    if not path:
        raise DocError("Alege un dosar.")
    with db() as con:
        _need(con, cid, user, 2)
        docs = con.execute("SELECT id, ext FROM documente WHERE cid = ? AND (folder = ? OR folder LIKE ? ESCAPE '\\')",
                           (cid, *_in_folder(path))).fetchall()
        con.executemany("DELETE FROM documente WHERE id = ?", [(d["id"],) for d in docs])
        con.execute("DELETE FROM dosare WHERE cid = ? AND (path = ? OR path LIKE ? ESCAPE '\\')", (cid, *_in_folder(path)))
        _bump(con, cid)
    for d in docs:
        file_path(cid, d["id"], d["ext"]).unlink(missing_ok=True)
    return len(docs)


def file_path(cid: str, did: str, ext: str) -> Path:
    return FILES_DIR / cid / (did + ext)


def check_upload(user: str, cid: str, folder: str, name: str) -> tuple:
    """Înainte de a primi conținutul: drept, nume, tip, loc pe disc. Întoarce (dosar, nume, extensie)."""
    folder = clean_folder(folder)
    name = clean_name(name, "Numele fișierului", 160)
    ext = os.path.splitext(name)[1].lower()
    if ext == ".doc":
        raise DocError(f"„{name}” e în formatul vechi Word. Deschide-l și salvează-l ca .docx.")
    if ext not in EXT:
        raise DocError(f"„{name}”: tip neacceptat. Se pot încărca PDF, Word (.docx), text, RTF, HTML și imagini (JPG, PNG, TIF).")
    with db() as con:
        _need(con, cid, user, 2)
    if shutil.disk_usage(ROOT).free < MIN_FREE:
        raise DocError("Pe discul serverului sunt mai puțin de 2 GB liberi; nu mai primesc fișiere.")
    return folder, name, ext


def looks_right(path: Path, ext: str) -> bool:
    """Conținutul trebuie să corespundă extensiei (un .exe redenumit .pdf e refuzat)."""
    with open(path, "rb") as f:
        head = f.read(4096)
    if ext == ".pdf":
        return b"%PDF-" in head[:1024]
    if ext == ".docx":
        import zipfile
        try:
            with zipfile.ZipFile(path) as z:
                return "word/document.xml" in z.namelist()
        except (zipfile.BadZipFile, OSError):
            return False
    if ext in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".tif", ".tiff"):
        return head[:4] in (b"II*\0", b"MM\0*", b"II+\0", b"MM\0+")
    if ext == ".rtf":
        return head.lstrip().startswith(b"{\\rtf")
    return head[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\0" not in head          # text


def add_document(user: str, cid: str, folder: str, name: str, ext: str, tmp: Path, sha: str) -> dict:
    """Trece fișierul primit (tmp) în colecție. Același nume în același dosar = versiune nouă: cea veche rămâne, marcată."""
    size = tmp.stat().st_size
    if not size:
        raise DocError(f"„{name}” e gol.")
    if not looks_right(tmp, ext):
        raise DocError(f"„{name}”: conținutul nu e de tip {ext}. Fișierul e stricat sau are extensia greșită.")
    did = _new_id()
    target = file_path(cid, did, ext)
    with db() as con:
        _need(con, cid, user, 2)
        same = con.execute("SELECT name, folder FROM documente WHERE cid = ? AND sha = ?", (cid, sha)).fetchone()
        if same:
            raise DocError(f"„{name}” există deja în colecție" + (f" ca „{same['name']}”" if same["name"] != name else "")
                           + (f", în dosarul {same['folder']}" if same["folder"] != folder and same["folder"] else "") + ".")
        prev = con.execute("UPDATE documente SET old = 1 WHERE cid = ? AND folder = ? AND lower(name) = lower(?) AND old = 0",
                           (cid, folder, name)).rowcount
        if folder:
            con.execute("INSERT OR IGNORE INTO dosare VALUES (?, ?)", (cid, folder))
        con.execute("INSERT INTO documente (id, cid, folder, name, ext, size, sha, user, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (did, cid, folder, name, ext, size, sha, user, time.time()))
        if prev:
            _bump(con, cid)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp, target)
    return {"id": did, "name": name, "replaced": bool(prev)}


def delete_document(user: str, did: str) -> str:
    with db() as con:
        d = _doc(con, did, user, 2)
        con.execute("DELETE FROM documente WHERE id = ?", (did,))
        _bump(con, d["cid"])
    file_path(d["cid"], did, d["ext"]).unlink(missing_ok=True)
    return d["name"]


def update_document(user: str, did: str, ch: dict) -> dict:
    with db() as con:
        d = _doc(con, did, user, 2)
        if "old" in ch:
            con.execute("UPDATE documente SET old = ? WHERE id = ?", (int(ch["old"] is True), did))
        if "folder" in ch:
            f = clean_folder(ch["folder"])
            con.execute("UPDATE documente SET folder = ? WHERE id = ?", (f, did))
            if f:
                con.execute("INSERT OR IGNORE INTO dosare VALUES (?, ?)", (d["cid"], f))
        if ch.get("again") is True:            # reia citirea de la zero
            if d["status"] == "procesare":
                raise DocError("Documentul se procesează chiar acum.")
            con.execute("DELETE FROM pagini WHERE did = ?", (did,))
            con.execute("UPDATE documente SET status = 'asteptare', note = '', attempts = 0, retry = 0, extracted = 0 WHERE id = ?", (did,))
        _bump(con, d["cid"])
        return dict(con.execute("SELECT * FROM documente WHERE id = ?", (did,)).fetchone())


def document_file(user: str, did: str) -> tuple:
    with db() as con:
        d = _doc(con, did, user, 1)
    p = file_path(d["cid"], did, d["ext"])
    if not p.is_file():
        raise NotFound("Fișierul nu mai e pe disc.")
    return p, d["name"], d["ext"]


def document_text(user: str, did: str) -> dict:
    with db() as con:
        d = _doc(con, did, user, 1)
        pages = con.execute("SELECT page, text, ocr FROM pagini WHERE did = ? ORDER BY page", (did,)).fetchall()
    return {"name": d["name"], "pages": [{"page": p["page"], "text": p["text"], "ocr": bool(p["ocr"])} for p in pages[:400]],
            "more": max(0, len(pages) - 400)}
