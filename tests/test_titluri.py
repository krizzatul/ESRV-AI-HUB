"""Titluri în care modelul a greșit câte o literă. Toate datele sunt inventate."""
import time

import pytest

from app import acte

POLICY = """POOL-UL DE ASIGURARE ÎMPOTRIVA DEZASTRELELOR NATURALE S.A.
B-dul Exemplu 4, București

prin: EXEMPLU BROKER DE ASIGURARE SA
Calea Test, nr. 1

Seria: XX-001 Nr: 00000000123 reînnoiește PAD Seria: Nr:

ASIGURAREA OBLIGATORIE A LOCUIȚEI ÎN BAZA LEGII NR. 260/2008
Riscuri acoperite prin contract: cutremure de pământ, alunecări de teren și inundații, ca fenomene naturale.

ASIGURAT: POPESCU ANA
CONTRACTANT: POPESCU ANA
PERIOADĂ DE VALABILITATE: 1 AN
SUMĂ ASIGURATĂ: 100.000 LEI TIP LOCUIȚĂ: A
PRIMA DE ASIGURARE: 130 LEI

Prezentul contract de asigurare a fost emis electronic de Pool-ul de Asigurare Împotriva Dezastrelor Naturale S.A. și este distribuit de EXEMPLU BROKER DE ASIGURARE SA prin XX1.
Vă puteți exercita drepturile printr-o cerere scrisă trimisă pe adresa societății."""


def test_polita_cu_titlul_scris_gresit():
    assert acte.recognise([POLICY]) == {"fel": "Poliță de asigurare obligatorie", "emitent": "Exemplu Broker de Asigurare S.A.", "impozit": []}


@pytest.mark.parametrize("title,fel", [
    ("CERTIFCAT DE ATESTARE FISCALĂ", "Certificat de atestare fiscală"), ("CERTIFICAT DE ATESTRE FISCALĂ", "Certificat de atestare fiscală"), ("CERTIFICAT DE NOMENCLATRĂ STRADALĂ", "Certificat de nomenclatură stradală"),
    ("PROCES VERBAL DE RECEPIE LA TERMINAREA LUCRĂRILOR", "Proces verbal de recepție la terminarea lucrărilor"), ("AUTORIZAIE DE CONSTRUIRE", "Autorizație de construire"),
    ("ACT DE CONSTATRE", "Act de constatare"), ("CERTIFICAT DE MOȘTENTOR", "Certificat de moștenitor"), ("CONTRACT DE VÂNZRE", "Contract de vânzare"), ("TITLU DE PROPIETATE", "Titlu de proprietate")])
def test_titlul_cu_o_litera_gresita(title, fel):
    assert acte.recognise([title + "\nnr. 5"])["fel"] == fel


@pytest.mark.parametrize("text", [
    "Autorizația de construire nr. 5 a expirat", "Certificatul de atestare fiscală se anexează", "Constatarea faptelor", "Contract de dotație", "Act de consultare", "Contact de vânzări", "Testare fiscală",
    "CERERE\n" + POLICY, "Către: " + POLICY, "Certificare de urbanism"])
def test_ce_doar_seamana_nu_devine_titlu(text):
    assert acte.recognise([text])["fel"] == ""


def test_cuvintele_din_titluri_raman_ele_insele():
    assert all(acte._word(w) == w for w in acte.WORDS)


def test_valoarea_fiscala_cu_o_litera_gresita_dar_numerele_neatinse():
    first = "CERTIFICAT DE ATESTARE FISCALĂ\nPRIMĂRIA COMUNEI TUZLA\n"
    assert acte.recognise([first + "Valoare impunre clădire: 1000.50"])["impozit"] == ["1000.50"]
    assert acte._mend("nr. 0o123 popescu ana") == "nr. 0o123 popescu ana"


def test_un_act_lung_se_citeste_repede():
    t = time.time()
    acte.recognise([" ".join(f"cuvant{chr(97 + i % 26)}{chr(97 + i // 26 % 26)} constatore" for i in range(700))] * 20)
    assert time.time() - t < 3
