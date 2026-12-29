"""0.19.2: actele comparate între ele, suprafețele din certificatul de edificare, numele fără cratimă și data din numele fișierului. Toate datele sunt inventate."""
import copy

import pytest

from app import acte, buletin, carnete, extras, fiscal
from app import actualizare as act
from .test_actualizare import body, files, form  # noqa: F401

EDIF = """PRIMARIA COMUNEI TEST
ANEXA 28
NR. 700/11.05.2026
CERTIFICAT
de atestare a edificării/extinderii construcției realizate cu autorizație de construire
există constructiile edificate dupa cum urmează: C3 edificata in anul 2026 si C4 edificata in anul 2026.
Edificarea/extinderea construcției s-a efectuat conform autorizației de construire nr .21 din 05.02.2025, există încheiat proces - verbal de recepție la terminarea lucrărilor nr. 08 din 30.04.2026.
C3 – Anexa
- regimul de înălțime: Parter
- suprafața construită la sol: 60,0 mp
- suprafața construită desfășurată: 60,0 mp
C4 – Anexa
- suprafața construită la sol: 7,6 mp
- suprafața construită desfășurată: 15,2 mp"""
PV = """PROCES - VERBAL DE RECEPȚIE
la terminarea lucrărilor
Nr. 8 din 30.04.2026
2. Lucrările au fost executate în baza Autorizației de construire nr. 21 , eliberată de
PRIMARIA TEST
la data de ___27.02.2025____ , cu valabilitate până la data: _27.02.2027_"""
AC = "COMUNA TEST\nAUTORIZAȚIE DE CONSTRUIRE\nNr. 21 din 05 februarie 2025\nMODIFICARE PROIECT AUTORIZAT CU AUTORIZATIA DE CONSTRUIRE NR. 9 DIN 01.02.2024"


def paper(nr, data, text):
    return {"tip": "act", "nume": f"{nr}-{data.replace('.', '')}.pdf", "nr": nr, "data": data, "stare": "citit", **acte.recognise([text])}


def titles(got, **k):
    return {x["titlu"]: x for x in act.check(act.build(got, form(got, **k)))}


def test_actele_citate():
    cert, pv, ac = (acte.recognise([t]) for t in (EDIF, PV, AC))
    assert [(c["fel"][:4], c["nr"], c["data"]) for c in cert["citate"]] == [("Auto", "21", "05.02.2025"), ("Proc", "8", "30.04.2026")]
    assert [(c["nr"], c["data"]) for c in pv["citate"]] == [("21", "27.02.2025")]      # nu termenul de valabilitate
    assert "citate" not in ac and ac["fel"] == "Autorizație de construire"             # autorizația dinainte nu e o nepotrivire


@pytest.mark.parametrize("text, want", [("autorizației de construire nr. 5 din 3 martie 2025", [("5", "03.03.2025")]), ("Autorizatia de construire nr. 5/03.03.2025", [("5", "03.03.2025")]),
                                        ("autorizatiei de construire nr. 5 si procesului verbal din 03.03.2025", []), ("autorizatiei de construire nr. 5, valabila pana la 03.03.2025", []),
                                        ("autorizatiei de construire nr. 5 din 03.17.03.2025", []), ("autorizatiei de construire nr. 5 din 31.02.2025", [])])
def test_citarea_doar_cand_e_limpede(text, want):
    assert [(c["nr"], c["data"]) for c in acte.citations("Adeverință", text)] == want


