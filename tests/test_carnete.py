"""0.17.0: mai multe carnete GPS, terenul trecut în intravilan, parcele fără stradă și numere cadastrale. Toate datele sunt inventate."""
import re

import pytest

from app import acte, cpgen
from app import actualizare as act

from .test_actualizare import E0, N0, body, dxf, extras, files, form, struck  # noqa: F401
from .test_geodata import cp

HCL = "Consiliul Local Exemplu\nJudetul Test Tel. 0200 000 000.\nHOTĂRÂREA CONSILIULUI LOCAL\nNR. 9/02.03.2026\nPrivind aprobare PUZ pentru intrare în intravilan, terenuri identificate cu nr. cadastral IE 200001, IE 200002,\nTE 210003, în suprafață totală de 12345 mp"
ADEV = "ROMANIA\nJUDETUL TEST\nPRIMARIA COMUNEI TUZLA\n\nNr. 77 din 05.03.2026\n\nADEVERINTA\n\nPrin prezenta, se adevereste ca imobilele cu urmatoarele nr. cadastrale 200001,\n200002 si 210003 sunt situate in intravilanul comunei,\naprobat prin H.C.L. nr. 9/02.03.2026."


def rw5(job, day, pts, more=(), clock="08:00:00"):
    """Un carnet SurvCE; „more”: [(altă zi, puncte)], pentru un carnet deschis din nou."""
    def shots(l):
        return [x for n, a, b in l for x in (f"GPS,PN{n},LA44.0,LN28.0,EL50.0,--COTA", f"--GS,PN{n},N {N0 + a:.4f},E {E0 + b:.4f},EL10.0000,--COTA", "--HSDV:0.010, VSDV:0.010, STATUS:FIXED, SATS:15")]
    out = [f"JB,NM{job},DT{day},TM{clock}", "MO,AD0,UN1,SF1.00000000,EC0,EO0.0,AU0", "--Equipment:   ,  , SN:SG139, FW:1", f"--RTK Method: RTCM V3.0, Device: Internal GSM, Network: {job}_NET", *shots(pts)]
    for d, l in more:
        out += [f"--DT{d}", "--TM09:00:00", *shots(l)]
    return "\n".join(out) + "\n"


def log(tmp_path, name, *a, **k):
    (tmp_path / name).write_text(rw5(*a, **k), encoding="utf-8")
    return act.read(tmp_path / name, name)


@pytest.fixture
def two(tmp_path):
    first = log(tmp_path, "a.rw5", "TZ180624-1", "06-18-2024", [(1, 0, 0), (2, 0, 30), (3, 20, 30)])
    return first, log(tmp_path, "b.rw5", "TZ180624-2", "06-18-2024", [(1, 20, 0), (2, 5, 5)], [("06-19-2024", [(3, 5, 15)]), ("06-20-2024", []), ("06-26-2024", [(4, 15, 15)])], clock="16:00:00")


# ------------------------------------------------------------ carnetele GPS
def test_zilele_cu_masuratori(two):
    assert [f["zile"] for f in two] == [["18.06.2024"], ["18.06.2024", "19.06.2024", "26.06.2024"]]      # pe 20 carnetul doar a fost deschis


def test_numerotarea_continua(files, two):
    rest = [f for f in files if f["tip"] not in ("gps", "ts")]
    for order in (two, two[::-1]):                                # contează când s-a măsurat, nu ordinea încărcării
        d = act._pick([*rest, *order])
        assert [p["n"] for p in d["puncte"]] == [str(i) for i in range(1, 8)] and not d["dublate"]
        assert (d["puncte"][3]["x"], d["puncte"][3]["y"]) == (N0 + 20, E0)
        assert [f["job"] for f in d["carnete"]] == ["TZ180624-1", "TZ180624-2"]
    r = {x["titlu"]: x for x in act.check(act.build([*rest, *two], form([*rest, *two])))}
    assert "1–4 sunt 4–7" in r["Numerotare continuă"]["text"] and "Același număr la puncte diferite" not in r
    m = body(act.carnet(act.build([*rest, *two], form([*rest, *two])), "gps"))
    assert m.count("JB,NM") == 2 and m.index("TZ180624-1") < m.index("TZ180624-2") and "GPS,PN4," in m and "PN7" not in m      # carnetul rămâne ca în teren


