"""0.19.6: teren cu mai multe categorii de folosință, vecini scriși cu „propr.”, soarta construcțiilor vechi, suprafețele din declarație. Toate datele sunt inventate."""
import copy
import re

import pytest

from app import acte, cpgen
from app import actualizare as act
from .test_actualizare import body, dxf, extras, files, form  # noqa: F401
from .test_cpgen import sheet_doc

NOTE = "Intre pct. 1-2-3 gard din lemn, pct. 3-4-1 gard din plasa metalica."


def rows(*r):
    return [{"cat": c, "mp": mp, "note": n} for c, mp, n in r]


@pytest.fixture
def two(files):  # noqa: F811
    """Lucrarea de probă, fără CP, cu două parcele în tabelul A."""
    got = [copy.deepcopy(f) for f in files if f["tip"] != "cp"]
    plan = next(f for f in got if f["tip"] == "plan")
    plan.update(rol="pad", tabele={"adresa": "", "scara": "", "masurata": 600.0, "acte": 600.0, "constructii": [{"nr": 3, "destinatie": "CL", "mp": 100.0, "note": "Constructie locuinta (P), supraf. constr. desf. = 100.0 mp."}],
                                   "teren": rows(("CC", 250.0, NOTE), ("A", 350.0, NOTE))})
    next(f for f in got if f["tip"] == "extras")["teren"] = [{"categorie": "curti constructii", "intravilan": "DA"}, {"categorie": "arabil", "intravilan": "DA"}]
    return got


def found(got, **k):
    return {r["titlu"]: r for r in act.check(act.build(got, form(got, gen_cp=True, nr_cp="1", **k)))}


def table(got):
    return next(f for f in got if f["tip"] == "plan")["tabele"]


@pytest.mark.parametrize("y,both", [(212, True), (217, False)])
def test_mentiunea_comuna_din_tabelul_a(tmp_path, y, both):
    doc = sheet_doc(tmp_path)
    lay = doc.layouts.get("PAD OCPI")
    for e in list(lay.query("MTEXT")):
        if e.plain_text() == "Gard.":
            lay.delete_entity(e)
    for x, yy, t in ((286, 227, "Suprafata\\P(mp)"), (238, 207, "2"), (256, 207, "A"), (286, 207, "350"), (306, y, NOTE), (286, 167, "950")):
        lay.add_mtext(t, dxfattribs={"insert": (x, yy), "layer": "Cartus"})
    got = cpgen.sheet(doc)["teren"]
    assert [(r["cat"], r["mp"]) for r in got] == [("CC", 600.0), ("A", 350.0)]
    assert [r["note"] for r in got] == [NOTE, NOTE if both else ""]


def test_cate_un_rand_in_cp_pentru_fiecare_parcela(two):
    p, r = act.propose(two), found(two)
    assert [x["cat"] for x in p["parcele"]] == ["CC", "A"] and p["mentiuni_teren"] == NOTE and p["imprejmuire"] == "împrejmuit pe toate laturile"
    assert r["Parcelele din tabelul A"]["nivel"] == "bine" and "Mai multe parcele" not in r
    d = act.build(two, form(two))
    assert act.new_category(d) == "" and "categoriei" not in act.scope(d)
    xml = re.findall(r"(?s)<Parcel>.*?</Parcel>", cpgen.cpxml({**d, "nr_cp": "1"}).decode())
    assert [re.findall(r"<(?:NUMBER|MEASUREDAREA|USECATEGORY|NOTES)>([^<]*)", x) for x in xml] == [["1", "250", "CC", NOTE], ["2", "350", "A", NOTE]]


@pytest.mark.parametrize("teren,why", [((("CC", 250.0, ""), ("A", 340.0, "")), "însumează 590 mp"), ((("CC", None, ""), ("A", 350.0, "")), "suprafața"), ((("CC", 250.0, ""), ("XX", 350.0, "")), "categoria de folosință")])
def test_parcele_care_nu_se_potrivesc_opresc_cp_ul(two, teren, why):
    table(two)["teren"] = rows(*teren)
    r = found(two)["Parcelele din tabelul A"]
    assert r["nivel"] == "grav" and why in r["text"] and r["opreste"] == list(act.CP)


