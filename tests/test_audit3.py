"""Constatările din verificarea independentă a versiunii 0.16.2: citirea scanărilor și polița. Toate datele sunt inventate."""
import pytest

from app import acte, doctext

from .conftest import CONFIG
from .test_scanari import PLAIN, THINK


# ------------------------------------------------------------ OCR-004
def test_varianta_fara_vedere_nu_opreste_cautarea(ollama, monkeypatch):
    monkeypatch.setitem(CONFIG, "ocr_model", "qwen3-vl:8b-instruct")
    ollama.extra = [(PLAIN[0], ["completion"]), THINK]
    assert doctext.ocr_model() == THINK[0]


# ------------------------------------------------------------ OCR-005
LOOP = "ACT\n" + "0 1 " * 900


def answers(monkeypatch, *l):
    """Răspunsurile modelului, pe rând: (text, done_reason). Întoarce opțiunile cu care a fost întrebat."""
    seq, asked = list(l), []

    def api(path, body, timeout=0):
        asked.append(body)
        t, why = seq.pop(0) if len(seq) > 1 else seq[0]
        return {"message": {"content": t}, "done": True, "done_reason": why}
    monkeypatch.setattr(doctext.ollama, "api", api)
    monkeypatch.setattr(doctext.ollama, "caps", lambda m: ["vision", "thinking"] if m == THINK[0] else ["vision"])
    return asked


def page(model=PLAIN[0]):
    from PIL import Image
    return doctext.ocr_page(Image.new("RGB", (60, 60), "white"), model)


@pytest.mark.parametrize("seq,want", [
    ([(LOOP, "length"), ("", "stop")], ("ACT\n0 1", False)), ([(LOOP, "length")], ("ACT\n0 1", False)),
    ([(LOOP, "length"), ("Tot", "stop")], ("Tot", True)),          # varianta întreagă, chiar dacă e mai scurtă
    ([("Început de act", "length"), ("Început de act întreg", "stop")], ("Început de act întreg", True)),
    ([("Început de act", "length")], ("Început de act", False)), ([("[fără text]", "stop")], ("", True))])
def test_raspunsul_incomplet_nu_trece_drept_complet(monkeypatch, seq, want):
    asked = answers(monkeypatch, *seq)
    assert page() == want and len(asked) <= 2


def test_raspuns_gol_dupa_curatare(monkeypatch):
    answers(monkeypatch, ("\x00", "stop"))
    with pytest.raises(doctext.NoText):
        page()
    asked = answers(monkeypatch, ("\x00", "stop"), ("Text", "stop"))
    assert page(THINK[0]) == ("Text", True) and len(asked) == 2
    asked = answers(monkeypatch, ("", "length"), (LOOP, "length"))
    assert page(THINK[0]) == ("ACT\n0 1", False) and len(asked) == 3      # cel mult trei cereri pe pagină


# ------------------------------------------------------------ OCR-006, 007, 008
HEAD = "POOL-UL DE ASIGURARE ÎMPOTRIVA DEZASTRELOR NATURALE S.A.\n"
FIELDS = "ASIGURAT: POPESCU ANA\nCONTRACTANT: POPESCU ANA\nPERIOADĂ DE VALABILITATE: 1 AN\nSUMĂ ASIGURATĂ: 100.000 LEI\nPRIMA DE ASIGURARE: 130 LEI\n"
POLICY = "Poliță de asigurare obligatorie"


@pytest.mark.parametrize("text", [
    "Către: " + HEAD + "Subsemnata solicit informații în baza Legii nr. 260/2008.", HEAD + "Adresă de răspuns\nVă informăm, potrivit Legii 260/2008, că cererea a fost înregistrată.",
    "Cerere — Poliță de asigurare obligatorie\nîncheiată prin: EXEMPLU BROKER S.R.L.", "Notificare privind contractul — conform poliței de asigurare obligatorie nr. 5, prin: EXEMPLU BROKER S.R.L."])
def test_adresa_despre_polita_nu_e_polita(text):
    assert acte.recognise([text])["fel"] == ""


@pytest.mark.parametrize("text", ["Antet — Poliță de asigurare obligatorie\nprin: EXEMPLU BROKER S.R.L.", "PAD: ASIGURAREA OBLIGATORIE A LOCUINȚEI\nprin: EXEMPLU BROKER S.R.L.\n" + FIELDS, HEAD + "prin: EXEMPLU BROKER S.R.L.\nLegea 260/2008\n" + FIELDS])
def test_titlul_politei_in_mijlocul_randului(text):
    r = acte.recognise([text])
    assert (r["fel"], r["emitent"]) == (POLICY, "Exemplu Broker S.R.L.")


def test_doi_intermediari_raman_la_alegerea_omului():
    base = "ASIGURAREA OBLIGATORIE A LOCUINȚEI\n" + FIELDS
    assert acte.recognise([base + "prin: UNU BROKER S.A.\nprin: DOI BROKER S.R.L."]) == {"fel": POLICY, "emitent": "", "impozit": []}
    assert acte.recognise([base + "prin: UNU BROKER S.A.\neste distribuit de UNU BROKER SA prin RAF1"])["emitent"] == "Unu Broker S.A."


def test_felul_nu_se_ia_din_pagina_a_doua_cand_prima_e_necitita(user, ollama, monkeypatch):
    assert acte.recognise([None, "Proces verbal de recepție la terminarea lucrărilor, pomenit în act"])["fel"] == ""
    assert acte.recognise(["", "ACT DE CONSTATARE"])["fel"] == "Act de constatare"


def test_se_completeaza_doar_ce_e_gol():          # OCR-003
    a = {"nr": "71", "data": "04.02.2026", "fel": "Act de constatare", "emitent": "Ing. Exemplu Dan"}
    end = " nr. 71 din 04.02.2026"
    assert acte.fill(["Act" + end, "Act de constatare" + end, "Certificat de urbanism" + end, "Act de constatare" + end + " – scris de om"], [a]) == [
        "Act de constatare" + end + " – Ing. Exemplu Dan", "Act de constatare" + end + " – Ing. Exemplu Dan", "Certificat de urbanism" + end + " – Ing. Exemplu Dan", "Act de constatare" + end + " – scris de om"]


def test_emitentul_politei_e_brokerul_nu_paid():
    base = HEAD + "ASIGURAREA OBLIGATORIE A LOCUINȚEI\n" + FIELDS
    assert acte.recognise([base + "prin: EXEMPLU BROKER SA\nemis electronic de Pool-ul de Asigurare Împotriva Dezastrelor Naturale S.A."])["emitent"] == "Exemplu Broker S.A."
    assert acte.recognise([base])["emitent"] == ""                  # fără broker citit nu se trece PAID în locul lui
