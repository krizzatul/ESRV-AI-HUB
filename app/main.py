"""eSurvey AI Hub — platforma AI a firmei eSurvey GeoControl (topografie, cadastru, legislație, inginerie).

Rulează pe serverul BLADE, alături de Server Manager, și folosește modelele din Ollama. E gândit pentru rețeaua
locală a biroului, cu conturi proprii (parolă + 2FA), separate de conturile de administrare a serverului.
"""

import ipaddress
import json
import re
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import time
from pathlib import Path

import pyotp
from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import acte, actualizare, archive, attach, auth, backup, backuproutes, buletin, chats, docindex, docroutes, docs, docsearch, extras, fiscal, jobs, localitati, ollama, sabloane, secretbox, stampila, topo
from .auth import (SESSION_COOKIE, audit, client_ip, external, get_session, require_admin, require_user)
from .config import (BASE_DIR, CONFIG, CONFIG_FILE, DATA_DIR, DEFAULT_SYSTEM_PROMPT, STATIC_DIR, VERSION, load_config, read_json, resolve_path,
                     save_config)
from .web import _MB, BODY_LIMIT, LOGIN_LIMIT, READ, SCAN, _body, _err, read_body, sent_name

app = FastAPI(title="eSurvey AI Hub", docs_url=None, redoc_url=None, openapi_url=None)


