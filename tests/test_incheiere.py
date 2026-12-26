"""0.17.1: încheierea OCPI, buletinele cu 7 cifre, adresa ca în PAD și rotunjirea suprafeței din CP. Toate datele sunt inventate."""
import re

import pytest

from app import actualizare as act
from app import buletin, cpgen

from .test_actualizare import body, files, form, text_pdf  # noqa: F401
from .test_carnete import field

FOOT = "Document care contine date cu caracter personal, protejat Pagina 1 din 2\nAutenticitatea documentului poate fi verificata la adresa www.exemplu.ro\nIncheiere Nr. 500 / 10-03-2026"
TEXT = """Dosarul nr. 500 / 10-03-2026
INCHEIERE Nr. 500
Incheiere Nr. 500 / 10-03-2026
Asupra cererii introduse de POPESCU ION privind Actualizarea informatii tehnice in
cartea funciara, in baza:
-Act Administrativ nr.9/02-03-2026 emis de Primaria Loc. Test;
-Act Notarial nr.0045/{day} emis de B.I.N. Exemplu
Ana;
{foot}
-Inscris Sub Semnatura Privata nr.R12/01-03-2026 emis de Exemplu S.A.;
tariful achitat in suma de 75 lei, cu documentul de plata:
-Dovada plata card online nr.777/09-03-2026 in suma de 75
DISPUNE
{what} cererii cu privire la:
- imobilul cu nr. cadastral 200001, inscris in cartea funciara 200001 UAT Test avand
proprietarii: POPESCU ION in cota de 1/2 de sub B.3, B.4, POPESCU-MARE ANA in cota de 1/2 de sub B.5;
- Se noteaza actualizarea documentatiei cadastrale;"""
ACTS = ["Extras de carte funciară pentru informare nr. 33 din 01.03.2026 – B.C.P.I. Test", "H.C.L. nr. 9 din 02.03.2026 – Primăria Loc. Test", "Contract nr. 45 din 05.02.2020 – B.I.N. Exemplu Ana", "Poliță nr. R12 din 01.03.2026 – Exemplu S.A."]


def ruling(tmp_path, day="05-02-2020", foot=FOOT, what="Admiterea", rol="incheiere", **swap):
    t = TEXT.format(day=day, foot=foot, what=what)
    for a, b in swap.values():
        t = t.replace(a, b)
    text_pdf(tmp_path / "i.pdf", [t.splitlines()])
    return act.read(tmp_path / "i.pdf", "Incheiere.pdf", rol)


def person(fam="Popescu", pre="Ion", **k):
    return {**dict.fromkeys(act.PERSON, ""), "familie": fam, "prenume": pre, "nume": f"{fam} {pre}".upper(), "fizica": True, **k}


def card(fam="Popescu", pre="Ion", **k):
    return {"tip": "ci", "nume": f"CI {fam} {pre}.pdf", "persoana": f"{fam} {pre}", "stare": "citit", "semne": [], **dict.fromkeys(buletin.FIELDS, ""), "familie": fam, "prenume": pre, **k}


def said(got, title, **k):
    p = form(got, cat="A")
    return [(x["nivel"], x["titlu"], x["text"]) for x in act.check(act.build(got, {**p, "acte": "\n".join(ACTS), "persoane": [person(), person("Popescu-Mare", "Ana")], **k})) if title in x["titlu"]]


# ------------------------------------------------------------ încheierea
def test_ce_se_citeste(tmp_path):
    r = ruling(tmp_path)
    assert (r["tip"], r["nr"], r["data"], r["cad"], r["admis"]) == ("incheiere", "500", "10.03.2026", ["200001"], True)
    assert r["acte"] == [{"nr": "9", "data": "02.03.2026"}, {"nr": "0045", "data": "05.02.2020"}, {"nr": "R12", "data": "01.03.2026"}]      # fără dovada plății
    assert r["proprietari"] == ["POPESCU ION", "POPESCU-MARE ANA"]
    assert ruling(tmp_path, rol="")["tip"] == "incheiere"         # încărcată fără folder
    assert act.choose(act.tree([{"path": "L/OCPI/Încheiere.pdf"}, {"path": "L/Dosar/PAD.pdf"}]))[0]["rol"] == "incheiere"


