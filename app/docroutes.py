"""Rute: documente (colecții, dosare, încărcare, căutare)."""
import hashlib
import secrets
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from . import archive, attach, auth, docindex, docs, docsearch
from .auth import audit, require_user
from .web import _body, _err, sent_name

router = APIRouter()
UPLOAD_PATH = "/api/docs/upload"
# tipurile pe care browserul le afișează fără să ruleze ceva; restul (inclusiv HTML) doar se descarcă
INLINE = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def _do(fn, *a):
    try:
        return fn(*a)
    except docs.NotFound as e:
        _err(e, 404)
    except docs.Forbidden as e:
        _err(e, 403)
    except docs.DocError as e:
        _err(e)


def _state() -> dict:
    return {"doc": dict(docindex.progress), "waiting": docindex.waiting["why"]}


def _old_parts(folder):
    """Fișierele rămase de la încărcări întrerupte (nu și norii de puncte în lucru)."""
    for old in folder.iterdir():
        if old.is_file() and not old.name.startswith("nor_") and time.time() - old.stat().st_mtime > 6 * 3600:
            old.unlink(missing_ok=True)


@router.get("/api/docs/collections")
def api_collections(s=Depends(require_user)):
    return {"collections": _do(docs.collections, s["user"]), "state": _state()}


@router.get("/api/docs/people")
def api_people(s=Depends(require_user)):
    """Numele colegilor, pentru a le da drepturi pe o colecție."""
    return [{"user": u, "name": v.get("name", "")} for u, v in sorted(auth.get_users().items()) if u != s["user"]]


@router.post("/api/docs/collections")
async def api_collection_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    cid = await run_in_threadpool(_do, docs.save_collection, s["user"], d)
    acc = d.get("access")
    audit(s["user"], "colecție modificată" if d.get("id") else "colecție nouă",
          str(d.get("name", "")) + (" · drepturi: " + (", ".join(f"{u}={lv}" for u, lv in acc.items() if lv) or "doar proprietarul")
                                     if isinstance(acc, dict) else ""), s["ip_now"])
    return {"id": cid}


@router.delete("/api/docs/collections/{cid}")
def api_collection_delete(cid: str, s=Depends(require_user)):
    name = _do(docs.delete_collection, s["user"], cid)
    audit(s["user"], "colecție ștearsă", name, s["ip_now"])
    return {"ok": True}


@router.get("/api/docs/collections/{cid}")
def api_listing(cid: str, s=Depends(require_user)):
    return {**_do(docs.listing, s["user"], cid), "state": _state()}


@router.post("/api/docs/collections/{cid}/folder")
async def api_folder(cid: str, request: Request, s=Depends(require_user)):
    d = await _body(request)
    path = str(d.get("path", ""))
    if d.get("action") == "delete":
        n = await run_in_threadpool(_do, docs.delete_folder, s["user"], cid, path)
        audit(s["user"], "dosar șters", f"{path} ({n} documente)", s["ip_now"])
        return {"deleted": n}
    return {"path": await run_in_threadpool(_do, docs.add_folder, s["user"], cid, path)}


@router.post(UPLOAD_PATH)
async def api_upload(request: Request, cid: str, name: str = "", folder: str = "", s=Depends(require_user)):
    """Corpul cererii e chiar fișierul. Se scrie pe disc pe măsură ce sosește, cu limita verificată pe parcurs."""
    folder, name = sent_name(request, folder, "x-dosar"), sent_name(request, name)
    folder, name, ext = await run_in_threadpool(_do, docs.check_upload, s["user"], cid, folder, name)
    tmp_dir = docs.FILES_DIR / "_primire"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    _old_parts(tmp_dir)
    tmp, h, size = tmp_dir / secrets.token_hex(8), hashlib.sha256(), 0
    try:
        with open(tmp, "wb") as f:
            async for part in request.stream():
                size += len(part)
                if size > docs.MAX_FILE:
                    _err(ValueError(f"„{name}” depășește {docs.MAX_FILE // 1024 ** 2} MB."), 413)
                h.update(part)
                await run_in_threadpool(f.write, part)
        r = await run_in_threadpool(_do, docs.add_document, s["user"], cid, folder, name, ext, tmp, h.hexdigest())
    finally:
        tmp.unlink(missing_ok=True)
    audit(s["user"], "document încărcat", f"{folder + '/' if folder else ''}{name}", s["ip_now"])
    docindex.wake()
    return r


@router.post("/api/docs/document/{did}")
async def api_doc_update(did: str, request: Request, s=Depends(require_user)):
    d = await _body(request)
    r = await run_in_threadpool(_do, docs.update_document, s["user"], did, d)
    audit(s["user"], "document modificat", r["name"] + (" (reluat)" if d.get("again") else " (versiune veche)" if d.get("old") else ""), s["ip_now"])
    docindex.wake()
    return {"ok": True}