def test_carnete_care_nu_se_calca(tmp_path, files):
    a = log(tmp_path, "a.rw5", "A", "06-18-2024", [(1, 0, 0), ("S1", 1, 1)])
    b = log(tmp_path, "b.rw5", "B", "06-19-2024", [(1, 0, 0.02), (2, 9, 9), ("S1", 1, 1)])      # punctul 1 e același, măsurat și a doua zi
    d = act._pick([a, b])
    assert [p["n"] for p in d["puncte"]] == ["1", "S1", "2"] and not d["renumerotate"]
    c = log(tmp_path, "c.rw5", "C", "06-20-2024", [(1, 50, 50), (2, 9, 9), ("S1", 1, 1)])
    d = act._pick([a, b, c])
    assert [p["n"] for p in d["puncte"]] == ["1", "S1", "2", "3"]                # doar numărul care se bate cap în cap se schimbă; S1 niciodată
    assert len(act._pick([a, {**a, "nume": "copie.rw5"}])["carnete"]) == 1


def test_toate_carnetele_in_memoriu(files, two):
    got = [*[f for f in files if f["tip"] not in ("gps", "ts")], *two]
    p = form(got, verificat=True)
    assert p["job_gps"] == "TZ180624-1; TZ180624-2" and p["data_gps"] == "18.06.2024; 18.06.2024, 19.06.2024, 26.06.2024"
    docx = act.memoriu(act.build(got, p))
    m = body(docx)
    assert "Nume JOB GPS: „TZ180624-1” din 18.06.2024; „TZ180624-2” din 18.06.2024, 19.06.2024 și 26.06.2024." in m
    assert "TZ180624-1_NET și TZ180624-2_NET" in m
    assert "Puncte de stație determinate GPS" in m and "300000.000" not in m and m.count("-\n-\n-\n-\n-") == 2      # punctele de detaliu nu se trec; rămâne un rând gol
    off = struck(docx)
    assert "stație totală" in off and "distomat" in off and "GPS" not in off
    titles = {x["titlu"] for x in act.check(act.build(got, p))}
    assert not any("Data măsurătorilor" in t or t == "Lucrările GPS din memoriu" for t in titles)
    r = {x["titlu"]: x for x in act.check(act.build(got, {**p, "data_gps": "18.06.2024; 18.06.2024"}))}
    assert "19.06.2024 și 26.06.2024" in r["Data măsurătorilor GPS-ului, „TZ180624-2”"]["text"]
    assert "Lucrările GPS din memoriu" in {x["titlu"] for x in act.check(act.build(got, {**p, "job_gps": "TZ180624-1"}))}


def test_textul_lucrarilor():
    assert act._said("A; B", "01.02.2026") == "„A” și „B” din 01.02.2026" == act._said("A; B", "01.02.2026; 01.02.2026")
    assert act._said("A", "01.02.2026, 02.02.2026") == "„A” din 01.02.2026 și 02.02.2026" and act._said("A", "") == "„A”"


def test_fiecare_carnet_e_controlat(tmp_path, files, two):
    bad = {**two[1], "puncte": [{**p, "fix": p["n"] != "3"} for p in two[1]["puncte"]]}
    got = [*[f for f in files if f["tip"] not in ("gps", "ts")], two[0], bad]
    r = {x["titlu"]: x for x in act.check(act.build(got, form(got)))}
    assert r["Puncte GPS fără soluție fixă în „TZ180624-2”"]["text"] == "3"      # numărul din carnet, nu cel din inventar


