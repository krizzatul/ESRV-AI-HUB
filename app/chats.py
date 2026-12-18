"""Conversațiile salvate pe server, separat pentru fiecare utilizator (data/chats/<utilizator>.json)."""
import re
import secrets
import time

from .config import CHATS_DIR, read_json, update_json

MAX_CHATS = 300
MAX_MESSAGES = 400
MAX_CONTENT = 200_000
_ID_RE = re.compile(r"^[a-f0-9]{12}$")


def _file(user: str):
    return CHATS_DIR / (re.sub(r"[^A-Za-z0-9._-]", "_", user) + ".json")


def _clean_messages(msgs) -> list[dict]:
    out = []
    for m in (msgs or [])[-MAX_MESSAGES:]:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        item = {"role": m["role"], "content": str(m.get("content", ""))[:MAX_CONTENT]}
        if m.get("thinking"):
            item["thinking"] = str(m["thinking"])[:MAX_CONTENT]
        if m.get("model"):
            item["model"] = str(m["model"])[:200]
        out.append(item)
    return out


def list_chats(user: str) -> list[dict]:
    data = read_json(_file(user), {})
    rows = [{"id": k, "title": v.get("title", ""), "updated": v.get("updated", 0), "model": v.get("model", "")}
            for k, v in data.items()]
    return sorted(rows, key=lambda r: -r["updated"])


def get_chat(user: str, cid: str) -> dict:
    if not _ID_RE.match(cid or ""):
        raise ValueError("Conversație invalidă.")
    c = read_json(_file(user), {}).get(cid)
    if not c:
        raise ValueError("Conversația nu există.")
    return {"id": cid, **c}


def save_chat(user: str, chat: dict) -> dict:
    cid = chat.get("id") or secrets.token_hex(6)
    if not _ID_RE.match(cid):
        raise ValueError("Conversație invalidă.")
    msgs = _clean_messages(chat.get("messages"))
    first_user = next((m["content"] for m in msgs if m["role"] == "user"), "")
    title = (str(chat.get("title") or "").strip() or first_user.strip().split("\n")[0] or "Conversație nouă")[:80]
    item = {"title": title, "model": str(chat.get("model") or "")[:200], "messages": msgs, "updated": time.time()}

    def fn(data: dict):
        data[cid] = item
        if len(data) > MAX_CHATS:      # păstrăm cele mai recente
            for k in sorted(data, key=lambda k: data[k].get("updated", 0))[: len(data) - MAX_CHATS]:
                data.pop(k)
        return data

    update_json(_file(user), {}, fn)
    return {"id": cid, "title": title}


def delete_chat(user: str, cid: str):
    if not _ID_RE.match(cid or ""):
        raise ValueError("Conversație invalidă.")
    def fn(data: dict):
        data.pop(cid, None)
        return data

    update_json(_file(user), {}, fn)