@pytest.mark.parametrize("row,level", [({"mp": 250.0}, "bine"), ({"mp": None, "obs": "s.mas - 249,52 mp"}, "bine"), ({"mp": 240.0}, "atentie"), ({"mp": None, "obs": ""}, None), ({"mp": None, "obs": "240 mp sau 250 mp"}, None)])
def test_curtile_constructii_isi_pastreaza_suprafata(two, row, level):
    """Terenul are 600 mp, iar în cartea funciară 610: diferența o iau celelalte categorii."""
    ex = next(f for f in two if f["tip"] == "extras")
    ex["teren"][0].update(row)
    assert found(two).get("Suprafața de curți construcții", {}).get("nivel") == level
    ex["imobil"][0]["suprafata"]["mp"] = 600.0                            # suprafața nu se schimbă: nu e nimic de verificat
    assert "Suprafața de curți construcții" not in found(two)


def test_mentiuni_diferite_raman_ale_fiecarei_parcele(two):
    table(two)["teren"] = rows(("CC", 250.0, "Gard din lemn."), ("A", 350.0, ""))
    p = act.propose(two)
    assert p["mentiuni_teren"] == p["imprejmuire"] == "" and [x["mentiuni"] for x in p["parcele"]] == ["Gard din lemn.", ""]
    assert "parcela 2" in found(two)["Mențiunile parcelelor"]["text"]


def test_pdf_cu_doua_parcele(tmp_path, monkeypatch):
    monkeypatch.setattr(act, "_pages", lambda path: ["Mentiuni 1 Cc 250 Gard din lemn. 2 A 350 Gard din plasa. Total: 600 Data: 01.01.2026"])
    assert act._padpdf(tmp_path / "x.pdf")["teren"] == [{"cat": "CC", "mp": 250.0, "note": "Gard din lemn."}, {"cat": "A", "mp": 350.0, "note": "Gard din plasa."}]


@pytest.mark.parametrize("t,ok", [("propr. Popescu Ion", True), ("Propr Popescu Ion", True), ("proprietatea Popescu Ion", True), ("aproprieri", False), ("2A", False)])
def test_vecinii_cu_propr(t, ok):
    assert act._neighbour(t) is ok


def test_chenarul_nu_e_contur(tmp_path):
    frame = [(-20, -20), (60, -20), (60, 60), (-20, 60)]
    assert {c["strat"] for c in dxf(tmp_path / "x.dxf", extra=((frame, "Cartus"),))["contururi"]} == {"Imobil", "Cladiri"}


def test_ce_se_intampla_cu_constructiile_vechi(two):
    i = next(i for i, f in enumerate(two) if f["tip"] == "extras")
    old = two[i]
    two[i] = {**old, "constructii": [{**old["constructii"][0], "nr": f"A1.{n}", "numar": f"100001-C{n}", "mp": mp, "situatie": s} for n, mp, s in ((1, 48.0, "Fara acte"), (3, 100.0, "Cu acte"))]}
    p = act.propose(two)
    assert [(o["nr"], o["act"]) for o in p["vechi"]] == [(1, "radiere"), (3, "ramane")] and p["constructii"][0]["mp_acte"] == 100.0
    for mp, s in ((90.0, "Cu acte"), (100.0, "Fara acte")):               # altă suprafață sau alte acte: alege omul
        two[i]["constructii"][1].update(mp=mp, situatie=s)
        assert act.propose(two)["vechi"][1]["act"] == ""
    assert [o["act"] for o in act.propose([f for f in two if f["tip"] != "plan"])["vechi"]] == ["", ""]      # fără plan nu se propune nimic


