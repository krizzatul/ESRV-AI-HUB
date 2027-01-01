"""CP-ul și DXF-urile generate; toate datele sunt inventate."""
import io
import re
import xml.etree.ElementTree as ET
import zipfile

import ezdxf
import pytest

from app import actualizare as act
from app import cpgen, geodata, localitati
from tests.test_actualizare import E0, HOUSE, LAND, N0, dxf, extras, form


def cnp(start="190010199999"):
    c = sum(int(a) * int(b) for a, b in zip(start, "279146358279")) % 11
    return start + str(1 if c == 10 else c)


def person(**k):
    return {**dict.fromkeys(act.PERSON, ""), "fizica": True, "familie": "Exemplu", "prenume": "Ana", "cnp": cnp(), "serie": "XX", "nrci": "000001", "loc": "Bucuresti Sectorul 1", "strada": "Probei", "numar": "1", **k}


FULL = dict(nr_cp="7", ie="100001", loc="Abrud (jud. Alba)", cat="CC", mp_acte="600", gen_cp=True, gen_dxf=True, persoane=[person()], data="02.03.2026", executant="PFA Exemplu Ion", autorizatie="Aut. Seria RO-B-F Nr. 0001",
            acte="Extras de carte funciară pentru informare nr. 100 din 01.03.2026 – B.C.P.I. Test\nContract de vânzare nr. 5 din 2.1.2020 – B.I.N. Exemplu & Asociații", mentiuni_teren="Împrejmuit pe toate laturile.")


@pytest.fixture
def made(tmp_path, monkeypatch):
    monkeypatch.setattr(act.extras, "owners", lambda d: d["proprietari"])
    return [extras(), dxf(tmp_path / "p.dxf")]


def build(made, **k):
    f = form(made, **{**FULL, **k})
    for b in f["constructii"]:
        b.update({"cod": "CL", "destinatie": "construcție locuință", "regim": "P+1E", "impozit": "12.345", **k.get("casa", {})})
    return act.build(made, f)


def test_cnp_acte_niveluri_adresa():
    good = cnp()
    assert cpgen.cnp_ok(good) and not cpgen.cnp_ok(good[:-1] + str((int(good[-1]) + 1) % 10)) and not cpgen.cnp_ok("123")
    assert [cpgen.levels(x) for x in ("P", "P+1E", "D+P+2E+M", "parter", "", "P+x")] == ["1", "2", "5", "1", "", ""]
    a = cpgen.deed("Autorizație de construire nr. 12/A din 5.6.2021 – Primăria Test")
    assert (a["nr"], a["data"], a["tip"], a["emitent"]) == ("12/A", "2021-06-05", "ADMINISTRATIVE_1", "Primăria Test")
    assert [cpgen.deed(f"{k} nr. 1 din 01.01.2020 – X")["tip"] for k in ("Contract de vânzare", "Poliță de asigurare obligatorie", "Hotărâre judecătorească", "Certificat de grefă", "Act")] == ["ACT_NOTARIAL", "INSCRIS_SUB_SEMNATURA_PRIVATA", "HOTARARE_JUDECATOREASCA", "CERTIFICAT_GREFA1", ""]
    assert cpgen.street("UAT TEST, Loc. Test, Str. Fântânii Nr. 7") == {"tip": "STR", "nume": "Fântânii", "nr": "7"}
    assert [cpgen.street(f"UAT TEST, Loc. Test, {x} Lungă Nr. 2A")["tip"] for x in ("Aleea", "Bd.", "B-dul", "Șos.", "Drumul", "Splaiul")] == ["AL", "BDUL", "BDUL", "SOS", "DRUMUL", "SPLAIUL"]
    assert cpgen.street("UAT TEST, Loc. Test, Aleea Lungă Nr. 2A") == {"tip": "AL", "nume": "Lungă", "nr": "2A"}
    assert cpgen.street("UAT TEST, Loc. Test, Lot 5 Cvartal 9")["nume"] == ""
    assert cpgen.plan_name("UAT TEST, Loc. Test, Str. Fântânii Nr. 7") == "Test, Str. Fantanii Nr. 7"


