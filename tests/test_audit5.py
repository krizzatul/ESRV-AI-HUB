"""Constatările din a doua reverificare: certificatul fiscal întreg, răspunsuri contradictorii și brokerul poliței. Toate datele sunt inventate."""
import base64
import io

import pytest

from app import acte, main

from .test_acte import text_pdf
from .test_audit3 import FIELDS, HEAD, POLICY, answers, page

COLORS = ["red", "green", "blue", "white", "black", "yellow", "gray", "purple"]
FISCAL = ["CERTIFICAT DE ATESTARE FISCALA", "PRIMARIA COMUNEI TUZLA", "Nr. 5 din 01.02.2026, pentru persoane fizice, proprietarul Popescu Ana", "Valoare impunere cladire: 1000.50"]


def scanned(path, n):
    from PIL import Image
    pics = [Image.new("RGB", (300, 420), COLORS[i % 8]) for i in range(n)]
    pics[0].save(path, "PDF", save_all=True, append_images=pics[1:])


def color(b64):
    from PIL import Image
    return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB").getpixel((50, 50))


# ------------------------------------------------------------ OCR-009
@pytest.mark.parametrize("n", [1, 3, 4, 5, 20])
def test_toate_paginile_scanate_ajung_in_pagina(tmp_path, n):
    from PIL import ImageColor
    scanned(tmp_path / "a.pdf", n)
    r = main._read_act(tmp_path / "a.pdf", "5-01022026.pdf", "extras")
    assert r["stare"] == "scanat" and len(r["pagini"]) == n and r["omise"] == 0
    assert all(max(abs(a - b) for a, b in zip(color(p), ImageColor.getrgb(COLORS[i % 8]))) < 12 for i, p in enumerate(r["pagini"]))


def test_peste_limita_de_pagini_se_spune(tmp_path):
    scanned(tmp_path / "a.pdf", acte.PAGES + 3)
    r = main._read_act(tmp_path / "a.pdf", "5-01022026.pdf", "extras")
    assert len(r["pagini"]) == acte.PAGES and r["omise"] == 3
    text_pdf(tmp_path / "b.pdf", [FISCAL, *[["Pagina are destul text ca sa nu fie luata drept scanare, " + "x" * 60]] * (acte.TEXT_PAGES + 1)])
    r = main._read_act(tmp_path / "b.pdf", "5-01022026.pdf", "extras")
    assert (r["fel"], r["stare"], r["impozit"], r["omise"]) == ("Certificat de atestare fiscală", "partial", [], 2) and "pagini" in r["motiv"]


def test_certificatul_fiscal_cu_text(tmp_path):
    more = ["Pagina are destul text ca sa nu fie luata drept scanare " + "x" * 60]
    text_pdf(tmp_path / "a.pdf", [FISCAL, *[more] * 24, [*more, "Valoare impunere cladire: 2000"]])
    r = main._read_act(tmp_path / "a.pdf", "5-01022026.pdf", "extras")
    assert (r["stare"], r["impozit"]) == ("citit", ["1000.50", "2000"])


def test_certificatul_fiscal_pe_jumatate_scanat(tmp_path):
    text_pdf(tmp_path / "a.pdf", [FISCAL, [], ["Pagina are destul text ca sa nu fie luata drept scanare " + "x" * 60]])
    r = main._read_act(tmp_path / "a.pdf", "5-01022026.pdf", "extras")
    assert r["stare"] == "scanat" and [bool(p) for p in r["pagini"]] == [False, True, False] and [t is None for t in r["texte"]] == [False, True, False]
    assert r["impozit"] == [] and r["fel"] == "Certificat de atestare fiscală"            # nu se dă o valoare cât timp o pagină e necitită


def test_alt_act_cu_text_si_o_pagina_scanata_ramane_citit(tmp_path):
    text_pdf(tmp_path / "a.pdf", [["ACT DE CONSTATARE", "Ing. Exemplu Ana", "x" * 90], []])
    r = main._read_act(tmp_path / "a.pdf", "5-01022026.pdf", "extras")
    assert (r["stare"], r["fel"], r["emitent"]) == ("citit", "Act de constatare", "Ing. Exemplu Ana")


def test_ruta_primeste_pagina_a_cincea(user, ollama, tmp_path, monkeypatch):
    from .test_scanari import PLAIN
    ollama.extra = [PLAIN]
    monkeypatch.setattr(ollama, "page_text", "Valoare impunere cladire: 2000")
    scanned(tmp_path / "a.pdf", 5)
    p = main._read_act(tmp_path / "a.pdf", "5-01022026.pdf", "extras")["pagini"][4]
    r = user.post("/api/actualizare/act", json={"pagina": p, "poz": 4, "texte": ["\n".join(FISCAL), None, None, None, None]}).json()
    assert r["impozit"] == ["1000.50", "2000"]
    assert user.post("/api/actualizare/act", json={"pagina": p, "poz": acte.PAGES, "texte": []}).status_code == 400


# ------------------------------------------------------------ OCR-005
@pytest.mark.parametrize("seq,want", [
    ([("FRAGMENT", "length"), ("[fără text]", "stop")], ("FRAGMENT", False)), ([("[fără text]", "stop")], ("", True)),
    ([("FRAGMENT", "length"), ("FRAGMENT întreg", "stop")], ("FRAGMENT întreg", True))])
def test_gol_dupa_un_fragment_nu_sterge_fragmentul(monkeypatch, seq, want):
    asked = answers(monkeypatch, *seq)
    assert page() == want and len(asked) <= 3


# ------------------------------------------------------------ OCR-006
@pytest.mark.parametrize("first", ["Cerere — Poliță de asigurare obligatorie", "CERERE\nPoliță de asigurare obligatorie", "Către: EXEMPLU S.R.L.\nPoliță de asigurare obligatorie", "Notificare: Poliță de asigurare obligatorie", "Adresă de răspuns\n" + HEAD + "Legea 260/2008",
                                   "Nr. 12/01.02.2026\nCERERE\nprivind Poliță de asigurare obligatorie", "Solicitare | Poliță de asigurare obligatorie"])
def test_cererea_cu_rubrici_de_polita_nu_e_polita(first):
    assert acte.recognise([first + "\n" + FIELDS + "prin: EXEMPLU BROKER S.R.L."]) == {"fel": "", "emitent": "", "impozit": []}


# ------------------------------------------------------------ OCR-008
PAID = "POOL-UL DE ASIGURARE ÎMPOTRIVA DEZASTRELOR NATURALE S.A."


@pytest.mark.parametrize("tail,want", [
    (f"prin: {PAID}", ""), ("prin: PAID S.A.", ""), ("prin: Pool-ul de Asigurare Impotriva Dezastrelor Naturale SA", ""), ("prin: POOL UL DE ASIGURARE\n", ""),
    (f"prin: {PAID}\nprin: EXEMPLU BROKER S.R.L.", "Exemplu Broker S.R.L."), (f"distribuit de {PAID} prin RAF1\nprin: EXEMPLU BROKER S.R.L.", "Exemplu Broker S.R.L."),
    (f"prin: {PAID}\nprin: UNU BROKER S.A.\nprin: DOI BROKER S.R.L.", ""), ("", "")])
def test_paid_nu_e_niciodata_emitentul(tail, want):
    r = acte.recognise(["Poliță de asigurare obligatorie\n" + tail])
    assert (r["fel"], r["emitent"]) == (POLICY, want)
