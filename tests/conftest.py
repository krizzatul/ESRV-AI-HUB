import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pyotp
import pytest

# datele testelor stau într-un dosar temporar, niciodată în data/ al instalării
os.environ["HUB_DATA_DIR"] = tempfile.mkdtemp(prefix="hub-test-")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, main  # noqa: E402
from app.config import CONFIG, CONFIG_FILE, USERS_FILE  # noqa: E402

ADMIN_SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
USER_SECRET = "KRSXG5CTMVRXEZLUKRSXG5CTMVRXEZLU"
PASSWORD = "Parola-Test-12345"


@pytest.fixture(autouse=True)
def _twofa_pornit():
    """Testele de securitate verifică 2FA pornit; testele pentru 2FA oprit îl opresc explicit."""
    old = CONFIG.get("twofa")
    CONFIG["twofa"] = True
    yield
    CONFIG["twofa"] = old


def _reset():
    auth._sessions.clear(); auth._failures.clear(); auth._user_failures.clear()
    auth._code_fails.clear(); auth._used_codes.clear()
    USERS_FILE.unlink(missing_ok=True)


@pytest.fixture
def users():
    saved = dict(CONFIG)
    _reset()
    auth.set_user("sef", PASSWORD, ADMIN_SECRET, "admin", "Șef birou")
    auth.set_user("ana", PASSWORD, USER_SECRET, "utilizator", "Ana")
    yield
    _reset()
    CONFIG.clear(); CONFIG.update(saved)
    CONFIG_FILE.unlink(missing_ok=True)


def _client(user: str, secret: str):
    token = auth.create_session(user, "127.0.0.1", "pytest")
    c = TestClient(main.app, base_url="https://127.0.0.1", client=("192.168.50.20", 50000), raise_server_exceptions=False,
                   headers={"X-Hub-Request": "1"}, cookies={auth.SESSION_COOKIE: token})
    c.token = token
    c.code = lambda: pyotp.TOTP(secret).now()
    return c


@pytest.fixture
def admin(users):
    return _client("sef", ADMIN_SECRET)


@pytest.fixture
def user(users):
    return _client("ana", USER_SECRET)


@pytest.fixture
def anon():
    return TestClient(main.app, base_url="https://127.0.0.1", client=("192.168.50.20", 50000), raise_server_exceptions=False)


class _FakeOllama(BaseHTTPRequestHandler):
    """Un Ollama simulat: două modele de chat (unul cu „gândire”) și unul doar de embedding."""
    last_chat = None
    extra: list = []          # modele în plus: [(nume, capabilități)]
    page_text = "EXTRAS DE CARTE FUNCIARĂ nr. 108234 Tuzla, teren intravilan în suprafață de 500 mp"
    reads = 0
    mute: dict = {}           # {model: câte feluri de cereri rămân fără text}: 1 = doar cele obișnuite, 2 = și cele cu răspunsul început
    looped = ""               # ce răspunde când se blochează repetând același lucru, până i se descurajează repetiția

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/api/version":
            return self._json({"version": "0.13.0"})
        if self.path == "/api/tags":
            return self._json({"models": [
                {"name": "qwen3:8b", "size": 5_200_000_000, "details": {"parameter_size": "8.2B", "quantization_level": "Q4_K_M"}},
                {"name": "bge-m3:latest", "size": 1_200_000_000, "details": {}},
                {"name": "llama3.1:8b", "size": 4_900_000_000, "details": {"parameter_size": "8.0B"}},
                *({"name": n, "size": 1, "details": {}} for n, _ in _FakeOllama.extra)]})
        if self.path == "/api/ps":
            return self._json({"models": [{"name": "qwen3:8b", "size": 8_000_000_000, "size_vram": 6_000_000_000}]})
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path == "/api/show":
            caps = {"qwen3:8b": ["completion", "thinking", "tools"], "bge-m3:latest": ["embedding"],
                    "llama3.1:8b": ["completion", "tools"], **dict(_FakeOllama.extra)}
            return self._json({"capabilities": caps.get(body.get("model"), [])})
        if self.path == "/api/embed":            # „sac de cuvinte” determinist: texte cu aceleași cuvinte ies apropiate
            import zlib
            from app.doctext import tokens
            out = []
            for t in body["input"]:
                v = [0.001] * 64
                for w in tokens(t):
                    v[zlib.crc32(w.encode()) % 64] += 1.0
                out.append(v)
            return self._json({"embeddings": out})
        if self.path == "/api/generate":
            return self._json({"eval_count": 100, "eval_duration": 2_500_000_000, "load_duration": 1_000_000_000, "done": True})
        if self.path == "/api/chat" and body.get("stream") is False:       # citirea unei scanări
            _FakeOllama.reads += 1
            if _FakeOllama.looped and "repeat_penalty" not in body["options"]:
                return self._json({"message": {"content": _FakeOllama.looped}, "done": True, "done_reason": "length"})
            started = body["messages"][-1]["role"] == "assistant"
            if _FakeOllama.mute.get(body["model"], 0) > started:              # a raționat până la limită, fără să scrie textul
                return self._json({"message": {"content": "", "thinking": "Mă gândesc la pagină…"}, "done": True, "done_reason": "length"})
            return self._json({"message": {"content": _FakeOllama.page_text}, "done": True})
        if self.path == "/api/chat":
            _FakeOllama.last_chat = body
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            parts = []
            if body.get("think"):
                parts.append({"message": {"role": "assistant", "thinking": "Mă gândesc."}, "done": False})
            parts += [{"message": {"role": "assistant", "content": "Bună "}, "done": False},
                      {"message": {"role": "assistant", "content": "ziua!"}, "done": False},
                      {"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop",
                       "eval_count": 3, "eval_duration": 1_500_000_000}]
            for p in parts:
                self.wfile.write((json.dumps(p) + "\n").encode())
                self.wfile.flush()
            return None
        self._json({"error": "not found"}, 404)


@pytest.fixture
def ollama(monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllama)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    monkeypatch.setitem(CONFIG, "ollama_url", f"http://127.0.0.1:{srv.server_address[1]}")
    from app import ollama as mod
    mod._caps_cache.clear()
    _FakeOllama.extra, _FakeOllama.reads, _FakeOllama.mute, _FakeOllama.looped = [], 0, {}, ""
    yield _FakeOllama
    srv.shutdown()
