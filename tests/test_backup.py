"""Copia de siguranță: criptare, verificare, eșecuri vizibile și restaurare, inclusiv pe o instalare nouă, cu altă cheie Windows."""
import base64
import io
import json
import os
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from app import attach, auth, backup, chats, docs, sabloane, sealed, secretbox
from app.config import BASE_DIR, CONFIG, CONFIG_FILE, DATA_DIR, USERS_FILE

from .conftest import ADMIN_SECRET, PASSWORD

PW = "Parola copiilor 2026"
URL = "/api/admin/backup"


@pytest.fixture
def windows(monkeypatch):
    """DPAPI simulat: ce criptează un „calculator” nu se poate decripta pe altul. Întoarce funcția care schimbă calculatorul."""
    key = {"v": b"A"}

    def call(protect_, data):
        if protect_:
            return key["v"] + data[::-1]
        if data[:1] != key["v"]:
            raise OSError("altă cheie")
        return data[1:][::-1]
    monkeypatch.setattr(secretbox, "available", lambda: True)
    monkeypatch.setattr(secretbox, "_call", call)
    return lambda k: key.update(v=k)


@pytest.fixture
def clean(monkeypatch):
    def wipe():
        for p in list(DATA_DIR.iterdir()):
            if p.name in ("config.json", "users.json"):
                continue
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        docs._ready.clear()
        docs.closed = docs.problem = ""
        backup.gate.update(closed="", active=0)
        backup._state.update(running=False)
    wipe()
    yield wipe
    wipe()


@pytest.fixture
def hub(admin, clean, windows, tmp_path):
    """Un Hub cu de toate: două conturi, conversații, un document, un atașament, un șablon și setări proprii."""
    CONFIG["system_prompt"] = "Instrucțiunile mele"
    from app.config import save_config
    save_config(CONFIG)
    auth.set_user("sef", PASSWORD, ADMIN_SECRET, "admin", "Șef birou")      # rescris cu DPAPI simulat
    chats.save_chat("sef", {"messages": [{"role": "user", "content": "Întrebare despre țarină"}, {"role": "assistant", "content": "Răspuns"}]})
    chats.save_chat("ana", {"messages": [{"role": "user", "content": "A Anei"}]})
    cid = docs.save_collection("sef", {"name": "Legislație", "access": {"ana": "citire"}})
    tmp = tmp_path / "x"
    tmp.write_bytes("Legea 7/1996, art. 1".encode() * 1000)
    did = docs.add_document("sef", cid, "2026", "lege.txt", ".txt", tmp, "sha")["id"]
    tmp.write_bytes(b"\x89PNG\r\n\x1a\n" + os.urandom(5000))
    aid = attach.add("ana", "poza.png", ".png", tmp)["id"]
    with docs.db() as con:
        con.execute("UPDATE atasamente SET status = 'procesare'")
    sabloane.save("sef", {"title": "Al meu", "text": "Text", "shared": True})
    auth.audit("sef", "acțiune veche")
    admin.dest = tmp_path / "Copii"
    admin.ids = (cid, did, aid)
    return admin


def save(c, **k):
    return c.post(URL, json={"enabled": True, "dest": str(c.dest), "time": "02:30", "keep": 3, "passphrase": PW, "code": c.code(), **k})


def wait():
    for _ in range(600):
        if not backup._state["running"]:
            return backup.history()[0]
        time.sleep(0.05)
    raise AssertionError("nu s-a terminat")


def copy(c):
    auth._used_codes.clear()
    assert save(c).status_code == 200
    assert c.post(URL + "/run").status_code == 200
    h = wait()
    assert h["status"] == "ok", h
    return h["file"]


def snapshot():
    return {p.relative_to(DATA_DIR).as_posix(): p.read_bytes() for p in DATA_DIR.rglob("*") if p.is_file() and p.name != "backup_history.json"
            and p.name != "audit.log" and p.name != "stare_documente.json"}


# ------------------------------------------------------------ fișierul criptat
@pytest.mark.parametrize("size", [0, 1, sealed.CHUNK - 1, sealed.CHUNK, sealed.CHUNK + 1, 2 * sealed.CHUNK + 77])
def test_criptare_pe_bucati(size):
    data, raw = os.urandom(size), io.BytesIO()
    w = sealed.Writer(raw, PW)
    for i in range(0, size, 1_000_003):
        w.write(data[i:i + 1_000_003])
    w.close()
    assert io.BufferedReader(sealed.Reader(raw, PW)).read() == data
    blob = raw.getvalue()
    with pytest.raises(sealed.BadPassword):
        sealed.Reader(io.BytesIO(blob), PW + "x")
    for bad in (blob[:-1], blob[:-(sealed.CHUNK + 16)] if size > sealed.CHUNK else blob[:45], blob + b"x", blob[:60 - 5] + bytes([blob[55] ^ 1]) + blob[56:]):
        with pytest.raises(sealed.SealError):
            io.BufferedReader(sealed.Reader(io.BytesIO(bad), PW)).read()