# ------------------------------------------------------------ extravilan → intravilan
def field(files, tmp_path, was="NU", **k):
    old = extras(builds=(), mp={"text": "600", "acte": None, "masurata": None, "mp": 600.0})
    old.update(cf="200001", adresa="Jud. Test, UAT Test, Parcela A 99/7/2", teren=[{"categorie": "arabil", "intravilan": was}])
    x = cp().replace("100001", "200001").replace("<USECATEGORY>CC", "<USECATEGORY>A")
    x = re.sub(r"<(STREETTYPE|STREETNAME|POSTALNUMBER)>[^<]*</\1>", "", x)
    (tmp_path / "z.cpxml").write_text(re.sub(r"(?s)<Building>.*?</Building>", "", x), encoding="utf-8")
    plan = dxf(tmp_path / "z.dxf", house=[(40, 40), (41, 40), (41, 41)], label="")
    pad = {"tip": "padpdf", "nume": "PAD.pdf", "adresa": "Loc. Test, Parcela A99/7/2", "pagini": 1, "text": True, "masurata": 600.0, "acte": 600.0, "constructii": [], "teren": [{"cat": "A", "note": "Limitele terenului nu sunt materializate."}], "scara": "500", "releveu": 0, **k}
    return [old, plan, act.read(tmp_path / "z.cpxml", "z.cpxml"), pad]


def test_schimbarea_destinatiei(tmp_path, files):
    got = field(files, tmp_path)
    p = form(got, verificat=True, cat="A")
    assert p["adresa"] == "UAT TEST, Loc. Test, Parcela A99/7/2" and p["imprejmuire"] == "neîmprejmuit" and p["intravilan"] is True
    d = act.build(got, p)
    assert act.scope(d) == "cu schimbarea destinației terenului din extravilan arabil în intravilan arabil" and not act.new_address(d)
    assert act.ticks(d) == ["actualizare informații cadastrale", "actualizare categorii de folosință / destinații"]
    m = body(act.memoriu(d))
    assert "Documentație de actualizare informații cadastrale." in m and "schimbarea destinației terenului" in m and "600 mp, nu este împrejmuit și are" in m
    assert "Limitele imobilului nu sunt materializate în teren; ele au fost verificate cu" in m and "măsurate în teren au fost" not in m
    late = {**got[0], "rol": "dupa", "cerere": "200"}
    assert {x["titlu"]: x["nivel"] for x in act.check(act.build([*got, late], p))}["Destinația din cartea funciară"] == "grav"
    late["teren"] = [{"categorie": "arabil", "intravilan": "DA"}]
    assert {x["titlu"]: x["nivel"] for x in act.check(act.build([*got, late], p))}["Destinația din cartea funciară"] == "bine"


def test_categoria_si_destinatia_impreuna(tmp_path, files):
    d = act.build(got := field(files, tmp_path), form(got, cat="CC"))
    assert act.scope({**d, "cp": None}) == "cu schimbarea destinației terenului din extravilan arabil în intravilan curți construcții"


def test_fara_cp_nu_se_ghiceste_intravilanul(tmp_path, files):
    got = [f for f in field(files, tmp_path) if f["tip"] != "cp"]
    p = form(got)
    assert p["intravilan"] is False and act.scope(act.build(got, p)) == ""
    a = {"tip": "act", "nume": "77-05032026.pdf", "nr": "77", "data": "05.03.2026", "stare": "citit", **acte.recognise([ADEV])}
    r = {x["titlu"]: x for x in act.check(act.build([*got, a], p))}
    assert "77 / 05.03.2026 spune că IE 200001" in r["Extravilan sau intravilan"]["text"]
    assert "Extravilan sau intravilan" not in {x["titlu"] for x in act.check(act.build([*got, a], {**p, "intravilan": True}))}


