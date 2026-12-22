"""Dosarul documentelor ales din Server Manager: verificare la pornire, disc lipsă, revenire."""
import json

import pytest

from app import docindex, docs


@pytest.fixture
def loc(tmp_path, monkeypatch):
    root = tmp_path / "D" / "Documente"
    for k, v in {"ROOT": root, "DB_FILE": root / "documente.db", "FILES_DIR": root / "documente", "STATE_FILE": tmp_path / "s.json", "problem": ""}.items():
        monkeypatch.setattr(docs, k, v)
    monkeypatch.setattr(docindex, "_last", {"requeue": 0.0, "ready": False})
    return root


def test_disc_lipsa_nu_creeaza_baza_goala(user, loc):
    assert docindex._prepare() is False
    assert not loc.exists() and json.loads(docs.STATE_FILE.read_text(encoding="utf-8"))["ok"] is False
    r = user.get("/api/docs/collections")
    assert r.status_code == 400 and "nu sunt disponibile" in r.json()["detail"]
    assert user.get("/api/chats").status_code == 200              # restul Hub-ului merge
    loc.mkdir(parents=True)                                       # discul a revenit
    assert docindex._prepare() is True
    st = json.loads(docs.STATE_FILE.read_text(encoding="utf-8"))
    assert st["ok"] is True and st["dir"] == str(loc) and user.get("/api/docs/collections").status_code == 200
    assert list((loc / "documente").iterdir()) == []              # fișierul de probă nu rămâne


def test_baza_stricata(loc):
    loc.mkdir(parents=True)
    docs.DB_FILE.write_bytes(b"nu e o baza de date" * 100)
    assert "nu sunt disponibile" in docs.check()
