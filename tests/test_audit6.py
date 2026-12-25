"""A treia reverificare: certificatul fiscal cu text digital și un tabel ca imagine pe aceeași pagină. Toate datele sunt inventate."""
import base64
import io

import pytest

from app import acte, main

from .test_acte import text_pdf

LONG = "Pagina are destul text ca sa nu fie luata drept scanare " + "x" * 60
FISCAL = ["CERTIFICAT DE ATESTARE FISCALA", "PRIMARIA COMUNEI TUZLA", "Nr. 5 din 01.02.2026, pentru persoane fizice, proprietarul Popescu Ana", "Valoare impunere cladire: 1000.50"]
TABLE = (60, 300, 400, 120)                                       # stânga, jos, lățime, înălțime, în puncte
LOGO = (40, 740, 40, 45)


def hybrid(path, pages, images, nested=False, rotate=0):
    """PDF cu text, peste care se pun imagini: {pagina: [(stânga, jos, lățime, înălțime)]}."""
    import pypdfium2
    from PIL import Image
    text_pdf(path, pages)
    pdf = pypdfium2.PdfDocument(path.read_bytes())
    for i, l in images.items():
        page = pdf[i]
        for x, y, w, h in l:
            f = io.BytesIO()
            Image.new("RGB", (int(w), int(h)), "red").save(f, "JPEG")
            f.seek(0)
            one = pypdfium2.PdfImage.new(pdf)
            one.load_jpeg(f, inline=True)
            one.set_matrix(pypdfium2.PdfMatrix().scale(w, h).translate(x, y))
            page.insert_obj(one)
        page.gen_content()
        if rotate:
            page.set_rotation(rotate)
    if nested:                                                    # fiecare pagină devine un singur obiect care le conține pe celelalte, micșorat la jumătate
        out = pypdfium2.PdfDocument.new()
        for i in range(len(pdf)):
            w, h = pdf[i].get_size()
            form = pdf.page_as_xobject(i, out).as_pageobject()
            form.set_matrix(pypdfium2.PdfMatrix().scale(.5, .5))
            p = out.new_page(w, h)
            p.insert_obj(form)
            p.gen_content()
        pdf = out
    pdf.save(path)


def got(path):
    return main._read_act(path, "5-01022026.pdf", "extras")


def red(b64):
    """Cât din imagine e roșu, adică din tabelul lipit în pagină."""
    from PIL import Image
    pic = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB").resize((60, 60))
    raw = pic.tobytes()
    return sum(raw[i] > 180 and raw[i + 1] < 90 for i in range(0, len(raw), 3)) / 3600


@pytest.mark.parametrize("nested,rotate", [(False, 0), (True, 0), (False, 90)])
def test_tabelul_din_imagine_trebuie_citit(tmp_path, nested, rotate):
    hybrid(tmp_path / "a.pdf", [FISCAL, [LONG]], {1: [TABLE]}, nested, rotate)
    r = got(tmp_path / "a.pdf")
    assert (r["fel"], r["emitent"], r["stare"], r["impozit"], r["mixte"]) == ("Certificat de atestare fiscală", "Primăria Loc. Tuzla", "scanat", [], [1])
    assert r["pagini"][0] is None and LONG in r["texte"][1] and r["baze"] == [None, r["texte"][1]]
    assert red(r["pagini"][1]) > (0.05 if rotate else 0.6)        # doar tabelul, nu toată pagina; la o pagină rotită, toată


def test_stema_si_sigla_nu_cer_modelul(tmp_path):
    hybrid(tmp_path / "a.pdf", [FISCAL, [LONG]], {0: [LOGO, (500, 740, 40, 45)], 1: [LOGO]})
    r = got(tmp_path / "a.pdf")
    assert (r["stare"], r["impozit"], "pagini" in r) == ("citit", ["1000.50"], False)


