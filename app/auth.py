"""Autentificare: parolă (scrypt) + cod TOTP, roluri, sesiuni, limitarea încercărilor, jurnal de audit.

Preluat din Server Manager, cu două diferențe: fiecare cont are un rol („admin” sau „utilizator”), iar conturile
Hub-ului sunt complet separate de cele ale panoului de administrare a serverului.
"""
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from datetime import datetime

import pyotp
from fastapi import HTTPException, Request

from . import secretbox
from .config import AUDIT_FILE, CONFIG, USERS_FILE, read_json, write_json

SESSION_COOKIE = "hub_session"
CSRF_HEADER = "x-hub-request"
ROLES = ("admin", "utilizator")
USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{2,40}$")
MIN_PASSWORD = 12

_sessions: dict[str, dict] = {}
_failures: dict[str, list[float]] = {}
_user_failures: dict[str, list[float]] = {}
_code_fails: dict[str, list[float]] = {}
_used_codes: dict[str, float] = {}
_lock = threading.Lock()
LAST_LOGIN_FILE = USERS_FILE.with_name("last_login.json")


# ---------- parole ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, h_hex = stored.split("$")
        h = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(h.hex(), h_hex)
    except Exception:
        return False


_DUMMY_HASH = hash_password(secrets.token_hex(8))


# ---------- conturi ----------
def get_users() -> dict:
    return secretbox.users_from_disk(read_json(USERS_FILE, {}))


def _save_users(users: dict):
    write_json(USERS_FILE, secretbox.users_for_disk(users))


def canonical(username: str) -> str:
    """Numele contului așa cum e salvat; la autentificare literele mari/mici nu contează („Krizza” = „krizza”)."""
    username = (username or "").strip()
    users = get_users()
    if username in users:
        return username
    return next((u for u in users if u.lower() == username.lower()), username)


def check_username(username: str) -> str:
    username = (username or "").strip()
    if not USERNAME_RE.match(username):
        raise ValueError("Nume de utilizator invalid (2–40 caractere: litere, cifre, . _ -).")
    return username


def check_new_password(password: str):
    if len(password or "") < MIN_PASSWORD:
        raise ValueError(f"Parola trebuie să aibă minim {MIN_PASSWORD} caractere.")


def set_user(username: str, password: str, totp_secret: str, role: str = "utilizator", name: str = ""):
    if role not in ROLES:
        raise ValueError("Rol invalid.")
    users = get_users()
    prev = users.get(username, {})
    users[username] = {"password": hash_password(password), **({"totp": totp_secret} if totp_secret else {}), "role": role,
                       "name": (name or prev.get("name") or "")[:80],
                       "created": prev.get("created") or datetime.now().isoformat(timespec="seconds")}
    _save_users(users)


def set_totp(username: str, totp_secret: str | None):
    users = get_users()
    if totp_secret:
        users[username]["totp"] = totp_secret
    else:
        users[username].pop("totp", None)
    _save_users(users)


def delete_user(username: str):
    users = get_users()
    users.pop(username, None)
    _save_users(users)
    revoke_sessions(username)


def role_of(username: str) -> str:
    return get_users().get(username, {}).get("role", "utilizator")


def admins() -> list[str]:
    return [u for u, v in get_users().items() if v.get("role") == "admin"]


def new_totp(username: str) -> tuple[str, str]:
    """Cheie 2FA nouă și adresa otpauth:// pentru codul QR."""
    import socket
    secret = pyotp.random_base32()
    uri = pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name=f"eSurvey AI Hub ({socket.gethostname()})")
    return secret, uri


def qr_svg(data: str) -> str:
    import io

    import qrcode
    import qrcode.image.svg
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, border=2, box_size=8)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode()


