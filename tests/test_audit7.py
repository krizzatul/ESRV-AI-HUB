"""Issue #36: imagini mici cu valori și sume întregi în certificatul fiscal. Toate datele sunt inventate."""
import pytest

from app import acte

from .test_acte import text_pdf
from .test_audit6 import FISCAL, LOGO, LONG, after, got, hybrid

TOTAL = "Total valoare imp. cladire 1000.50 lei"
PAGE = "Pagina de continuare, text digital mai lung de optzeci de caractere, partea de jos contine un tabel scanat."


# ------------------------------------------------------------ A: ce imagini se citesc
@pytest.mark.parametrize("box", [(40, 400, 85, 60), (40, 400, 60, 40), (300, 100, 85, 30), (40, 720, 85, 60), (40, 400, 500, 130), (200, 500, 45, 45), (40, 400, 60, 9)])
def test_o_imagine_mica_din_corpul_paginii_se_citeste(tmp_path, box):
    hybrid(tmp_path / "a.pdf", [FISCAL, [LONG]], {1: [box]})
    r = got(tmp_path / "a.pdf")
    assert (r["stare"], r["impozit"], r["mixte"]) == ("scanat", [], [1])


@pytest.mark.parametrize("boxes", [[LOGO], [LOGO, (500, 740, 40, 45)], [(500, 10, 45, 45)], [(40, 400, 500, 1)], [(100, 400, 8, 8)]])
def test_stema_din_antet_si_liniile_nu_cer_modelul(tmp_path, boxes):
    hybrid(tmp_path / "a.pdf", [FISCAL, [LONG]], {0: boxes, 1: boxes})
    r = got(tmp_path / "a.pdf")
    assert (r["stare"], r["impozit"]) == ("citit", ["1000.50"])


# ------------------------------------------------------------ B: sume întregi și alte denumiri ale rubricii
@pytest.mark.parametrize("said", [
    "Construcție | Valoare impozabilă (lei)\nC2 | 2000", "Construcție | Valoare de impozitare (lei)\nC2 | 2000", "C2 | 2000", "C2 | 2.000", "C2 | 2 000", "C2 | 2000,5", "Valoare impunere clădire (lei)\n12 | 2000",
    "Valoare impunere clădire | 54 | 2000", "Valoare impunere clădire: 2OOO", "", "   "])
def test_ce_nu_se_leaga_sigur_se_semnaleaza(monkeypatch, said):
    r = after(monkeypatch, said, base=PAGE)
    assert r["partial"] is True and r["motiv"] and r["impozit"] == ["1000.50"] and r["text"].startswith(PAGE)


@pytest.mark.parametrize("said", ["Valoare impozabilă clădire: 2000", "Valoare de impozitare a clădirii (lei): 2000", "Valoare impunere cladire | 2000", "Valoare impunere clădire 2000 lei"])
def test_rubrica_limpede_se_ia(monkeypatch, said):
    r = after(monkeypatch, said, base=PAGE)
    assert (r["impozit"], r["partial"], r["motiv"]) == (["1000.50", "2000"], False, "")


@pytest.mark.parametrize("said", ["ROMÂNIA\nJUDEȚUL TEST\nCOMUNA TUZLA", "Nr. 1234 din 02.03.2026", "anul 2026", "tel. 0200/123456", "suprafață 154 mp", "Legea 227/2015, art. 457"])
def test_stampila_nu_da_alarma(monkeypatch, said):
    assert after(monkeypatch, said, base=PAGE)["partial"] is False


# ------------------------------------------------------------ totalul din certificat, drept control
def cert(*lines):
    return "\n".join([*FISCAL[:3], *lines])


@pytest.mark.parametrize("lines,sure", [
    ((FISCAL[3], TOTAL), True), ((FISCAL[3],), True), ((FISCAL[3], "Valoare impunere cladire: 2000", "Total valoare imp. cladire 3000.50 lei"), True),
    (("Valoare impunere cladire: 1000", "Valoare impunere cladire: 1000", "Total valoare imp. cladire: 2.000,00 lei"), True),
    ((FISCAL[3], "Total valoare imp. cladire 3000.50 lei"), False), ((FISCAL[3], "Valoare impozabila (lei)", "C2 | 2000"), False),
    ((FISCAL[3], "Valoare impunere teren: 500", "valoarea impozabila se stabileste conform legii"), True)])
def test_totalul_confirma_valorile(tmp_path, lines, sure):
    text_pdf(tmp_path / "a.pdf", [cert(*lines).split("\n")])
    r = got(tmp_path / "a.pdf")
    assert (r["stare"], bool(r["impozit"])) == (("citit", True) if sure else ("partial", False)) and bool(r.get("motiv")) is not sure


def test_imaginea_goala_nu_conteaza_cand_totalul_se_potriveste(monkeypatch):
    ok, short = cert(FISCAL[3], TOTAL), cert(FISCAL[3], "Total valoare imp. cladire 3000.50 lei")
    assert after(monkeypatch, "", base=PAGE, before=[ok, PAGE])["partial"] is False
    assert after(monkeypatch, "", base=PAGE, before=[short, PAGE])["partial"] is True
    assert after(monkeypatch, "C2 | 2000", base=PAGE, before=[ok, PAGE])["partial"] is True      # o sumă văzută nu se trece sub tăcere
    r = after(monkeypatch, "Valoare impunere cladire: 2000", base=PAGE, before=[short, PAGE])
    assert (r["impozit"], r["partial"], r["indoiala"]) == (["1000.50", "2000"], False, "")
    r = after(monkeypatch, "Valoare impunere cladire: 1000,50", base=PAGE, before=[ok, PAGE])   # aceeași valoare, repetată în imagine
    assert (r["impozit"], r["indoiala"]) == (["1000.50"], "")


def test_pagina_scanata_intreaga_se_controleaza_si_ea(monkeypatch):
    monkeypatch.setattr(acte, "_picture", lambda image, prompt: (cert(FISCAL[3], "Total valoare imp. cladire 3000.50 lei"), True))
    r = acte.ocr("", [], 0)
    assert r["impozit"] == ["1000.50"] and "3000.50" in r["indoiala"] and r["partial"] is False
