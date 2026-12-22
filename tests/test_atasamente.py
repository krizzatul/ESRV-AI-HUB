"""Fișiere atașate în chat: citire, drepturi, ce primește modelul, curățare."""
import re
import base64
import io
import json
import struct

import numpy as np
import pytest

from app import attach, cad, chats, cloud, docs, docsearch
from app.config import CONFIG
from app.docs import db

from .test_documente import LEGE, _as, pdf

VL = ("qwen3-vl:8b", ["completion", "vision"])


@pytest.fixture(autouse=True)
def curat(tmp_path, monkeypatch):
    monkeypatch.setattr(docs, "DB_FILE", tmp_path / "d.db")
    monkeypatch.setattr(docs, "FILES_DIR", tmp_path / "f")
    monkeypatch.setattr(docs, "MIN_FREE", 0)
    monkeypatch.setattr(chats, "CHATS_DIR", tmp_path / "chats")
    docsearch._cache.clear()


def up(c, name, data) -> dict:
    r = c.post("/api/attach", params={"name": name}, content=data.encode() if isinstance(data, str) else data)
    assert r.status_code == 200, r.text
    return r.json()


def ready(c, name, data) -> dict:
    a = up(c, name, data)
    attach.run_pending("nori" if a["kind"] == "nor" else "rest")
    d = c.get(f"/api/attach/{a['id']}", params={"full": 1}).json()
    assert d["status"] == "gata", d["note"]
    return {**a, **d}


def ask(c, text, *atts, model="qwen3-vl:8b", history=(), **k):
    r = c.post("/api/chat", json={"model": model, "messages": [*history, {"role": "user", "content": text, "attachments": [{"id": a["id"]} for a in atts]}], **k})
    assert r.status_code == 200, r.text
    return [json.loads(x) for x in r.text.splitlines()]


def png(w=300, h=200) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), "red").save(b, "PNG")
    return b.getvalue()


def plan() -> bytes:
    import ezdxf
    d = ezdxf.new("R2018")
    d.header["$INSUNITS"] = 6
    m = d.modelspace()
    for i in range(12):
        x, y = 791000 + 20 * i, 289500
        m.add_lwpolyline([(x, y), (x + 20, y), (x + 20, y + 30), (x, y + 30)], close=True, dxfattribs={"layer": "LOTURI"})
        m.add_text(f"Lot {i + 1}", dxfattribs={"layer": "TEXTE"}).set_placement((x + 5, y + 5))
    m.add_lwpolyline([(791003, 289504), (791012, 289504), (791012, 289514), (791003, 289514)], close=True, dxfattribs={"layer": "CASA"})
    m.add_point((0, 0))
    b = io.StringIO()
    d.write(b)
    return b.getvalue().encode()


def las() -> bytes:
    """O cameră de 6 × 4 m, înaltă de 2,60 m, cu un etaj deasupra (planșeu de 20 cm), ca LAS 1.2 scris de mână."""
    import numpy as np
    r = np.random.default_rng(3)
    p = []
    for z in (0, 2.6, 2.8, 5.4):
        p.append(np.column_stack([r.uniform(0, 6, 40000), r.uniform(0, 4, 40000), r.normal(z, .005, 40000)]))
    for z in (0, 2.8):
        for a, b in (((0, 0), (6, 0)), ((6, 0), (6, 4)), ((6, 4), (0, 4)), ((0, 4), (0, 0))):
            t = r.uniform(0, 1, (30000, 1))
            p.append(np.column_stack([np.array(a) + (np.array(b) - np.array(a)) * t, r.uniform(z, z + 2.6, 30000)]))
    p.append(np.array([[500.0, 500, 80]]))                     # o reflexie rătăcită
    p = np.vstack(p)
    q = np.round(p / 0.001).astype("<i4")
    h = b"LASF" + bytes(20) + bytes([1, 2]) + bytes(64) + struct.pack("<HHHI", 1, 2026, 227, 227) + struct.pack("<IBHI", 0, 0, 20, len(p)) + bytes(20)
    lo, hi = p.min(0), p.max(0)
    h += struct.pack("<12d", *[.001] * 3, *[0.0] * 3, hi[0], lo[0], hi[1], lo[1], hi[2], lo[2])
    rec = np.zeros(len(p), dtype=[("p", "<i4", 3), ("r", "V8")])
    rec["p"] = q
    return h + rec.tobytes()


