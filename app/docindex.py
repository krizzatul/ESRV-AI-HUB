"""Procesarea documentelor încărcate, pe un singur fir: text → citirea scanărilor → fragmente → vectori.

Starea stă în bază, deci o repornire continuă de unde a rămas: paginile citite nu se mai citesc o dată. Un document care
oprește brusc Hub-ul de două ori e marcat cu eroare, ca să nu-l oprească la nesfârșit.
"""
import threading
import time
import traceback

from . import docs, doctext, ollama
from .config import CONFIG
from .docs import db

BATCH = 24
MAX_ATTEMPTS = 2
_wake = threading.Event()
_started = threading.Lock()
_thread: threading.Thread | None = None
progress: dict = {}           # {"id", "step", "done", "total"} pentru documentul în lucru
waiting = {"why": ""}         # de ce stă coada (Ollama oprit, model lipsă)


class Gone(Exception):
    """Documentul a fost șters între timp."""


class Wait(Exception):
    """Lipsește ceva trecător (Ollama, modelul); documentul rămâne la rând."""


def embed_model() -> str:
    want = CONFIG.get("embed_model") or "bge-m3"
    name = ollama.installed(want)
    if not name:
        raise Wait(f"modelul de căutare „{want}” nu e descărcat (Server Manager → eSurvey AI Hub → Modele)")
    return name


def embed(model: str, texts: list):
    """Vectori normalizați (float32), câte un rând pe text."""
    import numpy as np
    d = ollama.api("/api/embed", {"model": model, "input": texts, "truncate": True, "keep_alive": CONFIG.get("keep_alive", "30m")}, timeout=600)
    v = np.asarray(d.get("embeddings") or [], dtype=np.float32)
    if v.ndim != 2 or len(v) != len(texts):
        raise ollama.OllamaError("Modelul de căutare a dat un răspuns incomplet.")
    n = np.linalg.norm(v, axis=1, keepdims=True)
    return v / np.where(n == 0, 1, n)


def _set(did: str, **k):
    with db() as con:
        cur = con.execute(f"UPDATE documente SET {', '.join(f'{c} = ?' for c in k)} WHERE id = ?", (*k.values(), did))  # noqa: S608 — nume fixe
        if not cur.rowcount:
            raise Gone


def _step(did: str, step: str, done: int = 0, total: int = 0):
    progress.clear()
    progress.update(id=did, step=step, done=done, total=total)


def _alive(did: str):
    with db() as con:
        if not con.execute("SELECT 1 FROM documente WHERE id = ?", (did,)).fetchone():
            raise Gone


def _read_page(src, n: int, model: str) -> str:
    img = src.image(n)
    for k in range(3):
        try:
            return doctext.ocr(img, model)
        except doctext.NoText:                                        # pagina rămâne fără text; restul documentului se citește
            return ""
        except ollama.OllamaError as e:
            if k == 2:
                raise Wait(f"citirea paginii {n} a eșuat: {e}") from None
            time.sleep(5 * (k + 1))
    return ""


def _extract(d) -> tuple:
    """Scrie paginile în bază. Întoarce (pagini, pagini scanate rămase necitite)."""
    did, path = d["id"], docs.file_path(d["cid"], d["id"], d["ext"])
    if not path.is_file():
        raise doctext.TextError("Fișierul nu mai e pe disc.")
    with db() as con:
        have = {r["page"] for r in con.execute("SELECT page FROM pagini WHERE did = ?", (did,))}

    def put(n, t, ocr=""):
        _alive(did)
        with db() as con:
            con.execute("INSERT OR REPLACE INTO pagini VALUES (?, ?, ?, ?)", (did, n, t, ocr))
            # s-a avansat o pagină: repornirile Hub-ului în timpul unui document lung nu se adună ca eșecuri
            con.execute("UPDATE documente SET attempts = 0 WHERE id = ?", (did,))

    if d["ext"] not in docs.IMG_EXT | {".pdf"}:
        _step(did, "Citesc textul")
        put(0, doctext.simple_text(path))
        return 1, 0
    src = doctext.Pdf(path) if d["ext"] == ".pdf" else doctext.Picture(path)
    try:
        scans = []
        for n in range(1, src.pages + 1):
            if n in have:
                continue
            if n % 20 == 1:
                _step(did, "Citesc textul", n - 1, src.pages)
            t, need = src.text(n)
            if need:
                scans.append((n, t))
            else:
                put(n, t)
        model = doctext.ocr_model() if scans else ""
        if scans and not model:                                       # păstrăm ce are text; scanările se reiau când apare modelul
            return src.pages, len(scans)
        for i, (n, t) in enumerate(scans):
            _step(did, "Citesc paginile scanate", i, len(scans))
            _alive(did)
            put(n, _read_page(src, n, model) or t, model)
        return src.pages, 0
    finally:
        src.close()


