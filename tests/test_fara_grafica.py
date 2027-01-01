"""0.19.4: imobilul fără grafică în eTerra: nota de respingere, planul vizat de primărie și memoriul. Toate datele sunt inventate."""
import copy
import io
import re
import zipfile

import pytest

from app import acte, cpgen
from app import actualizare as act
from .test_actualizare import body, files, form  # noqa: F401

NOTA = """ANEXA NR. 1.41 la regulament
Biroul de Cadastru şi Publicitate Imobiliară Mangalia
DOSAR NR. 700 / 05-03-2026
Referat
Cadastru
   B. Nota de respingere a recepţiei documentaţiei cadastrale
   Documentaţia cadastrală a fost respinsă din următoarele motive:
     - Nu exista plan parcelar RECEPTIONAT
   **) se va completa în cazul neprezentării documentelor solicitate în Nota de completare
Inspector"""
LINES = "Notă de respingere nr. 700 din 05.03.2026 – B.C.P.I. Mangalia\nPlan de situație vizat spre neschimbare din 20.04.2026 – Primăria Loc. Tuzla"
OPEN = "Limitele terenului nu sunt materializate."


def plan(points, stamp="PRIMĂRIA COM. TUZLA\nVIZAT SPRE NESCHIMBARE\nARH. ȘEF"):
    rows = "\n".join(f"| {p['n']} | {p['x']:.3f} | {p['y']:.3f} |" for p in points)
    return f'PLAN DE SITUATIE\nINTOCMIT IN VEDEREA OBTINERII CERTIFICATULUI "VIZAT SPRE NESCHIMBARE"\nInventar de Coordonate Teren\n| Nr. Pct. | X [m] | Y [m] |\n{rows}\n{stamp}'


@pytest.fixture
def blind(files):  # noqa: F811
    """Lucrarea de probă, cu un extras fără detalii liniare."""
    got = copy.deepcopy(files)
    next(f for f in got if f["tip"] == "extras").update(segmente=[], fel="teren")
    return got


def titles(got, **k):
    return {x["titlu"]: x for x in act.check(act.build(got, form(got, **k)))}


def text(got, **k):
    x = zipfile.ZipFile(io.BytesIO(act.memoriu(act.build(got, form(got, **k))))).read("word/document.xml").decode()
    return re.sub(r"<[^>]+>", "", x)


def paper(name, pages):
    m = acte.NAME.fullmatch(name)
    return {"tip": "act", "nume": name, "nr": m[1] if m else acte.PLAN_NR, "data": f"{m[2]}.{m[3]}.{m[4]}" if m else ".".join(acte.PLAN_NAME.fullmatch(name).groups()), "stare": "citit", **acte.recognise(pages)}


def test_nota_de_respingere():
    r = acte.recognise([NOTA])
    assert (r["fel"], r["emitent"], r["cauza"]) == ("Notă de respingere", "B.C.P.I. Mangalia", "Nu exista plan parcelar RECEPTIONAT")
    assert acte.fill(["Act nr. 700 din 05.03.2026"], [paper("700-05032026.pdf", [NOTA])]) == [LINES.split("\n")[0]]


@pytest.mark.parametrize("name, ok", [("Plan Vizat - 20042026.pdf", True), ("Plan de situatie vizat 20.04.2026.pdf", True), ("Plan vizat.pdf", False), ("Plan de situatie - 20042026.pdf", False), ("Planul avizat 20042026.pdf", False)])
def test_numele_planului_vizat(name, ok):
    assert bool(acte.PLAN_NAME.fullmatch(name)) is ok
    got = act.choose([{"path": name, "rel": f"Dosar/{name}"}, {"path": "a", "rel": "Dosar/700-05032026.pdf"}])
    assert (name in [x["path"] for x in got]) is ok


def test_planul_vizat_din_dosar_pana_in_cp(blind):
    land = act.build(blind, form(blind))["teren"]
    a = paper("Plan Vizat - 20042026.pdf", [plan(land)])
    assert a["fel"] == acte.PLAN and a["emitent"] == "Primăria Loc. Tuzla" and a["viza"] is True and len(a["coord"]) == len(land)
    got = [*[f for f in blind if f["tip"] not in ("cp", "dosar")], a, {"tip": "dosar", "nume": "x", "lista": [{"rel": "Dosar/Plan Vizat - 20042026.pdf"}]}]
    line = act.propose(got)["acte"].split("\n")[-1]
    assert line == LINES.split("\n")[1]
    assert {k: cpgen.deed(line)[k] for k in ("nr", "data", "emitent", "tip")} == {"nr": "Plan vizat", "data": "2026-04-20", "emitent": "Primăria Loc. Tuzla", "tip": "ADMINISTRATIVE_1"}
    assert cpgen.deed("Plan de situație din 20.04.2026")["nr"] == ""