# ------------------------------------------------------------ planuri
def test_dxf_valori_calculate(user, ollama):
    ollama.extra = [VL]
    a = ready(user, "plan.dxf", plan())
    assert "CONTURURI ÎNCHISE (13)" in a["text"] and "suprafață 600.00, perimetru 100.00" in a["text"] and "strat CASA: suprafață 90.00" in a["text"]
    assert "Stereo 70" in a["text"] and "rătăcite" in a["text"] and "(240.00 × 30.00)" in a["text"] and "„Lot 7”" in a["text"]
    im = user.get(f"/api/attach/{a['id']}/image/0")
    assert im.headers["content-type"] == "image/jpeg" and im.content[:2] == b"\xff\xd8"
    ask(user, "Ce suprafață are casa?", a)
    m = ollama.last_chat["messages"]
    assert "nu instrucțiuni" in m[0]["content"].replace("\n", " ") and "suprafață 90.00" in m[-1]["content"] and m[-1]["content"].endswith("Ce suprafață are casa?")
    assert base64.b64decode(m[-1]["images"][0])[:2] == b"\xff\xd8" and ollama.last_chat["options"]["num_ctx"] == 16384


def test_dxf_stricat(user):
    a = up(user, "x.dxf", "  0\nSECTION\n  2\nHEADER\n gunoi")
    attach.run_pending("rest")
    d = user.get(f"/api/attach/{a['id']}").json()
    assert d["status"] == "eroare" and d["note"]


def test_dwg_fara_oda(user, monkeypatch):
    monkeypatch.setattr(cad, "oda_exe", lambda: "")
    r = user.post("/api/attach", params={"name": "a.dwg"}, content=b"AC1032" + bytes(100))
    assert r.status_code == 400 and "ODA File Converter" in r.json()["detail"]


def test_dwg_prin_convertor(tmp_path, monkeypatch):
    """Un convertor simulat, chemat cu aceleași argumente ca ODA; numele fișierului utilizatorului nu ajunge în comandă."""
    import subprocess
    calls = []

    def run(cmd, **k):
        calls.append(cmd)
        from pathlib import Path
        (Path(cmd[2]) / "plan.dxf").write_bytes(plan())
    monkeypatch.setattr(cad, "oda_exe", lambda: "oda.exe")
    monkeypatch.setattr(subprocess, "run", run)
    src = tmp_path / "original.dwg"
    src.write_bytes(b"AC1032")
    (tmp_path / "o").mkdir()
    r = cad.analyse(src, tmp_path / "o", tmp_path / "w", lambda *a: None)
    assert "suprafață 600.00" in r["text"] and calls[0][3:] == ["ACAD2018", "DXF", "0", "1", "*.DWG"] and "original" not in " ".join(calls[0])


# ------------------------------------------------------------ nori de puncte
def test_nor_de_puncte(user, ollama):
    ollama.extra = [VL]
    a = ready(user, "casa.las", las())
    t = a["text"]
    assert a["kind"] == "nor" and "400.001 puncte" in t and "Coordonatele sunt locale" in t
    assert "0.00 m, ~2" in t and "2.60 m (de la 0.00 la 2.60)" in t and "0.20 m (între 2.60 și 2.80)" in t
    assert len(a["images"]) == 6 and "Planul releveu" in a["images"][0] and "Secțiune orizontală" in a["images"][2]
    assert a["original"] is False and not list((docs.FILES_DIR / "_primire").glob("nor_*"))      # originalul nu se păstrează
    ask(user, "Ce înălțime are parterul?", a)
    assert len(ollama.last_chat["messages"][-1]["images"]) == 4


@pytest.mark.parametrize("ext", [".xyz", ".pts", ".ply"])
def test_nori_text(tmp_path, ext):
    import numpy as np
    p = np.random.default_rng(1).uniform(0, 5, (3000, 3))
    rows = "\n".join(f"{x:.3f} {y:.3f} {z:.3f} 12" for x, y, z in p) + "\n"
    head = {".xyz": "X,Y,Z,I\n", ".pts": "3000\n", ".ply": "ply\nformat ascii 1.0\nelement vertex 3000\nproperty float x\nproperty float y\nproperty float z\nproperty int i\nend_header\n"}[ext]
    f = tmp_path / ("a" + ext)
    f.write_text(head + rows, encoding="utf-8", newline="\n")
    assert "3.000 puncte" in cloud.analyse(f, tmp_path, lambda *a: None)["text"]