# ------------------------------------------------------------ copiere
def test_copia_e_criptata_si_verificata(hub):
    name = copy(hub)
    blob = (hub.dest / name).read_bytes()
    assert not any(x in blob for x in (b"manifest", b"users.json", b"Legea 7", ADMIN_SECRET.encode()))
    assert [p.name for p in hub.dest.iterdir()] == [name]
    disc = CONFIG_FILE.read_text(encoding="utf-8")
    assert PW not in disc and '"passphrase": "dpapi:' in disc
    st = hub.get(URL).json()
    assert PW not in json.dumps(st) and st["cfg"]["has_passphrase"] and st["alert"] == "" and st["last_ok"]["file"] == name
    with backup._open(hub.dest / name, PW) as (z, man):
        assert man["accounts"] == {"ana": "utilizator", "sef": "admin"} and (man["chats"], man["docs"]) == (2, 1)
        assert json.loads(z.read("data/users.json"))["sef"]["totp"] == ADMIN_SECRET
        assert not any("_primire" in n or n.endswith(".hubsafe") or "history" in n for n in z.namelist())
    assert not list((docs.FILES_DIR / "_primire").glob("copie_*"))


def test_doar_administratorii(user, clean):
    assert user.get(URL).status_code == 403
    for p in ("", "/run", "/copies", "/inspect", "/restore"):
        assert user.post(URL + p, json={}).status_code == 403
    assert "backup_alert" in user.get("/api/me").json() and user.get("/api/me").json()["backup_alert"] == ""


def test_setari_gresite(hub, tmp_path, monkeypatch):
    def bad(**k):
        auth._used_codes.clear()
        r = save(hub, **k)
        assert r.status_code == 400, k
        return r.json()["detail"]
    assert "minim 12" in bad(passphrase="scurta")
    assert "parolă" in bad(passphrase="")
    assert "HH:MM" in bad(time="25:00")
    assert "între 1 și 365" in bad(keep=0)
    assert "întreagă" in bad(dest="Copii")
    assert "dosarele Hub-ului" in bad(dest=str(DATA_DIR / "copii"))
    assert "dosarele Hub-ului" in bad(dest=str(BASE_DIR))
    assert save(hub, code="000000").status_code == 403
    monkeypatch.setattr(Path, "mkdir", lambda *a, **k: (_ for _ in ()).throw(PermissionError(13, "refuzat")))
    assert "LOCAL SERVICE" in bad() and "icacls" in bad()
    assert not CONFIG.get("backup")


def test_pastreaza_numarul_ales(hub):
    copy(hub)
    for i in range(4):
        (hub.dest / f"aihub_2026-01-0{i + 1}_020000.hubsafe").write_bytes(b"veche")
    (hub.dest / "altceva.txt").write_text("al meu")
    time.sleep(1.1)
    new = copy(hub)
    names = sorted(p.name for p in hub.dest.iterdir())
    assert len(names) == 4 and new in names and "altceva.txt" in names


@pytest.mark.parametrize("ce", ["disc", "verificare", "secret", "json", "loc"])
def test_esecul_se_vede_si_nu_sterge_copiile_vechi(hub, monkeypatch, windows, ce):
    first = copy(hub)
    time.sleep(1.1)
    if ce == "disc":
        os.rename(hub.dest, str(hub.dest) + "2")
        text = "nu există"
    elif ce == "verificare":                         # NAS-ul întoarce altceva decât s-a scris
        real = backup._verify

        def flip(part, pw, man):
            b = bytearray(part.read_bytes())
            b[len(b) // 2] ^= 1
            part.write_bytes(b)
            real(part, pw, man)
        monkeypatch.setattr(backup, "_verify", flip)
        text = "stricată"
    elif ce == "secret":
        u = json.loads(USERS_FILE.read_text(encoding="utf-8"))
        u["ana"]["totp"] = "dpapi:" + base64.b64encode(b"Baltceva").decode()
        USERS_FILE.write_text(json.dumps(u), encoding="utf-8")
        text = "2FA al contului ana"
    elif ce == "json":
        (DATA_DIR / "chats" / "ana.json").write_text("{stricat", encoding="utf-8")
        text = "ana.json"
    else:
        monkeypatch.setattr(backup.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10, 10, 0))
        text = "loc"
    h = backup.run()
    assert h["status"] == "error" and text in h["error"], h
    if ce != "disc":
        assert [p.name for p in hub.dest.iterdir()] == [first]
    st = hub.get(URL).json()
    assert "a eșuat" in st["alert"] and text in st["alert"] and st["history"][0]["status"] == "error"
    assert "a eșuat" in hub.get("/api/me").json()["backup_alert"]


