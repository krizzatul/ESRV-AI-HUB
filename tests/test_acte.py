"""Actele din Dosar: felul și emitentul; toate numele și textele sunt inventate."""
import pytest

from app import acte, actualizare as act, main

from .conftest import _FakeOllama
from .test_actualizare import text_pdf
from .test_atasamente import VL

NOTAR = "DUPLICAT\nDECLARATIE\nSubsemnatul Pop Ion declar pe proprie răspundere.\nRedactată la sediul Biroului Individual Notarial Exemplu Maria - Ana,\n"


@pytest.mark.parametrize("text,fel,emitent", [
    ("PRIMĂRIA COMUNEI TUZLA\nJUDEŢUL CONSTANȚA\nNR. 12 / 01.02.2026\nCERTIFICAT\nde nomenclatură stradală\nImobilul a fost dobândit prin\n- Contract de vânzare nr. 1", "Certificat de nomenclatură stradală", "Primăria Loc. Tuzla"),
    ("**PRIMARIA COMUNEI ALBESTII DE MUSCEL**\n1\n# AUTORIZAȚIE DE CONSTRUIRE/DESFIINȚARE\nNr. 5", "Autorizație de construire", "Primăria Loc. Albestii de Muscel"),
    ("INVESTITOR\nPROCES - VERBAL DE RECEPTIE LA TERMINAREA\nLUCRARILOR\nautorizată de către Primaria TUZLA\n", "Proces verbal de recepție la terminarea lucrărilor", "Primăria Loc. Tuzla"),
    ("Comuna Tuzla\nCERTIFICAT\nde atestare a edificării/extinderii construcţiei\n- Autorizaţia de construire nr. 5 emisa de primaria comunei Tuzla.\n- Proces verbal de recepție, primăria comunei Tuzla", "Certificat de atestare a edificării construcției", "Primăria Loc. Tuzla"),
    ("CONSILIUL JUDEȚEAN CONSTANȚA\nCERTIFICAT DE URBANISM\n", "Certificat de urbanism", "Consiliul Județean Constanța"),
    ("S.C. PROIECT S.R.L.\nAct de constatare nr. 01/05.02.2026\nnu e nevoie de certificatul de performanță energetică\nIng. Exemplu Dana | Ioana_\n", "Act de constatare", "Ing. Exemplu Dana Ioana"),
    ("POOL-UL DE ASIGURARE\nprin: EXEMPLU BROKER DE ASIGURARE SA\nASIGURAREA OBLIGATORIE A LOCUINŢEI ÎN BAZA LEGII", "Poliță de asigurare obligatorie", "Exemplu Broker de Asigurare S.A."),
    (NOTAR, "Declarație notarială", "B.I.N. Exemplu Maria Ana"),
    ("ROMÂNIA\nJUDECĂTORIA MANGALIA\nSENTINȚA CIVILĂ nr. 5", "Hotărâre judecătorească", "Judecătoria Mangalia"),
    # neclar: rămâne gol, îl trece omul
    ("PRIMARIA COMUNEI TUZLA\npentru PRIMARIA ORASULUI EFORIE\nCERTIFICAT DE URBANISM", "Certificat de urbanism", ""),
    ("PRIMARIA COMUNEI XYZQ\nCERTIFICAT DE URBANISM", "Certificat de urbanism", ""),
    ("SERVICIUL PUBLIC DE IMPOZITE ȘI TAXE\nCERTIFICAT DE ATESTARE FISCALĂ\nPrimăria Constanta", "Certificat de atestare fiscală", ""),
    ("Contract de vânzare\nBirou Individual Notarial Exemplu Ana\nBirou Individual Notarial Altul Dan\n", "Contract de vânzare", ""),
    ("DECLARATIE\nSubsemnatul declar", "", ""), ("text oarecare, prezentul nu e titlu de proprietate", "", ""), ("", "", "")])
def test_felul_si_emitentul(text, fel, emitent):
    r = acte.recognise([text])
    assert (r["fel"], r["emitent"]) == (fel, emitent)