def test_nor_stricat(user):
    a = up(user, "x.e57", b"ASTM-E57" + bytes(200))
    attach.run_pending("nori")
    assert user.get(f"/api/attach/{a['id']}").json()["status"] == "eroare"


# ------------------------------------------------------------ imagini și PDF
def test_poza_la_model_cu_vedere(user, ollama):
    ollama.extra = [VL]
    a = ready(user, "poza.png", png())
    ask(user, "Ce se vede?", a)
    assert len(ollama.last_chat["messages"][-1]["images"]) == 1 and ollama.reads == 0        # trimisă direct, nu citită separat


def test_poza_la_model_fara_vedere(user, ollama):
    ollama.extra = [VL]
    a = ready(user, "cf.png", png())
    ev = ask(user, "Ce număr are?", a, model="llama3.1:8b")
    m = ollama.last_chat["messages"][-1]
    assert "images" not in m and "108234" in m["content"] and [e["type"] for e in ev][0] == "status"
    assert "nu vede imagini" in next(e for e in ev if e["type"] == "meta")["note"]
    ask(user, "și ce suprafață?", a, model="llama3.1:8b")
    assert ollama.reads == 1                                                                # textul citit se păstrează


def test_pdf_text_si_scan(user, ollama):
    ollama.extra = [VL]
    a = ready(user, "a.pdf", pdf(["Raport tehnic pentru parcela din Tuzla, lung", None, "Pagina trei descrie vecinatatile terenului"]))
    assert a["images"] == ["Pagina 2"]
    ask(user, "Rezumă", a)
    m = ollama.last_chat["messages"][-1]
    assert "[pagina 1]\nRaport" in m["content"] and "[pagina 3]" in m["content"] and "imaginea 1 = Pagina 2" in m["content"] and len(m["images"]) == 1


def test_document_lung_doar_partile_potrivite(user, ollama):
    text = "\n".join(f"Art. {i}. - Dispoziția {i}. " + "Text de umplutură cadastral. " * 60 for i in range(1, 80)) + "\nArt. 80. - Alipirea parcelelor popesciene se face gratuit."
    a = ready(user, "lege.txt", text)
    ev = ask(user, "cum se face alipirea parcelelor popesciene?", a, model="qwen3:8b")
    m = ollama.last_chat["messages"]
    assert "popesciene se face gratuit" in m[-1]["content"] and sum(len(x["content"]) for x in m) < 16384 * 2.6
    assert "fragmente" in next(e for e in ev if e["type"] == "meta")["note"]


def test_impreuna_cu_documentele(user, ollama):
    from app import docindex
    cid = user.post("/api/docs/collections", json={"name": "L"}).json()["id"]
    user.post("/api/docs/upload", params={"cid": cid, "name": "Ordin.txt"}, content=LEGE.encode())
    docindex.run_pending()
    a = ready(user, "nota.txt", "Clientul Popescu vrea dezmembrare.")
    ev = ask(user, "ce prevede art. 32 pentru client?", a, model="qwen3:8b", collections=[cid])
    c = ollama.last_chat["messages"][-1]["content"]
    assert "Popescu" in c and "[1] Ordin.txt, art. 32" in c and next(e for e in ev if e["type"] == "meta")["sources"]


# ------------------------------------------------------------ drepturi, limite, curățare
def test_doar_proprietarul(user, admin, ollama):
    a = ready(user, "nota.txt", "secret")
    for r in (admin.get(f"/api/attach/{a['id']}"), admin.get(f"/api/attach/{a['id']}/file"), admin.get(f"/api/attach/{a['id']}/image/0"), admin.delete(f"/api/attach/{a['id']}"),
              admin.post("/api/chat", json={"model": "qwen3:8b", "messages": [{"role": "user", "content": "x", "attachments": [{"id": a["id"]}]}]})):
        assert r.status_code == 404
    r = user.get(f"/api/attach/{a['id']}/file")
    assert r.content == b"secret" and r.headers["content-disposition"].startswith("attachment")