def test_imaginea_taiata_in_fasii_se_vede(tmp_path):
    hybrid(tmp_path / "a.pdf", [[*FISCAL]], {0: [(60 + 70 * (i % 6), 300 + 20 * (i // 6), 70, 20) for i in range(36)]})
    assert got(tmp_path / "a.pdf")["mixte"] == [0]


def test_alt_act_cu_imagini_nu_cere_modelul(tmp_path):
    hybrid(tmp_path / "a.pdf", [["ACT DE CONSTATARE", "Ing. Exemplu Ana", "x" * 90]], {0: [TABLE]})
    assert got(tmp_path / "a.pdf")["stare"] == "citit"


def test_prima_pagina_scanata_a_doua_cu_imagine(tmp_path):
    hybrid(tmp_path / "a.pdf", [[], [LONG]], {1: [TABLE]})
    r = got(tmp_path / "a.pdf")
    assert r["texte"][0] is None and r["mixte"] == [1]            # felul se află abia după prima pagină


# ------------------------------------------------------------ ce iese după citirea imaginii
BASE = LONG + "\nTotal 150,00"


def after(monkeypatch, said, full=True, base=BASE, before=None):
    def pic(image, prompt):
        if said is None:
            from app import doctext
            raise doctext.NoText("nimic")
        return said, full
    monkeypatch.setattr(acte, "_picture", pic)
    return acte.ocr("", before or ["\n".join(FISCAL), base], 1, base)


@pytest.mark.parametrize("said,values,partial", [
    ("Valoare impunere cladire: 2000.50", ["1000.50", "2000.50"], False),
    ("Valoare impunere clădire: 1000,50", ["1000.50"], False),      # aceeași valoare, altă scriere
    ("Valoare impunere cladire: 1.000,50\nValoare impunere cladire: 2.000,50", ["1000.50", "2.000,50"], False),
    ("Primăria Comunei Tuz1a\nemblemă, program 08.00-16.00, din 02.03.2026", ["1000.50"], False),
    ("Total 150,00", ["1000.50"], False),                           # suma e și în textul digital
    ("C2  casă  2000,50", ["1000.50"], True), ("Valoare impunere cladire: ----", ["1000.50"], True)])
def test_valorile_din_text_si_din_imagine(monkeypatch, said, values, partial):
    r = after(monkeypatch, said)
    assert (r["fel"], r["emitent"], r["impozit"], r["partial"]) == ("Certificat de atestare fiscală", "Primăria Loc. Tuzla", values, partial)
    assert r["text"].startswith(BASE) and bool(r["motiv"]) is partial


def test_imaginea_necitita_nu_strica_textul(monkeypatch):
    r = after(monkeypatch, None)
    assert r["necitit"] == "nimic" and r["emitent"] == "Primăria Loc. Tuzla"
    assert after(monkeypatch, "Valoare impunere cla", full=False)["partial"] is True


def test_emitentul_se_poate_lua_si_din_imagine(monkeypatch):
    first = "\n".join(FISCAL[:1] + FISCAL[2:])
    r = after(monkeypatch, "PRIMĂRIA COMUNEI TUZLA\nValoare impunere cladire: 2000.50", before=[first, BASE])
    assert (r["emitent"], r["impozit"]) == ("Primăria Loc. Tuzla", ["1000.50", "2000.50"])


def test_rotunjirea_in_sus():
    from app import cpgen
    assert [cpgen.tax(x) for x in ("1000.50", "2000.50", "2.000,50")] == ["1001", "2001", "2001"]


def test_ruta(user, monkeypatch):
    monkeypatch.setattr(acte, "_picture", lambda image, prompt: ("Valoare impunere cladire: 2000.50", True))
    ask = {"pagina": "x", "poz": 1, "texte": ["\n".join(FISCAL), BASE], "baza": BASE}
    assert user.post("/api/actualizare/act", json=ask).json()["impozit"] == ["1000.50", "2000.50"]
    for bad in (5, "x" * 20001):
        assert user.post("/api/actualizare/act", json={**ask, "baza": bad}).status_code == 400
