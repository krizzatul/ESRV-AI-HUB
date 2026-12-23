"""Legătura cu Ollama (modelele AI locale).

Ollama e instalat și administrat de Server Manager (instalare, placa video, repornire). Hub-ul doar îl folosește:
listează modelele și trimite conversațiile. Ollama ascultă numai pe 127.0.0.1, deci Hub-ul trebuie să ruleze pe
același server; adresa e verificată să fie locală, ca Hub-ul să nu poată fi îndreptat spre un server străin.
"""
import http.client
import json
import re
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request

from .config import CONFIG

_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/:]{0,199}$")
_caps_cache: dict[str, list] = {}
_cache_lock = threading.Lock()


class OllamaError(RuntimeError):
    pass


def base_url() -> str:
    url = (CONFIG.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
    host = urllib.parse.urlparse(url).hostname or ""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise OllamaError("Adresa lui Ollama trebuie să fie pe acest server (127.0.0.1).")
    return url


def _req(path: str, data=None, timeout=20):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(base_url() + path, data=body, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)   # noqa: S310 — adresa e verificată în base_url()


def api(path: str, data=None, timeout=20) -> dict:
    try:
        with _req(path, data, timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error")
        except Exception:
            msg = None
        raise OllamaError(msg or f"Ollama a răspuns cu eroarea {e.code}.") from None
    except (urllib.error.URLError, OSError) as e:
        raise OllamaError("Ollama nu răspunde. Verifică în Server Manager → eSurvey AI Hub → Ollama că serviciul rulează. "
                          f"({str(e)[:120]})") from None


def status() -> dict:
    try:
        v = api("/api/version", timeout=5).get("version", "")
        return {"running": True, "version": v}
    except OllamaError as e:
        return {"running": False, "error": str(e)}


def check_name(name: str) -> str:
    name = (name or "").strip()
    if not _MODEL_RE.match(name):
        raise OllamaError("Nume de model invalid.")
    return name


def caps(name: str) -> list:
    with _cache_lock:
        if name in _caps_cache:
            return _caps_cache[name]
    try:
        c = list(api("/api/show", {"model": name}, timeout=10).get("capabilities") or [])
    except OllamaError:
        return []
    with _cache_lock:
        _caps_cache[name] = c
    return c


def installed(name: str) -> str:
    """Numele complet al modelului, dacă e descărcat („bge-m3” → „bge-m3:latest”); altfel „”."""
    name = (name or "").strip()
    if not name:
        return ""
    names = [m.get("name") or m.get("model") or "" for m in api("/api/tags", timeout=10).get("models") or []]
    if name in names:
        return name
    return next((n for n in names if ":" not in name and n.split(":")[0] == name), "")


def chat_models() -> list[dict]:
    """Modelele care pot conversa (fără cele doar de embedding), cu capabilitățile lor."""
    tags = api("/api/tags", timeout=10).get("models") or []
    out = []
    for m in tags:
        name = m.get("name") or m.get("model")
        if not name:
            continue
        c = caps(name)
        if c and "completion" not in c:
            continue        # model doar de embedding (ex. bge-m3)
        d = m.get("details") or {}
        out.append({"name": name, "size": m.get("size", 0), "params": d.get("parameter_size", ""),
                    "quant": d.get("quantization_level", ""), "caps": c})
    out.sort(key=lambda x: x["name"])
    return out


def speed(name: str, num_ctx: int) -> dict:
    """Probă de viteză, cu contextul folosit în chat: tokeni pe secundă și cât din model stă în placa video."""
    full = installed(check_name(name))
    if not full:
        raise OllamaError(f"Modelul {name} nu e descărcat.")
    r = api("/api/generate", {"model": full, "stream": False, "keep_alive": CONFIG.get("keep_alive", "30m"), "options": {"num_ctx": num_ctx, "num_predict": 128},
                              "prompt": "Descrie în câteva fraze ce conține un plan de amplasament și delimitare a imobilului."}, timeout=600)
    sec = (r.get("eval_duration") or 0) / 1e9
    run = next((m for m in api("/api/ps", timeout=10).get("models") or [] if full in (m.get("name"), m.get("model"))), {})
    size = run.get("size") or 0
    return {"model": full, "tokens_s": round((r.get("eval_count") or 0) / sec, 1) if sec else 0, "load_s": round((r.get("load_duration") or 0) / 1e9, 1),
            "gpu": round(100 * (run.get("size_vram") or 0) / size) if size else None, "gb": round(size / 1e9, 1), "context": num_ctx}


def default_model(models: list[dict]) -> str:
    want = CONFIG.get("default_model") or ""
    names = [m["name"] for m in models]
    if want in names:
        return want
    return names[0] if names else ""


def fit_history(msgs: list[dict], num_ctx: int, reserve: int = 3000) -> tuple[list[dict], int]:
    """Lasă deoparte mesajele cele mai vechi care nu mai încap în context (aprox. 3,5 caractere pe token).
    Mesajul de sistem și ultimul mesaj al utilizatorului rămân mereu."""
    budget = max(1000, num_ctx - reserve) * 3.5
    system = [m for m in msgs if m["role"] == "system"]
    rest = [m for m in msgs if m["role"] != "system"]
    used = sum(len(m["content"]) for m in system)
    kept: list[dict] = []
    for m in reversed(rest):
        n = len(m["content"])
        if kept and used + n > budget:
            break
        kept.append(m)
        used += n
    kept.reverse()
    return system + kept, len(rest) - len(kept)


class Link:
    """Legătura unui răspuns cu Ollama, care poate fi tăiată din alt fir, chiar și cât modelul încă se încarcă."""
    def __init__(self):
        self.sock, self.closed = None, False

    def open(self, path: str, body: dict, timeout: int):
        u = urllib.parse.urlparse(base_url())
        cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        con = cls(u.hostname, u.port, timeout=timeout)
        con.connect()
        self.sock = con.sock
        if self.closed:
            self.close()
        con.request("POST", u.path + path, json.dumps(body).encode(), {"Content-Type": "application/json", "Connection": "close"})
        return con.getresponse()

    def close(self):
        self.closed = True
        try:
            if self.sock:
                self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def chat_stream(body: dict, first: dict | None = None, link: Link | None = None):
    """Generator NDJSON pentru browser: {"type": "meta"|"thinking"|"delta"|"done"|"error", ...}."""
    def line(obj):
        return json.dumps(obj, ensure_ascii=False) + "\n"

    if first:
        yield line({"type": "meta", **first})
    link = link or Link()
    for attempt in (1, 2):
        try:
            done = False
            with link.open("/api/chat", body, timeout=600) as r:
                if r.status >= 400:
                    try:
                        msg = json.loads(r.read()).get("error") or f"Ollama a răspuns cu eroarea {r.status}."
                    except ValueError:
                        msg = f"Ollama a răspuns cu eroarea {r.status}."
                    if attempt == 1 and "think" in body and "think" in msg.lower():
                        body = {k: v for k, v in body.items() if k != "think"}     # modelul nu știe „gândire”
                        continue
                    yield line({"type": "error", "message": msg})
                    return
                for raw in r:
                    try:
                        d = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if d.get("error"):
                        yield line({"type": "error", "message": d["error"]})
                        return
                    msg = d.get("message") or {}
                    if msg.get("thinking"):
                        yield line({"type": "thinking", "content": msg["thinking"]})
                    if msg.get("content"):
                        yield line({"type": "delta", "content": msg["content"]})
                    if d.get("done"):
                        done = True
                        yield line({"type": "done", "reason": d.get("done_reason", ""),
                                    "tokens": d.get("eval_count", 0),
                                    "seconds": round((d.get("eval_duration") or 0) / 1e9, 1)})
            if not done:
                yield line({"type": "error", "message": "Ollama a închis răspunsul înainte de final (posibil lipsă de "
                                                       "memorie pe placa video). Vezi jurnalul în Server Manager → eSurvey AI Hub."})
            return
        except (http.client.HTTPException, OSError, OllamaError) as e:
            yield line({"type": "error", "message": "Ollama nu răspunde: " + str(e)[:200]})
            return
