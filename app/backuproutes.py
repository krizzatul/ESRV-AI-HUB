"""Rute: copia de siguranță (doar administratori)."""
from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from . import auth, backup
from .auth import audit, require_admin
from .web import _body, _err

router = APIRouter()
STATE_PATH = "/api/admin/backup"


async def _do(fn, *a):
    try:
        return await run_in_threadpool(fn, *a)
    except backup.BackupError as e:
        _err(e)


def _code(s: dict, d: dict, what: str):
    if not auth.verify_code(s["user"], str(d.get("code", "")), force=s["external"]):
        audit(s["user"], what, "cod 2FA greșit", s["ip_now"], ok=False)
        _err(ValueError("Cod 2FA greșit."), 403)


@router.get(STATE_PATH)
def api_backup(s=Depends(require_admin)):
    return backup.status()


@router.post(STATE_PATH)
async def api_backup_save(request: Request, s=Depends(require_admin)):
    """Cine alege destinația și parola poate citi apoi toate datele, deci se confirmă ca o schimbare de cont."""
    d = await _body(request)
    _code(s, d, "setări copie de siguranță")
    c = await _do(backup.save_cfg, d)
    audit(s["user"], "setări copie de siguranță", f"{'zilnic la ' + c['time'] if c['enabled'] else 'oprită'}, {c['keep']} copii, {c['dest']}"
          + (", parolă nouă" if d.get("passphrase") else ""), s["ip_now"])
    return {"ok": True}


@router.post(STATE_PATH + "/run")
async def api_backup_run(s=Depends(require_admin)):
    await _do(backup.start, s["user"])
    return {"ok": True}


@router.post(STATE_PATH + "/copies")
async def api_backup_copies(request: Request, s=Depends(require_admin)):
    return await _do(backup.copies, await _body(request))


@router.post(STATE_PATH + "/browse")
async def api_backup_browse(request: Request, s=Depends(require_admin)):
    d = await _body(request)
    r = await _do(backup.browse, d)
    if d.get("new"):
        audit(s["user"], "dosar nou pe server", r["path"], s["ip_now"])
    return r


@router.post(STATE_PATH + "/inspect")
async def api_backup_inspect(request: Request, s=Depends(require_admin)):
    return await _do(backup.inspect, await _body(request))


@router.post(STATE_PATH + "/restore")
async def api_backup_restore(request: Request, s=Depends(require_admin)):
    d = await _body(request)
    _code(s, d, "restaurare")
    await _do(backup.start_restore, d, s["user"], s["ip_now"])
    audit(s["user"], "restaurare pornită", str(d.get("name", "")), s["ip_now"])
    return {"ok": True}


@router.delete(STATE_PATH + "/aside")
async def api_backup_aside(s=Depends(require_admin)):
    await _do(backup.delete_aside)
    audit(s["user"], "date dinainte de restaurare șterse", "", s["ip_now"])
    return {"ok": True}