# ---------- audit ----------
def audit(user: str, action: str, detail: str = "", ip: str = "", ok: bool = True):
    entry = {"time": datetime.now().isoformat(timespec="seconds"), "user": user, "ip": ip,
             "action": action, "detail": detail, "ok": ok}
    with _lock:
        with open(AUDIT_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_audit(limit: int = 300) -> list[dict]:
    try:
        with open(AUDIT_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()[-limit:]
    except FileNotFoundError:
        return []
    out = []
    for line in reversed(lines):
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


# ---------- limitarea încercărilor ----------
def client_ip(request: Request) -> str:
    # Hub-ul nu stă în spatele unui proxy: adresa directă e singura de încredere.
    return request.client.host if request.client else "?"


def is_locked(ip: str) -> bool:
    window = CONFIG["lockout_minutes"] * 60
    now = time.time()
    with _lock:
        attempts = [t for t in _failures.get(ip, []) if now - t < window]
        _failures[ip] = attempts
        return len(attempts) >= CONFIG["max_login_failures"]


def register_failure(ip: str):
    with _lock:
        _failures.setdefault(ip, []).append(time.time())


def clear_failures(ip: str):
    with _lock:
        _failures.pop(ip, None)


def _acc():
    return (CONFIG.get("account_max_failures", 10), CONFIG.get("account_window_minutes", 30) * 60,
            CONFIG.get("account_lock_minutes", 30) * 60)


def account_locked(username: str) -> bool:
    now = time.time()
    max_f, window, lock = _acc()
    with _lock:
        hits = [t for t in _user_failures.get(username, []) if now - t < max(window, lock)]
        _user_failures[username] = hits
        recent = [t for t in hits if now - t < window]
        return len(recent) >= max_f and now - hits[-1] < lock


def register_user_failure(username: str):
    with _lock:
        _user_failures.setdefault(username, []).append(time.time())


# ---------- login ----------
def has_totp(username: str) -> bool:
    return bool((get_users().get(username) or {}).get("totp"))


def twofa_on() -> bool:
    return bool(CONFIG.get("twofa", False))


def needs_2fa_setup(username: str) -> bool:
    """Administratorii au 2FA obligatoriu: un administrator fără 2FA poate doar să și-l configureze."""
    if not twofa_on():
        return False
    u = get_users().get(username) or {}
    return u.get("role") == "admin" and not u.get("totp")


def check_login(username: str, password: str, code: str) -> str:
    """„ok”, „need_code” (parola e bună, lipsește codul 2FA) sau „” (date greșite).
    2FA e cerut celor care îl au: obligatoriu pentru administratori, opțional pentru utilizatori."""
    u = get_users().get(username)
    # calculăm hash-ul și pentru conturi inexistente, ca timpul de răspuns să nu le trădeze
    stored = u["password"] if u else _DUMMY_HASH
    if not verify_password(password, stored) or not u:
        return ""
    if not u.get("totp") or not twofa_on():
        return "ok"
    if not (code or "").strip():
        return "need_code"
    return "ok" if verify_code(username, code) else ""


def verify_code(username: str, code: str) -> bool:
    if not twofa_on():
        return True
    u = get_users().get(username)
    if not u or not u.get("totp"):
        return False
    code = (code or "").strip().replace(" ", "")
    now = time.time()
    with _lock:   # după 5 coduri greșite în 15 minute, niciun cod nu mai trece 15 minute
        fails = [t for t in _code_fails.get(username, []) if now - t < 900]
        _code_fails[username] = fails
        if len(fails) >= 5:
            return False
    if not pyotp.TOTP(u["totp"]).verify(code, valid_window=1):
        with _lock:
            _code_fails.setdefault(username, []).append(now)
        return False
    key = f"{username}:{code}"
    with _lock:
        for k, t in list(_used_codes.items()):
            if now - t > 120:
                _used_codes.pop(k)
        if key in _used_codes:     # același cod nu poate fi folosit de două ori
            return False
        _used_codes[key] = now
    return True


def change_password(username: str, current: str, new: str, code: str):
    u = get_users().get(username)
    if not u or not verify_password(current, u["password"]):
        raise ValueError("Parola actuală este greșită.")
    check_new_password(new)
    if new == current:
        raise ValueError("Parola nouă trebuie să fie diferită de cea actuală.")
    if u.get("totp") and not verify_code(username, code):
        raise ValueError("Cod 2FA greșit.")
    set_user(username, new, u.get("totp") or "", u.get("role", "utilizator"), u.get("name", ""))


def record_login(username: str, ip: str) -> dict | None:
    data = read_json(LAST_LOGIN_FILE, {})
    prev = data.get(username)
    data[username] = {"time": datetime.now().isoformat(timespec="seconds"), "ip": ip}
    write_json(LAST_LOGIN_FILE, data)
    return prev


# ---------- sesiuni ----------
def create_session(username: str, ip: str, ua: str = "") -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with _lock:
        _sessions[token] = {"user": username, "ip": ip, "ua": ua[:200], "created": now, "last": now,
                            "expires": now + CONFIG["session_minutes"] * 60}
    return token


def destroy_session(token: str):
    with _lock:
        _sessions.pop(token, None)


def revoke_sessions(user: str, keep_token: str | None = None) -> int:
    n = 0
    with _lock:
        for tok, s in list(_sessions.items()):
            if s["user"] == user and tok != keep_token:
                _sessions.pop(tok, None)
                n += 1
    return n


def get_session(request: Request):
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    now = time.time()
    with _lock:
        s = _sessions.get(token)
        if not s:
            return None
        if s["expires"] < now or now - s["created"] > CONFIG.get("session_max_hours", 12) * 3600:
            _sessions.pop(token, None)
            return None
        s["expires"] = now + CONFIG["session_minutes"] * 60
        s["last"] = now
        out = dict(s, token=token)
    if s["user"] not in get_users():        # cont șters între timp
        destroy_session(token)
        return None
    return out


def require_user(request: Request) -> dict:
    s = get_session(request)
    if not s:
        raise HTTPException(status_code=401, detail="Neautentificat")
    # protecție CSRF: cererile care modifică ceva trebuie să vină din aplicația noastră
    if request.method not in ("GET", "HEAD") and request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status_code=403, detail="Cerere respinsă (CSRF)")
    s["ip_now"] = client_ip(request)
    s["role"] = role_of(s["user"])
    s["needs_2fa_setup"] = needs_2fa_setup(s["user"])
    if s["needs_2fa_setup"] and request.url.path not in SETUP_PATHS:
        raise HTTPException(status_code=403, detail="Configurează întâi autentificarea în doi pași (obligatorie pentru administratori).")
    return s


SETUP_PATHS = {"/api/me", "/api/logout", "/api/me/2fa/begin", "/api/me/2fa/confirm", "/api/me/password"}


def require_admin(request: Request) -> dict:
    s = require_user(request)
    if s["role"] != "admin":
        raise HTTPException(status_code=403, detail="Doar administratorii Hub-ului pot face asta.")
    return s
