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
    for m in (msgs if isinstance(msgs, list) else [])[-MAX_MESSAGES:]:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        item = {"role": m["role"], "content": str(m.get("content", ""))[:MAX_CONTENT]}
        if m.get("thinking"):
            item["thinking"] = str(m["thinking"])[:MAX_CONTENT]
        if m.get("model"):
            item["model"] = str(m["model"])[:200]
        att = _clean_attachments(m.get("attachments"))
        if att and m["role"] == "user":
            item["attachments"] = att
        src = _clean_sources(m.get("sources"))
        if src:
            item["sources"] = src
        for k, lim in (("error", 500), ("stats", 500)):
            if m.get(k) and m["role"] == "assistant":
                item[k] = str(m[k])[:lim]
        out.append(item)
    return out


def _clean_attachments(v) -> list[dict]:
    """Fișierele atașate unui mesaj: doar referința și numele; conținutul e în attach."""
    out = []
    for a in (v if isinstance(v, list) else [])[:3000]:
        if isinstance(a, dict) and _ID_RE.match(str(a.get("id", ""))):
            out.append({"id": a["id"], "name": str(a.get("name") or "")[:160], "kind": str(a.get("kind") or "")[:20],
                        **({"plans": min(a["plans"], 6)} if isinstance(a.get("plans"), int) and a["plans"] > 0 else {})})
    return out


def attachment_ids(user: str, cid: str = "") -> set:
    data = read_json(_file(user), {})
    return {a["id"] for k, c in data.items() if not cid or k == cid for m in c.get("messages", []) for a in m.get("attachments", [])}


def _clean_sources(src) -> list[dict]:
    """Sursele unui răspuns pe documente (ce fragmente a primit modelul), ca să se vadă și la redeschiderea conversației."""
    out = []
    for x in (src if isinstance(src, list) else [])[:20]:
        if isinstance(x, dict) and re.fullmatch(r"[0-9a-f]{12}", str(x.get("did", ""))) and isinstance(x.get("n"), int):
            out.append({"n": x["n"], "did": x["did"], "page": x["page"] if isinstance(x.get("page"), int) else None,
                        **{k: str(x.get(k) or "")[:lim] for k, lim in (("name", 200), ("coll", 100), ("label", 60), ("text", 3000))}})
    return out


def list_chats(user: str) -> list[dict]:
    data = read_json(_file(user), {})
    rows = [{"id": k, "title": v.get("title", ""), "updated": v.get("updated", 0), "model": v.get("model", ""), "unread": bool(v.get("unread"))}
            for k, v in data.items()]
    return sorted(rows, key=lambda r: -r["updated"])


def get_chat(user: str, cid: str) -> dict:
    if not _ID_RE.match(cid or ""):
        raise ValueError("Conversație invalidă.")
    c = read_json(_file(user), {}).get(cid)
    if not c:
        raise ValueError("Conversația nu există.")
    if c.pop("unread", None):
        seen(user, cid)
    return {"id": cid, **c}


def seen(user: str, cid: str):
    def fn(data: dict):
        if cid in data:
            data[cid].pop("unread", None)
        return data

    update_json(_file(user), {}, fn)


def new_id() -> str:
    return secrets.token_hex(6)


def ask(user: str, cid: str, msg: dict | None, model: str, collections, save: bool = True) -> dict:
    """Pune întrebarea în conversație (creată dacă e nouă) și o întoarce. msg=None: se cere din nou răspunsul la ultima întrebare.
    save=False: doar arată cum ar fi, ca întrebarea să fie verificată înainte de a fi scrisă."""
    if not _ID_RE.match(cid or ""):
        raise ValueError("Conversație invalidă.")
    out: dict = {}

    def fn(data: dict):
        c = data.get(cid) or {"title": "", "messages": []}
        msgs = list(c.get("messages", []))
        if msg is None:
            if msgs and msgs[-1]["role"] == "assistant" and not msgs[-1].get("content"):
                msgs.pop()
            if not msgs or msgs[-1]["role"] != "user":
                raise ValueError("Nu e nicio întrebare fără răspuns.")
        else:
            msgs += _clean_messages([{**msg, "role": "user"}])
        out.update(c, id=cid, model=model[:200], messages=msgs[-MAX_MESSAGES:], updated=time.time(),
                   title=c.get("title") or msgs[0]["content"].strip().split("\n")[0][:80] or "Conversație nouă",
                   collections=[str(x) for x in (collections if isinstance(collections, list) else [])[:20] if _ID_RE.match(str(x))])
        out.pop("unread", None)
        data[cid] = {k: v for k, v in out.items() if k != "id"}
        return _trim(data)

    if save:
        update_json(_file(user), {}, fn)
    else:
        fn(read_json(_file(user), {}))
    return out


def exists(user: str, cid: str) -> bool:
    return cid in read_json(_file(user), {})


def add_answer(user: str, cid: str, answer: dict, unread: bool):
    """Răspunsul terminat. O conversație ștearsă între timp nu e creată din nou."""
    item = _clean_messages([answer])

    def fn(data: dict):
        if cid in data:
            c = data[cid]
            c["messages"] = (c.get("messages", []) + item)[-MAX_MESSAGES:]
            c["updated"] = time.time()
            if unread:
                c["unread"] = True
        return data

    update_json(_file(user), {}, fn)


def _trim(data: dict) -> dict:
    for k in sorted(data, key=lambda k: data[k].get("updated", 0))[: max(0, len(data) - MAX_CHATS)]:      # păstrăm cele mai recente
        data.pop(k)
    return data


def save_chat(user: str, chat: dict) -> dict:
    cid = chat.get("id") or new_id()
    if not _ID_RE.match(cid):
        raise ValueError("Conversație invalidă.")
    msgs = _clean_messages(chat.get("messages"))
    first_user = next((m["content"] for m in msgs if m["role"] == "user"), "")
    title = (str(chat.get("title") or "").strip() or first_user.strip().split("\n")[0] or "Conversație nouă")[:80]
    item = {"title": title, "model": str(chat.get("model") or "")[:200], "messages": msgs, "updated": time.time(),
            "collections": [str(c) for c in (chat.get("collections") if isinstance(chat.get("collections"), list) else [])[:20]
                            if _ID_RE.match(str(c))]}

    def fn(data: dict):
        data[cid] = item
        return _trim(data)

    update_json(_file(user), {}, fn)
    return {"id": cid, "title": title}


def delete_chat(user: str, cid: str):
    if not _ID_RE.match(cid or ""):
        raise ValueError("Conversație invalidă.")
    def fn(data: dict):
        data.pop(cid, None)
        return data

    update_json(_file(user), {}, fn)