def test_cp_ul_se_scrie_si_se_citeste_inapoi(made, tmp_path):
    d = build(made)
    assert cpgen.missing(d) == []
    raw = cpgen.cpxml(d)
    assert raw.startswith(b'<?xml version="1.0" standalone="yes"?>\r\n<CPXML>\r\n  <Address>\r\n') and raw.endswith(b"</CPXML>") and b"\n" not in raw.replace(b"\r\n", b"")
    root = ET.fromstring(raw)
    tags = [x.tag for x in root]
    assert list(dict.fromkeys(tags)) == ["Address", "Building", "Deed", "FileDescription", "Land", "Parcel", "Person", "Points"] and tags.count("Address") == 3
    assert root.findtext("Building/TAXVALUE") is None and root.findtext("Building/LEVELSNO") == "2" and "Fara acte." in root.findtext("Building/NOTES")
    assert root.findtext("Parcel/NOTES") == "Imprejmuit pe toate laturile." and root.findtext("Land/ISNEW") == "false"
    (tmp_path / "x.cpxml").write_bytes(raw)
    back = geodata.cp_data(tmp_path / "x.cpxml")
    assert (back["sirsup"], back["siruta"]) == localitati.codes("Abrud (jud. Alba)") and back["persoane"][0]["siruta"] == localitati.codes("Bucuresti Sectorul 1")[1] and back["persoane"][0]["cnp"] == cnp() and [a["nr"] for a in back["acte"]] == ["100", "5"]
    pts = [p for p in root.iter("Points") if p.find("IMMOVABLEID") is not None]
    assert [p.findtext("NO") for p in pts] == [str(i + 1) for i in range(len(LAND))]
    assert (float(pts[0].findtext("X")), float(pts[0].findtext("Y"))) == (pytest.approx(d["teren"][1]["y"]), pytest.approx(d["teren"][1]["x"]))
    house = [p.findtext("NO") for p in root.iter("Points") if p.find("BUILDINGID") is not None]
    assert house == [str(i) for i in range(2, len(HOUSE) + 1)] + ["1"]


@pytest.mark.parametrize("k,word", [({"nr_cp": ""}, "numărul CP-ului"), ({"loc": "abc"}, "localitatea imobilului"), ({"persoane": [person(loc="Satu Nou")]}, "localitatea de domiciliu"), ({"persoane": [person(strada="x" * 51)]}, "50 de caractere"), ({"persoane": [person(cnp=cnp()[:-1] + str((int(cnp()[-1]) + 1) % 10))]}, "CNP"), ({"persoane": []}, "proprietarii"),
                                    ({"acte": "Act nr. 5 din 01.01.2020"}, "emitentul"), ({"casa": {"cod": ""}}, "codul destinației"), ({"cat": ""}, "categoria")])
def test_cp_ul_nu_se_scrie_incomplet(made, k, word):
    d = build(made, **{"nr_cp": "7", **k})
    assert word in "; ".join(cpgen.missing(d))
    res = act.check(d)
    assert any(r["titlu"].startswith("CP-ul nu se poate face") for r in res)
    assert not [n for n in zipfile.ZipFile(io.BytesIO(act.archive(d, res))).namelist() if n.endswith(".cpxml")]


def pad_dwg(tmp_path):
    """Un PAD cu tot ce trebuie lăsat afară: cartuș, tabel de coordonate, cote."""
    dxf(tmp_path / "pad.dxf")
    doc = ezdxf.readfile(tmp_path / "pad.dxf")
    ms = doc.modelspace()
    x, y = E0, N0
    ms.add_text("12", dxfattribs={"layer": "Masuratori", "insert": (x, y)})
    ms.add_mtext("Vecin", dxfattribs={"layer": "Text", "insert": (x + 5, y + 5)})
    for a, b in (((500, 500), (600, 500)), ((500, 500), (500, 560))):
        ms.add_line(a, b, dxfattribs={"layer": "Text"})
    ms.add_text("TABEL", dxfattribs={"layer": "Text", "insert": (520, 520)})
    ms.add_text("CARTUS", dxfattribs={"layer": "Cartus", "insert": (x, y)})
    ms.add_text("COTA", dxfattribs={"layer": "Dimensiuni", "insert": (x, y)})
    return doc


def test_dxf_urile_din_pad(tmp_path, made):
    pad = dxf(tmp_path / "q.dxf") | {"rol": "pad", "ocpi": cpgen.extract(pad_dwg(tmp_path))}
    d = build([made[0], pad])
    z = zipfile.ZipFile(io.BytesIO(act.archive(d, act.check(d))))
    names = [n for n in z.namelist() if n.startswith(("Planuri/", "CP/"))]
    assert [n.split("/")[1][:4] for n in names] == ["eTer", "DXF ", "RO-B"]

    def load(n):
        doc = ezdxf.read(io.StringIO(z.read(n).decode("utf-8", "replace")))
        assert doc.dxfversion == "AC1018" and not doc.audit().errors
        return doc.modelspace()
    e, o = load(names[0]), load(names[1])
    assert [(x.dxftype(), x.dxf.layer) for x in e] == [("LWPOLYLINE", "Imobil"), ("LWPOLYLINE", "Cladiri")]
    texts = " ".join(x.dxf.text if x.dxftype() == "TEXT" else x.plain_text() for x in o.query("TEXT MTEXT"))
    assert "12" in texts and "Vecin" in texts and not re.search("TABEL|CARTUS|COTA", texts)
    assert {x.dxf.layer for x in o} <= {"Imobil", "Cladiri", "Text", cpgen.STRAT_PUNCTE}