def test_date_diferite_ale_aceluiasi_act(files):  # noqa: F811
    cert, pv, ac = paper("700", "11.05.2026", EDIF), paper("8", "30.04.2026", PV), paper("21", "05.02.2025", AC)
    r = titles([*files, cert, pv, ac])["Acte citate cu altă dată"]
    assert r["nivel"] == "atentie" and "construire nr. 21: 05.02.2025 în " in r["text"] and "actul din Dosar" in r["text"] and "27.02.2025 în Proces verbal" in r["text"] and "nr. 8:" not in r["text"]
    assert "Acte citate cu altă dată" in titles([*files, cert, pv])             # se compară și fără autorizație în dosar
    good = paper("8", "30.04.2026", PV.replace("27.02.2025", "05.02.2025"))
    assert "Acte citate cu altă dată" not in titles([*files, cert, good, ac])
    other = paper("8", "30.04.2026", PV.replace("27.02.2025", "11.09.2023"))      # nr. 21 din alt an e alt act
    assert "Acte citate cu altă dată" not in titles([*files, cert, other, ac])
    year = paper("8", "30.04.2026", PV.replace("27.02.2025", "05.02.2024"))
    assert "Acte citate cu altă dată" in titles([*files, cert, year, ac])


def test_autorizatia_nu_e_obligatorie_expertiza_da(files):  # noqa: F811
    r = titles([*files, paper("700", "11.05.2026", EDIF)])
    assert not any("Autoriza" in t or "Expertiza" in t for t in r)
    text = EDIF.replace("conform autorizației de construire nr .21 din 05.02.2025, există încheiat proces - verbal de recepție la terminarea lucrărilor nr. 08 din 30.04.2026", "în baza expertizei tehnice nr. 3 din 02.03.2026")
    cert, exp = paper("700", "11.05.2026", text), paper("3", "02.03.2026", "RAPORT DE EXPERTIZĂ TEHNICĂ\nprivind construcția C3")
    assert exp["fel"] == acte.EXPERTIZA and cert["fel"] == acte.EDIFICARE
    line = {"c": "Certificat de atestare a edificării construcției nr. 700 din 11.05.2026", "e": "Raport de expertiză tehnică nr. 3 din 02.03.2026"}
    r = titles([*files, cert], acte=line["c"])["Expertiza tehnică"]
    assert r["nivel"] == "grav" and r["opreste"] == [] and "700" in r["text"]
    r = titles([*files, cert, exp], acte="\n".join(line.values()))
    assert "Expertiza tehnică" not in r and "Certificatul de edificare" not in r
    assert "Certificatul de edificare" in titles([*files, exp], acte=line["e"])


def test_suprafetele_din_certificat():
    r = acte.recognise([EDIF])
    assert r["corpuri"] == [{"nr": 3, "sol": 60.0, "desf": 60.0}, {"nr": 4, "sol": 7.6, "desf": 15.2}]
    a = paper("700", "11.05.2026", EDIF)
    assert acte.legal_areas([{"nr": "3"}, {"nr": 4}, {"nr": 5}], [a]) == {3: "60", 4: "7.6"}
    twice = paper("701", "12.05.2026", EDIF.replace("60,0 mp", "61,0 mp"))
    assert acte.legal_areas([{"nr": 3}, {"nr": 4}], [a, twice]) == {4: "7.6"}            # două certificate cu suprafețe diferite: alege omul
    one = paper("9", "01.05.2026", "PRIMARIA COMUNEI TEST\nCERTIFICAT DE ATESTARE A EDIFICĂRII CONSTRUCȚIEI\nsuprafața construită la sol: 60 mp")
    assert acte.legal_areas([{"nr": 3}], [one]) == {3: "60"} and acte.legal_areas([{"nr": 3}, {"nr": 4}], [one]) == {}
    adev = acte.recognise(["PRIMARIA COMUNEI TEST\nADEVERINTA\npe care sunt amplasate constructiile C1- anexa in suprafata de 49,50 mp si C2- anexa in suprafata de 7,60 mp"])
    assert [(c["nr"], c["sol"]) for c in adev["corpuri"]] == [(1, 49.5), (2, 7.6)]


