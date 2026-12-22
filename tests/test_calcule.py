"""Calculele topografice exacte, șabloanele și uneltele din Setări."""
import io
import json
import math

import ezdxf
import pytest

from app import sabloane, topo
from app.config import CONFIG, DEFAULT_SYSTEM_PROMPT

SQ = "1 305123.456 789456.123\n2 305143.456 789456.123\n3 305143.456 789486.123\n4 305123.456 789486.123"


@pytest.mark.parametrize("text", [
    SQ, SQ.replace(".", ","), SQ.replace(" ", "\t"), SQ.replace(" ", ";"), SQ.replace(" ", ","), SQ.replace(" ", ", "),
    "Nr X Y\n" + SQ, SQ + "\n" + SQ.split("\n")[0].replace("1 ", "5 ", 1),
    "\n".join(f"{n} {x[:3]}.{x[3:].replace('.', ',')} {y[:3]}.{y[3:].replace('.', ',')}" for n, x, y in (r.split() for r in SQ.split("\n"))),
    "\n".join(f"P{n}: X={x} m, Y={y} m" for n, x, y in (r.split() for r in SQ.split("\n"))),
    "\n".join(f"{n} {y} {x} 12.5" for n, x, y in (r.split() for r in SQ.split("\n"))),              # est, nord, cotă (din AutoCAD)
])
def test_suprafata_in_toate_formatele(text):
    r = topo.compute(text)
    assert r["system"] == "stereo70" and len(r["points"]) == 4
    assert r["area"] == pytest.approx(600, abs=1e-6) and r["length"] == pytest.approx(100, abs=1e-6)
    assert [round(s["t"], 6) for s in r["sides"]] == [0, 100, 200, 300]          # nord, est, sud, vest în grade centezimale
    assert r["points"][0]["x"] == pytest.approx(305123.456)


def test_antetul_spune_ordinea():
    a = topo.compute("Y X\n1 450000 350000\n2 450010 350000")
    assert a["points"][0]["x"] == 350000 and round(a["sides"][0]["t"], 6) == 100


def test_contur_incrucisat_nu_da_suprafata():
    r = topo.compute("1 0 0\n2 10 10\n3 0 10\n4 10 0")
    assert r["area"] is None and "intersectează" in r["notes"][0] and r["points"][1]["n"] == "2"


def test_precizia_la_coordonate_mari():
    n = 720
    pts = [(300000 + 50 * math.cos(2 * math.pi * i / n), 790000 + 50 * math.sin(2 * math.pi * i / n)) for i in range(n)]
    r = topo.compute("\n".join(f"{x!r} {y!r}" for x, y in pts))
    assert r["area"] == pytest.approx(n / 2 * 2500 * math.sin(2 * math.pi / n), abs=1e-5)


def test_stereo_geografic():
    assert topo.to_stereo(46, 25) == pytest.approx((500000, 500000), abs=200)       # centrul proiecției, cu decalajul dintre datumuri
    x, y = topo.to_stereo(*topo.to_geo(305123.456, 789456.123))
    assert (x, y) == pytest.approx((305123.456, 789456.123), abs=0.002)
    for t in ("44.1413, 28.6233\n44.1420, 28.6240", "28.6233 44.1413\n28.6240 44.1420", "44°08'28.68\"N 28°37'23.88\"E\n44°08'31.2\" 28°37'26.4\""):
        r = topo.compute(t)
        assert r["system"] == "geo" and abs(r["points"][0]["x"] - 299993.5) < 1 and "TransDatRO" in " ".join(r["notes"])


@pytest.mark.parametrize("text", ["Ce acte trebuie?", "Legea 350/2001 și Legea 7/1996, art. 47", "Terenul de 300000 mp costă 250000 lei\nIar altul 100 lei",
                                  "Tel. 0736 387 900\nCUI 41234567", "1 0 0\n2 10 0\n3 10 10"])
def test_chatul_nu_vede_coordonate_unde_nu_sunt(text):
    assert topo.for_chat(text) is None


def test_calcul_in_chat(user, ollama):
    r = user.post("/api/chat", json={"model": "llama3.1:8b", "messages": [{"role": "user", "content": "Ce suprafață are?\n" + SQ}]})
    ev = [json.loads(x) for x in r.text.splitlines()]
    assert ev[0]["type"] == "meta" and ev[1]["type"] == "delta" and "600,00 m²" in ev[1]["content"]
    assert "Bună ziua!" in "".join(e.get("content", "") for e in ev[2:])
    sent = ollama.last_chat["messages"]
    assert "CALCULE EXACTE" in sent[-1]["content"] and "Nu recalcula" in sent[0]["content"]
    user.post("/api/chat", json={"model": "llama3.1:8b", "messages": [{"role": "user", "content": "Bună"}]})
    assert "CALCULE" not in json.dumps(ollama.last_chat)


def test_pagina_calcule(user):
    r = user.post("/api/calc", json={"text": SQ}).json()
    assert r["area"] == pytest.approx(600) and 43 < r["points"][0]["lat"] < 45
    d = user.post("/api/calc/dxf", json={"text": SQ})
    doc = ezdxf.read(io.StringIO(d.text.replace("\r\n", "\n")))
    c = doc.modelspace().query("LWPOLYLINE")[0]
    assert c.closed and tuple(c.get_points("xy")[0]) == pytest.approx((789456.123, 305123.456)) and not doc.audit().errors
    assert user.post("/api/calc", json={"text": "abc"}).status_code == 400
    assert user.post("/api/calc", json={"text": "1 300000 700000\n" * 2500}).status_code == 400


def test_sabloane_si_drepturi(admin, user):
    sabloane.FILE.unlink(missing_ok=True)
    rows = user.get("/api/templates").json()
    assert len(rows) == len(sabloane.DEFAULTS) and not rows[0]["can_edit"]
    com = rows[0]["id"]
    for bad in ({"id": com, "title": "x", "text": "y"}, {"title": "x", "text": "y", "shared": True}, {"title": "", "text": "y"}):
        assert user.post("/api/templates", json=bad).status_code == 400
    assert user.delete("/api/templates/" + com).status_code == 400
    mine = user.post("/api/templates", json={"title": "Al meu", "text": "Întrebare [x]"}).json()["id"]
    assert mine not in [x["id"] for x in admin.get("/api/templates").json()]          # cel personal nu se vede la alții
    assert admin.delete("/api/templates/" + mine).status_code == 400
    sid = admin.post("/api/templates", json={"title": "Nou", "text": "Text", "shared": True}).json()["id"]
    assert sid in [x["id"] for x in user.get("/api/templates").json()]
    assert admin.post("/api/admin/users", json={"action": "delete", "user": "ana", "code": admin.code()}).status_code == 200
    left = [x["id"] for x in json.loads(sabloane.FILE.read_text(encoding="utf-8"))["items"]]
    assert mine not in left and sid in left
    sabloane.FILE.unlink()


def test_setari_liste_text_implicit_si_proba(admin, user, ollama):
    s = admin.get("/api/admin/settings").json()
    assert s["default_prompt"] == DEFAULT_SYSTEM_PROMPT and {"name": "bge-m3:latest", "caps": ["embedding"]} in s["models"]
    r = admin.post("/api/admin/test-model", json={"model": "qwen3:8b"}).json()
    assert r["tokens_s"] == 40.0 and r["gpu"] == 75 and r["context"] == CONFIG["context"]
    assert admin.post("/api/admin/test-model", json={"model": "lipsa:1b"}).status_code == 400
    assert user.post("/api/admin/test-model", json={"model": "qwen3:8b"}).status_code == 403