def test_document_fara_fisier(hub):
    cid, did, _ = hub.ids
    docs.file_path(cid, did, ".txt").unlink()
    copy(hub)
    assert "lege.txt" in backup.history()[0]["note"]


def test_fisier_sters_in_timpul_copiei(hub, monkeypatch):
    cid, did, _ = hub.ids
    real = backup._doc_files

    def gone():
        out = real()
        docs.delete_document("sef", did)
        return out
    monkeypatch.setattr(backup, "_doc_files", gone)
    copy(hub)
    assert backup.history()[0]["note"] == ""


# ------------------------------------------------------------ planificare
def test_planificare(hub):
    copy(hub)
    c, now = CONFIG["backup"], datetime(2027, 3, 1, 12, 0)
    c.update(time="02:30", changed=0)
    hist = lambda *rows: backup.HISTORY_FILE.write_text(json.dumps([{"id": str(i), "kind": "copie", "ts": t.timestamp(), "status": s, "trigger": g}
                                                                     for i, (t, s, g) in enumerate(rows)]), encoding="utf-8")
    hist((now - timedelta(days=1), "ok", "programat"))
    assert backup.due(now)                                                   # serverul era oprit la 02:30: se recuperează
    hist((now - timedelta(hours=1), "ok", "manual"))
    assert not backup.due(now)
    hist((now - timedelta(minutes=30), "error", "programat"))
    assert not backup.due(now) and backup.due(now + timedelta(minutes=31))
    hist(*[(now - timedelta(hours=2 + i), "error", "programat") for i in range(3)])
    assert not backup.due(now) and backup.due(now + timedelta(days=1))
    hist()
    c["changed"] = now.timestamp() - 60                                      # pornită după ora de azi
    assert not backup.due(now) and backup.due(now + timedelta(hours=15))
    c["enabled"] = False
    assert not backup.due(now + timedelta(days=3))


def test_lipsa_copiilor_se_vede(hub):
    copy(hub)
    assert backup.alert() == ""
    h = backup.history()
    h[0]["ts"] -= 3 * 86400
    backup.HISTORY_FILE.write_text(json.dumps(h), encoding="utf-8")
    CONFIG["backup"]["changed"] = 0
    assert "nicio copie" in backup.alert()


def test_o_singura_operatie(hub):
    copy(hub)
    backup._begin("copie")
    r = hub.post(URL + "/run")
    assert r.status_code == 400 and "Rulează deja" in r.json()["detail"]
    backup._end()


# ------------------------------------------------------------ restaurare
def restore(c, name, **k):
    auth._used_codes.clear()
    return c.post(URL + "/restore", json={"name": name, "code": c.code(), **k})


