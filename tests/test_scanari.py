"""Citirea scanărilor când modelul raționează și nu mai ajunge la text. Toate datele sunt inventate."""
import pytest

from app import acte, buletin, docindex, doctext, main

from .conftest import CONFIG
from .test_acte import text_pdf
from .test_documente import new, pdf, row, up

THINK, PLAIN = ("qwen3-vl:8b", ["completion", "vision", "thinking"]), ("qwen3-vl:8b-instruct", ["completion", "vision"])


@pytest.mark.parametrize("want", ["qwen3-vl:8b", "qwen3-vl:8b-instruct", "qwen3-vl"])
@pytest.mark.parametrize("have,use", [([THINK], THINK[0]), ([THINK, PLAIN], PLAIN[0]), ([PLAIN], PLAIN[0]), ([], "")])
def test_se_alege_varianta_care_scrie_direct(ollama, monkeypatch, want, have, use):
    monkeypatch.setitem(CONFIG, "ocr_model", want)
    ollama.extra = have
    assert doctext.ocr_model() == use


def test_alt_model_ales_de_om_ramane(ollama, monkeypatch):
    ollama.extra = [THINK, PLAIN, ("alt-model:4b", ["completion", "vision"]), ("qwen3-vl:4b", ["completion", "vision"])]
    for name in ("alt-model:4b", "qwen3-vl:4b"):
        monkeypatch.setitem(CONFIG, "ocr_model", name)
        assert doctext.ocr_model() == name
    monkeypatch.setitem(CONFIG, "ocr_model", "")
    assert doctext.ocr_model() == ""


@pytest.fixture
def page(tmp_path):
    p = tmp_path / "a.pdf"
    text_pdf(p, [[]])
    return main._read_act(p, "77-04022026.pdf", "extras")["pagini"][0]


def ask(user, page, what="act", **k):
    r = user.post(f"/api/actualizare/{what}", json={"pagina": page, "texte": [], **k})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_doua_incercare_fara_rationament(user, ollama, page, monkeypatch):
    ollama.extra, ollama.mute = [THINK], {THINK[0]: 1}
    monkeypatch.setattr(ollama, "page_text", "ACT DE CONSTATARE\nIng. Exemplu Ana")
    r = ask(user, page)
    assert (r["fel"], r["emitent"], r["necitit"], ollama.reads) == ("Act de constatare", "Ing. Exemplu Ana", "", 2)


def test_fara_text_se_spune_de_ce(user, ollama, page):
    ollama.extra, ollama.mute = [THINK], {THINK[0]: 2}
    for what in ("act", "buletin"):
        r = ask(user, page, what, persoana="Exemplu Ana")
        assert r["text"] == "" and "qwen3-vl:8b-instruct" in r["necitit"]
    ollama.extra, ollama.mute, n = [PLAIN], {PLAIN[0]: 2}, ollama.reads
    r = ask(user, page)
    assert "nu a scos niciun text" in r["necitit"] and "descarcă" not in r["necitit"] and ollama.reads == n + 1


def test_pagina_goala_nu_e_o_eroare(user, ollama, page, monkeypatch):
    ollama.extra = [THINK]
    monkeypatch.setattr(ollama, "page_text", "[fără text]")
    r = ask(user, page)
    assert (r["text"], r["necitit"], ollama.reads) == ("", "", 1)


def test_documentele_merg_mai_departe(user, ollama):
    ollama.extra, ollama.mute = [THINK], {THINK[0]: 2}
    did = up(user, new(user), "cf.pdf", pdf(["Prima pagina are text normal, suficient de lung", None])).json()["id"]
    docindex.run_pending()
    assert row(did)["status"] == "gata"


@pytest.mark.parametrize("extras,want", [("BĂLAN ȘTEFANIA", ("Bălan", "Ștefania")), ("BALAN STEFANIA", ("Balan", "Stefania"))])
def test_diacriticele_din_extras_raman(extras, want):
    a, b = extras.title().split()
    c = {"tip": "ci", "nume": "CI Balan Stefania.pdf", "persoana": "Balan Stefania", "stare": "citit", **dict.fromkeys(buletin.FIELDS, ""), "familie": "Balan", "prenume": "Stefania"}
    p = buletin.fill([{"nume": extras, "familie": a, "prenume": b, "sursa": "extras"}], [c])["persoane"][0]
    assert (p["familie"], p["prenume"], p["nume"]) == (*want, extras)


HEAD, BY = "POOL-UL DE ASIGURARE ÎMPOTRIVA DEZASTRELOR NATURALE S.A.\nB-dul Exemplu 4\n", "prin: EXEMPLU BROKER DE ASIGURARE SA\nCalea Test, nr. 1\n"
TITLE = "ASIGURAREA OBLIGATORIE A LOCUINȚEI ÎN BAZA LEGII NR. 260/2008"


@pytest.mark.parametrize("text", [
    HEAD + BY + TITLE, HEAD + BY + "PAD " + TITLE, HEAD + BY + "Seria: RA-065 Nr: 00123 " + TITLE,
    HEAD.strip() + " " + BY + TITLE, f"PAD | {HEAD.strip()} | {BY.strip()} | {TITLE}", f"**{HEAD.strip()}**\n**prin:** EXEMPLU BROKER DE ASIGURARE S.A.\n**{TITLE}**",
    f"<table><tr><td>PAD</td><td>{HEAD}</td></tr><tr><td>{BY}</td></tr><tr><td>{TITLE}</td></tr></table>",
    HEAD + TITLE + "\neste distribuit de EXEMPLU BROKER DE ASIGURARE SA prin RAF1."])
def test_polita_oricum_ar_iesi_asezata(text):
    r = acte.recognise([text])
    assert (r["fel"], r["emitent"]) == ("Poliță de asigurare obligatorie", "Exemplu Broker de Asigurare S.A.")


def test_polita_doar_pomenita_nu_schimba_felul():
    t = "ACT DE CONSTATARE\nIng. Exemplu Ana\nlocuința are asigurarea obligatorie după Legea 260/2008, la Pool-ul de Asigurare Împotriva Dezastrelor"
    assert acte.recognise([t])["fel"] == "Act de constatare"
    assert acte.recognise(["Cerere\npoliță în baza Legii 260/2008, prin: EXEMPLU BROKER SA"])["fel"] == ""


def test_blocat_pe_repetitie(user, ollama, page, monkeypatch):
    ollama.extra, ollama.looped = [PLAIN], "PAD\n" + "*0 0 1 2 " * 900
    monkeypatch.setattr(ollama, "page_text", HEAD + BY + TITLE)
    r = ask(user, page)
    assert (r["fel"], ollama.reads) == ("Poliță de asigurare obligatorie", 2)


def test_repetitia_se_taie_doar_la_coada():
    import time
    t = "ACT DE CONSTATARE\n" + "." * 5000
    assert doctext._stuck(t) == len("ACT DE CONSTATARE\n") + 1
    normal = "\n".join(f"{i} | punct {i * 7} | {i * 1.37:.2f}" for i in range(400))
    s = time.time()
    assert doctext._stuck(normal) == 0 and doctext._stuck("Rând" + "_" * 80) == 0 and time.time() - s < 1