def test_suprafata_din_acte_se_completeaza_si_se_compara(files):  # noqa: F811
    p = act.propose(files)
    b = next(x for x in p["constructii"] if x["nr"] == 3)
    text = EDIF.replace("60,0 mp", f"{b['mp']:.1f} mp".replace(".", ","))
    legal = [{**x, "acte": True, "desf": x["mp"]} for x in p["constructii"]]
    assert "Suprafața construcțiilor în acte" not in titles([*files, paper("700", "11.05.2026", text)], constructii=legal)
    off = text.replace(f"{b['mp']:.1f}".replace(".", ","), "44,0")
    r = titles([*files, paper("700", "11.05.2026", off)], constructii=legal)["Suprafața construcțiilor în acte"]
    assert r["nivel"] == "atentie" and "C3 are în plan" in r["text"] and "44 mp la sol în Certificat de atestare a edificării construcției nr. 700" in r["text"]


def test_doua_anexe_din_acelasi_an():
    row = "Impozit Cladiri DETALII: Adresa: X, An anexa: 2026 , Suprafata construita desfasurata(total): {} (din care utila: 5,00) , TOTAL valoarea impozabila:{} lei . Nr. Cadastral: {} ANEXA"
    low = acte._mend(acte._flat("Cladiri din care:\n" + row.format("60,00", "20.000,10", "C1") + "\n" + row.format("7,60", "3.000,20", "C2")))
    c = fiscal.buildings(low)
    assert [(x["an"], x["mp"]) for x in c] == [("2026", 60.0), ("2026", 7.6)]
    blds = [{"nr": 1, "mp": 60.1, "mentiuni": "edificată în anul 2026"}, {"nr": 2, "mp": 7.6, "mentiuni": "edificată în anul 2026"}]
    assert fiscal.assign(blds, [{"cladiri": c}]) == {1: "20.000,10", 2: "3.000,20"}


@pytest.mark.parametrize("row", ["INTRARE Nr. 100 PROCES - VERBAL DE RECEPȚIE\nIESIRE Zi 15 Luna 12 An 2026", "INTRARE Nr. 100\nIESIRE Zi 15 Luna 12 An 2026 PROCES - VERBAL DE RECEPȚIE",
                                 "PRIMARIA COMUNEI TUZLA INTRARE/IESIRE Nr. __100__ PROCES - VERBAL DE RECEPȚIE", "INTRARE | Nr. 100 | PROCES - VERBAL DE RECEPȚIE"])
def test_titlul_pe_randul_stampilei(row):                          # 0.19.3
    r = acte.recognise([f"Conform Anexei nr. 2 privind aprobarea Regulamentului de recepție a lucrărilor\nINVESTITOR: X\n\n{row}\nNr. din 01.02.2026\n"
                        "2. Lucrările au fost executate în baza Autorizației de construire nr. 21, eliberată de\nPRIMARIA TUZLA\nla data de 05.02.2025"])
    assert (r["fel"], r["emitent"]) == ("Proces verbal de recepție la terminarea lucrărilor", "Primăria Loc. Tuzla") and r["citate"][0]["data"] == "05.02.2025"


def test_stampila_nu_face_titlu_dintr_o_fraza():
    assert acte.recognise(["CERERE\nINTRARE Nr. 100 din 01.02.2026\nVă rog să eliberați copia după autorizatie de construire"])["fel"] == ""


def test_blocul_cu_litera(files):                                 # noqa: F811  0.19.3: „I7” citit „17”
    text = "COMUNA TEST\nAUTORIZAȚIE DE CONSTRUIRE\nNr. 21 din 05 februarie 2025\nUrmare cererii adresate de X, cu domiciliul în str. LUNGĂ nr. 40, bl. i7, sc. 2,\net. 3, ap. 90, telefon"
    a = paper("21", "05.02.2025", text)
    assert a["adrese"] == [{"numar": "40", "bloc": "I7", "ap": "90"}]
    who = {**dict.fromkeys(act.PERSON, ""), "familie": "Popescu", "prenume": "Ion", "nume": "POPESCU ION", "fizica": True, "numar": "40", "ap": "90"}
    t = "Blocul de la Popescu Ion"
    r = titles([*files, a], persoane=[{**who, "bloc": "17"}])[t]
    assert r["nivel"] == "atentie" and r["text"].startswith("Aici e 17, dar I7 în Autorizație de construire nr. 21.")
    assert t not in titles([*files, a], persoane=[{**who, "bloc": "I7"}]) and t not in titles([*files, a], persoane=[{**who, "bloc": "17", "ap": "12"}])
    card = {"tip": "ci", "nume": "CI Popescu Ion.pdf", "persoana": "Popescu Ion", "stare": "citit", "familie": "Popescu", "prenume": "Ion", "numar": "40", "bloc": "17", "ap": "90", "semne": []}
    r = titles([*files, card], persoane=[{**who, "bloc": "17"}])[t]
    assert r["nivel"] == "info" and "I7" in r["text"]                # fără alt act, doar o informare
    assert buletin.differences({**who, "bloc": "I7"}, card) == ([], []) and buletin.differences({**who, "bloc": "18"}, card)[1]      # după corectură nu mai e o nepotrivire
    assert t not in titles([*files, card, paper("21", "05.02.2025", text.replace("i7", "17"))], persoane=[{**who, "bloc": "17"}])