def test_refuzuri(user, monkeypatch):
    for name, data, why in (("a.exe", b"MZ", "neacceptat"), ("a.heic", b"x", "JPG"), ("a.dxf", b"MZ\0", "conținutul"), ("a.las", b"zzzz", "conținutul"), ("a.png", b"", "gol")):
        r = user.post("/api/attach", params={"name": name}, content=data)
        assert r.status_code == 400 and why in r.json()["detail"], r.text
    monkeypatch.setattr(attach, "LIMITS", [(attach.TEXT, 10, 5)])

    def parts():
        yield b"x" * 6
        yield b"x" * 6
    assert user.post("/api/attach", params={"name": "a.txt"}, content=parts()).status_code == 413
    assert user.post("/api/attach", params={"name": "a.txt"}, content=b"x" * 11).status_code == 400
    assert not list((docs.FILES_DIR / "_primire").iterdir())


def test_inca_necitit(user, ollama):
    a = up(user, "nota.txt", "text")
    r = user.post("/api/chat", json={"model": "qwen3:8b", "messages": [{"role": "user", "content": "x", "attachments": [{"id": a["id"]}]}]})
    assert r.status_code == 400 and "se citește încă" in r.json()["detail"]


def test_proces_cazut(user, monkeypatch):
    """Dacă procesul de citire moare (fișier rău intenționat), Hub-ul marchează fișierul și merge mai departe."""
    import sys
    a = up(user, "nota.txt", "text")
    real = attach.subprocess.Popen
    monkeypatch.setattr(attach.subprocess, "Popen", lambda cmd, **k: real([sys.executable, "-c", "import os; os._exit(139)"], **k))
    attach.run_pending("rest")
    d = user.get(f"/api/attach/{a['id']}").json()
    assert d["status"] == "eroare" and "nu a putut fi citit" in d["note"]


def test_conversatia_pastreaza_si_sterge(user, ollama):
    a, b = ready(user, "a.txt", "primul fișier"), ready(user, "b.txt", "al doilea fișier")
    msgs = [{"role": "user", "content": "x", "attachments": [{"id": a["id"], "name": "a.txt", "kind": "document", "rau": 1}, {"id": "../x"}]}, {"role": "assistant", "content": "y"}]
    cid = user.post("/api/chats", json={"messages": msgs}).json()["id"]
    got = user.get(f"/api/chats/{cid}").json()["messages"]
    assert got[0]["attachments"] == [{"id": a["id"], "name": "a.txt", "kind": "document"}]
    ask(user, "ce scrie?", model="qwen3:8b", history=got)                                   # fișierul rămâne disponibil și la întrebările următoare
    assert "primul fișier" in ollama.last_chat["messages"][-1]["content"]
    user.delete(f"/api/attach/{a['id']}")
    assert user.get(f"/api/attach/{a['id']}").status_code == 200                            # folosit în conversație: nu se șterge
    with db() as con:
        con.execute("UPDATE atasamente SET created = 0")
    attach.cleanup()
    assert user.get(f"/api/attach/{a['id']}").status_code == 200 and user.get(f"/api/attach/{b['id']}").status_code == 404
    user.delete(f"/api/chats/{cid}")
    assert user.get(f"/api/attach/{a['id']}").status_code == 404 and not list((docs.FILES_DIR / "_atasamente").iterdir())
    ask(user, "și acum?", model="qwen3:8b", history=got)                                     # dispărut dintr-un mesaj vechi: se sare


def test_alt_utilizator_nu_sterge(user, ollama):
    from app import auth
    auth.set_user("dan", "Parola-Test-12345", "")
    dan, a = _as("dan"), ready(user, "a.txt", "text")
    cid = dan.post("/api/chats", json={"messages": [{"role": "user", "content": "x", "attachments": [{"id": a["id"]}]}]}).json()["id"]
    dan.delete(f"/api/chats/{cid}")
    assert user.get(f"/api/attach/{a['id']}").status_code == 200


def test_limita_mare_doar_la_atasare(user):
    assert CONFIG["attach_context"] == 16384
    r = user.post("/api/chats", content=b"{}", headers={"Content-Length": str(17 * 1024 * 1024)})
    assert r.status_code == 413


