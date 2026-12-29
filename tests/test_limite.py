"""0.18.5: corpul se numără pe măsură ce sosește, citirile grele merg la rând, numele fișierelor vin în antet."""
import asyncio

import pytest
from fastapi import HTTPException

from app import acte, main, web
from app.config import CONFIG


def parts(n, size=1024 * 1024):
    for _ in range(n):
        yield b" " * size


def test_corpul_fara_marime_declarata_e_limitat(user, anon):
    assert anon.post("/api/login", content=parts(2, 40 * 1024)).status_code == 413
    assert anon.post("/api/login", json={"username": "x", "password": "y"}).status_code == 401
    assert user.post("/api/calc", content=parts(17)).status_code == 413
    assert user.post("/api/cf", content=parts(17)).status_code == 413
    assert user.post("/api/calc", content=b"\xff{").status_code == 400
    assert user.post("/api/calc", content=b"[" * 200000).status_code == 400
    assert user.post("/api/calc", content=b"[]").status_code == 400


def test_pagina_scanata_prea_mare_nu_se_mai_decodeaza(monkeypatch):
    from app import doctext
    monkeypatch.setattr(doctext, "ocr_model", lambda: "m")
    monkeypatch.setattr(acte.base64, "b64decode", lambda *a, **k: pytest.fail("decodat"))
    with pytest.raises(ValueError, match="nu poate fi citită"):
        acte._picture("A" * (acte.PAGE_BYTES * 4 // 3 + 5), "")


def test_citirile_merg_la_rand(monkeypatch):
    monkeypatch.setitem(CONFIG, "scan_parallel", 2)
    line, now, most, order = web.Line("scan_parallel"), [0], [0], []

    async def work(user, i, fail=False):
        async with line.turn(user):
            now[0] += 1
            most[0] = max(most[0], now[0])
            order.append(i)
            await asyncio.sleep(0.02)
            now[0] -= 1
            if fail:
                raise RuntimeError

    async def go():
        r = await asyncio.gather(*(work("ana", i, i == 1) for i in range(web.Line.MINE)), work("ana", 99), work("dan", 50), return_exceptions=True)
        assert isinstance(r[1], RuntimeError) and isinstance(r[-2], HTTPException) and r[-2].status_code == 429 and r[-1] is None
        gone = [asyncio.create_task(work("ana", 60 + i)) for i in range(3)]        # cine renunță cât așteaptă nu blochează rândul
        await asyncio.sleep(0.01)
        gone[2].cancel()
        await asyncio.gather(*gone, return_exceptions=True)
    asyncio.run(go())
    assert most[0] == 2 and order == [0, 1, 2, 3, 4, 5, 50, 60, 61] and line.queue == []


def test_numele_fisierului_vine_in_antet(user, monkeypatch):
    seen = []
    monkeypatch.setattr(main, "_read_act", lambda p, name, rol="": seen.append((name, rol)) or {"tip": "gol", "nume": name})
    url = "/api/actualizare/fisier"
    assert user.post(url, params={"rol": "ci"}, headers={"x-fisier": "CI%20%C8%98tefan.pdf"}, content=b"x").status_code == 200
    assert user.post(url, params={"name": "vechi.pdf"}, content=b"x").status_code == 200        # pagină deschisă dinainte de actualizare
    assert user.post(url, content=b"x").status_code == 400
    assert seen == [("CI Ștefan.pdf", "ci"), ("vechi.pdf", "")]
    r = user.post("/api/attach", headers={"x-fisier": "not%C4%83.txt"}, content=b"salut")
    assert r.status_code == 200 and r.json()["name"] == "notă.txt"