# ------------------------------------------------------------ numele
def test_acelasi_proprietar_scris_in_mai_multe_feluri(files):  # noqa: F811
    got = [f for f in copy.deepcopy(files) if f["tip"] != "cp"]
    ex = next(f for f in got if f["tip"] == "extras")
    row = ex["proprietari"][0]
    ex["proprietari"] = [{**row, "persoane": [{**row["persoane"][0], "nume": n} for n in l]} for l in (["POPESCU ANA MARIA", "POPESCU ION DAN"], ["POPESCU ION -DAN", "POPESCU ANA-MARIA"], ["S.C. ALFA-BETA S.R.L."])]
    p = act.propose(got)
    assert p["proprietari"] == "POPESCU ANA MARIA, POPESCU ION DAN, S.C. ALFA-BETA S.R.L."
    assert [(x["familie"], x["prenume"]) for x in p["persoane"][:2]] == [("Popescu", "Ana Maria"), ("Popescu", "Ion Dan")] and len(p["persoane"]) == 3


def test_cotele_dupa_alipire():
    e = {"teren_apartament": False, "valoare": "", "text": "", "tip": "proprietate", "ref": "A1", "cota": "1/1"}
    who = lambda *l: [{"nume": n} for n in l]  # noqa: E731
    d = {"imobil": [{"suprafata": {"acte": None, "masurata": None, "mp": 10.0}}], "teren": [], "constructii": [], "segmente": [], "fel": "", "sarcini": [],
         "proprietari": [{**e, "nr": "B1", "persoane": who("POP ANA MARIA", "POP ION")}, {**e, "nr": "B2", "persoane": who("POP ION", "POP ANA-MARIA")}]}
    assert extras.warnings(d) == []
    d["proprietari"][1]["persoane"] = who("ALTUL DAN")
    assert extras.warnings(d) == ["Cotele de proprietate însumează 2, nu 1/1."]


# ------------------------------------------------------------ datele și colțurile
@pytest.mark.parametrize("nume, job, zile, want", [("XY120527.rw5", "ALTA", ["03.03.2003"], ["12.05.2027"]), ("XY120527_600.TXT", "XY120527", ["20.05.2027"], ["12.05.2027"]), ("carnet.txt", "XY120527", ["20.05.2027"], ["12.05.2027"]),
                                                    ("TZ180626-2.rw5", "", ["18.06.2026", "20.06.2026"], ["18.06.2026", "20.06.2026"]), ("carnet.txt", "JOB", ["25.06.2026"], ["25.06.2026"]), ("carnet.txt", "JOB", [], [])])
def test_data_din_numele_fisierului(nume, job, zile, want):
    assert carnete.days({"nume": nume, "job": job, "zile": zile}) == want


def test_coltul_dedus():
    p = [{"n": str(i), "x": x, "y": y} for i, (x, y) in enumerate([(0, 0), (0, 5), (4, 5), (4, 0.03)], 1)]
    assert act._closes(p, "4") == pytest.approx(0.03) and act._closes(p[:3], "1") is None
