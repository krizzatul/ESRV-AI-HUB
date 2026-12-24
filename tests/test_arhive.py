"""Arhive ZIP și RAR în chat: cuprins, alegere, refuzuri, curățenie."""
import io
import json
import os
import time
import zipfile

import pytest

from app import archive, attach, docs

from .rar import rar
from .test_atasamente import curat, png  # noqa: F401 — curat e aplicat automat

URL = "/api/attach/arhiva"


def zipped(files: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in files.items():
            z.writestr(n, d)
    return b.getvalue()


def send(c, data, name="lucrare.zip"):
    return c.post(URL, params={"name": name}, content=data)


def left():
    return sorted(p.name for p in (docs.FILES_DIR / "_primire").iterdir())


WORK = {"Lucrare țară/Memoriu [Ordin 600].txt": "memoriu", "Lucrare țară/Dosar/PAD.txt": "nesemnat", "Lucrare țară/Dosar/Semnate/PAD.txt": "semnat",
        "Lucrare țară/CP/x.bak": "<a/>", "Lucrare țară/gol.txt": "", "Lucrare țară/Thumbs.db": "x"}


@pytest.mark.parametrize("make,name", [(zipped, "a.zip"), (lambda f: rar({k: v.encode() for k, v in f.items()}), "a.rar")])
def test_cuprins_si_alegere(user, make, name):
    if name == "a.rar" and not archive._lib():
        pytest.skip("fără libarchive")
    r = send(user, make(WORK), name)
    assert r.status_code == 200, r.text
    d = r.json()
    f = {x["path"]: x for x in d["files"]}
    assert set(f) == {"Memoriu [Ordin 600].txt", "Dosar/PAD.txt", "Dosar/Semnate/PAD.txt", "CP/x.bak", "gol.txt"}
    assert f["CP/x.bak"]["why"] == "tip neacceptat" and f["gol.txt"]["why"] == "gol"
    assert f["Dosar/PAD.txt"]["pick"] and not f["Dosar/Semnate/PAD.txt"]["pick"]
    pick = [i for i, x in enumerate(d["files"]) if not x["why"]]
    out = user.post(f"{URL}/{d['id']}", json={"pick": pick}).json()["files"]
    assert sorted(x["name"] for x in out) == ["Dosar - PAD.txt", "Memoriu [Ordin 600].txt", "Semnate - PAD.txt"]
    attach.run_pending("rest")
    texts = {x["name"]: user.get(f"/api/attach/{x['id']}", params={"full": 1}).json()["text"].strip() for x in out}
    assert texts == {"Dosar - PAD.txt": "nesemnat", "Semnate - PAD.txt": "semnat", "Memoriu [Ordin 600].txt": "memoriu"}
    assert not [x for x in left() if x.startswith("arh_")]
    assert user.post(f"{URL}/{d['id']}", json={"pick": pick}).status_code == 404


def test_multe_fisiere_documentele_intai(user):
    files = {f"poze/{i}.png": png() for i in range(12)} | {f"acte/{i}.txt": "x" for i in range(4)}
    d = send(user, zipped(files)).json()
    assert {x["path"] for x in d["files"] if x["pick"]} == {f"acte/{i}.txt" for i in range(4)}
    for bad in ([], ["0"], [99], [-1], [True], "0", None):
        assert user.post(f"{URL}/{d['id']}", json={"pick": bad}).status_code == 400, bad
    assert user.delete(f"{URL}/{d['id']}").status_code == 200 and left() == []


def test_fara_limita_la_numar(user, ollama):
    """60 de fișiere din arhivă: intră toate, rămân în conversație, iar modelul primește ce se potrivește cu întrebarea."""
    files = {f"L/acte/nota {i}.txt": f"Nota {i}. " + "Text de umplutură cadastral. " * 150 for i in range(58)}
    files["L/acte/contract.txt"] = "Umplutură generală. " * 200 + "Avansul popescian este de 1234 lei. " + "Umplutură generală. " * 200
    files["L/acte/scurt.txt"] = "Da."
    d = send(user, zipped(files)).json()
    r = user.post(f"{URL}/{d['id']}", json={"pick": list(range(60))}).json()["files"]
    assert len(r) == 60 and all(x.get("id") for x in r)
    attach.run_pending("rest")
    atts = [{"id": x["id"], "name": x["name"], "kind": x["kind"]} for x in r]

    def go(q):
        ans = user.post("/api/chat", json={"model": "qwen3:8b", "chat": "", "content": q, "attachments": atts})
        assert ans.status_code == 200, ans.text
        return [json.loads(x) for x in ans.text.splitlines()], ollama.last_chat["messages"]
    ev, m = go("cât este avansul popescian?")
    c = m[-1]["content"]
    assert "1234 lei" in c and "LISTA FIȘIERELOR (60)" in c and "- nota 57.txt" in c and sum(len(x["content"]) for x in m) < 16384 * 2.6
    assert "din 60 fișiere" in next(e for e in ev if e["type"] == "meta")["note"]
    chat = next(e for e in ev if e["type"] == "job")["chat"]
    assert len(user.get(f"/api/chats/{chat}").json()["messages"][0]["attachments"]) == 60
    c = go("ce scrie în „nota 41”?")[1][-1]["content"]
    assert c.index("FIȘIER: nota 41.txt") and c.count("Nota 41.") == 1 and c.index("- nota 41.txt") < c.index("- nota 0.txt")
    assert "FIȘIER: scurt.txt (document)\nDa." in go("ce scrie în scurt.txt?")[1][-1]["content"]


def test_citirea_scanarilor_se_opreste_si_continua(user, ollama, monkeypatch):
    ollama.extra = [("qwen3-vl:8b", ["completion", "vision"])]
    d = send(user, zipped({f"p/{i}.png": png() for i in range(5)})).json()
    r = user.post(f"{URL}/{d['id']}", json={"pick": list(range(5))}).json()["files"]
    attach.run_pending("rest")
    body = {"model": "llama3.1:8b", "messages": [{"role": "user", "content": "ce număr?", "attachments": [{"id": x["id"]} for x in r]}]}

    def note():
        return next(e for e in map(json.loads, user.post("/api/chat", json=body).text.splitlines()) if e["type"] == "meta")["note"]
    monkeypatch.setattr(attach, "OCR_SECONDS", -1)
    assert "5 poze sau pagini scanate nu au fost încă citite" in note() and ollama.reads == 0
    monkeypatch.setattr(attach, "OCR_SECONDS", 300)
    assert "încă citite" not in note() and ollama.reads == 5


def test_doar_al_meu(user, admin):
    d = send(user, zipped({"a.txt": "x"})).json()
    assert admin.post(f"{URL}/{d['id']}", json={"pick": [0]}).status_code == 404
    assert admin.delete(f"{URL}/{d['id']}").status_code == 404
    assert user.post(f"{URL}/..%2F..%2Fx", json={"pick": [0]}).status_code in (404, 405)


def test_nume_periculoase_nu_ies_din_dosar(user, tmp_path):
    d = send(user, zipped({"../../../rau.txt": "x", "C:\\Windows\\rau2.txt": "y", "/etc/rau3.txt": "z", "CON.txt": "w"})).json()
    base = docs.FILES_DIR / "_primire" / f"arh_{d['id']}"
    assert sorted(p.name for p in base.iterdir()) == ["0000.txt", "0001.txt", "0002.txt", "0003.txt", "cuprins.json"]
    out = user.post(f"{URL}/{d['id']}", json={"pick": [0, 1, 2, 3]}).json()["files"]
    assert all("id" in x and "/" not in x["name"] and "\\" not in x["name"] for x in out)
    assert not list(tmp_path.rglob("rau*"))


def test_rar_care_iese_din_dosar(user, tmp_path):
    if not archive._lib():
        pytest.skip("fără libarchive")
    d = send(user, rar({"../../rau.txt": b"x", "C:/Windows/rau2.txt": b"y"}), "a.rar").json()
    base = docs.FILES_DIR / "_primire" / f"arh_{d['id']}"
    assert len(d["files"]) == 2 and not list(tmp_path.rglob("rau*")) and all(p.parent == base for p in base.rglob("*"))


def test_refuzuri(user, monkeypatch):
    enc = bytearray(zipped({"a.txt": "x"}))
    enc[6] |= 1
    enc[enc.index(b"PK\x01\x02") + 8] |= 1
    good = zipped({"a.txt": "x" * 5000})
    cases = [(b"MZ" * 50, "a.zip", "nu e o arhivă ZIP"), (b"PK\x03\x04" + b"x" * 99, "a.zip", "stricată"), (good[:60], "a.zip", "stricată"),
             (bytes(enc), "a.zip", "parolă"), (zipped({"a.exe": "MZ"}), "a.zip", "niciun fișier"), (good, "a.7z", "ZIP sau RAR"), (good, "a.rar", "nu e o arhivă RAR")]
    if archive._lib():
        r2 = rar({"a.txt": b"abc" * 50, "b.txt": b"def" * 50})
        cases += [(r2[:-n], "a.rar", "stricată sau incompletă") for n in (3, 8, 12, 60, 158, 165, 190, 200, len(r2) - 9)]
        cases += [(r2.replace(b"defdef", b"dXfdef", 1), "a.rar", "desfăcută complet"), (r2.replace(b"b.txt", b"c.txt"), "a.rar", "stricată")]
    for data, name, why in cases:
        r = send(user, data, name)
        assert r.status_code == 400 and why in r.json()["detail"], (name, why, r.text)
    monkeypatch.setattr(archive, "MAX_TOTAL", 1000)
    assert "depășește" in send(user, good).json()["detail"]                 # bombă ZIP: mică în arhivă, mare desfăcută
    monkeypatch.setattr(archive, "MAX_ITEMS", 1)
    assert "peste 1" in send(user, zipped({"a.txt": "x", "b.txt": "y"})).json()["detail"]
    monkeypatch.setattr(archive, "MAX_FILE", 10)
    assert send(user, good).status_code == 413
    monkeypatch.setattr(archive, "_lib", lambda: "")
    monkeypatch.setattr(archive, "MAX_FILE", 10 ** 6)
    assert "ca ZIP" in send(user, rar({"a.txt": b"x"}), "a.rar").json()["detail"]
    assert left() == []


def test_marimea_declarata_fals(user):
    """Un ZIP care declară mai puțin decât conține nu trece de limita de loc."""
    b = bytearray(zipped({"a.txt": "x" * 100_000}))
    at = b.index(b"PK\x01\x02") + 24
    b[at:at + 4] = (10).to_bytes(4, "little")
    r = send(user, bytes(b))
    assert r.status_code == 400 or r.json()["files"][0]["size"] == 10 and max(p.stat().st_size for p in docs.FILES_DIR.rglob("0000.txt")) <= 10


def test_nume_vechi_852(user):
    b = zipped({"Tara_X.txt": "x"}).replace(b"Tara_X.txt", "Țară_X.txt".replace("Ț", "T").encode("cp852"))
    assert send(user, b).json()["files"][0]["path"] == "Tară_X.txt"


def test_alegerile_abandonate_se_sterg(user):
    d = send(user, zipped({"a.txt": "x"})).json()
    p = docs.FILES_DIR / "_primire" / f"arh_{d['id']}"
    os.utime(p, (time.time() - 3 * 3600,) * 2)
    e = send(user, zipped({"b.txt": "x"})).json()
    assert left() == [f"arh_{e['id']}"]


def test_rar_vechi(user):
    """RAR4: antetele, parola și volumele."""
    import struct
    import zlib

    def head(kind, flags, body):
        b = struct.pack("<BHH", kind, flags, 7 + len(body)) + body
        return struct.pack("<H", zlib.crc32(b) & 0xFFFF) + b

    def make(main=0, file=0x8000, data=b"salut", crc=None):
        f = struct.pack("<IIBIIBBHI", len(data), len(data), 2, zlib.crc32(data) if crc is None else crc, 0x5A210000, 29, 0x30, 5, 32) + b"a.txt"
        return b"Rar!\x1a\x07\x00" + head(0x73, main, b"\0" * 6) + head(0x74, file, f) + data + head(0x7B, 0x4000, b"")
    if archive._lib():
        assert [x["path"] for x in send(user, make(), "a.rar").json()["files"]] == ["a.txt"]
        for data, why in ((make(crc=1), "desfăcută complet"), (make(main=0x80), "parolă"), (make(file=0x8004), "parolă"), (make(main=1), "volume"), (make()[:-9], "incompletă")):
            r = send(user, data, "a.rar")
            assert r.status_code == 400 and why in r.json()["detail"], (why, r.text)
