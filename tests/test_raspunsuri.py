"""Răspunsurile care continuă pe server când pagina se închide."""
import json
import threading
import time

import pytest

from app import chats, jobs, main, ollama as ol
from app.config import CONFIG

from .conftest import _client


@pytest.fixture(autouse=True)
def curat(tmp_path, monkeypatch):
    monkeypatch.setattr(chats, "CHATS_DIR", tmp_path / "chats")
    jobs._jobs.clear()
    yield
    for j in list(jobs._jobs.values()):
        j.stop(gone=True)
    jobs._jobs.clear()


@pytest.fixture
def model(monkeypatch):
    """Un model care scrie doar cât i se dă voie."""
    class M:
        go, sent = threading.Semaphore(0), []

    m = M()

    def stream(body, first=None, link=None):
        m.sent.append(body["messages"])
        yield json.dumps({"type": "meta", **first}) + "\n"
        for i in range(3):
            while not m.go.acquire(timeout=0.02):
                if link.closed:
                    return
            yield json.dumps({"type": "delta", "content": f"p{i} "}) + "\n"
        yield json.dumps({"type": "done", "reason": "stop", "tokens": 9, "seconds": 2.0}) + "\n"

    monkeypatch.setattr(ol, "chat_stream", stream)
    return m


def begin(user="ana", chat=None, **k):
    d = {"chat": chat, "model": "qwen3:8b", "content": "Ce e un PAD?", **k}
    return main._start_answer(user, d, "192.168.50.20")[0]


def wait(fn):
    for _ in range(300):
        if fn():
            return
        time.sleep(0.01)
    raise AssertionError("nu s-a întâmplat la timp")


def ev(r):
    return [json.loads(x) for x in r.text.splitlines()]


def test_continua_fara_pagina(user, model):
    j = begin()                                                      # nimeni nu urmărește
    c = user.get(f"/api/chats/{j.cid}").json()
    assert c["live"] and [m["role"] for m in c["messages"]] == ["user"]                    # întrebarea e deja salvată
    assert user.get("/api/chats").json()[0]["live"] is True
    model.go.release(3)
    wait(lambda: j.done)
    row = user.get("/api/chats").json()[0]
    assert (row["live"], row["unread"], row["title"]) == (False, True, "Ce e un PAD?")
    a = user.get(f"/api/chats/{j.cid}").json()["messages"][1]
    assert (a["content"], a["stats"], a["model"]) == ("p0 p1 p2 ", "9 tokeni în 2.0 s", "qwen3:8b") and "error" not in a
    assert user.get("/api/chats").json()[0]["unread"] is False       # văzut


def test_reluare_de_unde_a_ramas(user, model):
    j = begin()
    model.go.release(3)
    wait(lambda: j.done)
    full = ev(user.get(f"/api/chats/{j.cid}/stream"))
    assert [e["type"] for e in full] == ["job", "meta", "delta", "delta", "delta", "done", "end"]
    assert ev(user.get(f"/api/chats/{j.cid}/stream", params={"start": 3})) == full[3:]
    assert user.get("/api/chats").json()[0]["unread"] is False
    assert user.get("/api/chats/aaaaaaaaaaaa/stream").status_code == 404


def test_istoricul_e_cel_de_pe_server(user, model):
    model.go.release(6)
    r = ev(user.post("/api/chat", json={"chat": None, "model": "qwen3:8b", "content": "Unu"}))
    cid = r[0]["chat"]
    assert r[-1] == {"type": "end", "stats": "9 tokeni în 2.0 s", "error": ""}
    user.post("/api/chat", json={"chat": cid, "model": "qwen3:8b", "content": "Doi"})
    assert [m["content"] for m in model.sent[1] if m["role"] != "system"] == ["Unu", "p0 p1 p2 ", "Doi"]
    assert len(user.get(f"/api/chats/{cid}").json()["messages"]) == 4