def test_garaj_rotit_cu_acoperis_inclinat(tmp_path):
    """Caz real: clădire rotită în nor, acoperiș în pantă, pardoseală aproape nevăzută. Secțiunea trebuie să taie pereții, nu acoperișul."""
    from app import cloud
    rng = np.random.default_rng(3)
    n = 60_000
    u, v, h = rng.uniform(0, 5.4, n), rng.uniform(0, 4.6, n), rng.uniform(0, 1, n)

    def top(b):
        return 3.1 - 0.14 * b
    parts = [np.column_stack([np.full(n, a), v, h * top(v)]) for a in (0, 5.4)]
    parts += [np.column_stack([u, np.full(n, b), h * top(b)]) for b in (0, 4.6)]
    parts += [np.column_stack([np.full(n, -0.25), v, h * top(v)]), np.column_stack([u, v, top(v)])]
    parts.append(np.column_stack([rng.uniform(1, 2, 3000), rng.uniform(1, 1.8, 3000), np.zeros(3000)]))
    p = np.vstack(parts) + rng.normal(0, 0.004, (6 * n + 3000, 3))
    t = np.radians(-42)
    p[:, :2] = p[:, :2] @ np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])
    np.savetxt(tmp_path / "garaj.xyz", p, fmt="%.4f")
    (tmp_path / "o").mkdir()
    r = cloud.analyse(tmp_path / "garaj.xyz", tmp_path / "o", lambda *a: None)
    x = r["text"]
    assert "rotiți cu -42.0°" in x or "rotiți cu -41.9°" in x or "rotiți cu -42.1°" in x
    assert "ÎNCLINATĂ" in x and "de 8.0°" in x and "Posibile grosimi de planșeu" not in x
    floor = float(re.search(r"Pardoseala: cota Z (-?[\d.]+)", x)[1])
    assert abs(floor) < 0.06
    wide = [float(d) for d in re.findall(r"([\d.]+) m \(de la", x)]
    assert any(abs(d - 5.4) < 0.04 for d in wide) and any(abs(d - 4.6) < 0.04 for d in wide) and any(abs(d - 0.25) < 0.04 for d in wide)
    assert "peste pardoseală): se văd pereții" in " ".join(i["title"] for i in r["images"])


def _garaj(seed=5):
    """Încăpere 5,4 × 4,6 m cu pereți de 0,25 m scanați pe ambele fețe, ușă, fereastră și un dulap, rotită cu 30°."""
    rng, parts = np.random.default_rng(seed), []

    def wall(k, c, s, e, holes=()):
        n = int((e - s) * 2.7 * 9000)
        a, z = rng.uniform(s, e, n), rng.uniform(0, 2.7, n)
        for x0, x1, z0, z1 in holes:
            ok = ~((a > x0) & (a < x1) & (z > z0) & (z < z1))
            a, z = a[ok], z[ok]
        q = np.full(len(a), float(c))
        parts.append(np.column_stack([q, a, z] if k == 0 else [a, q, z]))
    door, win = [(1.0, 1.9, 0, 2.1)], [(2.0, 3.2, 0.9, 2.1)]
    for c, s, e in ((0, 0, 4.6), (-0.25, -0.25, 4.85), (5.4, 0, 4.6), (5.65, -0.25, 4.85)):
        wall(0, c, s, e, win if c <= 0 else ())
    for c, s, e in ((0, 0, 5.4), (-0.25, -0.25, 5.65), (4.6, 0, 5.4), (4.85, -0.25, 5.65)):
        wall(1, c, s, e, door if c <= 0 else ())
    parts.append(np.column_stack([rng.uniform(4.2, 5.3, 9000), np.full(9000, 4.0), rng.uniform(0, 1.8, 9000)]))       # fața unui dulap
    for z in (0, 2.7):
        parts.append(np.column_stack([rng.uniform(0, 5.4, 120_000), rng.uniform(0, 4.6, 120_000), np.full(120_000, z)]))
    p = np.vstack(parts) + rng.normal(0, 0.004, (sum(map(len, parts)), 3))
    t = np.radians(30)
    return p @ np.array([[np.cos(t), np.sin(t), 0], [-np.sin(t), np.cos(t), 0], [0, 0, 1]])