def test_fara_cp_actele_si_persoanele_se_propun(made):
    p = act.propose([*made, {"tip": "dosar", "nume": "x", "lista": [{"rel": "Dosar/55-02032020.pdf"}, {"rel": "Dosar/PAD.pdf"}, {"rel": "Dosar/100-01032026.pdf"}]}])
    assert not any("CP" in r["titlu"] and r["nivel"] == "info" for r in act.check(build(made)))      # 0.19.6: CP-ul se face în Hub, deci lipsa lui nu se semnalează
    assert p["gen_cp"] and p["gen_dxf"] and "Act nr. 55 din 02.03.2020" in p["acte"].split("\n")
    assert all(set(act.PERSON) <= set(q) for q in p["persoane"])


def test_adresa_noua_din_pad(made):
    pad = {"tip": "padpdf", "nume": "PAD.pdf", "adresa": "Loc. Test, Str. Noua Nr. 12"}
    assert act.propose([*made, pad])["adresa"] == "UAT TEST, Loc. Test, Str. Noua Nr. 12"
    assert act.propose([*made, pad | {"adresa": "Loc. Test, Str. Fantanii Nr. 7"}])["adresa"].endswith("Str. Fântânii Nr. 7")


def test_localitatile():
    assert len(localitati._all()) > 13000 and len(localitati._labels()) == len(localitati._all())        # nicio etichetă nu e ambiguă
    assert all(localitati.codes(x[5]) == (x[3], x[4]) for x in localitati._all()[::500])
    assert localitati.codes("Satu Nou") == ("", "") and localitati.codes("") == ("", "")                 # sunt zeci cu numele acesta
    assert localitati.find("bucuresti sector 4") == ["Bucuresti Sectorul 4"] and localitati.find("x") == []
    assert localitati.find("câmpeni alba")[0].endswith("(jud. Alba)")
    assert localitati.place("ALBA", "ABRUD", "Abrud") == "Abrud (jud. Alba)" and localitati.place("Test", "Test", "Test") == ""


def test_localitatea_si_artera_din_cp(made):
    a, b = localitati.codes("Abrud (jud. Alba)"), localitati.codes("Bucuresti Sectorul 1")
    cp = {"tip": "cp", "nume": "x", "terenuri": [], "constructii": [], "persoane": [], "acte": [], "siruta": b[1], "sirsup": b[0]}
    d = build(made) | {"cp": cp | {"terenuri": [{"strada": "SPLAIUL"}]}}
    d["cp"]["terenuri"][0] |= {"strada_nume": "Fântânii", "strada_nr": "7", "puncte": [], "cad": "100001", "categorii": ["CC"], "mentiuni": "", "mp": 600, "masurata": 600, "acte": 600}
    try:
        t = {r["titlu"] for r in act.check(d)}
    except KeyError as e:
        pytest.fail(f"lipsește {e}")
    assert {"Localitatea din CP", "Artera din CP"} <= t
    d["cp"]["siruta"], d["cp"]["terenuri"][0]["strada"] = a[1], "STR"
    assert not {"Localitatea din CP", "Artera din CP"} & {r["titlu"] for r in act.check(d)}


def test_regulile_din_validare(made):
    t = {r["titlu"] for r in act.check(build(made, intravilan=False, mp_acte="650", casa={"impozit": "", "acte": True}))}
    assert {"Valoarea de impozitare", "Suprafața din acte a construcțiilor", "Construcții în extravilan", "Diferența față de acte"} <= t


def test_ruta_localitatilor(user):
    assert user.get("/api/actualizare/localitati?q=abrud").json()["l"][0] == "Abrud (jud. Alba)"


def test_valoarea_de_impozitare_se_rotunjeste_in_sus():
    got = {s: cpgen.tax(s) for s in ("61.204,37", "61204.01", "61.204,00", "61.204", "61204", "125.350,99 lei", "", "abc", "0")}
    assert list(got.values()) == ["61205", "61205", "61204", "61204", "61204", "125351", "", "", ""]


