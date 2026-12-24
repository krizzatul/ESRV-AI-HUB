"""CP-ul și DXF-urile generate; toate datele sunt inventate."""
import io
import re
import xml.etree.ElementTree as ET
import zipfile

import ezdxf
import pytest

from app import actualizare as act
from app import cpgen, geodata
from tests.test_actualizare import E0, HOUSE, LAND, N0, dxf, extras, form


def cnp(start="190010199999"):
    c = sum(int(a) * int(b) for a, b in zip(start, "279146358279")) % 11
    return start + str(1 if c == 10 else c)


def person(**k):
    return {**dict.fromkeys(act.PERSON, ""), "fizica": True, "familie": "Exemplu", "prenume": "Ana", "cnp": cnp(), "serie": "XX", "nrci": "000001", "sirsup": "1001", "siruta": "1002", "strada": "Probei", "numar": "1", **k}


FULL = dict(nr_cp="7", ie="100001", sirsup="1001", siruta="1003", cat="CC", mp_acte="600", gen_cp=True, gen_dxf=True, persoane=[person()], data="02.03.2026", executant="PFA Exemplu Ion", autorizatie="Aut. Seria RO-B-F Nr. 0001",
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
    assert [cpgen.deed(f"{k} nr. 1 din 01.01.2020 – X")["tip"] for k in ("Contract de vânzare", "Poliță de asigurare obligatorie", "Hotărâre judecătorească", "Act")] == ["ACT_NOTARIAL", "INSCRIS_SUB_SEMNATURA_PRIVATA", "", ""]
    assert cpgen.street("UAT TEST, Loc. Test, Str. Fântânii Nr. 7") == {"tip": "STR", "nume": "Fântânii", "nr": "7", "scris": "Str"}
    assert cpgen.street("UAT TEST, Loc. Test, Aleea Lungă Nr. 2A")["tip"] == ""          # codul nu se ghicește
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
    assert root.findtext("Building/TAXVALUE") == "12345" and root.findtext("Building/LEVELSNO") == "2" and "Fara acte." in root.findtext("Building/NOTES")
    assert root.findtext("Parcel/NOTES") == "Imprejmuit pe toate laturile." and root.findtext("Land/ISNEW") == "false"
    (tmp_path / "x.cpxml").write_bytes(raw)
    back = geodata.cp_data(tmp_path / "x.cpxml")
    assert back["siruta"] == "1003" and back["sirsup"] == "1001" and back["persoane"][0]["cnp"] == cnp() and [a["nr"] for a in back["acte"]] == ["100", "5"]
    pts = [p for p in root.iter("Points") if p.find("IMMOVABLEID") is not None]
    assert [p.findtext("NO") for p in pts] == [str(i + 1) for i in range(len(LAND))]
    assert (float(pts[0].findtext("X")), float(pts[0].findtext("Y"))) == (pytest.approx(d["teren"][1]["y"]), pytest.approx(d["teren"][1]["x"]))
    house = [p.findtext("NO") for p in root.iter("Points") if p.find("BUILDINGID") is not None]
    assert house == [str(i) for i in range(2, len(HOUSE) + 1)] + ["1"]


@pytest.mark.parametrize("k,word", [({"nr_cp": ""}, "numărul CP-ului"), ({"siruta": "abc"}, "SIRUTA"), ({"persoane": [person(cnp=cnp()[:-1] + str((int(cnp()[-1]) + 1) % 10))]}, "CNP"), ({"persoane": []}, "proprietarii"),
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
    assert p["gen_cp"] and p["gen_dxf"] and "Act nr. 55 din 02.03.2020" in p["acte"].split("\n")
    assert all(set(act.PERSON) <= set(q) for q in p["persoane"])


def test_adresa_noua_din_pad(made):
    pad = {"tip": "padpdf", "nume": "PAD.pdf", "adresa": "Loc. Test, Str. Noua Nr. 12"}
    assert act.propose([*made, pad])["adresa"] == "UAT TEST, Loc. Test, Str. Noua Nr. 12"
    assert act.propose([*made, pad | {"adresa": "Loc. Test, Str. Fantanii Nr. 7"}])["adresa"].endswith("Str. Fântânii Nr. 7")