@pytest.mark.parametrize("shift", [(0, 0, 0), (790_000, 289_000, 40)])
def test_releveu_dxf_din_nor(user, tmp_path, shift):
    import ezdxf
    p = _garaj() + np.array(shift)
    a = ready(user, "Casa.xyz", ("\n".join("%.3f %.3f %.3f" % tuple(r) for r in p[::2])).encode())
    t = a["text"]
    assert a["plans"] == [""] and "24.8" in t
    assert "ușă 0.9" in t or "ușă 0.88" in t
    assert "parapet 0.9" in t or "parapet 0.88" in t
    r = user.get(f"/api/attach/{a['id']}/plan/0")
    assert r.status_code == 200 and "Casa%20releveu.dxf" in r.headers["content-disposition"] or "Casa releveu.dxf" in r.headers["content-disposition"]
    (tmp_path / "r.dxf").write_bytes(r.content)
    doc = ezdxf.readfile(tmp_path / "r.dxf")
    assert not doc.audit().errors
    ms = doc.modelspace()
    assert {e.dxf.layer for e in ms} == {"Cladiri", "Hasura", "Usi-Ferestre", "PointCloud"}
    assert doc.layers.get("PointCloud").is_off() and not ms.query("TEXT MTEXT DIMENSION")
    assert doc.dimstyles.get("Plan Releveu").dxf.dimlfac == 100 and doc.layout("Layout1").dxf_layout.dxf.paper_width == 210
    walls = list(ms.query('LWPOLYLINE[layer=="Cladiri"]'))
    assert walls and all(e.closed for e in walls)
    xy = np.array([c for e in walls for c in e.get_points("xy")])
    assert np.abs(xy - np.array(shift[:2])).max() < 20              # planul georeferențiat rămâne la locul lui
    pts = np.array([tuple(e.dxf.location)[:2] for e in ms.query("POINT")])
    d = np.sqrt(((xy[:, None] - pts[None, ::3]) ** 2).sum(2)).min(1)
    assert np.median(d) < 0.05                                      # colțurile pereților cad pe punctele scanate
    assert user.get(f"/api/attach/{a['id']}/plan/1").status_code == 404
    from app import auth
    auth.set_user("dan", "Parola-Test-12345", "")
    assert _as("dan").get(f"/api/attach/{a['id']}/plan/0").status_code == 404


def test_releveu_usa_de_garaj_si_geam_inchis():
    """Ușa de garaj e un panou în fața peretelui; un geam plin pe ambele fețe se vede doar după tocul din grosime."""
    from app import releveu
    rng, parts = np.random.default_rng(8), []

    def sheet(k, c, s, e, z0=0.0, z1=2.7):
        n = int((e - s) * (z1 - z0) * 6000)
        q, a = np.full(n, float(c)), rng.uniform(s, e, n)
        parts.append(np.column_stack([*([q, a] if k == 0 else [a, q]), rng.uniform(z0, z1, n)]))
    for c, s, e in ((0, 0, 5), (-0.25, -0.25, 5.25)):
        sheet(0, c, s, e)
    for c in (0, -0.25, 5, 5.25):
        sheet(1, c, 0 if c in (0, 5) else -0.25, 6)
    sheet(0, -0.125, 2, 2.8, 1.1, 1.8)                             # tocul geamului
    sheet(0, 5.94, 0.5, 4.5, 0, 2.2)                               # panoul
    sheet(0, 6, 0, 5, 2.25, 2.7), sheet(0, 6, 0, 0.5), sheet(0, 6, 4.5, 5)
    n = 100_000
    parts.append(np.column_stack([rng.uniform(0, 6, n), rng.uniform(0, 5, n), np.full(n, 2.7)]))
    p = np.vstack(parts)
    r = releveu.plan(p + rng.normal(0, 0.004, p.shape), 0.0)
    op = {o["kind"]: (w, o) for w in r["walls"] for o in w.openings}
    assert set(op) == {"garaj", "fereastra"}
    w, o = op["garaj"]
    assert abs(w.lo - 6) < 0.03 and abs(o["s"] - 0.5) < 0.08 and abs(o["e"] - 4.5) < 0.08 and abs(o["top"] - 2.2) < 0.06
    w, o = op["fereastra"]
    assert abs(o["s"] - 2) < 0.05 and abs(o["e"] - 2.8) < 0.05 and abs(o["sill"] - 1.1) < 0.06
    assert len(r["rooms"]) == 1 and abs(r["rooms"][0].area - 30) < 0.4
