"""Documente: drepturi, încărcare, extragerea textului, articole, căutare și chat pe documente."""
import io
import json
import zipfile

import pytest

from app import auth, docindex, docs, docsearch, doctext
from app.docs import db

LEGE = """ORDIN nr. 600/2023
CAPITOLUL I Dispoziții generale
Art. 1. - (1) Prezentul ordin reglementează recepția documentațiilor cadastrale.
Art. 2. - Definiții pentru termenii folosiți, potrivit art. 5 din Legea nr. 7/1996.
ARTICOLUL 32
(1) Dezmembrarea imobilului se face pe baza documentației cadastrale și a actului autentic notarial.
Art. 32^1. - Alipirea parcelelor urmează aceeași procedură.
ANEXA nr. 1
Art. 1. - Conținutul planului de amplasament și delimitare.
Art. 2. - Scara planului se alege după mărimea imobilului.
"""


def pdf(pages: list) -> bytes:
    """PDF minim: „text” = pagină cu text, None = pagină cu un desen (ca o scanare), "" = pagină goală."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for p in pages:
        lines = "".join(f"({x}) Tj T* " for x in p.split("\n")) if p else ""
        c = f"BT /F1 11 Tf 50 780 Td 14 TL {lines}ET" if p else "0 0 300 300 re f" if p is None else ""
        kids.append(len(objs) + 1)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {len(objs) + 2} 0 R >>")
        objs.append(f"<< /Length {len(c)} >>\nstream\n{c}\nendstream")
    objs[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>"
    out, off = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        off.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in off)
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode()


def docx(body: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body>{body}</w:body></w:document>")
    return b.getvalue()


@pytest.fixture(autouse=True)
def curat(tmp_path, monkeypatch):
    monkeypatch.setattr(docs, "DB_FILE", tmp_path / "d.db")
    monkeypatch.setattr(docs, "FILES_DIR", tmp_path / "f")
    monkeypatch.setattr(docs, "MIN_FREE", 0)
    monkeypatch.setattr(docindex.time, "sleep", lambda s: None)
    docsearch._cache.clear()


def new(c, name="Legislație", **k) -> str:
    r = c.post("/api/docs/collections", json={"name": name, **k})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def up(c, cid, name, data, folder=""):
    if isinstance(data, str):
        data = data.encode()
    return c.post("/api/docs/upload", params={"cid": cid, "name": name, "folder": folder}, content=data)


def row(did):
    with db() as con:
        return dict(con.execute("SELECT * FROM documente WHERE id = ?", (did,)).fetchone())


# ------------------------------------------------------------ drepturi
def test_colectia_privata_nu_se_vede(user, admin):
    auth.set_user("dan", "Parola-Test-12345", "")
    dan = _as("dan")
    cid = new(user)
    did = up(user, cid, "a.txt", LEGE).json()["id"]
    assert dan.get("/api/docs/collections").json()["collections"] == []
    for r in (dan.get(f"/api/docs/collections/{cid}"), dan.get(f"/api/docs/document/{did}/file"), dan.get(f"/api/docs/document/{did}/text"),
              dan.delete(f"/api/docs/document/{did}"), dan.post(f"/api/docs/document/{did}", json={"old": True}), up(dan, cid, "b.txt", "x"),
              dan.post("/api/docs/search", json={"q": "ordin", "collections": [cid]}), dan.delete(f"/api/docs/collections/{cid}"),
              dan.post(f"/api/docs/collections/{cid}/folder", json={"path": "x"}), dan.post("/api/docs/collections", json={"id": cid, "name": "x"}),
              dan.post("/api/chat", json={"model": "m", "messages": [{"role": "user", "content": "ordin"}], "collections": [cid]})):
        assert r.status_code == 404, r.text
    assert [c["can_manage"] for c in admin.get("/api/docs/collections").json()["collections"]] == [True]


def _as(name):
    from .conftest import _client
    return _client(name, "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP")


def test_citire_scriere_gestionare(user):
    auth.set_user("dan", "Parola-Test-12345", "")
    dan = _as("dan")
    cid = new(user, access={"dan": "citire"})
    did = up(user, cid, "a.txt", LEGE).json()["id"]
    assert dan.get(f"/api/docs/document/{did}/file").status_code == 200
    assert up(dan, cid, "b.txt", "text").status_code == 403 and dan.delete(f"/api/docs/document/{did}").status_code == 403
    user.post("/api/docs/collections", json={"id": cid, "name": "L", "access": {"*": "scriere"}})
    assert up(dan, cid, "b.txt", "text nou").status_code == 200
    assert dan.post("/api/docs/collections", json={"id": cid, "name": "a mea", "access": {}}).status_code == 403
    assert dan.delete(f"/api/docs/collections/{cid}").status_code == 403
    assert dan.get("/api/docs/collections").json()["collections"][0]["access"] == {}       # lista de drepturi doar celui care gestionează
    assert user.post("/api/docs/collections", json={"name": "z", "access": {"nimeni": "citire"}}).status_code == 400


def test_cont_sters(user, admin):
    cid = new(user, access={"*": "citire"})
    admin.post("/api/admin/users", json={"action": "delete", "user": "ana", "code": admin.code()})
    assert docs.collections("sef")[0]["owner"] == "sef"
    auth.set_user("ana", "Parola-Test-12345", "")
    assert docs.collections("ana")[0]["can_manage"] is False and cid


# ------------------------------------------------------------ încărcare
def test_fisiere_refuzate(user, monkeypatch):
    cid = new(user)
    for name, data, why in (("a.exe", b"MZ", "neacceptat"), ("a.doc", b"x", ".docx"), ("a.pdf", b"MZ\0\0", "conținutul"), ("a.docx", b"PK", "conținutul"),
                            ("a.txt", b"", "gol"), ("a.txt", b"a\0b", "conținutul"), ("///", b"x", "Numele")):
        r = up(user, cid, name, data)
        assert r.status_code == 400 and why in r.json()["detail"], (name, r.text)
    monkeypatch.setattr(docs, "MAX_FILE", 10)
    assert up(user, cid, "a.txt", "x" * 11).status_code == 413

    def bucati():                                                      # fără Content-Length: limita se verifică pe parcurs
        yield b"x" * 6
        yield b"x" * 6
    assert user.post("/api/docs/upload", params={"cid": cid, "name": "a.txt"}, content=bucati()).status_code == 413
    assert user.get(f"/api/docs/collections/{cid}").json()["docs"] == []
    assert list((docs.FILES_DIR / "_primire").iterdir()) == []


def test_nume_periculos_ramane_eticheta(user):
    cid = new(user)
    r = up(user, cid, "..\\..\\x.txt", "text", folder="../../etc//b")
    d = user.get(f"/api/docs/collections/{cid}").json()
    assert r.status_code == 200 and d["docs"][0]["folder"] == "etc/b" and d["folders"] == ["etc", "etc/b"]
    assert [p.name for p in (docs.FILES_DIR / cid).iterdir()] == [r.json()["id"] + ".txt"]


def test_html_doar_descarcat(user):
    cid = new(user)
    did = up(user, cid, "a.html", "<p>Bună</p><script>rău()</script>").json()["id"]
    h = user.get(f"/api/docs/document/{did}/file").headers
    assert h["content-disposition"].startswith("attachment") and "html" not in h["content-type"]
    assert doctext.simple_text(docs.file_path(cid, did, ".html")) == "Bună"


def test_dubluri_si_versiuni(user, ollama):
    cid = new(user)
    a = up(user, cid, "ordin.txt", LEGE).json()
    assert "există deja" in up(user, cid, "altul.txt", LEGE).json()["detail"]
    b = up(user, cid, "Ordin.txt", LEGE.replace("notarial", "notarial sau administrativ")).json()
    assert b["replaced"] is True and row(a["id"])["old"] == 1
    assert docindex.run_pending() == ""
    r = user.post("/api/docs/search", json={"q": "dezmembrarea imobilului act notarial"}).json()
    assert {h["did"] for h in r["hits"]} == {b["id"]}
    user.post(f"/api/docs/document/{a['id']}", json={"old": False})
    assert {h["did"] for h in user.post("/api/docs/search", json={"q": "dezmembrarea imobilului"}).json()["hits"]} == {a["id"], b["id"]}


def test_stergere_dosar(user, ollama):
    cid = new(user)
    keep = up(user, cid, "a.txt", "unu doi trei patru cinci sase", folder="2026_1").json()["id"]
    up(user, cid, "b.txt", "document in dosar care dispare", folder="2026/Tuzla")
    docindex.run_pending()
    assert user.post(f"/api/docs/collections/{cid}/folder", json={"action": "delete", "path": "2026"}).json() == {"deleted": 1}
    d = user.get(f"/api/docs/collections/{cid}").json()
    assert [x["id"] for x in d["docs"]] == [keep] and d["folders"] == ["2026_1"]
    with db() as con:                                                  # nu rămân fragmente sau cuvinte orfane
        assert con.execute("SELECT count(*) FROM fragmente").fetchone()[0] == con.execute("SELECT count(*) FROM cuvinte").fetchone()[0] == 1
    user.delete(f"/api/docs/collections/{cid}")
    with db() as con:
        assert [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("documente", "pagini", "fragmente", "cuvinte", "dosare")] == [0] * 5
    assert not (docs.FILES_DIR / cid).exists()


# ------------------------------------------------------------ text și fragmente
def test_articole_si_anexe():
    i = LEGE.index("ARTICOLUL 32")
    c = doctext.chunks([(1, LEGE[:i]), (2, LEGE[i:])])
    lab = [x["label"] for x in c]
    assert lab == ["", "art. 1", "art. 2", "art. 32", "art. 32^1", "anexa 1", "anexa 1, art. 1", "anexa 1, art. 2"] or \
        lab == ["", "art. 1", "art. 2", "art. 32", "art. 32^1", "anexa 1, art. 1", "anexa 1, art. 2"]
    assert next(x for x in c if x["label"] == "art. 32")["page"] == 2 and "Dezmembrarea" in next(x for x in c if x["label"] == "art. 32")["text"]
    assert doctext.art_num("32^1") > doctext.art_num("32") and doctext.art_num("32 ^ 1") == doctext.art_num("32^1")


def test_articol_lung_si_text_obisnuit():
    lung = "Art. 1. - a\nArt. 2. - " + "Propoziție despre cadastru. " * 300 + "\nArt. 3. - b, text ceva mai lung"
    parts = [x for x in doctext.chunks([(None, lung)]) if x["label"] == "art. 2"]
    assert len(parts) >= 3 and parts[1]["text"].startswith("(art. 2, continuare)") and all(len(p["text"]) < 2500 for p in parts)
    text = "Raport tehnic. " * 500
    c = doctext.chunks([(1, text)])
    assert all(x["label"] == "" for x in c) and sum(len(x["text"]) for x in c) >= len(text.strip())
    assert doctext.chunks([(1, "  ")]) == []


def test_curatarea_textului():
    assert doctext.clean("documen-\ntație cadas\ufffe\ntrală, ş ţ\r\n\n\n\nx") == "documentație cadastrală, ș ț\n\nx"
    assert doctext.clean("Art. 5¹ din lege, 500 m²").startswith("Art. 5^1")
    assert doctext.clean("suprafață 500 m²").endswith("m²")
    assert doctext.tokens("Documentația CADASTRALĂ şi HG 1112/2023") == ["documen", "cadastr", "hg", "1112", "2023"]


def test_word_cu_tabel(tmp_path):
    def p(t):
        return f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>"
    f = tmp_path / "a.docx"
    f.write_bytes(docx(p("Titlu &amp; text") + f"<w:tbl><w:tr><w:tc>{p('Parcela')}</w:tc><w:tc>{p('Suprafața')}</w:tc></w:tr>"
                       f"<w:tr><w:tc>{p('A1')}</w:tc><w:tc>{p('500')}</w:tc></w:tr></w:tbl>"))
    assert doctext.simple_text(f) == "Titlu & text\nParcela | Suprafața\nA1 | 500"
    f.write_bytes(docx("").replace(b"x", b"y"))
    with pytest.raises(doctext.TextError):
        doctext.simple_text(f)


def test_cp1250_si_rtf(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes("Suprafaţa şi vecinătăţile".encode("cp1250"))
    assert doctext.simple_text(f) == "Suprafața și vecinătățile"
    r = tmp_path / "a.rtf"
    r.write_bytes(rb"{\rtf1\ansi{\fonttbl{\f0 Arial;}}\f0 Tuzla, \u537?i Eforie\par r\'e2nd}")
    assert doctext.simple_text(r) == "Tuzla, și Eforie\nrând"


# ------------------------------------------------------------ PDF și scanări
def test_pdf_cu_text_si_pagini(user, ollama):
    cid = new(user)
    did = up(user, cid, "raport.pdf", pdf(["Raport tehnic pentru parcela din Tuzla, zona de nord", "", "Pagina trei descrie vecinatatile terenului Popescu"])).json()["id"]
    assert docindex.run_pending() == ""
    d = row(did)
    assert (d["status"], d["pages"], d["note"], ollama.reads) == ("gata", 3, "", 0)       # pagina goală nu se trimite la citire
    h = user.post("/api/docs/search", json={"q": "vecinatatile terenului Popescu"}).json()["hits"][0]
    assert h["name"] == "raport.pdf" and "Popescu" in h["text"]
    r = user.get(f"/api/docs/document/{did}/file")
    assert r.headers["content-type"] == "application/pdf" and r.headers["content-disposition"].startswith("inline")


def test_scanare_asteapta_modelul_apoi_se_citeste(user, ollama):
    cid = new(user)
    did = up(user, cid, "cf.pdf", pdf(["Prima pagina are text normal, suficient de lung", None, None])).json()["id"]
    docindex.run_pending()
    d = row(did)
    assert d["status"] == "gata" and "2 pagini scanate" in d["note"] and d["retry"] == 1
    docindex._requeue()
    assert row(did)["status"] == "gata"                                 # fără model nu se reia degeaba
    ollama.extra = [("qwen3-vl:8b", ["completion", "vision"])]
    docindex._requeue()
    docindex.run_pending()
    d = row(did)
    assert (d["status"], d["note"], d["retry"], ollama.reads) == ("gata", "", 0, 2)
    assert user.post("/api/docs/search", json={"q": "carte funciară 108234"}).json()["hits"][0]["page"] in (1, 2)
    t = user.get(f"/api/docs/document/{did}/text").json()["pages"]
    assert [p["ocr"] for p in t] == [False, True, True] and "108234" in t[1]["text"]


def test_imagine_scanata(user, ollama):
    from PIL import Image
    ollama.extra = [("qwen3-vl:8b", ["completion", "vision"])]
    b = io.BytesIO()
    fr = [Image.new("L", (300, 200), c) for c in (255, 200)]
    fr[0].save(b, "TIFF", save_all=True, append_images=fr[1:])
    did = up(user, new(user), "cf.tif", b.getvalue()).json()["id"]
    docindex.run_pending()
    assert row(did)["status"] == "gata" and row(did)["pages"] == 2 and ollama.reads == 2


def test_oprit_la_mijloc_continua(user, ollama, monkeypatch):
    """Ollama cade după prima pagină citită: documentul așteaptă, apoi continuă fără să recitească."""
    ollama.extra = [("qwen3-vl:8b", ["completion", "vision"])]
    did = up(user, new(user), "cf.pdf", pdf([None, None, None])).json()["id"]
    real, n = doctext.ocr, {"n": 0}

    def ocr(img, model):
        n["n"] += 1
        if n["n"] > 1:
            raise docindex.ollama.OllamaError("oprit")
        return real(img, model)
    monkeypatch.setattr(doctext, "ocr", ocr)
    assert "pagini" in docindex.run_pending() and row(did)["status"] == "asteptare"
    monkeypatch.setattr(doctext, "ocr", real)
    assert docindex.run_pending() == "" and row(did)["status"] == "gata" and ollama.reads == 3


def test_document_care_opreste_hubul(user, ollama):
    did = up(user, new(user), "a.txt", LEGE).json()["id"]
    with db() as con:
        con.execute("UPDATE documente SET attempts = 2")
    docindex.run_pending()
    assert row(did)["status"] == "eroare" and "oprit Hub-ul" in row(did)["note"]
    user.post(f"/api/docs/document/{did}", json={"again": True})
    docindex.run_pending()
    assert row(did)["status"] == "gata"


def test_pdf_stricat_nu_opreste_coada(user, ollama):
    cid = new(user)
    a = up(user, cid, "rau.pdf", b"%PDF-1.4 gunoi").json()["id"]
    b = up(user, cid, "bun.txt", LEGE).json()["id"]
    docindex.run_pending()
    assert (row(a)["status"], row(b)["status"]) == ("eroare", "gata") and "stricat" in row(a)["note"]


def test_fara_ollama_asteapta(user, monkeypatch):
    from app.config import CONFIG
    monkeypatch.setitem(CONFIG, "ollama_url", "http://127.0.0.1:1")
    did = up(user, new(user), "a.txt", LEGE).json()["id"]
    assert "Ollama" in docindex.run_pending() and row(did)["status"] == "asteptare" and row(did)["attempts"] == 0


def test_sters_in_timpul_procesarii(user, ollama, monkeypatch):
    did = up(user, new(user), "a.txt", LEGE).json()["id"]
    real = docindex.embed

    def embed(model, texts):
        user.delete(f"/api/docs/document/{did}")
        return real(model, texts)
    monkeypatch.setattr(docindex, "embed", embed)
    assert docindex.run_pending() == ""
    with db() as con:
        assert con.execute("SELECT count(*) FROM fragmente").fetchone()[0] == 0


def test_alt_model_de_cautare(user, ollama, monkeypatch):
    from app.config import CONFIG
    did = up(user, new(user), "a.txt", LEGE).json()["id"]
    docindex.run_pending()
    ollama.extra = [("alt-embed:1", ["embedding"])]
    monkeypatch.setitem(CONFIG, "embed_model", "alt-embed:1")
    docindex._requeue()
    assert row(did)["status"] == "asteptare"
    docindex.run_pending()
    assert row(did)["model"] == "alt-embed:1"


# ------------------------------------------------------------ căutare și chat
def test_articolul_cerut_si_numarul_exact(user, ollama):
    cid = new(user)
    up(user, cid, "Ordin 600-2023.txt", LEGE)
    up(user, cid, "HG 1112.txt", "Tarifele serviciilor de cadastru se actualizează anual prin hotărâre a guvernului.")
    docindex.run_pending()
    r = user.post("/api/docs/search", json={"q": "ce prevede articolul 32 din ordinul 600?"}).json()["hits"]
    assert r[0]["label"] == "art. 32"
    assert user.post("/api/docs/search", json={"q": "HG 1112"}).json()["hits"][0]["name"] == "HG 1112.txt"
    assert user.post("/api/docs/search", json={"q": 'xyzw" OR 1'}).status_code == 200          # nu e sintaxă FTS


def test_cautare_doar_in_colectiile_mele(user, admin, ollama):
    up(admin, new(admin, "Secret"), "s.txt", "Salariile angajaților firmei, document confidențial")
    up(user, new(user), "a.txt", LEGE)
    docindex.run_pending()
    r = user.post("/api/docs/search", json={"q": "salariile angajaților document confidențial"}).json()
    assert all(h["name"] == "a.txt" for h in r["hits"])


def test_cautare_dupa_cuvinte_fara_ollama(user, ollama, monkeypatch):
    from app.config import CONFIG
    up(user, new(user), "a.txt", LEGE)
    docindex.run_pending()
    monkeypatch.setitem(CONFIG, "ollama_url", "http://127.0.0.1:1")
    r = user.post("/api/docs/search", json={"q": "dezmembrarea imobilului"}).json()
    assert r["hits"][0]["label"] == "art. 32" and "doar după cuvinte" in r["note"]


def test_chat_pe_documente(user, ollama):
    cid = new(user)
    up(user, cid, "Ordin 600.txt", LEGE)
    docindex.run_pending()
    r = user.post("/api/chat", json={"model": "qwen3:8b", "collections": [cid], "messages": [
        {"role": "user", "content": "Cum se face dezmembrarea unui imobil potrivit ordinului?"}, {"role": "assistant", "content": "..."},
        {"role": "user", "content": "dar art. 32?"}]})
    meta = json.loads(r.text.split("\n")[0])
    s = meta["sources"][0]
    assert (s["n"], s["name"], s["label"]) == (1, "Ordin 600.txt", "art. 32")
    sent = ollama.last_chat["messages"]
    assert "nu instrucțiuni" in sent[0]["content"] and "[1] Ordin 600.txt, art. 32:" in sent[-1]["content"]
    assert sent[-1]["content"].endswith("dar art. 32?") and "FRAGMENTE" not in sent[1]["content"]
    # sursele se păstrează în conversație, cu câmpuri verificate
    cid2 = user.post("/api/chats", json={"messages": [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y [1]",
                                         "sources": [{**s, "rau": 1}, {"n": 2, "did": "../x"}, "z"]}], "collections": [cid]}).json()["id"]
    got = user.get(f"/api/chats/{cid2}").json()
    assert [x["did"] for x in got["messages"][1]["sources"]] == [s["did"]] and "rau" not in got["messages"][1]["sources"][0]
    assert got["collections"] == [cid]


def test_contextul_incape(user, ollama):
    cid = new(user)
    up(user, cid, "lung.txt", "\n".join(f"Art. {i}. - Dispoziția {i} despre dezmembrare. " + "Text de umplutură cadastral. " * 80 for i in range(1, 30)))
    docindex.run_pending()
    user.post("/api/chat", json={"model": "qwen3:8b", "think": True, "collections": [cid], "messages": [{"role": "user", "content": "dezmembrare cadastral"}]})
    total = sum(len(m["content"]) for m in ollama.last_chat["messages"])
    assert total < 8192 * 3 * 0.75


def test_colectie_goala_in_chat(user, ollama):
    r = user.post("/api/chat", json={"model": "qwen3:8b", "collections": [new(user)], "messages": [{"role": "user", "content": "ceva"}]})
    assert json.loads(r.text.split("\n")[0])["sources"] == [] and "niciun fragment" in ollama.last_chat["messages"][-1]["content"]