def test_restaurare_pe_instalare_noua(hub, clean, windows, anon):
    name = copy(hub)
    cid, did, aid = hub.ids
    clean()                                                                  # Windows nou: altă cheie, date goale, alt administrator
    USERS_FILE.unlink()
    CONFIG_FILE.unlink()
    windows(b"B")
    for k in ("backup", "system_prompt"):
        CONFIG.pop(k)
    CONFIG["port"] = 8777
    auth._sessions.clear()
    auth.set_user("nou", PASSWORD, ADMIN_SECRET, "admin")
    chats.save_chat("nou", {"messages": [{"role": "user", "content": "De probă"}]})
    docs.save_collection("nou", {"name": "Probă"})
    from .conftest import _client
    c = _client("nou", ADMIN_SECRET)
    here = {"dest": str(hub.dest), "passphrase": PW}
    assert [x["name"] for x in c.post(URL + "/copies", json=here).json()["copies"]] == [name]
    assert "greșită" in c.post(URL + "/inspect", json={**here, "name": name, "passphrase": "alta parola lunga"}).json()["detail"]
    r = c.post(URL + "/inspect", json={**here, "name": name}).json()
    assert r["docs"] == 1 and r["accounts"]["sef"] == "admin"
    assert restore(c, name, **here, ).status_code == 200
    h = wait()
    assert h["status"] == "ok" and h["kind"] == "restaurare", h
    assert c.get("/api/me").status_code == 401                               # toată lumea intră din nou, cu conturile din copie
    assert set(auth.get_users()) == {"sef", "ana"}
    r = anon.post("/api/login", json={"username": "sef", "password": PASSWORD, "code": c.code()})
    assert r.status_code == 200, r.text                                      # parola și telefonul vechi merg: 2FA e criptat cu cheia nouă
    assert base64.b64decode(json.loads(USERS_FILE.read_text(encoding="utf-8"))["sef"]["totp"][6:])[:1] == b"B"
    assert [x["title"] for x in chats.list_chats("sef")] == ["Întrebare despre țarină"] and not chats.list_chats("nou")
    assert [x["name"] for x in docs.collections("ana")] == ["Legislație"]
    assert docs.document_file("ana", did)[0].read_bytes().startswith("Legea 7/1996".encode())
    assert attach.original("ana", aid)[0].is_file() and attach.view("ana", aid)["status"] == "asteptare"
    assert "Al meu" in [x["title"] for x in sabloane.listing("ana")]
    assert CONFIG["system_prompt"] == "Instrucțiunile mele" and CONFIG["port"] == 8777
    assert CONFIG["backup"]["dest"] == str(hub.dest) and CONFIG["backup"]["passphrase"] == PW      # copiile zilnice continuă singure
    assert "acțiune veche" in (DATA_DIR / "audit_din_copie.log").read_text(encoding="utf-8")
    assert not (DATA_DIR / backup.WORK).exists() and not backup.JOURNAL.exists()
    assert (DATA_DIR / backup.ASIDE / "chats" / "nou.json").exists()         # ce era înainte se poate recupera
    assert backup.run()["status"] == "ok"
    admin = _client("sef", ADMIN_SECRET)
    assert admin.get(URL).json()["aside"] is True and admin.delete(URL + "/aside").status_code == 200
    assert not (DATA_DIR / backup.ASIDE).exists()


def test_documente_pe_alt_disc(hub, tmp_path, monkeypatch):
    name = copy(hub)
    root = tmp_path / "D"
    root.mkdir()
    for k, v in {"ROOT": root, "DB_FILE": root / "documente.db", "FILES_DIR": root / "documente"}.items():
        monkeypatch.setattr(docs, k, v)
    (root / "altceva.txt").write_text("nu e al Hub-ului")
    assert restore(hub, name).status_code == 200
    assert wait()["status"] == "ok"
    assert docs.document_file("sef", hub.ids[1])[0].is_relative_to(root) and (root / "altceva.txt").exists()
    assert not (root / backup.WORK).exists()


@pytest.mark.parametrize("la", [1, 4, 9])
def test_restaurarea_esuata_lasa_datele_neatinse(hub, monkeypatch, la):
    name = copy(hub)
    chats.save_chat("ana", {"messages": [{"role": "user", "content": "După copie"}]})
    before, real, n = snapshot(), os.rename, {"v": 0}

    def rename(a, b):
        n["v"] += 1
        if n["v"] == la:
            raise OSError("disc plin")
        real(a, b)
    monkeypatch.setattr(backup.os, "rename", rename)
    assert restore(hub, name).status_code == 200
    h = wait()
    assert h["status"] == "error" and "rămas cele dinainte" in h["error"], h
    assert snapshot() == before and not backup.JOURNAL.exists()
    assert hub.get("/api/chats").status_code == 200                          # sesiunea și Hub-ul merg mai departe


def test_oprire_brusca_in_timpul_restaurarii(hub):
    name = copy(hub)
    chats.save_chat("ana", {"messages": [{"role": "user", "content": "După copie"}]})
    before = snapshot()
    at = backup._stage(backup.source({}), name, PW)
    backup._adapt(at["data"])
    ops = backup._plan(at)
    backup._sync(backup.JOURNAL, backup._dump(ops))
    for op in ops[:4]:                                                       # curentul cade aici
        if op["had"]:
            backup._move(Path(op["cur"]), Path(op["old"]))
        if op["has"]:
            backup._move(Path(op["new"]), Path(op["cur"]))
    backup._log({**backup._entry("restaurare", "manual", "sef")})
    assert snapshot() != before
    backup.recover()
    assert snapshot() == before and not backup.JOURNAL.exists() and "Întreruptă" in backup.history()[0]["error"]