def test_terenul_deja_in_intravilan(tmp_path, files):
    p = form(got := field(files, tmp_path, was="DA"))
    assert act.scope(act.build(got, p)) == "" and p["tip"] == act.TIP and p["op"]


# ------------------------------------------------------------ PAD-ul
def test_suprafata_gresita_in_pad(tmp_path, files):
    got = field(files, tmp_path)
    got[1] = {**got[1], "rol": "pad", "tabele": {**{k: v for k, v in got[3].items() if k not in ("tip", "nume")}, "acte": 510.0}}
    r = {x["titlu"]: x for x in act.check(act.build(got, form(got)))}
    assert r["Suprafața din acte"]["nivel"] == "atentie" and "În PAD sunt 510 mp, iar în extrasul de carte funciară 600 mp" in r["Suprafața din acte"]["text"]      # 0.19.4: rămâne cea din PAD
    r = {x["titlu"]: x for x in act.check(act.build(got, form(got, mp_acte="600")))}
    assert r["Suprafața scrisă în PAD.dwg"]["nivel"] == "grav" and "510 mp, iar în pagină sunt 600 mp" in r["Suprafața scrisă în PAD.dwg"]["text"]
    got[1]["tabele"]["acte"] = 600.0
    assert "Suprafața scrisă în PAD.dwg" not in {x["titlu"] for x in act.check(act.build(got, form(got)))}


@pytest.mark.parametrize("note,out", [("Limitele terenului nu sunt materializate.", "neîmprejmuit"), ("Teren neimprejmuit", "neîmprejmuit"), ("Imobilul este imprejmuit cu gard din plasa metalica.", "împrejmuit cu gard din plasă metalică"),
                                      ("Limitele nu sunt materializate pe latura 1-2.", ""), ("Gard din beton.", ""), ("", "")])
def test_imprejmuirea_din_mentiuni(note, out):
    assert act._fence(note) == out


@pytest.mark.parametrize("t,ok", [("DE 99/4", True), ("De 12", True), ("HC 7/1", True), ("DN 39", True), ("A 99/3", True), ("A99/3", True), ("1A", False), ("C1", False), ("12.55", False), ("A 12", False), ("de 12 ori", False), ("x DE", False)])
def test_textele_vecinilor(t, ok):
    assert act._neighbour(t) is ok


# ------------------------------------------------------------ actele și numerele cadastrale
def test_hotararea_si_adeverinta():
    a = acte.recognise([HCL.replace("Exemplu", "Tuzla")])
    assert (a["fel"], a["emitent"], a["cad"], a["intravilan"]) == ("H.C.L.", "Primăria Loc. Tuzla", ["200001", "200002", "210003"], True)
    b = acte.recognise([ADEV])
    assert (b["fel"], b["emitent"], b["cad"], b["intravilan"]) == ("Adeverință", "Primăria Loc. Tuzla", ["200001", "200002", "210003"], True)
    assert acte.recognise(["CONSILIUL LOCAL AL COMUNEI TUZLA\nHOTĂRÂRE\nprivind aprobarea unui plan"])["fel"] == "H.C.L."
    assert acte.recognise(["CONSILIUL LOCAL AL COMUNEI TUZLA\nHOTĂRÂREA Nr. 5\nprivind aprobarea unui plan"])["emitent"] == "Primăria Loc. Tuzla"
    assert cpgen.deed("H.C.L. nr. 9 din 02.03.2026 – Primăria Loc. Tuzla")["tip"] == cpgen.deed("Adeverință nr. 77 din 05.03.2026 – Primăria Loc. Tuzla")["tip"] == "ADMINISTRATIVE_1"


@pytest.mark.parametrize("t", ["JUDECĂTORIA TEST\nHOTĂRÂRE\nprivind pe pârâtul Consiliul Local Tuzla", "Raport\nprin care s-a constatat, având în vedere și\nHotărârea Consiliului Local nr. 5 din 2020 privind aprobarea bugetului pe anul curent, că",
                               "Referat\nvă rugăm să emiteți\nadeverința solicitată de noi în luna martie", "CONSILIUL JUDEȚEAN TEST\nHOTĂRÂRE\nprivind drumurile"])