def test_punctele_gps_si_ale_statiei():
    def pt(n, x, y, z=1.0):
        return {"n": n, "x": x, "y": y, "z": z, "cod": "C"}
    ts = {"tip": "ts", "nume": "t", "statii": [], "puncte": [pt("1", 0, 0), pt("2", 10, 0), pt("7", 10.01, 0)]}
    gps = {"tip": "gps", "nume": "g", "puncte": [pt("1", 0.03, 0.03, 9), pt("2", 20, 0), pt("8", 0, 0.05), pt("9", 0, 0.06), pt("4", 30, 0)]}
    d = act._pick([gps, ts])
    assert {p["n"]: p["x"] for p in d["puncte"]} == {"1": 0, "2": 10, "7": 10.01, "GPS2": 20, "9": 0, "4": 30} and d["dublate"] == ["2"]      # la 5 cm rămâne stația, cota nu contează
    assert [p["n"] for p in act._pick([gps])["puncte"]] == ["1", "2", "8", "9", "4"]                    # doar cu GPS nu se schimbă nimic


def sheet_doc(tmp_path, twist=0.0):
    """Plan cu planșa „PAD OCPI”: fereastra vede doar terenul, iar tabelele A și B sunt scrise pe planșă."""
    import math
    doc = pad_dwg(tmp_path)
    ms, lay = doc.modelspace(), doc.layouts.new("PAD OCPI")
    ms.add_mtext("AFARA", dxfattribs={"layer": "Text", "insert": (E0 + 200, N0 + 10)})
    a, x, y = math.radians(twist), E0 + 15, N0 + 10
    v = lay.add_viewport(center=(100, 100), size=(200, 200), view_center_point=(x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)), view_height=60)
    v.dxf.id, v.dxf.view_twist_angle = 2, twist
    for x, y, t in ((238, 227, "Nr.\\Pparcela"), (238, 217, "1"), (256, 217, "Cc"), (286, 217, "600"), (306, 217, "Gard."), (238, 147, "Cod"), (238, 137, "C3"), (256, 137, "CL"), (286, 137, "100.0"),
                    (306, 137, "Constructie locuinta (P+1E), supraf. constr. desf. = 180.5 mp,\\Pcu balcon. Fara acte."), (357, 254, "Loc. Test, Str. Noua Nr. 9"), (320, 275, "Scara 1:500")):
        lay.add_mtext(t, dxfattribs={"insert": (x, y), "layer": "Cartus"})
    return doc


@pytest.mark.parametrize("twist", [0.0, 270.0, 30.0])
def test_plansa_pad_ocpi(tmp_path, made, twist):
    doc = sheet_doc(tmp_path, twist)
    s = cpgen.sheet(doc)
    assert s["constructii"] == [{"nr": 3, "destinatie": "CL", "mp": 100.0, "note": "Constructie locuinta (P+1E), supraf. constr. desf. = 180.5 mp, cu balcon. Fara acte."}]
    assert s["teren"] == [{"cat": "CC", "mp": 600.0, "note": "Gard."}] and s["adresa"] == "Loc. Test, Str. Noua Nr. 9" and s["scara"] == "500"
    pad = dxf(tmp_path / "q.dxf") | {"rol": "pad", "ocpi": cpgen.extract(doc), "tabele": s}
    p = act.propose([made[0], pad])
    assert p["constructii"][0]["desf"] == 180.5 and p["constructii"][0]["acte"] is False and p["scara"] == "500" and "Str. Noua Nr. 9" in p["adresa"]
    d = act.build([made[0], pad], {**p, **FULL, "teren": next(i for i, c in enumerate(p["contururi"]) if c["rol"] == "teren")})
    assert s["constructii"][0]["note"] in cpgen.cpxml(d).decode()                                        # mențiunea se copiază întocmai
    o = ezdxf.read(io.StringIO(cpgen.dxf_ocpi(d).decode("utf-8", "replace")))
    texts = [x.dxf.text if x.dxftype() == "TEXT" else x.plain_text() for x in o.modelspace().query("TEXT MTEXT")]
    assert "Vecin" in texts and "AFARA" not in texts
    assert {l.dxf.name: (l.color, l.dxf.lineweight) for l in o.layers} == cpgen.STRATURI


def test_numarul_scris_langa_o_cladire_mica(tmp_path):
    small = [(20, 5), (21.5, 5), (21.5, 6.5), (20, 6.5)]
    plan = dxf(tmp_path / "m.dxf", extra=((small, "Cladiri"),))
    doc = ezdxf.readfile(tmp_path / "m.dxf")
    doc.modelspace().add_mtext("C4", dxfattribs={"insert": (E0 + 22.5, N0 + 6)})
    act._outside(plan["contururi"], doc, None)
    assert [(c["eticheta"], c.get("alaturi")) for c in plan["contururi"] if c["strat"] == "Cladiri"] == [("C3", None), ("C4", True)]