def test_copie_stricata_sau_nepotrivita(hub, monkeypatch):
    name = copy(hub)
    before = snapshot()
    with monkeypatch.context() as m:
        m.setattr(backup, "VERSION", "0.1.0")
        assert "Actualizează" in restore(hub, name).json()["detail"]
    p = hub.dest / name
    b = bytearray(p.read_bytes())
    b[60] ^= 1
    p.write_bytes(b)
    assert restore(hub, name, passphrase=PW).status_code == 400
    assert restore(hub, "../" + name, passphrase=PW).status_code == 400
    assert not backup._state["running"] and snapshot() == before


@pytest.mark.parametrize("n", ["data/../x", "data/hub.log", "/data/x", "data/a:b", "docs/altceva", "data", "cod/main.py", "data\\x", "data/chats/..", "data/documente.db"])
def test_cai_nepermise(n):
    assert not backup._safe(n)


def test_cat_se_restaureaza_cererile_asteapta(hub):
    backup.gate["closed"] = "Se restaurează"
    assert hub.get("/api/chats").status_code == 503 and hub.post("/api/login", json={}).status_code == 503
    assert hub.get("/api/health").status_code == 200 and hub.get(URL).status_code == 200


def test_incarcare_in_curs_opreste_restaurarea(hub, monkeypatch):
    name = copy(hub)
    before = snapshot()
    monkeypatch.setattr(backup, "_wait", lambda busy: (_ for _ in ()).throw(backup.BackupError("Hub-ul e folosit")) if busy() else None)
    backup.gate["active"] = 5
    backup._begin("restaurare")
    h = backup._job(backup._entry("restaurare", "manual", "sef"), lambda e: backup._restore(backup.source({}), name, PW))
    assert h["status"] == "error" and snapshot() == before and backup.gate["closed"] == "" and docs.closed == ""


def test_parola_nas_nu_pleaca_spre_alt_server(monkeypatch):
    monkeypatch.setattr(backup, "clean_dest", lambda d: d)
    monkeypatch.setitem(CONFIG, "backup", {"dest": r"\\nas\copii\hub", "nas_user": "hub", "nas_password": "secret"})
    assert backup.source({})["nas_password"] == "secret"
    assert backup.source({"dest": r"\\NAS\alta"})["nas_password"] == "secret"
    for d in ({"dest": r"\\rau\copii"}, {"nas_user": "altul"}):
        with pytest.raises(backup.BackupError, match="parola contului"):
            backup.source(d)
    assert backup.source({"dest": "/mnt/x"}) == {"dest": "/mnt/x", "nas_user": "", "nas_password": ""}


def test_document_mare_nu_sta_in_memorie(hub, monkeypatch):
    """Peste limita de 2 GB a copiei din Server Manager nu se poate testa aici; verificăm că se lucrează pe bucăți."""
    cid, did, _ = hub.ids
    with open(docs.file_path(cid, did, ".txt"), "wb") as f:
        for _ in range(60):
            f.write(os.urandom(backup.MB))
    import tracemalloc
    tracemalloc.start()
    copy(hub)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 40 * backup.MB, peak


# ------------------------------------------------------------ alegerea dosarului
def test_rasfoieste(admin, user, clean, tmp_path):
    def go(**k):
        return admin.post(URL + "/browse", json=k)
    assert user.post(URL + "/browse", json={}).status_code == 403
    top = go().json()
    assert top["parent"] is None and top["folders"]
    (tmp_path / "Zece").mkdir()
    (tmp_path / "aihub_2026-01-01_020000.hubsafe").write_bytes(b"x")
    r = go(dest=str(tmp_path)).json()
    assert [f["name"] for f in r["folders"]] == ["Zece"] and r["copies"] == 1 and r["parent"] == str(tmp_path.parent)
    r = go(dest=str(tmp_path), new="Copii țară").json()
    assert r["path"] == str(tmp_path / "Copii țară") and (tmp_path / "Copii țară").is_dir()
    assert "există deja" in go(dest=str(tmp_path), new="Zece").json()["detail"]
    for bad in ("..", "a/b", "a\\b", "x:y"):
        assert "nu e valid" in go(dest=str(tmp_path), new=bad).json()["detail"]
    assert "nu există" in go(dest=str(tmp_path / "lipsa")).json()["detail"]
    assert go(dest=str(tmp_path.anchor)).json()["parent"] == ""