def lan_ok(ip: str) -> bool:
    """Doar rețelele locale (a doua barieră, după firewall). Se verifică adresa conexiunii, nu antetele de proxy."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    nets = []
    for n in CONFIG.get("allowed_networks") or []:
        try:
            nets.append(ipaddress.ip_network(n, strict=False))
        except ValueError:
            pass
    return any(a in n for n in nets)


def refused(request: Request) -> JSONResponse | None:
    if not lan_ok(auth._peer(request)):
        return JSONResponse({"detail": "eSurvey AI Hub e accesibil doar din rețeaua locală a biroului."}, status_code=403)
    if external(request):
        dom, host = auth.public_domain(), request.headers.get("host", "").rsplit(":", 1)[0].lower()
        if not dom or host != dom or client_ip(request) == "?":
            return JSONResponse({"detail": "Accesul din internet la eSurvey AI Hub e oprit."}, status_code=403)
        if request.url.path in ("/ca.crt", "/api/health"):       # utile doar în birou și panoului
            return JSONResponse({"detail": "Not Found"}, status_code=404)
    return None


# cât se înlocuiesc datele la restaurare: panoul vede că Hub-ul trăiește, administratorul vede cum merge
OPEN_IN_RESTORE = {("GET", "/api/health"), ("GET", backuproutes.STATE_PATH)}


@app.exception_handler(secretbox.SecretError)
async def secret_failed(request: Request, e: secretbox.SecretError):
    return JSONResponse({"detail": str(e)}, status_code=503)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    cl = request.headers.get("content-length")
    if (no := refused(request)) is not None:
        return no
    limit = {docroutes.UPLOAD_PATH: docs.MAX_FILE, docroutes.ATTACH_PATH: attach.MAX_LIMIT,
             docroutes.ARCHIVE_PATH: archive.MAX_FILE, "/api/admin/stampila": stampila.MAX, ACT_PATH + "/fisier": ACT_FILE, ACT_PATH + "/arhiva": archive.MAX_FILE}.get(request.url.path, BODY_LIMIT)
    if request.method not in ("GET", "HEAD", "OPTIONS") and cl and cl.isdigit() and int(cl) > limit:
        resp = JSONResponse({"detail": f"Cererea depășește limita de {limit // _MB} MB."}, status_code=413)
    elif backup.gate["closed"] and request.url.path.startswith("/api/") and (request.method, request.url.path) not in OPEN_IN_RESTORE:
        resp = JSONResponse({"detail": backup.gate["closed"]}, status_code=503)
    else:
        backup.gate["active"] += 1
        try:
            resp = await call_next(request)
        finally:
            backup.gate["active"] -= 1
    h = resp.headers
    h["X-Frame-Options"] = "DENY"
    h["X-Content-Type-Options"] = "nosniff"
    h["Referrer-Policy"] = "no-referrer"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    h["Cross-Origin-Resource-Policy"] = "same-origin"
    h["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                    "script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; "
                                    "object-src 'none'")
    if CONFIG["secure_cookies"]:
        h["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api/"):
        h["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/static/") or request.url.path in ("/", "/login"):
        h.setdefault("Cache-Control", "no-cache")
    return resp


# Singurele rute care răspund fără autentificare; testul tests/test_securitate.py pică dacă apare una nouă.
PUBLIC_ROUTES = {("GET", "/"), ("GET", "/login"), ("GET", "/favicon.ico"), ("POST", "/api/login"),
                 ("GET", "/api/health"), ("GET", "/ca.crt")}


def route_audit() -> dict:
    from fastapi.routing import APIRoute
    from starlette.routing import Mount
    guards = {auth.require_user, auth.require_admin}
    unprotected = []
    for r in app.routes:
        if isinstance(r, Mount) and r.path == "/static":
            continue
        if not isinstance(r, APIRoute):        # ce nu știm verifica apare ca neprotejat, nu ca „OK”
            unprotected.append(f"? {type(r).__name__} {getattr(r, 'path', '')}")
            continue
        calls = {d.call for d in r.dependant.dependencies}
        for meth in r.methods:
            if not (calls & guards) and (meth, r.path) not in PUBLIC_ROUTES:
                unprotected.append(f"{meth} {r.path}")
    return {"unprotected": sorted(unprotected)}


# ============================ PAGINI ============================
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    if not get_session(request):
        return RedirectResponse("/login", status_code=302)
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if not external(request):
        return FileResponse(STATIC_DIR / "login.html")
    # din internet codul se cere de la început, pe aceeași pagină: nimeni nu află dacă a ghicit parola
    h = (STATIC_DIR / "login.html").read_text(encoding="utf-8")
    return HTMLResponse(h.replace('maxlength="7" hidden>', 'maxlength="7" required>'))


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(STATIC_DIR / "favicon.ico")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ============================ PUBLIC ============================
@app.get("/api/health")
def api_health():
    """Pentru Server Manager: Hub-ul răspunde și ce versiune are. Nu dă alte informații."""
    return {"app": "eSurvey AI Hub", "version": VERSION}


@app.get("/ca.crt")
def ca_cert():
    """Certificatul public al autorității interne a firmei (fără cheia privată), de instalat o dată pe fiecare
    calculator din birou; după aceea browserele acceptă Hub-ul fără avertisment."""
    from . import tlscert
    if not tlscert.CA_CRT.exists():
        _err(ValueError("Hub-ul nu folosește certificatul intern al firmei."), 404)
    return FileResponse(tlscert.CA_CRT, media_type="application/x-x509-ca-cert", filename="eSurvey-CA.crt")


@app.post("/api/login")
async def api_login(request: Request):
    d = await _body(request, LOGIN_LIMIT)
    ip = client_ip(request)
    username, ext = auth.canonical(str(d.get("username", ""))), external(request)
    # conturile se blochează separat din internet: cine le ghicește parola de afară nu le poate închide în birou
    acc = f"internet:{username}" if ext else username
    if auth.is_locked(ip):
        audit(username, "login", "IP blocat temporar", ip, ok=False)
        _err(ValueError(f"Prea multe încercări greșite. Încearcă din nou peste {CONFIG['lockout_minutes']} minute."), 429)
    if auth.account_locked(acc):
        audit(username, "login", "cont blocat temporar", ip, ok=False)
        _err(ValueError("Contul e blocat temporar după prea multe încercări greșite."), 429)
    if ext:
        res = "ok" if await run_in_threadpool(auth.check_login_external, username, str(d.get("password", "")), str(d.get("code", ""))) else ""
    else:
        res = await run_in_threadpool(auth.check_login, username, str(d.get("password", "")), str(d.get("code", "")))
    if res == "need_code":
        return {"need_code": True}
    if res != "ok":
        auth.register_failure(ip)
        if username in auth.get_users():
            auth.register_user_failure(acc)
        audit(username, "login", "date greșite" + (" (din internet)" if ext else ""), ip, ok=False)
        _err(ValueError("Utilizator, parolă sau cod 2FA greșit." + (" Un cont fără 2FA nu poate intra din afara biroului: activează-l din birou, la Cont."
                                                                    if ext else "")), 401)
    auth.clear_failures(ip)
    mfa = ext or (auth.twofa_on() and auth.has_totp(username))
    token = auth.create_session(username, ip, request.headers.get("user-agent", ""), mfa=mfa)
    prev = auth.record_login(username, ip)
    audit(username, "login", "din internet" if ext else "", ip)
    resp = JSONResponse({"ok": True, "previous": prev})
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, secure=CONFIG["secure_cookies"], samesite="strict",
                    max_age=CONFIG.get("session_max_hours", 12) * 3600, path="/")
    return resp


# ============================ CONT ============================
@app.post("/api/logout")
def api_logout(s=Depends(require_user)):
    auth.destroy_session(s["token"])
    audit(s["user"], "logout", "", s["ip_now"])
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


@app.get("/api/me")
def api_me(s=Depends(require_user)):
    u = auth.get_users().get(s["user"], {})
    return {"user": s["user"], "name": u.get("name", ""), "role": s["role"], "version": VERSION,
            "totp": bool(u.get("totp")), "needs_2fa_setup": s["needs_2fa_setup"],
            "twofa": auth.twofa_on() or s["external"], "public": bool(auth.public_domain()), "publicUrl": auth.public_url(), "external": s["external"],
            "backup_alert": backup.alert() if s["role"] == "admin" else ""}


_pending_2fa: dict = {}


@app.post("/api/me/2fa/begin")
async def api_me_2fa_begin(request: Request, s=Depends(require_user)):
    """Activare sau mutare pe alt telefon. La mutare: parola și codul de pe telefonul actual."""
    d = await _body(request)
    u = auth.get_users().get(s["user"], {})
    if u.get("totp"):
        ok = await run_in_threadpool(auth.verify_password, str(d.get("password", "")), u.get("password", ""))
        if not ok or not auth.verify_code(s["user"], str(d.get("code", "")), force=s["external"]):     # telefon pierdut: din birou ajunge parola
            audit(s["user"], "2FA", "parolă sau cod greșit la mutare", s["ip_now"], ok=False)
            _err(ValueError("Parola sau codul 2FA e greșit."), 403)
    elif auth.public_domain() and not s["needs_2fa_setup"]:      # 2FA deschide accesul din internet: nu ajunge un calculator lăsat pornit
        if not await run_in_threadpool(auth.verify_password, str(d.get("password", "")), u.get("password", "")):
            audit(s["user"], "2FA", "parolă greșită la activare", s["ip_now"], ok=False)
            _err(ValueError("Parola e greșită."), 403)
    secret, uri = auth.new_totp(s["user"])
    _pending_2fa[s["token"]] = (secret, time.time())
    return {"secret": secret, "qr": auth.qr_svg(uri)}


@app.post("/api/me/2fa/confirm")
async def api_me_2fa_confirm(request: Request, s=Depends(require_user)):
    d = await _body(request)
    secret, t0 = _pending_2fa.get(s["token"], (None, 0))
    if not secret or time.time() - t0 > 600:
        _err(ValueError("Configurarea a expirat. Începe din nou."))
    if not pyotp.TOTP(secret).verify(str(d.get("code", "")).replace(" ", ""), valid_window=1):
        _err(ValueError("Codul nu se potrivește. Verifică ora telefonului și încearcă din nou."), 403)
    auth.set_totp(s["user"], secret)
    _pending_2fa.pop(s["token"], None)
    auth.revoke_sessions(s["user"], keep_token=s["token"])
    audit(s["user"], "2FA", "activat", s["ip_now"])
    return {"ok": True}


@app.post("/api/me/2fa/disable")
async def api_me_2fa_disable(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if s["role"] == "admin":
        _err(ValueError("Pentru administratori, 2FA e obligatoriu."), 403)
    if not auth.verify_code(s["user"], str(d.get("code", "")), force=s["external"]):
        _err(ValueError("Cod 2FA greșit."), 403)
    auth.set_totp(s["user"], None)
    auth.revoke_sessions(s["user"], keep_token=None if s["external"] else s["token"])
    audit(s["user"], "2FA", "dezactivat", s["ip_now"])
    return {"ok": True}


@app.post("/api/me/password")
async def api_me_password(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        await run_in_threadpool(auth.change_password, s["user"], str(d.get("current", "")), str(d.get("new", "")),
                                str(d.get("code", "")), s["external"])
    except ValueError as e:
        audit(s["user"], "schimbare parolă", str(e), s["ip_now"], ok=False)
        _err(e)
    auth.revoke_sessions(s["user"], keep_token=s["token"])
    audit(s["user"], "schimbare parolă", "", s["ip_now"])
    return {"ok": True}


# ============================ AI ============================
@app.get("/api/models")
async def api_models(s=Depends(require_user)):
    st = await run_in_threadpool(ollama.status)
    if not st["running"]:
        return {"running": False, "error": st.get("error", ""), "models": [], "default": ""}
    try:
        models = await run_in_threadpool(ollama.chat_models)
    except ollama.OllamaError as e:
        return {"running": False, "error": str(e), "models": [], "default": ""}
    return {"running": True, "version": st.get("version", ""), "models": models, "default": ollama.default_model(models)}


def _with_files(files: list, body: dict, first: dict, reserve: int, link):
    """Pregătirea fișierelor poate dura (citirea scanărilor, căutarea într-un document lung), deci pașii se trimit pe parcurs."""
    msgs, num_ctx = body["messages"], body["options"]["num_ctx"]
    prep = attach.build(files, msgs[-1]["content"][-4000:], body["model"], num_ctx, reserve, sum(len(m["content"]) for m in (msgs[0], msgs[-1])))
    try:
        while True:
            try:
                yield json.dumps({"type": "status", "text": next(prep)}, ensure_ascii=False) + "\n"
            except StopIteration as e:
                text, images, tokens, note = e.value
                break
    except Exception as e:  # noqa: BLE001 — răspunsul a început deja: eroarea se trimite în flux
        import traceback
        traceback.print_exc()
        yield json.dumps({"type": "error", "message": f"Fișierele nu au putut fi pregătite: {str(e)[:200]}"}, ensure_ascii=False) + "\n"
        return
    msgs[-1] = {"role": "user", "content": text + msgs[-1]["content"], **({"images": images} if images else {})}
    body["messages"], dropped = ollama.fit_history(msgs, num_ctx, reserve=reserve + tokens)
    first["note"] = "; ".join(x for x in (first.get("note"), note) if x)
    if dropped:
        first["trimmed"] = dropped
    yield json.dumps({"type": "status", "text": "Modelul citește fișierele"}, ensure_ascii=False) + "\n"
    yield from ollama.chat_stream(body, first, link=link)


def _with_calc(stream, calc):
    """Calculul exact apare primul în răspuns, scris de program, înainte de textul modelului."""
    for i, line in enumerate(stream):
        yield line
        if i == 0 and calc:
            yield json.dumps({"type": "delta", "content": calc[0]}, ensure_ascii=False) + "\n"


def _answer(user: str, model: str, msgs: list, files: list, colls: list, think, link):
    """Tot drumul de la întrebare la răspuns, ca flux de linii JSON. Rulează în firul răspunsului (jobs)."""
    system = (CONFIG.get("system_prompt") or "").strip()
    num_ctx = int(CONFIG.get("context") or 8192)
    if files:
        num_ctx = max(num_ctx, int(CONFIG.get("attach_context") or 16384))
    reserve = 6000 if think else 3000
    first = {"model": model}
    calc = topo.for_chat(msgs[-1]["content"])
    if colls:
        reserve = min(reserve, num_ctx // 2)
        room = int((num_ctx - reserve) * 2.4) - len(system) - len(docsearch.RULES) - len(msgs[-1]["content"])
        try:
            src, asked, note = docsearch.context(user, colls, msgs, max(2500, min(room // (2 if files else 1), 24_000)))
        except docs.DocError as e:
            yield json.dumps({"type": "error", "message": str(e)}, ensure_ascii=False) + "\n"
            return
        msgs[-1] = {"role": "user", "content": asked}
        system = (system + "\n\n" + docsearch.RULES).strip()
        first.update(sources=src, note=note)
    if files:
        system = (system + "\n\n" + attach.RULES).strip()
    if calc:
        system = (system + "\n\n" + topo.RULES).strip()
        msgs[-1]["content"] += "\n\n" + calc[1]
    if system:
        msgs = [{"role": "system", "content": system}] + msgs
    body = {"model": model, "messages": msgs, "stream": True, "keep_alive": CONFIG.get("keep_alive", "30m"), "options": {"num_ctx": num_ctx}}
    if think is not None:
        body["think"] = bool(think)
    if files:
        yield from _with_calc(_with_files(files, body, first, reserve, link), calc)
        return
    body["messages"], dropped = ollama.fit_history(msgs, num_ctx, reserve=reserve)
    if dropped:
        first["trimmed"] = dropped
    yield from _with_calc(ollama.chat_stream(body, first, link=link), calc)


def _stream(gen) -> StreamingResponse:
    return StreamingResponse(gen, media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


def _start_answer(user: str, d: dict, ip: str) -> tuple:
    """Verifică cererea, scrie întrebarea în conversație și pornește răspunsul. Întoarce (răspunsul, are conversație)."""
    model = ollama.check_name(str(d.get("model", "")))
    keep = "chat" in d              # pagina nouă trimite conversația; cererile fără ea nu se salvează
    cid = str(d["chat"] or "") if keep else ""
    if cid and not chats.exists(user, cid):
        raise docs.NotFound("Conversația nu mai există.")
    cid = cid or (chats.new_id() if keep else "")
    colls = d["collections"] if isinstance(d.get("collections"), list) else []
    job = jobs.reserve(user, cid) if keep else jobs.Job(user, "")
    try:
        ask = None
        if keep:
            ask = None if d.get("retry") else {k: d.get(k) for k in ("content", "attachments")}
            if ask and not str(ask["content"] or "").strip():
                raise ValueError("Scrie un mesaj.")
            raw = chats.ask(user, cid, ask, model, colls, save=False)["messages"]
        else:
            raw = [m for m in (d.get("messages") or []) if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
        raw = [m for m in raw if m["role"] == "user" or m.get("content")][-100:]
        msgs = [{"role": m["role"], "content": str(m.get("content", ""))[:100_000]} for m in raw]
        if not msgs or msgs[-1]["role"] != "user" or not msgs[-1]["content"].strip():
            raise ValueError("Scrie un mesaj.")
        if colls:
            colls = docs.readable(user, colls)
        files = attach.collect(user, raw)
        if keep:
            c = chats.ask(user, cid, ask, model, colls)
            job.lines.append(json.dumps({"type": "job", "chat": cid, "title": c["title"], "n": len(c["messages"])}, ensure_ascii=False) + "\n")
        audit(user, "chat cu fișiere" if files else "chat pe documente" if colls else "chat",
              model + (": " + ", ".join(f["name"] for f in files[:10]) + (f" și încă {len(files) - 10}" if len(files) > 10 else "") if files else ""), ip)
        job.run(_answer(user, model, msgs, files, colls, d.get("think"), job.link), model)
    except BaseException:
        jobs.release(job)
        raise
    return job, keep


@app.post("/api/chat")
async def api_chat(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        job, keep = await run_in_threadpool(_start_answer, s["user"], d, s["ip_now"])
    except docs.NotFound as e:
        _err(e, 404)
    except jobs.Busy as e:
        _err(e, 409)
    except (docs.DocError, ollama.OllamaError, ValueError) as e:
        _err(e)
    return _stream(job.follow(only=not keep))


@app.get("/api/chats/{cid}/stream")
async def api_chat_follow(cid: str, start: int = 0, s=Depends(require_user)):
    """Reia urmărirea unui răspuns de la linia „start”: după o pană de rețea, pe alt dispozitiv sau la redeschiderea paginii."""
    job = jobs.get(s["user"], cid)
    if not job:
        _err(ValueError("Răspunsul nu mai e în lucru."), 404)
    return _stream(job.follow(start))


@app.post("/api/chats/{cid}/stop")
def api_chat_stop(cid: str, s=Depends(require_user)):
    job = jobs.get(s["user"], cid)
    if job:
        job.stop()
    return {"ok": True}


@app.get("/api/chats")
def api_chats(s=Depends(require_user)):
    live = jobs.live(s["user"])
    return [{**c, "live": c["id"] in live} for c in chats.list_chats(s["user"])]


@app.get("/api/chats/{cid}")
def api_chat_get(cid: str, s=Depends(require_user)):
    live = cid in jobs.live(s["user"])         # înainte de citire: un răspuns terminat între timp apare atunci în fișier
    try:
        return {**chats.get_chat(s["user"], cid), "live": live}
    except ValueError as e:
        _err(e, 404)


@app.post("/api/chats")
async def api_chat_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    if str(d.get("id") or "") in jobs.live(s["user"]):
        _err(jobs.Busy("În conversație se scrie un răspuns."), 409)
    try:
        return chats.save_chat(s["user"], d)
    except ValueError as e:
        _err(e)


@app.delete("/api/chats/{cid}")
def api_chat_delete(cid: str, s=Depends(require_user)):
    ids = chats.attachment_ids(s["user"], cid)
    jobs.drop(s["user"], cid)
    try:
        chats.delete_chat(s["user"], cid)
    except ValueError as e:
        _err(e)
    if ids:
        attach.cleanup(s["user"], ids)
    return {"ok": True}


# ============================ ADMINISTRARE ============================
def _need_code(s: dict, d: dict, what: str):
    """Acțiunile asupra conturilor cer codul 2FA al administratorului, chiar dacă e deja autentificat."""
    if not auth.verify_code(s["user"], str(d.get("code", "")), force=s["external"]):
        audit(s["user"], what, "cod 2FA greșit", s["ip_now"], ok=False)
        _err(ValueError("Cod 2FA greșit."), 403)


@app.get("/api/admin/users")
def api_users(s=Depends(require_admin)):
    last = auth.read_json(auth.LAST_LOGIN_FILE, {})
    return [{"user": u, "name": v.get("name", ""), "role": v.get("role", "utilizator"), "created": v.get("created", ""),
             "totp": bool(v.get("totp")),
             "last_login": (last.get(u) or {}).get("time", "")} for u, v in sorted(auth.get_users().items())]


@app.post("/api/admin/users")
async def api_users_action(request: Request, s=Depends(require_admin)):
    d = await _body(request)
    action = d.get("action")
    try:
        username = auth.check_username(str(d.get("user", "")))
    except ValueError as e:
        _err(e)
    users = auth.get_users()
    if action == "create":
        if any(u.lower() == username.lower() for u in users):
            _err(ValueError("Există deja un cont cu acest nume."))
        role = d.get("role", "utilizator")
        if role not in auth.ROLES:
            _err(ValueError("Rol invalid."))
        try:
            auth.check_new_password(str(d.get("password", "")))
        except ValueError as e:
            _err(e)
        _need_code(s, d, "cont nou")
        # administratorii primesc 2FA de la început (obligatoriu); utilizatorii și-l pot activa singuri din „Cont”
        secret, uri = auth.new_totp(username) if role == "admin" and auth.twofa_on() else ("", "")
        await run_in_threadpool(auth.set_user, username, str(d["password"]), secret, role, str(d.get("name", "")))
        audit(s["user"], "cont nou", f"{username} ({role})", s["ip_now"])
        return {"ok": True, **({"secret": secret, "qr": auth.qr_svg(uri)} if secret else {})}
    if username not in users:
        _err(ValueError("Contul nu există."), 404)
    if action == "delete":
        if username == s["user"]:
            _err(ValueError("Nu îți poți șterge propriul cont."))
        _need_code(s, d, "ștergere cont")
        auth.delete_user(username)
        jobs.drop(username)
        docs.user_deleted(username, s["user"])
        sabloane.user_deleted(username)
        audit(s["user"], "ștergere cont", username, s["ip_now"])
        return {"ok": True}
    if action == "reset2fa":
        _need_code(s, d, "2FA nou")
        auth.revoke_sessions(username)
        if users[username].get("role") != "admin":     # utilizator: 2FA se scoate; și-l reactivează singur dacă vrea
            auth.set_totp(username, None)
            audit(s["user"], "2FA resetat", username, s["ip_now"])
            return {"ok": True}
        secret, uri = auth.new_totp(username)
        auth.set_totp(username, secret)
        audit(s["user"], "2FA nou", username, s["ip_now"])
        return {"ok": True, "secret": secret, "qr": auth.qr_svg(uri)}
    if action == "role":
        role = d.get("role")
        if role not in auth.ROLES:
            _err(ValueError("Rol invalid."))
        if username == s["user"] and role != "admin":
            _err(ValueError("Nu îți poți lua singur rolul de administrator."))
        _need_code(s, d, "schimbare rol")
        u = users[username]
        u["role"] = role
        auth._save_users(users)
        audit(s["user"], "schimbare rol", f"{username} → {role}", s["ip_now"])
        # un administrator nou fără 2FA își va configura 2FA la următoarea intrare (până atunci nu poate face altceva)
        auth.revoke_sessions(username)
        return {"ok": True}
    _err(ValueError("Acțiune necunoscută."))


def _all_models() -> list:
    """Toate modelele descărcate, cu ce știu să facă, pentru listele din Setări."""
    try:
        names = [m.get("name") or m.get("model") for m in ollama.api("/api/tags", timeout=10).get("models") or []]
        return [{"name": n, "caps": ollama.caps(n)} for n in sorted(x for x in names if x)]
    except ollama.OllamaError:
        return []


@app.post("/api/admin/test-model")
async def api_test_model(request: Request, s=Depends(require_admin)):
    d = await _body(request)
    try:
        r = await run_in_threadpool(ollama.speed, str(d.get("model", "")), int(CONFIG.get("context") or 8192))
    except ollama.OllamaError as e:
        _err(e)
    audit(s["user"], "probă model", f"{r['model']}: {r['tokens_s']} tokeni/s", s["ip_now"])
    return r


# ============================ CALCULE ȘI ȘABLOANE ============================
def _calc(d: dict) -> dict:
    text = str(d.get("text") or "")
    if len(text) > 400_000:
        raise topo.TopoError("Textul e prea lung.")
    r = topo.compute(text)
    if not r["points"]:
        raise topo.TopoError("Nu am găsit coordonate. Scrie câte un punct pe rând: număr, X, Y.")
    return r


@app.post("/api/calc")
async def api_calc(request: Request, s=Depends(require_user)):
    try:
        return await run_in_threadpool(_calc, await _body(request))
    except topo.TopoError as e:
        _err(e)


@app.post("/api/calc/dxf")
async def api_calc_dxf(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        b = await run_in_threadpool(lambda: topo.dxf(_calc(d)))
    except topo.TopoError as e:
        _err(e)
    return Response(b, media_type="application/octet-stream", headers={"Content-Disposition": 'attachment; filename="contur.dxf"'})


def _read_extras(data: bytes) -> dict:
    """Citirea se face într-un proces separat; fișierul temporar se șterge imediat, iar datele nu se păstrează pe server."""
    f = tempfile.NamedTemporaryFile(suffix=".pdf", dir=DATA_DIR, delete=False)
    try:
        with f:
            f.write(data)
        r = subprocess.run([sys.executable, "-m", "app.extras", f.name], cwd=BASE_DIR, capture_output=True, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return json.loads(r.stdout.decode("utf-8")) if r.returncode == 0 else {"error": "Extrasul nu a putut fi citit."}
    except (subprocess.TimeoutExpired, ValueError):
        return {"error": "Extrasul nu a putut fi citit."}
    finally:
        Path(f.name).unlink(missing_ok=True)


@app.post("/api/cf")
async def api_cf(request: Request, s=Depends(require_user)):
    data = await read_body(request)
    if not data[:1024].lstrip().startswith(b"%PDF-"):
        _err(ValueError("Alege un extras de carte funciară în format PDF."))
    async with READ.turn(s["user"]):
        r = await run_in_threadpool(_read_extras, data)
    if r.get("error"):
        _err(ValueError(r["error"]))
    audit(s["user"], "extras CF citit", f"CF {r['cf']} {r['uat']}", s["ip_now"])
    return r


@app.post("/api/cf/xlsx")
async def api_cf_xlsx(request: Request, s=Depends(require_user)):
    d = await _body(request)
    items = d.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 200:
        _err(ValueError("Nu e niciun extras de exportat."))
    try:
        b = await run_in_threadpool(extras.xlsx, items)
    except (KeyError, TypeError, IndexError, AttributeError):
        _err(ValueError("Date incomplete."))
    return Response(b, media_type="application/octet-stream", headers={"Content-Disposition": 'attachment; filename="extrase CF.xlsx"'})


# ============================ DOCUMENTAȚIE DE ACTUALIZARE ============================
ACT_PATH = "/api/actualizare"
ACT_FILE = 150 * _MB


def _read_act(path: Path, name: str, rol: str = "") -> dict:
    try:
        r = subprocess.run([sys.executable, "-m", "app.actualizare", str(path), name, rol], cwd=BASE_DIR, capture_output=True, timeout=300,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        d = json.loads(r.stdout.decode("utf-8")) if r.returncode == 0 else {"error": "Fișierul nu a putut fi citit."}
    except (subprocess.TimeoutExpired, ValueError):
        d = {"error": "Fișierul nu a putut fi citit."}
    if d.get("error") and rol == "extras":                       # în Dosar sunt și alte PDF-uri numite la fel, de ex. declarația
        return {"tip": "gol", "nume": name}
    if d.get("error") and rol in ("ci", "pad", "dupa", "incheiere", "atasamente", "padpdf", "cereri"):
        return {"tip": "eroare", "rol": rol, "nume": name, "text": d["error"]}
    return d


async def _receive_act(request: Request, tmp: Path, limit: int):
    size = 0
    with open(tmp, "wb") as f:
        async for part in request.stream():
            size += len(part)
            if size > limit:
                _err(ValueError(f"Fișierul depășește {limit // _MB} MB."), 413)
            await run_in_threadpool(f.write, part)


@app.post(ACT_PATH + "/fisier")
async def api_act_file(request: Request, name: str = "", rol: str = "", s=Depends(require_user)):
    """Un fișier al lucrării: se citește și se șterge. Datele rămân în pagina utilizatorului, nu pe server."""
    name = re.sub(r"[\x00-\x1f]", " ", sent_name(request, name))[-200:]
    if Path(name).suffix.lower() not in actualizare.EXT or rol not in actualizare.ROLES:
        _err(ValueError("Alege extrasul CF (PDF), planul (DXF sau DWG), CP-ul (.cpxml) sau măsurătorile (.rw5, .crd, .txt, .csv, .dat)."))
    work = Path(tempfile.mkdtemp(dir=DATA_DIR, prefix="_act"))
    try:
        tmp = work / ("fisier" + Path(name).suffix.lower())
        await _receive_act(request, tmp, ACT_FILE)
        async with READ.turn(s["user"]):
            r = await run_in_threadpool(_read_act, tmp, name, rol)
    finally:
        await run_in_threadpool(shutil.rmtree, work, True)
    if r.get("error"):
        _err(ValueError(r["error"]))
    return r


@app.post(ACT_PATH + "/alege")
async def api_act_choose(request: Request, s=Depends(require_user)):
    """Din cuprinsul folderului (doar căi, mărimi și date), ce fișiere trebuie încărcate."""
    items = (await _body(request)).get("lista")
    if not isinstance(items, list) or not 1 <= len(items) <= 5000 or not all(isinstance(i, dict) and i.get("path") for i in items):
        _err(ValueError("Folderul e gol sau are prea multe fișiere."))
    try:
        t = actualizare.tree(items)
        return {"lista": t, "alese": actualizare.choose(t)}
    except (ValueError, TypeError) as e:
        _err(e if isinstance(e, actualizare.ActError) else ValueError("Date incomplete."))


def _act_archive(tmp: Path, work: Path, name: str) -> list:
    """Arhiva lucrării: se desface, se citesc fișierele de care e nevoie și se șterge tot."""
    items, dates = archive.unpack(tmp, work, name)
    t = actualizare.tree([{"path": i["path"], "size": i["size"], "data": dates.get(i["path"], "")} for i in items])
    at, out = {i["path"]: i["file"] for i in items}, [{"tip": "dosar", "nume": name, "lista": t}]
    for c in actualizare.choose(t):
        p = at.get(c["path"]) or ""
        r = _read_act(work / p, c["path"].rsplit("/", 1)[-1], c["rol"]) if p else {"error": "Fișierul e gol sau nu poate fi citit."}
        out.append(r if not r.get("error") else {"tip": "eroare", "rol": c["rol"], "nume": c["path"].rsplit("/", 1)[-1], "text": r["error"]})
    return [x for x in out if x["tip"] != "gol"]


@app.post(ACT_PATH + "/arhiva")
async def api_act_archive(request: Request, name: str = "", s=Depends(require_user)):
    cl = request.headers.get("content-length", "")
    try:
        name, ext, limit = await run_in_threadpool(archive.check, sent_name(request, name), int(cl) if cl.isdigit() else 0)
    except docs.DocError as e:
        _err(e)
    work = await run_in_threadpool(archive.workdir)
    try:
        await _receive_act(request, work / ("arhiva" + ext), limit)
        async with READ.turn(s["user"]):
            return {"fisiere": await run_in_threadpool(_act_archive, work / ("arhiva" + ext), work, name)}
    except (docs.DocError, actualizare.ActError) as e:
        _err(e)
    finally:
        await run_in_threadpool(shutil.rmtree, work, True)


async def _act(request: Request, work):
    d = await _body(request)
    files = d.get("fisiere")
    if not isinstance(files, list) or not files:
        _err(ValueError("Încarcă întâi fișierele lucrării."))
    if len(files) > actualizare.MAX_FILES:
        _err(ValueError(f"Lucrarea are {len(files)} de fișiere, iar limita este de {actualizare.MAX_FILES}."))
    form = d.get("date") if isinstance(d.get("date"), dict) else {}
    try:
        return await run_in_threadpool(work, files, form)
    except actualizare.ActError as e:
        _err(e)
    except (KeyError, TypeError, IndexError, AttributeError, ValueError, ArithmeticError):
        _err(ValueError("Date incomplete."))


@app.post(ACT_PATH + "/propune")
async def api_act_propose(request: Request, s=Depends(require_user)):
    return await _act(request, lambda files, _: actualizare.propose(files))


def _scan_place(d: dict, before, most: int) -> int | None:
    """A câta pagină e cea trimisă; „texte” sunt paginile actului, cu null la cele necitite."""
    at = d.get("poz")
    if not isinstance(d.get("pagina"), str) or not isinstance(before, list) or len(before) > most or not all(t is None or isinstance(t, str) and len(t) <= 20000 for t in before) \
            or at is not None and (type(at) is not int or not 0 <= at < most):
        _err(ValueError("Date incomplete."))
    return at


@app.post(ACT_PATH + "/act")
async def api_act_scan(request: Request, s=Depends(require_user)):
    """O pagină scanată a unui act: se citește cu modelul de pe server și nu se păstrează."""
    d = await _body(request)
    before = d.get("texte") or []
    at, base = _scan_place(d, before, acte.PAGES), d.get("baza") or ""
    if not isinstance(base, str) or len(base) > 20000:
        _err(ValueError("Date incomplete."))
    try:
        async with SCAN.turn(s["user"]):
            return await run_in_threadpool(acte.ocr, d["pagina"], before, at, base)
    except (ValueError, ollama.OllamaError) as e:
        _err(e, 503 if isinstance(e, ollama.OllamaError) else 400)


@app.post(ACT_PATH + "/acte")
async def api_act_fill(request: Request, s=Depends(require_user)):
    """Rândurile cu actele, completate din actele citite până acum."""
    d = await _body(request)
    lines, acts, blds = d.get("randuri"), d.get("acte"), d.get("constructii") or []
    if not isinstance(lines, list) or not isinstance(acts, list) or not isinstance(blds, list) or len(blds) > actualizare.MAX_ITEMS or len(lines) > 2 * actualizare.MAX_ITEMS or len(acts) > actualizare.MAX_ITEMS:
        _err(ValueError("Date incomplete."))
    try:
        return {"randuri": acte.fill([str(x)[:600] for x in lines], acts, d.get("unif") is True), "impozit": fiscal.single(acts), "impozite": fiscal.assign(blds, acts), "suprafete": acte.legal_areas(blds, acts)}
    except (KeyError, TypeError, AttributeError, ValueError):
        _err(ValueError("Date incomplete."))


@app.post(ACT_PATH + "/buletin")
async def api_act_card(request: Request, s=Depends(require_user)):
    """O pagină scanată a unui act de identitate: se citește pe server și nu se păstrează."""
    d = await _body(request)
    before = d.get("texte") or []
    at = _scan_place(d, before, buletin.PAGES)
    try:
        async with SCAN.turn(s["user"]):
            r = await run_in_threadpool(buletin.ocr, d["pagina"], before, str(d.get("persoana") or "")[:200], at)
        return {**r, "gata": buletin.complete(r)}
    except (ValueError, ollama.OllamaError) as e:
        _err(e, 503 if isinstance(e, ollama.OllamaError) else 400)


@app.post(ACT_PATH + "/persoane")
async def api_act_people(request: Request, s=Depends(require_user)):
    """Persoanele din formular, completate din buletinele citite până acum."""
    d = await _body(request)
    people, cards = d.get("persoane"), d.get("buletine")
    if not isinstance(people, list) or not isinstance(cards, list) or len(people) > actualizare.MAX_ITEMS or len(cards) > actualizare.MAX_ITEMS:
        _err(ValueError("Date incomplete."))
    try:
        return buletin.fill(people, cards)
    except (KeyError, TypeError, AttributeError):
        _err(ValueError("Date incomplete."))


@app.get(ACT_PATH + "/localitati")
async def api_act_places(q: str = "", s=Depends(require_user)):
    return {"l": await run_in_threadpool(localitati.find, q[:80])}


@app.post(ACT_PATH + "/verifica")
async def api_act_check(request: Request, s=Depends(require_user)):
    def work(files, form):
        d = actualizare.build(files, form)
        res = actualizare.check(d)
        return {"rezultate": res, "puncte": next((r["text"] for r in res if r["titlu"] == actualizare.POINTS), ""), "oprite": actualizare.drafts(d, res), "scop": actualizare.scope(d), "bife": actualizare.ticks(d) + (["partea II, notarea: adresa"] if actualizare.new_address(d) else [])}
    return await _act(request, work)


@app.post(ACT_PATH + "/zip")
async def api_act_zip(request: Request, s=Depends(require_user)):
    def work(files, form):
        d = actualizare.build(files, form)
        res = actualizare.check(d)
        # semnătura o pune doar administratorul, pe piesele semnate de el
        stamp, how = (None, "rol") if s["role"] != "admin" else (None, "altul") if not actualizare.ours(d) else (b, "da") if (b := stampila.load()) else (None, "lipsa")
        return d["ie"], actualizare.archive(d, res, stamp), list(actualizare.drafts(d, res)), how
    ie, b, stop, how = await _act(request, work)
    audit(s["user"], "piese de actualizare", f"IE {ie}"[:60] + (", cu ștampilă" if how == "da" else ""), s["ip_now"])
    return Response(b, media_type="application/octet-stream", headers={"Content-Disposition": 'attachment; filename="actualizare.zip"', "X-Hub-Provizoriu": ",".join(stop), "X-Hub-Stampila": how})


@app.get("/api/templates")
def api_templates(s=Depends(require_user)):
    return sabloane.listing(s["user"])


@app.post("/api/templates")
async def api_template_save(request: Request, s=Depends(require_user)):
    d = await _body(request)
    try:
        sid = await run_in_threadpool(sabloane.save, s["user"], d)
    except ValueError as e:
        _err(e)
    audit(s["user"], "șablon salvat", str(d.get("title", ""))[:80] + (" (comun)" if d.get("shared") is True else ""), s["ip_now"])
    return {"id": sid}


@app.delete("/api/templates/{sid}")
def api_template_delete(sid: str, s=Depends(require_user)):
    try:
        audit(s["user"], "șablon șters", sabloane.delete(s["user"], sid), s["ip_now"])
    except ValueError as e:
        _err(e)
    return {"ok": True}


@app.get("/api/admin/settings")
def api_settings(s=Depends(require_admin)):
    from .cad import oda_exe
    return {**{k: CONFIG.get(k) for k in ("default_model", "context", "keep_alive", "system_prompt", "port", "embed_model", "ocr_model")},
            "oda": bool(oda_exe()), "default_prompt": DEFAULT_SYSTEM_PROMPT, "models": _all_models()}


@app.post("/api/admin/settings")
async def api_settings_save(request: Request, s=Depends(require_admin)):
    d = await _body(request)
    cfg = load_config()
    if "default_model" in d:
        name = str(d["default_model"] or "").strip()
        if name:
            try:
                ollama.check_name(name)
            except ollama.OllamaError as e:
                _err(e)
        cfg["default_model"] = name
    if "context" in d:
        try:
            ctx = int(d["context"])
        except (TypeError, ValueError):
            _err(ValueError("Context invalid."))
        if not 2048 <= ctx <= 131072:
            _err(ValueError("Contextul trebuie să fie între 2048 și 131072."))
        cfg["context"] = ctx
    for k, need in (("embed_model", True), ("ocr_model", False)):
        if k in d:
            name = str(d[k] or "").strip()
            try:
                cfg[k] = ollama.check_name(name) if name or need else ""
            except ollama.OllamaError as e:
                _err(e)
    if "system_prompt" in d:
        cfg["system_prompt"] = str(d["system_prompt"] or "")[:8000]
    save_config(cfg)
    CONFIG.update(cfg)
    audit(s["user"], "setări", ", ".join(k for k in d if k in ("default_model", "context", "system_prompt", "embed_model", "ocr_model")), s["ip_now"])
    docindex.recheck()
    return {"ok": True}


@app.get("/api/admin/stampila")
def api_stamp(s=Depends(require_admin)):
    b = stampila.load()
    return Response(b, media_type="image/png") if b else JSONResponse({"detail": "Nu e încărcată nicio ștampilă."}, status_code=404)


@app.post("/api/admin/stampila")
async def api_stamp_save(request: Request, s=Depends(require_admin)):
    """Corpul cererii e chiar imaginea; gol înseamnă că se scoate."""
    raw = bytearray()
    async for part in request.stream():
        raw += part
        if len(raw) > stampila.MAX:
            _err(ValueError(f"Imaginea depășește {stampila.MAX // _MB} MB."), 413)
    try:
        await run_in_threadpool(stampila.save, bytes(raw)) if raw else stampila.remove()
    except ValueError as e:
        _err(e)
    audit(s["user"], "ștampila", "încărcată" if raw else "scoasă", s["ip_now"])
    return {"ok": True}


@app.get("/api/admin/audit")
def api_audit(s=Depends(require_admin)):
    return auth.read_audit(300)


# Rutele se adaugă direct, nu cu include_router: altfel verificarea rutelor fără autentificare nu le-ar mai vedea.
app.router.routes.extend(docroutes.router.routes)
app.router.routes.extend(backuproutes.router.routes)


# ============================ PORNIRE ============================
class _Tee:
    """Scrie în fișier și, dacă există, și în consola originală."""
    def __init__(self, f, orig):
        self.f, self.orig = f, orig

    def write(self, s):
        try:
            self.f.write(s)
        except Exception:  # noqa: BLE001
            pass
        if self.orig is not None:
            try:
                self.orig.write(s)
            except Exception:  # noqa: BLE001
                pass
        return len(s)

    def flush(self):
        for x in (self.f, self.orig):
            try:
                x and x.flush()
            except Exception:  # noqa: BLE001
                pass

    def isatty(self):
        return False


def _log_to_file():
    """Tot ce scrie Hub-ul (inclusiv erorile de la pornire) merge și în data\\hub.log, ca să se poată vedea de ce
    s-a oprit. Pornit ca sarcină programată, Hub-ul are o consolă ascunsă, deci nu ne bazăm pe ea."""
    import sys
    p = resolve_path("data/hub.log")
    try:
        if p.exists() and p.stat().st_size > 5 * 1024 * 1024:
            p.replace(p.with_suffix(".log.1"))
    except OSError:
        pass
    f = open(p, "a", encoding="utf-8", buffering=1)   # noqa: SIM115 — rămâne deschis cât rulează
    sys.stdout = _Tee(f, sys.stdout)
    sys.stderr = _Tee(f, sys.stderr)
    return f


def run():
    import faulthandler
    import sys
    import time
    import traceback

    _log_to_file()
    print(time.strftime("%Y-%m-%d %H:%M:%S"), f"eSurvey AI Hub {VERSION} pornește")
    _fh = open(resolve_path("data/crash.log"), "a", encoding="utf-8")   # noqa: SIM115 — rămâne deschis cât rulează
    faulthandler.enable(file=_fh, all_threads=True)
    try:
        backup.recover()
        if not read_json(CONFIG_FILE, {}).get("text_ok"):
            save_config(CONFIG)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    # la pornirea serverului rețeaua sau discurile pot să nu fie gata: reîncercăm înainte să renunțăm
    for i in range(20):
        try:
            _serve()
            return
        except SystemExit as e:
            print(time.strftime("%Y-%m-%d %H:%M:%S"), f"serverul web s-a oprit (cod {e.code}); reîncerc în 15 s ({i + 1}/20)")
        except Exception:  # noqa: BLE001
            print(time.strftime("%Y-%m-%d %H:%M:%S"), "eroare la pornire; reîncerc în 15 s")
            traceback.print_exc()
        time.sleep(15)
    sys.exit(1)


_once = {"scheduler": False}


def _serve():
    import sys

    import uvicorn
    from . import secretbox
    try:
        secretbox.migrate()
    except Exception as e:  # noqa: BLE001
        print("Criptarea secretelor a eșuat:", e)
    docindex.start()
    attach.start()
    if not _once["scheduler"]:
        _once["scheduler"] = True
        backup.start_scheduler()
    kwargs = {"host": CONFIG["host"], "port": CONFIG["port"], "log_level": "warning", "proxy_headers": False,
              "timeout_graceful_shutdown": 3}
    from . import tlscert
    if CONFIG["tls"]:
        cert, key = tlscert.ensure()     # CA-ul firmei + certificatul serverului (reînnoit singur)
        kwargs.update(ssl_certfile=str(cert), ssl_keyfile=str(key))
    print(f"eSurvey AI Hub {VERSION} pornit pe {'https' if CONFIG['tls'] else 'http'}://{CONFIG['host']}:{CONFIG['port']}")
    conf = uvicorn.Config(app, **kwargs)
    conf.load()

    def new_cert():
        """Certificatul firmei restaurat dintr-o copie intră în folosință fără repornire."""
        if conf.ssl:
            conf.ssl.load_cert_chain(*tlscert.ensure())
    backup.after_restore[:] = [new_cert]
    server = uvicorn.Server(conf)
    server.run()
    if not server.started:
        sys.exit(3)


if __name__ == "__main__":
    run()