@pytest.mark.parametrize("legal", [True, False])
def test_valoarea_de_impozitare_doar_la_cladirile_cu_acte(made, legal):
    d = build(made, casa={"acte": legal, "mp_acte": "100", "impozit": "12.345"})
    b = ET.fromstring(cpgen.cpxml(d)).find("Building")
    assert b.findtext("ISLEGAL") == str(legal).lower() and b.findtext("TAXVALUE") == ("12345" if legal else None)
    empty = {r["titlu"] for r in act.check(build(made, casa={"acte": legal, "mp_acte": "100", "impozit": ""}))}
    assert ("Valoarea de impozitare" in empty) is legal


def test_punctele_masurate_nedesenate_in_pad(made):
    """0.18.4: punctele din DXF-ul pentru OCPI sunt cele din PAD; ce lipsește de acolo se ia din carnete doar dacă omul spune da."""
    def run(drawn, points, answer=""):
        src = ezdxf.new("R2004", units=6)
        src.layers.add(cpgen.STRAT_PUNCTE)
        src.modelspace().add_mtext("Vecin", dxfattribs={"insert": (E0 - 3, N0), "layer": "Text"})
        cpgen._points(src, drawn)
        d = build(made, puncte_carnet=answer)
        d = {**d, "puncte": points, "planuri": {**d["planuri"], "pad": {"nume": "PAD.dwg", "contururi": [], "ocpi": cpgen.extract(src)}}}
        d = {**d, **act._own(d, d["teren"], answer == "da")}
        doc = ezdxf.read(io.StringIO(cpgen.dxf_ocpi(d).decode("utf-8", "replace")))
        assert not doc.audit().errors
        said = [(r["nivel"], r["text"]) for r in act.check(d) if r["titlu"] == act.POINTS]
        return doc, [e.attribs[0].dxf.text for e in doc.modelspace().query("INSERT")], said[0] if said else ("", "")
    a, b, c = {"n": "S1", "x": N0 + 1, "y": E0 + 1, "z": 10.5, "cod": "ST"}, {"n": "2", "x": N0 + 5.1234, "y": E0 + 7, "z": None, "cod": ""}, {"n": "3", "x": N0 + 9, "y": E0 + 7, "z": 1.0, "cod": "C"}
    for answer, end in (("", "Alege dacă se iau din carnetele de teren."), ("nu", "Ai ales să rămână ca în PAD."), ("altceva", "Alege dacă se iau din carnetele de teren.")):
        _, got, (level, text) = run([], [a, b], answer)
        assert got == [] and level == "atentie" and text.startswith("Niciun punct măsurat nu e desenat în PAD, pe stratul „Masuratori”, deci") and text.endswith(end)
    doc, got, (level, text) = run([], [a, b], "da")
    assert got == ["S1", "2"] and level == "info" and "din carnetele de teren" in text
    at = [e for e in doc.modelspace() if e.dxf.layer == cpgen.STRAT_PUNCTE]
    assert [e.dxftype() for e in at] == ["INSERT", "TEXT", "TEXT", "LWPOLYLINE", "INSERT", "TEXT", "LWPOLYLINE"]
    assert [[x.dxf.text for x in e.attribs] for e in at if e.dxftype() == "INSERT"] == [["S1", "10.500", "ST"], ["2", "", ""]]
    assert tuple(at[4].dxf.insert)[:2] == pytest.approx((E0 + 7, N0 + 5.1234))                           # X e nordul, deci pe verticală
    near = {**a, "x": N0 + 1.03}                                                                         # S1 e desenat cu determinarea GPS, la 3 cm
    assert run([near, b, c], [a, b, c], "da")[1:] == (["S1", "2", "3"], ("", ""))
    _, got, (level, text) = run([near, {**b, "x": N0 + 6}], [a, b, c], "da")
    assert got == ["S1", "2", "2", "3"] and text.startswith("2 din 3 puncte măsurate nu sunt desenate în PAD (2, 3).")
    assert run([], [])[2] == ("", "")
    _, got, (level, text) = run([near], [a, b, c])                                                       # 0.19.4: ce nu e pe stratul „Masuratori” nu intră nici în inventar
    assert got == ["S1"] and level == "atentie" and "și din inventarul punctelor măsurate" in text
    far = {"n": "9", "x": N0 + 3000, "y": E0, "z": 1.0, "cod": ""}
    for answer in ("", "da"):
        assert "9" not in run([near], [a, far], answer)[1] and run([near], [a, far], answer)[2] == ("", "")