def test_ce_nu_e_hcl_sau_adeverinta(t):
    assert acte.kind(t) == ""


def test_titlurile_vechi_raman():
    assert acte.kind("ROMÂNIA\nPRIMĂRIA TUZLA\nADEVERINȚĂ DE NOMENCLATURĂ STRADALĂ") == "Adeverință cu nomenclator stradal"
    assert acte.kind("CERTIFICAT DE URBANISM\nîn temeiul\nHOTĂRÂREA CONSILIULUI LOCAL NR. 5") == "Certificat de urbanism"
    assert acte.recognise(["ADEVERINȚĂ\nAsociația Exemplu adeverește că Primăria Tuzla a fost înștiințată."])["emitent"] == ""


def test_numerele_cadastrale_din_act():
    assert acte.cadastral("nr. cadastral 200001 și 200002, în suprafață de 43210 mp, CNP 1234567890123, tel. 0200000000") == ["200001", "200002"]
    assert acte.cadastral("chitanta nr. 22431/02.10.2026") == []


def test_vecinul_cu_o_cifra_schimbata(tmp_path, files):
    a = {"tip": "act", "nume": "9-02032026.pdf", "nr": "9", "data": "02.03.2026", "stare": "citit", "fel": "H.C.L.", "emitent": "", "impozit": [], "cad": ["200001", "200002", "210003"]}
    got = [*field(files, tmp_path), a, {**a, "nr": "77", "nume": "77-02032026.pdf"}]

    def said(**v):
        p = form(got)
        return [(x["nivel"], x["text"]) for x in act.check(act.build(got, {**p, "vecini": {**dict.fromkeys("NESV", "DE 1"), **v}})) if x["titlu"].startswith("Numere cadastrale")]
    (level, text), = said(N="IE 200002", S="IE 200003")
    assert level == "atentie" and "vecinul de la sud e 200003, iar în 9 / 02.03.2026 și 77 / 02.03.2026 apare 210003" in text and "nord" not in text
    assert said(N="IE 200002", S="IE 210003") == [] and said(S="IE 345678 (DE 26)") == []
    assert [x[0] for x in said(S="IE 200009")] == ["info"]        # numere apropiate: de obicei altă parcelă din aceeași dezmembrare


# ------------------------------------------------------------ CP-ul și cererea fără stradă
def test_parcela_in_cp(tmp_path, files):
    got = field(files, tmp_path)
    d = act.build(got, form(got, cat="A", nr_cp="5", gen_cp=True))
    x = cpgen.cpxml(d).decode("utf-8")
    assert "<DESCRIPTION>Parcela A99/7/2</DESCRIPTION>" in x and "<PARCELNO>99/7/2</PARCELNO>" in x
    assert "Parcela A99/7/2" in {r["titlu"]: r for r in act.check(d)}["Adresa din CP"]["text"]
    street = cpgen.cpxml({**d, "adresa": "UAT TEST, Loc. Test, Str. Lungă Nr. 7"}).decode("utf-8")
    assert "<PARCELNO />" in street and "Parcela" not in street and "<STREETNAME>Lunga</STREETNAME>" in street
    assert re.search(r"–\nA99/7/2\n", body(act.cerere(d)))
    assert cpgen.plan_name(d["adresa"]) == "Test, Parcela A99-7-2"


@pytest.mark.parametrize("a,nr", [("Parcela A99/7/2", "99/7/2"), ("Parcela A 99/7/2", "99/7/2"), ("Parcela nr. 12", "12"), ("Lot 5, Cvartal 9", ""), ("Str. Parcelelor Nr. 4", "")])
def test_numarul_parcelei(a, nr):
    assert cpgen.parcel("UAT X, " + a) == nr