def test_incheierea_se_potriveste(tmp_path, files):
    (level, title, text), = said([*field(files, tmp_path), ruling(tmp_path)], "Încheierea")
    assert (level, title) == ("bine", "Încheierea OCPI nr. 500") and "imobilul, proprietarii și actele" in text


def test_greselile_din_incheiere(tmp_path, files):
    base = field(files, tmp_path)
    (level, _, text), = said([*base, ruling(tmp_path, day="06-02-2020")], "Încheierea")
    assert level == "grav" and "Actul nr. 0045 are data 06.02.2020, iar la tine 05.02.2020." in text
    (level, _, text), = said([*base, ruling(tmp_path, x=("POPESCU ION in cota", "POPESCU IOAN in cota"))], "Încheierea")
    assert level == "grav" and "POPESCU IOAN nu e în lucrare" in text and "Popescu Ion din lucrare lipsește" in text
    (level, title, _), = said([*base, ruling(tmp_path, x=("cadastral 200001", "cadastral 200009"))], "Încheierea")
    assert level == "grav" and "alt imobil" in title
    assert said([*base, ruling(tmp_path, what="Respingerea")], "Încheierea")[0][1].endswith("cerere respinsă")
    got = said([*base, ruling(tmp_path, x=("nr.9/02-03-2026", "nr.8/12-03-2026"))], "Încheierea")      # act depus la completare
    assert {x[0] for x in got} == {"info", "bine"} and any("8 / 12.03.2026" in x[2] for x in got) and any("9 / 02.03.2026" in x[2] and "nepomenite" in x[1] for x in got)
    assert "nu e printre actele" in said([*base, ruling(tmp_path, x=("nr.9/02-03-2026", "nr.8/02-03-2026"))], "diferă")[0][2]


def test_incheierea_nu_opreste_piesele(tmp_path, files):
    base = field(files, tmp_path)

    def kept(day):
        got = [*base, ruling(tmp_path, day=day)]
        d = act.build(got, form(got, cat="A", acte="\n".join(ACTS)))
        return list(act.drafts(d, act.check(d)))
    assert kept("05-02-2020") == kept("06-02-2020")               # lucrarea e deja depusă: diferența se arată, dar nu blochează nimic


def test_incheierea_scanata_sau_a_altei_cereri(tmp_path, files):
    base = field(files, tmp_path)
    r = ruling(tmp_path)
    assert said([*base, {**r, "nr": "", "text": False}], "Încheierea")[0][0] == "info"
    late = {**base[0], "rol": "dupa", "cerere": "500"}
    assert act._pick([*base, late, r, {**r, "nr": "600", "data": "10.04.2026"}])["incheiere"]["nr"] == "500"
    assert act._pick([*base, r, {**r, "nr": "600", "data": "10.04.2026"}])["incheiere"]["nr"] == "600"


# ------------------------------------------------------------ buletinul
def test_buletinul_cu_7_cifre(tmp_path, files):
    p, c = person(serie="XX", nrci="123456"), card(serie="XX", nrci="1234567")
    assert buletin.differences(p, c) == ([], [])
    got = buletin.fill([p], [c])
    assert got["persoane"][0]["nrci"] == "1234567" and got["diferente"] == {}
    assert buletin.fill([{**p, "manual": ["nrci"]}], [c])["persoane"][0]["nrci"] == "123456"      # scris de om în pagină: nu se atinge
    base = [*field(files, tmp_path), c]
    f = {**form(base, cat="A"), "persoane": [p], "c_nrci": "123456", "gen_cp": True, "nr_cp": "5"}
    d = act.build(base, f)
    assert d["c_nrci"] == "1234567" and "<IDCARDNUMBER>123456</IDCARDNUMBER>" in cpgen.cpxml(d).decode("utf-8")
    assert "1234567" in body(act.cerere(d)) and "1234567" in body(act.declaratie(d))
    r = {x["titlu"]: x for x in act.check(d)}
    assert r["Numărul buletinului nou"]["nivel"] == "info" and "Datele din buletin" not in r