def test_randurile_completate_nu_se_schimba():
    done = [{"nr": "01", "data": "05.02.2026", "fel": "Act de constatare", "emitent": "Ing. X"}, {"nr": "5", "data": "01.02.2026", "fel": "Certificat de urbanism", "emitent": "Primăria Loc. Eforie Sudesti"},
            {"nr": "6", "data": "01.02.2026", "fel": "", "emitent": "Primăria Loc. Eforie Sudești"}]
    assert acte.fill(["Act nr. 01 din 05.02.2026", "Alt fel nr. 5 din 01.02.2026", "Act nr. 5 din 01.02.2026 – Altcineva", "Act nr. 6 din 01.02.2026", "Act nr. 9 din 01.02.2026", "ceva", "Certificat de urbanism nr. 5 din 01.02.2026 – Primăria Loc. Eforie Sudesti"], done, True) == \
        ["Act de constatare nr. 01 din 05.02.2026 – Ing. X", "Alt fel nr. 5 din 01.02.2026 – Primăria Loc. Eforie Sudești", "Certificat de urbanism nr. 5 din 01.02.2026 – Altcineva",
         "Act nr. 6 din 01.02.2026 – Primăria Loc. Eforie Sudești", "Act nr. 9 din 01.02.2026", "ceva", "Certificat de urbanism nr. 5 din 01.02.2026 – Primăria Loc. Eforie Sudești"]


def test_act_cu_text_si_valoarea_de_impunere(tmp_path):
    p = tmp_path / "a.pdf"
    text_pdf(p, [["CERTIFICAT DE ATESTARE FISCALA PENTRU PERSOANE FIZICE", "Primaria Tuzla", "Valoare impunere cladire: 32100.25; Suprafata construita desfasurata 77.02 mp", "Total valoare imp. cladire 32100.25 lei"]])
    r = act.read(p, "159-03022026.pdf", "extras")
    assert (r["tip"], r["stare"], r["nr"], r["data"], r["emitent"], r["impozit"]) == ("act", "citit", "159", "03.02.2026", "Primăria Loc. Tuzla", ["32100.25"])
    with pytest.raises(Exception):
        act.read(p, "alt nume.pdf", "extras")


def test_actul_scanat_se_citeste_pe_pagini(user, ollama, tmp_path, monkeypatch):
    p = tmp_path / "a.pdf"
    text_pdf(p, [[], [], [], []])
    r = main._read_act(p, "77-04022026.pdf", "extras")
    assert r["stare"] == "scanat" and len(r["pagini"]) == 3                       # primele două și ultima
    url = "/api/actualizare/act"
    monkeypatch.setattr(_FakeOllama, "extra", [])
    assert "nu e descărcat" in user.post(url, json={"pagina": r["pagini"][0], "texte": []}).json()["detail"]
    monkeypatch.setattr(_FakeOllama, "extra", [VL])
    monkeypatch.setattr(_FakeOllama, "page_text", "DUPLICAT\nDECLARATIE\nnotar public")
    a = user.post(url, json={"pagina": r["pagini"][0], "texte": []}).json()
    assert (a["fel"], a["emitent"]) == ("Declarație notarială", "")
    monkeypatch.setattr(_FakeOllama, "page_text", "BIROU INDIVIDUAL NOTARIAL EXEMPLU ANA\n")
    assert user.post(url, json={"pagina": r["pagini"][1], "texte": [a["text"]]}).json()["emitent"] == "B.I.N. Exemplu Ana"
    for bad in ({"pagina": "x", "texte": []}, {"pagina": "aGVsbG8=", "texte": []}, {"pagina": r["pagini"][0], "texte": ["x"] * 4}, {}):
        assert user.post(url, json=bad).status_code == 400
    d = user.post("/api/actualizare/acte", json={"randuri": ["Act nr. 77 din 04.02.2026"], "acte": [{**r, "pagini": None, "fel": "Declarație notarială", "emitent": "B.I.N. Exemplu Ana"}]}).json()
    assert d["randuri"] == ["Declarație notarială nr. 77 din 04.02.2026 – B.I.N. Exemplu Ana"]


def test_rutele_cer_autentificare(anon):
    assert anon.post("/api/actualizare/act", json={}, headers={"x-hub-request": "1"}).status_code == 401
    assert anon.post("/api/actualizare/acte", json={}, headers={"x-hub-request": "1"}).status_code == 401