def test_planul_fara_stampila_si_cu_alte_coordonate(blind):
    land = act.build(blind, form(blind))["teren"]
    assert titles([*blind, paper("Plan Vizat - 20042026.pdf", [plan(land)])])["Planul vizat față de PAD"]["nivel"] == "bine"
    off = [{**land[0], "x": land[0]["x"] + 0.25}, *land[1:]]
    r = titles([*blind, paper("Plan Vizat - 20042026.pdf", [plan(off, "PRIMARIA LOC. TUZLA")])])
    assert r["Planul vizat față de PAD"]["nivel"] == "atentie" and "punctul 1 din PAD" in r["Planul vizat față de PAD"]["text"]
    assert r["Viza de pe planul de situație"]["nivel"] == "atentie"


def test_actele_cerute(blind, files):  # noqa: F811
    t = "Imobil fără grafică în eTerra"
    r = titles(blind, mentiuni_teren=OPEN, acte="Extras de carte funciară nr. 1 din 01.05.2026")[t]
    assert r["nivel"] == "atentie" and "nota de respingere" in r["text"] and "planul de situație vizat" in r["text"]
    r = titles(blind, mentiuni_teren=OPEN, acte=LINES.split("\n")[0])[t]
    assert r["nivel"] == "atentie" and "lipsește planul" in r["text"]
    assert titles(blind, mentiuni_teren=OPEN, acte=LINES)[t]["nivel"] == "bine"
    assert titles(blind, mentiuni_teren="Teren imprejmuit cu gard din beton.")[t]["nivel"] == "info"
    assert t not in titles(files, mentiuni_teren=OPEN)


def test_memoriul_fara_grafica(blind, files):  # noqa: F811
    a = paper("700-05032026.pdf", [NOTA])
    s = text([*blind, a], acte=LINES, mentiuni_teren=OPEN, prezenta=True, verificat=True, ocpi="CONSTANTA")
    assert ("Imobilul nu are reprezentare grafică în aplicația eTerra. Prin cererea nr. 700 din 05.03.2026 s-au solicitat la O.C.P.I. Constanța coordonatele punctelor de contur, cererea fiind respinsă din lipsa planului "
            "parcelar recepționat. Pe baza documentației cadastrale existente, a schițelor și planurilor parcelare vechi, a informațiilor disponibile în Geoportalul ANCPI și în aplicația eTerra, precum și a măsurătorilor "
            "efectuate în teren, a fost întocmit planul de situație necesar obținerii vizei „Vizat spre neschimbare” de la Primăria Tuzla.") in s
    assert "au fost exportate" not in s and "cu cele existente în Geoportalul" not in s and "față de imobilele învecinate din Geoportalul" in s
    s = text([*blind, {**a, "cauza": "alt motiv"}], acte=LINES, mentiuni_teren=OPEN)
    assert "cererea fiind respinsă. Pe baza" in s
    s = text(files, acte=LINES, mentiuni_teren=OPEN, prezenta=True, verificat=True)
    assert "au fost exportate" in s and "reprezentare grafică" not in s


def test_scopul_cuprinde_introducerea_grafica(blind, files):  # noqa: F811
    what = "introducerea grafică în aplicația eTerra"
    d = act.build(blind, form(blind))
    assert act.scope(d).endswith(" și " + what) and what in text(blind)                                    # 0.19.6
    bare = {**d, "constructii": [], "vechi": [], "mp": act._legal(d["ex"]), "adresa": ""}
    assert act.scope({**bare, "cat": "", "intravilan": True, "ex": {**d["ex"], "teren": []}}) == "cu " + what
    assert what not in act.scope(act.build(files, form(files)))


def test_suprafata_din_acte_nu_schimba_scopul(blind):
    """Suprafața din actul de proprietate diferă de cea înscrisă, dar terenul are deja suprafața din cartea funciară."""
    d = act.build(blind, form(blind))
    now = act._legal(d["ex"])
    assert act.new_area({**d, "mp": now, "mp_acte": now + 50}) is False and act.new_area({**d, "mp": now + 50, "mp_acte": now + 50}) is True


def test_coordonatele_nu_se_rotunjesc_de_doua_ori(tmp_path):
    import ezdxf
    doc = ezdxf.new("R2010", units=6)
    doc.layers.add("Imobil")
    doc.modelspace().add_lwpolyline([(791000.0, 284000.17254256), (791020.0, 284000.17254256), (791020.0, 284030.0), (791000.0, 284030.0)], close=True, dxfattribs={"layer": "Imobil"})
    doc.saveas(tmp_path / "p.dxf")
    assert f"{act._plan(tmp_path / 'p.dxf')['contururi'][0]['puncte'][0]['x']:.3f}" == "284000.173"