def test_constructia_deja_inscrisa_are_valoarea_de_impozitare_zero(two):
    ex = next(f for f in two if f["tip"] == "extras")
    title = "Valoarea de impozitare"
    assert title in found(two) and "<TAXVALUE>" not in cpgen.cpxml(act.build(two, form(two, nr_cp="1"))).decode()      # C3 e nouă: se cere certificatul
    ex["constructii"] = [{**ex["constructii"][0], "nr": "A1.3", "numar": "100001-C3", "mp": 100.0, "situatie": "Cu acte"}]

    def done(action, **k):
        f = form(two, nr_cp="1", gen_cp=True)
        f["vechi"][0]["act"] = action
        f["constructii"][0].update(k)
        d = act.build(two, f)
        return {r["titlu"] for r in act.check(d)}, re.findall(r"<TAXVALUE>([^<]*)", cpgen.cpxml(d).decode())
    seen, value = done("ramane")
    assert value == ["0"] and title not in seen and title + " 0" in seen
    assert done("ramane", impozit="61.204,37")[1] == ["61205"]            # cu certificat, valoarea lui
    assert done("modificare")[1] == [] and title in done("modificare")[0]


def test_radierea_cu_acte_cere_actele_desfiintarii(two):
    title, ex = "Radierea construcțiilor cu acte", next(f for f in two if f["tip"] == "extras")
    assert title not in found(two) and "C1, C2" in found(two)["Radierea construcțiilor fără acte"]["text"]      # C1 și C2 sunt fără acte
    ex["constructii"][0]["situatie"] = "Cu acte"
    r = found(two)[title]
    assert r["nivel"] == "atentie" and "C1 e înscrisă" in r["text"] and "autorizația de desființare și procesul-verbal" in r["text"]
    both = "Autorizație de desființare nr. 1 din 01.02.2026 – Primăria Test\nProces verbal de recepție la terminarea lucrărilor nr. 2 din 01.03.2026 – Primăria Test"
    assert title not in found(two, acte=both)
    assert "lipsește procesul-verbal" in found(two, acte=both.splitlines()[0])[title]["text"]


SAID = """DECLARATIE
Subsemnatul POPESCU ION declar că sunt de acord cu măsurătorile cadastrale şi ştiu că suprafaţa de teren rezultată este mai mare, respectiv {a} m.p. (în litere m.p.), faţă de cea înscrisă în Cartea funciară de 1.610 m.p.
Redactată la sediul Biroului Individual Notarial Ionescu Ana"""


def test_suprafetele_din_declaratie(two):
    got = acte.recognise([SAID.format(a="1.700,5")])
    assert got["fel"] == acte.DECLARATIE and got["suprafete"] == [1700.5, 1610.0]
    assert "suprafete" not in acte.recognise(["DECLARATIE\nDeclar că apartamentul are 50 mp.\nBirou Individual Notarial Ionescu Ana"])
    paper = {"tip": "act", "nume": "4-01022026.pdf", "nr": "4", "data": "01.02.2026", "stare": "citit", "emitent": "", "impozit": [], "fel": acte.DECLARATIE}
    title = "Suprafețele din declarație"
    assert found([*two, {**paper, "suprafete": [600.0]}])[title]["nivel"] == "bine"
    r = found([*two, {**paper, "suprafete": [580.0, 600.0]}], mp_acte="580")[title]
    assert r["nivel"] == "bine"
    r = found([*two, {**paper, "suprafete": [590.0, 610.0]}])[title]
    assert r["nivel"] == "atentie" and "590 și 610 mp" in r["text"]


def test_strada_proprietarului_fara_diacritice_in_cp(two):
    d = act.build(two, form(two, nr_cp="1"))
    d["persoane"] = [{**d["persoane"][0], "strada": "Fântânii"}]
    assert "<STREETNAME>Fantanii</STREETNAME>" in cpgen.cpxml(d).decode()


def test_memoriul_cu_proprietarii_vecini(two):
    plan = next(f for f in two if f["tip"] == "plan")
    for t in plan["texte"]:
        t["t"] = t["t"].replace("IE 3", "propr. Popescu Ion")
    assert "propr. Popescu Ion" in body(act.memoriu(act.build(two, form(two))))


@pytest.mark.parametrize("nr,acte,want", [((2,), False, " (edificată fără acte)"), ((2,), True, " (edificată cu acte)"), ((1, 2), False, " (edificate fără acte)"), ((1, 2), True, " (edificate cu acte)")])
def test_acordul_in_scop(nr, acte, want):
    assert act._docs([{"nr": n, "acte": acte} for n in nr]) == want