def test_oprire_si_cerere_din_nou(user, model):
    j = begin()
    assert user.post("/api/chat", json={"chat": j.cid, "model": "qwen3:8b", "content": "alta"}).status_code == 409
    assert user.post("/api/chats", json={"id": j.cid, "messages": []}).status_code == 409
    assert user.post(f"/api/chats/{j.cid}/stop").status_code == 200
    m = user.get(f"/api/chats/{j.cid}").json()
    assert m["live"] is False and m["messages"][1]["error"] == "Oprit." and j.link.closed
    wait(lambda: not any(t.name == f"raspuns-{j.cid}" for t in threading.enumerate()))
    model.go.release(3)
    user.post("/api/chat", json={"chat": j.cid, "model": "qwen3:8b", "retry": True})
    m = user.get(f"/api/chats/{j.cid}").json()["messages"]
    assert [x["content"] for x in m] == ["Ce e un PAD?", "p0 p1 p2 "]
    assert user.post("/api/chat", json={"chat": j.cid, "model": "qwen3:8b", "retry": True}).status_code == 400


def test_cererea_gresita_nu_lasa_urme(user, model):
    for body in ({"content": " "}, {"content": "x", "attachments": [{"id": "0" * 12}]}, {"content": "x", "collections": ["0" * 12]}, {"retry": True}):
        assert user.post("/api/chat", json={"chat": None, "model": "qwen3:8b", **body}).status_code in (400, 404)
    assert user.post("/api/chat", json={"chat": "b" * 12, "model": "qwen3:8b", "content": "x"}).status_code == 404
    assert user.get("/api/chats").json() == [] and not jobs.live("ana")


def test_stergerea_opreste(user, admin, model):
    j = begin()
    assert user.delete(f"/api/chats/{j.cid}").status_code == 200
    assert j.done and user.get("/api/chats").json() == []
    k = begin()
    assert admin.post("/api/admin/users", json={"action": "delete", "user": "ana", "code": admin.code()}).status_code == 200
    assert k.done and k.link.closed


def test_fiecare_cu_raspunsurile_lui(user, admin, anon, model):
    j = begin()
    assert admin.get(f"/api/chats/{j.cid}/stream").status_code == 404
    admin.post(f"/api/chats/{j.cid}/stop")
    assert not j.done
    assert anon.get(f"/api/chats/{j.cid}/stream").status_code == 401
    assert anon.post(f"/api/chats/{j.cid}/stop", headers={"X-Hub-Request": "1"}).status_code == 401


def test_limita_pe_utilizator(user, model):
    for _ in range(jobs.MAX_PER_USER):
        begin()
    assert user.post("/api/chat", json={"chat": None, "model": "qwen3:8b", "content": "x"}).status_code == 409


def test_limita_de_timp(user, model, monkeypatch):
    monkeypatch.setattr(jobs, "MAX_SECONDS", -1)
    j = begin()
    wait(lambda: j.done)
    assert "peste o oră" in user.get(f"/api/chats/{j.cid}").json()["messages"][1]["error"]


def test_oprirea_taie_legatura_cu_ollama(users, monkeypatch):
    """Și cât modelul încă se încarcă (Ollama nu a trimis nimic)."""
    import socket
    srv = socket.create_server(("127.0.0.1", 0))
    monkeypatch.setitem(CONFIG, "ollama_url", f"http://127.0.0.1:{srv.getsockname()[1]}")
    j = begin()
    con, _ = srv.accept()
    con.settimeout(5)
    con.recv(65536)
    t = time.time()
    j.stop()
    while con.recv(65536):
        pass
    assert time.time() - t < 3 and j.answer["error"] == "Oprit."
    con.close(); srv.close()


def test_ollama_oprit(users, monkeypatch):
    monkeypatch.setitem(CONFIG, "ollama_url", "http://127.0.0.1:9")
    j = begin()
    wait(lambda: j.done)
    assert "Ollama nu răspunde" in _client("ana", "").get(f"/api/chats/{j.cid}").json()["messages"][1]["error"]