def process(d):
    did = d["id"]
    if d["attempts"] >= MAX_ATTEMPTS:
        _set(did, status="eroare", note="Procesarea acestui fișier a oprit Hub-ul de două ori. Salvează-l din nou (ex. „Print to PDF”) și încarcă-l iar.")
        return
    model = embed_model()                                             # înainte de muncă: fără el nu are rost să începem
    _set(did, status="procesare", attempts=d["attempts"] + 1)
    pages, unread = (d["pages"], 0) if d["extracted"] else _extract(d)
    with db() as con:
        rows = con.execute("SELECT page, text FROM pagini WHERE did = ? ORDER BY page", (did,)).fetchall()
    parts = doctext.chunks([(r["page"] or None, r["text"]) for r in rows])
    note = ""
    if unread:
        want = CONFIG.get("ocr_model") or ""
        note = (f"{unread} {'pagină scanată necitită' if unread == 1 else 'pagini scanate necitite'}; se citesc singure după ce descarci modelul „{want}”"
                if want else f"{unread} pagini scanate necitite (citirea scanărilor e oprită din Administrare)")
    if not parts:
        _set(did, status="eroare", note=note or "Nu am găsit text în document.", retry=int(bool(unread)), pages=pages, attempts=0)
        return
    vecs = []
    title = d["name"].rsplit(".", 1)[0]
    for i in range(0, len(parts), BATCH):
        _step(did, "Pregătesc căutarea", i, len(parts))
        _alive(did)
        vecs += list(embed(model, [f"{title}{', ' + p['label'] if p['label'] else ''}\n{p['text']}" for p in parts[i:i + BATCH]]))
    head = " ".join(doctext.tokens(title))
    with db() as con:                                                 # totul sau nimic: căutarea nu vede un document pe jumătate
        if not con.execute("SELECT 1 FROM documente WHERE id = ?", (did,)).fetchone():
            raise Gone
        con.execute("DELETE FROM fragmente WHERE did = ?", (did,))
        for p, v in zip(parts, vecs):
            rid = con.execute("INSERT INTO fragmente (did, page, label, art, text, vec) VALUES (?, ?, ?, ?, ?, ?)",
                              (did, p["page"], p["label"], p["art"], p["text"], v.tobytes())).lastrowid
            con.execute("INSERT INTO cuvinte (rowid, t) VALUES (?, ?)", (rid, head + " " + " ".join(doctext.tokens(p["text"]))))
        con.execute("UPDATE documente SET status = 'gata', note = ?, pages = ?, chunks = ?, retry = ?, attempts = 0, extracted = ?, "
                    "model = ? WHERE id = ?", (note, pages, len(parts), int(bool(unread)), int(not unread), model, did))
        docs._bump(con, d["cid"])


def _requeue():
    """Documentele de reluat: scanări necitite, dacă a apărut modelul, și cele indexate cu alt model de căutare."""
    with db() as con:
        retry = con.execute("SELECT count(*) n FROM documente WHERE retry = 1").fetchone()["n"]
    if retry and doctext.ocr_model():
        with db() as con:
            con.execute("UPDATE documente SET status = 'asteptare', retry = 0 WHERE retry = 1 AND status IN ('gata', 'eroare')")
    model = ollama.installed(CONFIG.get("embed_model") or "bge-m3")
    if model:
        with db() as con:
            con.execute("UPDATE documente SET status = 'asteptare' WHERE status = 'gata' AND model <> ?", (model,))


def run_pending() -> str:
    """Procesează tot ce e la rând. Întoarce motivul pentru care coada așteaptă, sau „”."""
    while True:
        with db() as con:
            d = con.execute("SELECT * FROM documente WHERE status = 'asteptare' ORDER BY created LIMIT 1").fetchone()
        if not d:
            return ""
        try:
            process(d)
        except Gone:
            pass
        except (Wait, ollama.OllamaError) as e:
            try:
                _set(d["id"], status="asteptare", attempts=0)
            except Gone:
                pass
            return str(e)
        except doctext.TextError as e:
            _fail(d, str(e))
        except Exception as e:  # noqa: BLE001 — un document cu probleme nu oprește coada
            traceback.print_exc()
            _fail(d, f"Eroare la procesare: {str(e)[:200] or type(e).__name__}")
        finally:
            progress.clear()


def _fail(d, note: str):
    try:
        _set(d["id"], status="eroare", note=note, attempts=0)
    except Gone:
        pass


_last = {"requeue": 0.0, "ready": False}


def _prepare() -> bool:
    """Dosarul documentelor e bun? O singură dată: ce era în lucru la oprire se pune din nou la rând."""
    if _last["ready"]:
        return True
    waiting["why"] = docs.check()
    if waiting["why"]:
        return False
    with db() as con:             # „attempts” ține minte încercarea întreruptă
        con.execute("UPDATE documente SET status = 'asteptare' WHERE status = 'procesare'")
    _last["ready"] = True
    return True


def _loop():
    while True:
        try:
            if not _prepare():
                _wake.wait(60)
                _wake.clear()
                continue
            if time.time() - _last["requeue"] > 600:
                _last["requeue"] = time.time()
                _requeue()
            waiting["why"] = run_pending()
        except Exception as e:  # noqa: BLE001 — firul nu are voie să moară
            traceback.print_exc()
            waiting["why"] = f"eroare: {str(e)[:200]}"
        _wake.wait(60)
        _wake.clear()


def start():
    global _thread
    with _started:
        if _thread is None:
            _prepare()
            _thread = threading.Thread(target=_loop, daemon=True, name="documente")
            _thread.start()


def wake():
    _wake.set()


def recheck():
    """După schimbarea modelelor: verifică imediat ce e de reluat."""
    _last["requeue"] = 0.0
    _wake.set()