@router.delete("/api/docs/document/{did}")
def api_doc_delete(did: str, s=Depends(require_user)):
    audit(s["user"], "document șters", _do(docs.delete_document, s["user"], did), s["ip_now"])
    return {"ok": True}


@router.get("/api/docs/document/{did}/file")
def api_doc_file(did: str, s=Depends(require_user)):
    p, name, ext = _do(docs.document_file, s["user"], did)
    return FileResponse(p, media_type=INLINE.get(ext, "application/octet-stream"), filename=name,
                        content_disposition_type="inline" if ext in INLINE else "attachment")


@router.get("/api/docs/document/{did}/text")
def api_doc_text(did: str, s=Depends(require_user)):
    return _do(docs.document_text, s["user"], did)


@router.post("/api/docs/search")
async def api_search(request: Request, s=Depends(require_user)):
    d = await _body(request)
    cids = d.get("collections") if isinstance(d.get("collections"), list) else []
    return await run_in_threadpool(_do, docsearch.search, s["user"], cids, str(d.get("q", ""))[:2000], 15)


# ============================================================ fișiere atașate în chat
ATTACH_PATH = "/api/attach"


ARCHIVE_PATH = ATTACH_PATH + "/arhiva"


async def _receive(request: Request, name: str, s: dict, check, add):
    """Corpul cererii e fișierul: se scrie pe disc pe măsură ce sosește, cu limita verificată pe parcurs."""
    cl = request.headers.get("content-length", "")
    name, ext, limit = await run_in_threadpool(_do, check, sent_name(request, name), int(cl) if cl.isdigit() else 0)
    tmp_dir = docs.FILES_DIR / "_primire"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    _old_parts(tmp_dir)
    tmp, size = tmp_dir / secrets.token_hex(8), 0
    try:
        with open(tmp, "wb") as f:
            async for part in request.stream():
                size += len(part)
                if size > limit:
                    _err(ValueError(f"„{name}” e prea mare."), 413)
                await run_in_threadpool(f.write, part)
        return await run_in_threadpool(_do, add, s["user"], name, ext, tmp)
    finally:
        tmp.unlink(missing_ok=True)


@router.post(ATTACH_PATH)
async def api_attach(request: Request, name: str = "", s=Depends(require_user)):
    r = await _receive(request, name, s, attach.check, attach.add)
    audit(s["user"], "fișier atașat în chat", r["name"], s["ip_now"])
    return r


@router.post(ARCHIVE_PATH)
async def api_archive(request: Request, name: str = "", s=Depends(require_user)):
    """Desface arhiva și întoarce cuprinsul; nimic nu e atașat până nu se alege."""
    return await _receive(request, name, s, archive.check, archive.open_)


@router.post(ARCHIVE_PATH + "/{aid}")
async def api_archive_take(aid: str, request: Request, s=Depends(require_user)):
    d = await _body(request)
    out = await run_in_threadpool(_do, archive.take, s["user"], aid, d.get("pick"))
    audit(s["user"], "fișiere atașate din arhivă", ", ".join(x["name"] for x in out if "id" in x)[:400], s["ip_now"])
    return {"files": out}


@router.delete(ARCHIVE_PATH + "/{aid}")
def api_archive_drop(aid: str, s=Depends(require_user)):
    _do(archive.drop, s["user"], aid)
    return {"ok": True}


@router.get("/api/attach/{aid}")
def api_attach_state(aid: str, full: int = 0, s=Depends(require_user)):
    return _do(attach.view, s["user"], aid, bool(full))


@router.get("/api/attach/{aid}/image/{n}")
def api_attach_image(aid: str, n: int, s=Depends(require_user)):
    return FileResponse(_do(attach.image, s["user"], aid, n), media_type="image/jpeg")


@router.get("/api/attach/{aid}/file")
def api_attach_file(aid: str, s=Depends(require_user)):
    p, name = _do(attach.original, s["user"], aid)
    return FileResponse(p, media_type="application/octet-stream", filename=name, content_disposition_type="attachment")


@router.get("/api/attach/{aid}/plan/{n}")
def api_attach_plan(aid: str, n: int, s=Depends(require_user)):
    p, name = _do(attach.plan, s["user"], aid, n)
    return FileResponse(p, media_type="application/octet-stream", filename=name, content_disposition_type="attachment")


@router.delete("/api/attach/{aid}")
def api_attach_delete(aid: str, s=Depends(require_user)):
    _do(attach.delete, s["user"], aid)
    return {"ok": True}