@pytest.mark.parametrize("a,b", [("123456", "1234657"), ("123456", "654321"), ("234567", "1234567"), ("12345", "1234567")])
def test_alt_numar_de_buletin(a, b, tmp_path, files):
    base = [*field(files, tmp_path), card(serie="XX", nrci=b)]
    (level, _, text), = said(base, "Datele din buletin", persoane=[person(serie="XX", nrci=a)])
    assert level == "grav" and f"aici {a}, pe buletin {b}" in text


def test_cnp_ul_nu_se_scrie_in_mesaj(tmp_path, files):
    base = [*field(files, tmp_path), card(cnp="5000101000012")]
    (_, _, text), = said(base, "Datele din buletin", persoane=[person(cnp="5000101000013")])
    assert "CNP-ul" in text and "5000101" not in text


def test_lipseste_buletinul(tmp_path, files):
    base = field(files, tmp_path)
    one = [person()]
    (level, _, text), = said([*base, card("Ionescu", "Dan")], "Buletinul proprietarului", persoane=one)
    assert level == "atentie" and "Popescu Ion" in text and "CI Ionescu Dan.pdf" in text
    assert said([*base, card()], "Buletinul proprietarului", persoane=one) == []
    assert said(base, "Buletinul proprietarului", persoane=one) == []      # fișiere încărcate pe rând, fără folder
    folder = {"tip": "dosar", "nume": "x", "lista": act.tree([{"path": "L/CP/a.cpxml"}])}
    assert "CI Nume Proprietar.pdf" in said([*base, folder], "Buletinul proprietarului", persoane=one)[0][2]
    assert said([*base, folder, {"tip": "eroare", "rol": "ci", "nume": "CI Popescu Ion.pdf", "text": "x"}], "Buletinul proprietarului", persoane=one) == []
    assert said([*base, folder], "Buletinul proprietarului", persoane=[person("Exemplu S.R.L.", "", fizica=False)]) == []


# ------------------------------------------------------------ adresa și suprafața
@pytest.mark.parametrize("a,b,ok", [("Loc. T, Parcela A99/7/2", "UAT T, Sola 12, Parcela A 99/7/2", True), ("Parcela A99/7/2", "Parcela 99/7/2", True), ("Tarla 12, Parcela A99/7/2", "Tarlaua 12, Parcela A99/7/2", True), ("Tarla 11, Parcela 9", "Tarla 12, Parcela 9", False),
                                    ("Parcela A99/7/2", "Parcela A99/7", False), ("Parcela A99/7/2", "Parcela A99/7/2/1", False), ("Parcela A9", "Parcela V9", False), ("Str. Lungă Nr. 4", "Parcela A9", False), ("Str. Parcelelor Nr. 9", "Str. Parcelelor Nr. 9", False)])
def test_aceeasi_parcela(a, b, ok):
    assert act._same_parcel(a, b) is ok


def test_adresa_din_pad(tmp_path, files):
    got = field(files, tmp_path)
    got[0]["adresa"] = "Jud. Test, UAT Test, Sola 12, Parcela A 99/7/2"
    p = form(got, cat="A")
    d = act.build(got, p)
    assert p["adresa"] == "UAT TEST, Loc. Test, Parcela A99/7/2" and not act.new_address(d)
    assert cpgen.described(d["adresa"]) == "Parcela A99/7/2" and cpgen.plan_name(d["adresa"]) == "Test, Parcela A99-7-2"


def test_un_metru_din_rotunjire(tmp_path, files):
    got = field(files, tmp_path)
    t = got[2]["terenuri"][0]
    area = abs(act.topo.area(t["puncte"]))

    def level(mp, grow=0.0):
        pts = [{**q, "x": q["x"] + (grow if i == 0 else 0)} for i, q in enumerate(t["puncte"])]
        f = [got[0], got[1], {**got[2], "terenuri": [{**t, "mp": mp, "puncte": pts}]}, got[3]]
        return [x["nivel"] for x in act.check(act.build(f, form(f, cat="A"))) if x["titlu"] == "Suprafața terenului în CP"]
    assert level(round(area)) == [] and level(round(area) + 1) == ["grav"] and level(round(area) + 30) == ["grav"]
    sign = 1 if abs(act.topo.area([{**q, "x": q["x"] + (0.05 if i == 0 else 0)} for i, q in enumerate(t["puncte"])])) > area else -1
    assert level(round(area) + 1, 0.05 * sign) == ["info"]        # din punctele CP-ului chiar atât iese
