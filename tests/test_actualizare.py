"""Documentația de actualizare: date inventate, în forma fișierelor reale."""
import copy
import ctypes
import io
import math
import re
import zipfile
from xml.etree import ElementTree

import ezdxf
import pypdfium2
import pypdfium2.raw as R
import pytest

from app import actualizare as act
from app import config, topo

from .test_geodata import RW5, cp

N0, E0 = 300000.0, 500000.0
LAND = [(0, 0), (30, 0), (30, 20), (0, 20)]                    # (est, nord), ca în CP-ul de probă
HOUSE = [(5, 5), (15, 5), (15, 15), (5, 15)]


def dxf(path, land=LAND, house=HOUSE, label="C3", texts=True, extra=()):
    doc = ezdxf.new("R2010")
    ms = doc.modelspace()

    def poly(pts, layer, **k):
        ms.add_lwpolyline([(E0 + x, N0 + y, *r) for x, y, *r in pts], close=True, format="xyb" if any(len(p) > 2 for p in pts) else "xy", dxfattribs={"layer": layer})
    poly(land, "Imobil")
    poly(house, "Cladiri")
    for pts, layer in extra:
        poly(pts, layer)
    if label:
        ms.add_mtext(label, dxfattribs={"insert": (E0 + 10, N0 + 10)})
    if texts:
        for t, x, y in (("IE 1 (Drum)", 15, 25), ("IE 2", 40, 10), ("IE 3", 15, -5), ("IE 4", -8, 10), ("text oarecare", 15, 24)):
            ms.add_mtext(t, dxfattribs={"insert": (E0 + x, N0 + y)})
    doc.saveas(path)
    return act.read(path, path.name)


def ts_text(shift=0.0, day="2026-03-15") -> str:
    """Stații S1 (GPS) și S2, din care se radiază colțurile casei; coordonatele ies din unghiuri și distanțe."""
    st = {"S1": (N0 - 5, E0 - 5, 10.0), "S2": (N0 + 40, E0 + 2, 11.0)}
    out = ["N6+        v20190905", r"JOB     A:\PROB150326.SMD,", "UNITS   M,G", f"DATE    {day}  08:26:06"]

    def xyz(p):
        return f"XYZ     {p[1]:.3f},{p[0]:.3f},{p[2]:.3f}"

    def shot(a, n, p, code, off=0.0):
        d, dz = math.hypot(p[0] - a[0], p[1] - a[1]), p[2] - a[2] - 1.6
        hz, v, sd = math.atan2(p[1] - a[1], p[0] - a[0]) * 200 / math.pi % 400, math.atan2(d, dz) * 200 / math.pi, math.hypot(d, dz)
        return [f"SS      {n},0.000,{code}", f"SD      {hz:.4f},{v:.4f},{sd:.3f}", f"SS      {n},0.000,{code}", xyz((p[0] + off, p[1], p[2]))]
    out += ["STN     S1,1.600,ST", xyz(st["S1"]), "BS      S2,1.500,ST", xyz(st["S2"])]
    pts = [(N0 + y, E0 + x, 10.125) for x, y in HOUSE]
    for i, p in enumerate(pts[:2], 1):
        out += shot(st["S1"], i, p, "C", shift)
    out += ["STN     S2,1.600,ST", xyz(st["S2"]), "BS      S1,1.500,ST", xyz(st["S1"])]
    for i, p in enumerate(pts[2:], 3):
        out += shot(st["S2"], i, p, "C")
    return "\r\n".join(out) + "\r\n"


def extras(cerere="100", data="01/03/2026", builds=((1, 48.0), (2, 20.0)), mp=None, segm=(), obs=""):
    return {"tip": "extras", "nume": f"{cerere}.pdf", "cf": "100001", "uat": "Test", "birou": "Test", "cerere": cerere, "data": data, "adresa": "Jud. Test, UAT Test, Loc. Test, Str Fântânii, Nr. 7",
            "imobil": [{"nr": "A1", "cad": "100001", "obs": obs, "suprafata": mp or {"text": "610", "acte": None, "masurata": None, "mp": 610.0}}],
            "proprietari": [{"tip": "proprietate", "nume": "", "cota": "1/1", "pozitii": ["A1"], "persoane": [{"nume": "POPESCU IONUŢ", "cota": "", "detalii": ""}]}],
            "constructii": [{"nr": f"A1.{n}", "numar": f"100001-C{n}", "destinatie": "constructii anexa", "mp": a, "supraf": str(a), "situatie": "Fara acte", "obs": ""} for n, a in builds],
            "segmente": [{"a": str(i), "b": "", "m": m} for i, m in enumerate(segm, 1)]}


def cp3(**k) -> str:
    return cp(**k).replace("<BUILDNO>1</BUILDNO>", "<BUILDNO>3</BUILDNO>")


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(act.extras, "owners", lambda d: d["proprietari"])
    (tmp_path / "a.cpxml").write_text(cp3(), encoding="utf-8")
    (tmp_path / "t.txt").write_bytes(ts_text().encode())
    (tmp_path / "g.rw5").write_text(RW5.format(n=N0 - 5, e=E0 - 5), encoding="utf-8")
    return [extras(), dxf(tmp_path / "p.dxf"), act.read(tmp_path / "a.cpxml", "a.cpxml"), act.read(tmp_path / "t.txt", "t.txt"), act.read(tmp_path / "g.rw5", "g.rw5")]


def form(files, **k):
    p = act.propose(files)
    p["teren"] = next(i for i, c in enumerate(p["contururi"]) if c["rol"] == "teren")
    for o in p["vechi"]:
        o["act"] = "radiere"
    return {**p, **k}


def results(files, **k):
    return {r["titlu"]: r for r in act.check(act.build(files, form(files, **k)))}


def body(docx: bytes) -> str:
    z = zipfile.ZipFile(io.BytesIO(docx))
    for n in z.namelist():
        ElementTree.fromstring(z.read(n))                          # fiecare parte e XML valid
    x = z.read("word/document.xml").decode()
    return "\n".join("".join(re.findall(r"<w:t [^>]*>([^<]*)</w:t>", p)) for p in re.findall(r"<w:p>.*?</w:p>", x, re.S))


def struck(docx: bytes) -> str:
    """Textul barat din document."""
    x = zipfile.ZipFile(io.BytesIO(docx)).read("word/document.xml").decode()
    return "\n".join("".join(re.findall(r"<w:t [^>]*>([^<]*)</w:t>", r)) for r in re.findall(r"<w:r>.*?</w:r>", x, re.S) if "<w:strike/>" in r)


def test_se_completeaza_singur_ce_e_in_fisiere(files):
    p = act.propose(files)
    assert p["vecini"] == {"N": "IE 1 (Drum)", "E": "IE 2", "S": "IE 3", "V": "IE 4"}
    assert [(b["nr"], b["mp"], b["destinatie"]) for b in p["constructii"]] == [(3, 100.0, "construcție locuință")]
    assert [(o["nr"], o["act"]) for o in p["vechi"]] == [(1, "radiere"), (2, "radiere")]             # planul nu le mai are; omul poate alege altceva
    assert p["proprietari"] == "POPESCU IONUȚ" and p["mp_acte"] == 610 and p["adresa"] == "UAT TEST, Loc. Test, Str. Fântânii Nr. 7"
    assert p["data_ts"] == "15.03.2026" and p["job_ts"] == "PROB150326"
    assert p["statii"].index("S1 cu orientarea pe S2") < p["statii"].index("S2 cu orientarea pe S1")


def test_constructiile_fara_eticheta_iau_urmatorul_numar_liber(tmp_path, files):
    files[1] = dxf(tmp_path / "q.dxf", label="")
    del files[2]
    assert [b["nr"] for b in act.propose(files)["constructii"]] == [3]


def test_lucrare_fara_nepotriviri(files):
    r = results(files, verificat=True, imprejmuire="împrejmuit", executant="Ing. Test", autorizatie="Nr. 0", corectii="utilizând ROMPOS", aparat_ts="stație")
    grav = [k for k, v in r.items() if v["nivel"] == "grav"]
    assert grav == ["Puncte GPS fără soluție fixă"]                 # carnetul de probă are dinadins 290 din 300 de citiri fixe
    assert "2: numărul" in r["Același număr la puncte diferite"]["text"]                  # punctul 2 din GPS nu e colțul 2 al casei
    assert {"2", "GPS2"} <= {p["n"] for p in act._pick(files)["puncte"]}
    assert r["C3"]["nivel"] == r["Vizele recalculate"]["nivel"] == r["Terenul: CP la fel cu planul"]["nivel"] == "bine"


def test_nepotrivirile_se_gasesc(tmp_path, files, monkeypatch):
    base = copy.deepcopy(files)
    f = form(files)
    f["vechi"][0]["act"] = ""
    r = {x["titlu"]: x for x in act.check(act.build(files, f))}
    assert r["C1 din cartea funciară"]["nivel"] == "grav"
    (tmp_path / "b.cpxml").write_text(cp3(c1=92, pts=((0, 0), (30, 0), (30, 20.05), (0, 20))), encoding="utf-8")
    files[2] = act.read(tmp_path / "b.cpxml", "b.cpxml")
    r = results(files)
    assert "0.050 m" in r["Terenul: CP diferit de plan"]["text"] and "92" in r["C3: suprafața din CP"]["text"]
    files = copy.deepcopy(base)
    (tmp_path / "u.txt").write_bytes(ts_text(shift=0.04, day="2026-04-01").encode())
    files[3] = act.read(tmp_path / "u.txt", "u.txt")
    r = results(files)
    assert r["Vizele recalculate"]["nivel"] == "grav" and "40 mm" in r["Vizele recalculate"]["text"]
    r = r["Ceasul stației totale"]                                # data din nume e cea bună, oricare ar fi ceasul aparatului
    assert r["nivel"] == "info" and "15.03.2026" in r["text"] and "01.04.2026" in r["text"]
    k = form(base)
    k["constructii"][0].update(destinatie="construcție spațiu comercial", acte=True)
    r = {x["titlu"]: x for x in act.check(act.build(base, k))}
    assert "CAS" in r["C3: destinația din CP"]["text"] and "C3: situația juridică" in r
    k["constructii"][0]["nr"] = "1"
    assert "C1 e și veche, și nouă" in {x["titlu"] for x in act.check(act.build(base, k))}


def test_contururi_gresite(tmp_path, files):
    files[1] = dxf(tmp_path / "x.dxf", house=[(25, 5), (32, 5), (32, 15), (25, 15)], extra=[([(26, 6), (29, 6), (29, 9), (26, 9)], "Cladiri")], label="")
    del files[2]
    p = form(files)
    p["constructii"] = [{"nr": 3 + i, "contur": i} for i in range(1, 3)]
    r = {x["titlu"] for x in act.check(act.build(files, p))}
    assert "C4 iese din teren" in r and "C4 și C5 se suprapun" in r
    curved = dxf(tmp_path / "y.dxf", land=[(0, 0, 0.3), (30, 0, 0), (30, 20, 0), (0, 20, 0)])
    assert "Terenul: contur cu arce" in results([files[0], curved])


def test_extrasul_de_dupa_receptie(files):
    sides = (20.0, 30.0, 20.0, 30.0)                               # în plan prima latură are 30 m
    new = extras("200", "10/04/2026", ((1, 48.0), (2, 20.0), (3, 100.0)), {"text": "", "acte": 610.0, "masurata": 600.0, "mp": 600.0}, sides, "Teren neimprejmuit; pct. 1-2 gard")
    r = results([new, *files], imprejmuire="împrejmuit parțial")     # ordinea încărcării nu contează
    assert r["Construcții vechi fără acte"]["nivel"] == "atentie" and "C1, C2" in r["Construcții vechi fără acte"]["text"] and "Construcții neradiate" not in r
    assert r["Numerotarea punctelor în cartea funciară"]["nivel"] == "atentie" and "Împrejmuirea" in r
    ok = extras("200", "10/04/2026", ((3, 100.0),), {"text": "", "acte": 610.0, "masurata": 600.0, "mp": 600.0}, topo_sides(files))
    r = results([*files, ok])
    assert "Construcții vechi fără acte" not in r and "Numerotarea punctelor în cartea funciară" not in r


def topo_sides(files):
    p = act.build(files, form(files))["teren"]
    return [topo.dist(a, b) for a, b in zip(p, p[1:] + p[:1])]


def test_piesele(files):
    d = act.build(files, form(files, acte="Extras nr. 100\nDeclarație <b>&\x01", imprejmuire="împrejmuit", executant="Ing. Test", autorizatie=""))
    z = zipfile.ZipFile(io.BytesIO(act.archive(d, act.check(d))))
    assert z.namelist() == ["Documente/Memoriu Tehnic [Ordin 600].docx", "Documente/Inventare si calcul analitic.docx", "Documente/Carnet de masuratori GPS.docx", "Documente/Carnet de masuratori TS.docx", "Planuri/eTerra Test, Str. Fantanii Nr. 7.dxf", "Raport de verificare (intern).docx"]
    t = {n.replace("Documente/", "").replace(" [Ordin 600]", ""): body(z.read(n)) for n in z.namelist() if n.endswith(".docx")}
    m = t["Memoriu Tehnic.docx"]
    assert "cu radierea construcțiilor C1, C2 (edificate fără acte), notarea construcției C3 (edificată fără acte) și modificarea suprafeței imobilului." in m
    assert "supraf. teren = 600 mp, supraf. corp C3 = 100 mp" in m and "[DE COMPLETAT: autorizația]" in m and "&lt;b&gt;&amp;" in m
    assert "Geoportal" not in m and "solicitată proprietarului" not in m                 # nebifat, deci neafirmat
    i = t["Inventare si calcul analitic.docx"]
    assert "S = 600 mp" in i and "10.13" in i                                             # 10.125 se rotunjește ca în Excel
    assert "SD      " in t["Carnet de masuratori TS.docx"]
    assert "Fără acte" in m and "din măsurători de 600 mp și din acte de 610 mp" in m
    d = act.build(files, form(files, verificat=True, prezenta=True, anexe=True))
    assert len(zipfile.ZipFile(io.BytesIO(act.archive(d, []))).namelist()) == 8
    assert "Geoportal" in body(act.memoriu(d)) and "solicitată proprietarului" in body(act.memoriu(d))


def test_sensul_si_formatul_punctelor(tmp_path):
    ccw = [{"n": "", "x": x, "y": y} for x, y in ((0, 0), (0, 10), (5, 10), (5, 0))]
    q = act._clockwise(ccw)
    assert (q[0]["x"], q[0]["y"]) == (0, 0) and topo.area(q) > 0 and [p["n"] for p in q] == ["1", "2", "3", "4"]
    assert act._points("1,300000.1,500000.2,7.5,C\n1,300009,500009,1,C\n2;300001;500001")["puncte"][0] == {"n": "1", "x": 300000.1, "y": 500000.2, "z": 7.5, "cod": "C"}
    assert act._points("1,790100.5,300200.25,6")["puncte"][0]["x"] == 300200.25
    (tmp_path / "g.txt").write_text("_'S1_(ST_)1.660_+S2_ U+300022263+500063656+00007330m+0608218g003_*ST_,1.600_+S2_ ?+00047938m", encoding="utf-8")
    with pytest.raises(act.ActError, match="600"):
        act.read(tmp_path / "g.txt", "g.txt")


def test_rutele(user, tmp_path, files):
    up = user.post("/api/actualizare/fisier?name=t.TXT", content=ts_text().encode())
    assert up.status_code == 200 and up.json()["tip"] == "ts" and not list(config.DATA_DIR.glob("_act*"))
    assert user.post("/api/actualizare/fisier?name=a.exe", content=b"x").status_code == 400
    bad = user.post("/api/actualizare/fisier?name=a.dxf", content=b"nu e dxf")
    assert bad.status_code == 400 and not list(config.DATA_DIR.glob("_act*"))
    p = user.post("/api/actualizare/propune", json={"fisiere": files[1:]})
    assert p.status_code == 200 and p.json()["ie"] == "100001"
    f = {**p.json(), "teren": 0}
    assert user.post("/api/actualizare/verifica", json={"fisiere": files[1:], "date": f}).json()["bife"][0] == "actualizare informații cadastrale"
    z = user.post("/api/actualizare/zip", json={"fisiere": files[1:], "date": f})
    assert z.status_code == 200 and "Documente/Memoriu Tehnic [Ordin 600].docx" in zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    for bad in ({}, {"fisiere": []}, {"fisiere": [{"tip": "plan"}]}, {"fisiere": [1]}, {"fisiere": files[1:], "date": {"teren": 99}}, {"fisiere": files[1:], "date": {"teren": 0, "constructii": [1]}}):
        assert user.post("/api/actualizare/zip", json=bad).status_code == 400
    user.cookies.clear()
    assert user.post("/api/actualizare/zip", json={}).status_code == 401


# ------------------------------------------------------------ folderul lucrării
NAMES = ["CP/RO 1.cpxml", "Documente/Memoriu.docx", "Documente/CF 1.pdf", "Dosar/50-01032026.pdf", "Dosar/13-01022026.pdf", "Dosar/PAD.pdf", "Dosar/Cereri si Anexe.pdf", "Dosar/CP, DXF, Masuratori.pdf",
         "Dosar/Semnate/50-01032026.pdf", "Masuratori/GPS/P.rw5", "Masuratori/GPS/P.crd", "Masuratori/TS/P_300.TXT", "Masuratori/TS/P_600.TXT", "OCPI/Extras informare.pdf", "OCPI/Incheiere.pdf",
         "OCPI/PAD Avizat.pdf", "Planuri/DXF Test.dxf", "Planuri/eTerra Test.dxf", "Planuri/PAD.dwg", "Planuri/DXF Test.dwg"]


def pdf_with(tmp_path, items) -> bytes:
    pdf = pypdfium2.PdfDocument.new()
    pdf.new_page(200, 200)
    for name, data in items:
        w = ctypes.create_string_buffer((name + "\0").encode("utf-16-le"))
        a = R.FPDFDoc_AddAttachment(pdf, ctypes.cast(w, ctypes.POINTER(R.FPDF_WCHAR)))
        assert R.FPDFAttachment_SetFile(a, pdf, ctypes.create_string_buffer(data, len(data)), len(data))
    pdf.save(tmp_path / "at.pdf")
    pdf.close()
    return (tmp_path / "at.pdf").read_bytes()


def test_alegerea_dupa_foldere():
    for root in ("", "Lucrare/", "2026\\Lucrare\\"):
        t = act.tree([{"path": root + n, "size": 1} for n in NAMES])
        got = {(x["rol"], x["path"].replace(root.replace("\\", "/"), "", 1)) for x in act.choose(t)}
        assert got == {("cp", "CP/RO 1.cpxml"), ("extras", "Dosar/50-01032026.pdf"), ("extras", "Dosar/13-01022026.pdf"), ("padpdf", "Dosar/PAD.pdf"), ("cereri", "Dosar/Cereri si Anexe.pdf"), ("atasamente", "Dosar/CP, DXF, Masuratori.pdf"), ("gps", "Masuratori/GPS/P.rw5"),
                       ("ts", "Masuratori/TS/P_600.TXT"), ("dupa", "OCPI/Extras informare.pdf"), ("incheiere", "OCPI/Incheiere.pdf"), ("plan", "Planuri/DXF Test.dxf"), ("eterra", "Planuri/eTerra Test.dxf"), ("pad", "Planuri/PAD.dwg")}
    assert act.tree([{"path": "L/Măsurători/GPS/P.rw5"}])[0]["rel"] == "Măsurători/GPS/P.rw5"
    with pytest.raises(act.ActError, match="2 lucrări"):
        act.tree([{"path": f"{x}/CP/a.cpxml"} for x in "AB"])
    with pytest.raises(act.ActError, match="Nu recunosc"):
        act.tree([{"path": "poze/a.jpg"}])


def work_dir(tmp_path, house2=HOUSE, attached=None) -> dict:
    """O lucrare inventată, în folderele ei: {cale: octeți}."""
    d = {}
    for n, h in (("DXF Test.dxf", HOUSE), ("eTerra Test.dxf", house2)):
        dxf(tmp_path / n, house=h)
        d["Planuri/" + n] = (tmp_path / n).read_bytes()
    d["CP/RO 1.cpxml"] = cp3().encode()
    d["Masuratori/TS/P_600.TXT"] = ts_text().encode()
    d["Masuratori/GPS/P.rw5"] = RW5.format(n=N0 - 5, e=E0 - 5).encode()
    m = io.BytesIO()
    with zipfile.ZipFile(m, "w") as z:
        for k in ("Masuratori/TS/P_600.TXT", "Masuratori/GPS/P.rw5"):
            z.writestr(k, d[k])
    items = {"RO 1.cpxml": d["CP/RO 1.cpxml"], "DXF Test.dxf": d["Planuri/DXF Test.dxf"], "Masuratori.zip": m.getvalue(), **(attached or {})}
    d["Dosar/CP, DXF, Masuratori.pdf"] = pdf_with(tmp_path, [x for x in items.items() if x[1]])
    d["Dosar/13-01022026.pdf"] = b"%PDF-1.4 nu e extras"
    d["Dosar/PAD.pdf"], d["Planuri/PAD.dwg"] = b"%PDF-1.4", b"AC1032"
    return d


def zipped(d, dates=None) -> bytes:
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        for k, v in d.items():
            z.writestr(zipfile.ZipInfo("Lucrare de probă/" + k, (dates or {}).get(k, (2026, 3, 20, 10, 0, 0))), v)
    return f.getvalue()


def checked(user, d, dates=None) -> dict:
    r = user.post("/api/actualizare/arhiva?name=lucrare.zip", content=zipped(d, dates))
    assert r.status_code == 200, r.text
    files = r.json()["fisiere"]
    assert "gol" not in {f["tip"] for f in files}
    p = user.post("/api/actualizare/propune", json={"fisiere": files}).json()
    return {x["titlu"]: x for x in user.post("/api/actualizare/verifica", json={"fisiere": files, "date": {**p, "teren": 0}}).json()["rezultate"]}


def test_arhiva_lucrarii(user, tmp_path):
    r = checked(user, work_dir(tmp_path))
    assert "CP-ul, DXF-ul, măsurătorile" in r["„CP, DXF, Masuratori.pdf”"]["text"]
    assert r["DXF-ul pentru eTerra la fel cu DXF-ul pentru OCPI"]["nivel"] == "bine" and r["PAD.dwg nu a fost comparat"]["nivel"] == "info"
    assert "PAD.pdf mai vechi decât PAD.dwg" not in r
    from app import archive
    assert not list(archive._inbox().glob("arh_*"))


def test_arhiva_lucrarii_cu_nepotriviri(user, tmp_path):
    d = work_dir(tmp_path, [(5, 5), (15, 5), (15, 15.1), (5, 15)], {"RO 1.cpxml": cp3(c1=99).encode(), "DXF Test.dxf": None, "Masuratori.zip": None})
    r = checked(user, d, {"Planuri/PAD.dwg": (2026, 4, 1, 9, 0, 0), "Planuri/eTerra Test.dxf": (2026, 4, 1, 9, 0, 0)})
    assert "C3 (până la 0.100 m)" in r["DXF-ul pentru eTerra diferit de DXF-ul pentru OCPI"]["text"] and "terenul" not in r["DXF-ul pentru eTerra diferit de DXF-ul pentru OCPI"]["text"]
    assert {"CP-ul atașat e altul", "DXF-ul lipsește din „CP, DXF, Masuratori.pdf”", "Măsurătorile lipsesc din „CP, DXF, Masuratori.pdf”", "PAD.pdf mai vechi decât PAD.dwg", "CP mai vechi decât DXF-ul pentru eTerra"} <= set(r)
    d = work_dir(tmp_path, attached={"Masuratori.zip": zipped({"altceva.txt": b"1"})})
    assert "P_600.TXT" in checked(user, d)["Măsurătorile atașate sunt altele"]["text"]


def test_rutele_folderului(user):
    r = user.post("/api/actualizare/alege", json={"lista": [{"path": "L/" + n, "size": 1, "data": "2026-01-01 10:00"} for n in NAMES]})
    assert r.status_code == 200 and len(r.json()["alese"]) == 13
    for bad in ({}, {"lista": []}, {"lista": [1]}, {"lista": [{"path": "x.txt"}]}, {"lista": [{"path": "CP/a.cpxml", "size": "x"}]}):
        assert user.post("/api/actualizare/alege", json=bad).status_code == 400
    assert user.post("/api/actualizare/fisier?name=a.pdf&rol=altul", content=b"%PDF-").status_code == 400
    assert user.post("/api/actualizare/fisier?name=a.pdf&rol=extras", content=b"%PDF-1.4 x").json()["tip"] == "gol"
    assert user.post("/api/actualizare/arhiva?name=a.zip", content=b"nu e zip").status_code == 400


def test_extrasul_din_ocpi_are_rolul_lui(files):
    """Data nu hotărăște când se știe folderul; destinația din CP se compară și cu cartea funciară."""
    new = {**extras("99", "01/01/2026", ((3, 100.0),)), "rol": "dupa"}
    new["constructii"][0]["destinatie"] = "constructii administrative si social culturale"
    d = act._pick([new, *files])
    assert d["ex"]["cerere"] == "100" and d["dupa"]["cerere"] == "99"
    assert "CAS" in results([new, *files])["C3: destinația din cartea funciară"]["text"]
    assert act._pick([new])["ex"] is None


# ------------------------------------------------------------ PDF-urile din Dosar, cererea și declarația
def text_pdf(path, pages) -> None:
    """PDF cu text, câte o listă de rânduri pe pagină; o pagină goală ține loc de scanare."""
    objs, kids = ["", "", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"], []
    for rows in pages:
        body = "BT /F1 9 Tf 12 TL 30 800 Td " + " ".join(f"({x.replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj T*" for x in rows) + " ET"
        objs += [f"<</Length {len(body)}>>stream\n{body}\nendstream", f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F1 3 0 R>>>>/Contents {len(objs) + 1} 0 R>>"]
        kids.append(f"{len(objs)} 0 R")
    objs[0], objs[1] = "<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Count {len(kids)}/Kids[{' '.join(kids)}]>>"
    out, at = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj{o}endobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{a:010d} 00000 n \n" for a in at) + f"trailer<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{x}\n%%EOF"
    path.write_bytes(out.encode("latin-1"))


PAD = ["PLAN DE AMPLASAMENT SI DELIMITARE A IMOBILULUI Scara 1:500", "Suprafata totala masurata a imobilului = 600 mp", "Suprafata din acte a imobilului = 610 mp",
       "C3 CL 100 Constructie locuinta (P+1E), supraf. constr. desf. = 200 mp. Fara acte."]
FIELD = "pentru imobilul situat in UAT TEST, Loc. Test, Str. Test Nr. 7"
CERERI = [[], [], ["ANEXA NR. 15 MEMORIU TEHNIC", "supraf. teren = 600 mp, supraf. corp C3 = 100 mp."], ["Piese scrise: Memoriu tehnic; Inventar de coordonate puncte de contur; Calcul analitic al suprafetei;"],
          ["Inventar de coordonate puncte de contur " + FIELD], ["Sistem de proiectie", "Calculul analitic al suprafetei " + FIELD], ["Inventar de coordonate puncte masurate " + FIELD],
          ["Carnet de masuratori GPS " + FIELD], ["Carnet de masuratori TS " + FIELD], []]


def dosar(tmp_path, files, pad=None, cer=None, **k):
    for n, rol, pages in (("PAD.pdf", "padpdf", pad), ("Cereri.pdf", "cereri", cer)):
        if pages:
            text_pdf(tmp_path / n, pages)
            files = [*files, act.read(tmp_path / n, n, rol)]
    return files, results(files, **k)


def test_pdfurile_din_dosar(tmp_path, files):
    got, r = dosar(tmp_path, files, [PAD], CERERI)
    assert r["PAD.pdf la fel cu planul"]["nivel"] == "bine" and r["„Cereri.pdf”"]["nivel"] == "bine"
    p = act.propose(got)
    assert p["scara"] == "500" and (p["constructii"][0]["destinatie"], p["constructii"][0]["regim"]) == ("construcție locuință", "P+1E")
    _, r = dosar(tmp_path, files, [[PAD[0], PAD[1].replace("600", "590"), PAD[2], "C1 CAS 80.5 Constructie"]], [x for i, x in enumerate(CERERI) if i not in (1, 5, 9)], releveu=True)
    t = r["PAD.pdf diferit de plan"]["text"]
    assert "590 mp" in t and "C3 lipsește" in t and "C1 e doar în PAD" in t and "Relevee lipsă din PAD.pdf" in r
    t = r["Lipsesc din „Cereri.pdf”"]["text"]
    assert "calculul analitic" in t and "cererea și declarația" in t and "actelor de identitate" in t and "carnetul GPS" not in t
    old = [*CERERI[:2], ["MEMORIU TEHNIC", "supraf. teren = 610 mp, supraf. corp C1 = 100.0 mp"], *CERERI[3:]]
    t = dosar(tmp_path, files, None, old)[1]["Memoriul din „Cereri.pdf” diferă de lucrare"]["text"]
    assert "610 mp" in t and "sunt C1, iar în plan C3" in t
    cas = [*PAD[:3], PAD[3].replace("CL", "CAS").replace("locuinta", "speciala")]
    assert "C3: destinația din CP față de PAD" in dosar(tmp_path, files, [cas])[1]
    assert dosar(tmp_path, files, [[]], [[], []])[1]["„Cereri.pdf” nu a fost verificat"]["nivel"] == "info"


def test_cererea_si_declaratia(files):
    p = act.propose(files)
    assert (p["c_nume"], p["c_localitate"], p["c_strada"], p["c_nr"], p["c_cnp"]) == ("POPESCU ION", "Test", "Fântânii", "7", "1")
    assert "Act notarial nr. 5 din 03.02.2026 – BNP Test" in p["acte"]
    d = act.build(files, form(files, executant="Ing. Test Unu", autorizatie="Aut. Seria RO-B-F Nr. 0000", op=["repoziționare", "ceva inventat"], anexe=True, decl=["limite"], comunicare="online"))
    t = body(act.cerere(d))
    rows = t.split("\n")
    on = [x[2:] for x in rows if x.startswith("☒ ")]
    assert on == ["actualizare informații cadastrale", "modificarea suprafeței imobilului", "repoziționare", "alte informații tehnice cu privire la imobil", "online"]
    assert "POPESCU ION" in t and "TEST UNU" in t and "100 / 01.03.2026; 5 / 03.02.2026" in t and "Str. Fântânii" in rows and "ceva inventat" not in t
    t = body(act.declaratie(d))
    assert [x[2:22] for x in t.split("\n") if x.startswith("☒ ")] == ["am indicat persoanei"] and " 600 mp" in t and "RO-B-F nr. 0000)" in t
    empty = act.build(files, form(files, **{f"c_{k}": "" for k in act.WHO}))
    assert "....................." in body(act.cerere(empty)) and "☒" not in body(act.declaratie(empty))      # nimic bifat în numele proprietarului


def test_constructie_cu_acte_adresa_si_categorie_noi(tmp_path, files):
    """Actualizare cu înscrierea unei construcții cu acte, notarea adresei și schimbarea categoriei."""
    old = extras(builds=(), mp={"text": "600", "acte": None, "masurata": None, "mp": 600.0})
    old.update(adresa="Jud. Test, UAT Test, Loc. Satul Nou, Lot 2 Cvartal 3", teren=[{"categorie": "arabil"}])
    x = cp3().replace("<ISLEGAL>false", "<ISLEGAL>true").replace("<INTRAVILAN>true</INTRAVILAN></Parcel>", "<INTRAVILAN>true</INTRAVILAN><NOTES>Imprejmuit pe toate laturile cu gard din plasa metalica.</NOTES></Parcel>")
    (tmp_path / "n.cpxml").write_text(x, encoding="utf-8")
    text_pdf(tmp_path / "P.pdf", [[*PAD[:2], PAD[2].replace("610", "600"), "C3 CL 100 Constructie locuinta (P), supraf. constr. desf. = 100 mp, edificata in anul 2026. Detine certificat de performanta energetica."]])
    got = [old, files[1], act.read(tmp_path / "n.cpxml", "n.cpxml"), *files[3:], act.read(tmp_path / "P.pdf", "P.pdf", "padpdf")]
    p = act.propose(got)
    assert p["adresa"] == "UAT TEST, Loc. Satul Nou, Str. Fântânii Nr. 7" and p["imprejmuire"] == "împrejmuit pe toate laturile cu gard din plasă metalică"
    assert p["constructii"][0]["mentiuni"] == "edificată în anul 2026. Deține certificat de performanță energetică" and p["constructii"][0]["acte"] is True
    f = {**form(got), "op": []}
    d = act.build(got, f)
    assert act.scope(d) == "cu înscrierea corpului de construcție C3, notarea adresei și schimbarea categoriei de folosință a terenului"
    assert act.ticks(d) == ["actualizare informații cadastrale", "înscriere construcții", "actualizare categorii de folosință / destinații"]
    m = body(act.memoriu(d))
    assert "atât din măsurători, cât și din acte de 600 mp" in m and "supraf. constr. desf. = 100 mp, edificată în anul 2026. Deține certificat de performanță energetică." in m and "Fără acte" not in m
    assert "arabil → curți construcții" in {x["titlu"]: x for x in act.check(d)}["Categoria de folosință se schimbă"]["text"]
    assert "distomat" in struck(act.memoriu(d)) and "planurile releveu nu au fost atașate" in body(act.memoriu(act.build(got, {**f, "interior": True, "aparat_disto": "distomat"})))
    late = {**extras("200", "10/04/2026", ((3, 100.0),), old["imobil"][0]["suprafata"]), "rol": "dupa", "adresa": old["adresa"], "teren": [{"categorie": "arabil"}]}
    late["constructii"][0]["destinatie"] = "constructii de locuinte"
    r = {x["titlu"]: x["nivel"] for x in act.check(act.build([*got, late], f))}
    assert r["Adresa din cartea funciară"] == r["Categoria de folosință din cartea funciară"] == "grav"
    late.update(adresa="Jud. Test, UAT Test, Loc. Satul Nou, Str Fantanii, Nr. 7", teren=[{"categorie": "curţi construcţii"}])
    r = {x["titlu"]: x["nivel"] for x in act.check(act.build([*got, late], f))}
    assert r["Adresa din cartea funciară"] == "bine" and "Categoria de folosință din cartea funciară" not in r


def test_actele_din_cp_si_din_dosar(files):
    def go(*names):
        got = [*files, {"tip": "dosar", "nume": "x", "lista": act.tree([{"path": "L/" + n} for n in ("CP/a.cpxml", *names)])}]
        return {x["titlu"]: x for x in act.check(act.build(got, form(got)))}
    assert go("Dosar/5-03022026.pdf", "Dosar/PAD.pdf", "Dosar/Semnate/9-01012026.pdf")["Actele"]["nivel"] == "bine"
    r = go("Dosar/6-03022026.pdf")
    assert "5 / 03.02.2026" in r["Acte din CP fără fișier în Dosar"]["text"] and "6-03022026.pdf" in r["Acte din Dosar care nu sunt în CP"]["text"]
    r = results(files, acte="Act nr. 9 din 01.01.2026 – Primăria\nAutorizație de construire nr. 8 din 01.01.2026")
    assert "9 / 01.01.2026" in r["Felul actelor"]["text"] and "8 /" not in r["Felul actelor"]["text"]
    assert "Actele" not in r                                       # fără folder nu se știe ce e în Dosar


def test_statiile_gps_ale_altei_lucrari_nu_intra_in_inventar(files):
    gps = next(f for f in files if f["tip"] == "gps")
    gps["puncte"] += [{"n": "S9", "x": N0 + 90, "y": E0 + 90, "z": 5.0, "cod": "ST", "fix": True}, {"n": "77", "x": N0 + 1, "y": E0 + 1, "z": 5.0, "cod": "GARD", "fix": True}]
    d = act._pick(files)
    names = [p["n"] for p in d["puncte"]]
    assert "S9" not in names and "77" in names and "S1" in names and d["nefolosite"] == ["S9"]
    assert "S9" in results(files)["Stații GPS nefolosite"]["text"]
    assert "S9" in [p["n"] for p in act._pick([f for f in files if f["tip"] != "ts"])["puncte"]]      # doar cu GPS, toate sunt măsurate


def test_doar_constructiile_cu_acte_se_inscriu_si_se_radiaza(files):
    """Cele fără acte sunt doar figurate pe PAD și introduse grafic în eTerra, deci nu cer bifele lor."""
    ins, rad, other = "înscriere construcții", "extindere / radiere construcții", "alte informații tehnice cu privire la imobil"

    def go(old_legal, new_legal, act_="radiere"):
        got = copy.deepcopy(files)
        for c in got[0]["constructii"]:
            c["situatie"] = "Cu acte" if old_legal else "Fara acte"
        f = {**form(got), "op": []}
        f["constructii"][0]["acte"] = new_legal
        for o in f["vechi"]:
            o["act"] = act_
        late = {**extras("200", "10/04/2026", ((1, 48.0),)), "rol": "dupa"}
        return act.ticks(act.build(got, f)), {x["titlu"]: x["nivel"] for x in act.check(act.build([*got, late], f))}
    t, r = go(False, False)
    assert ins not in t and rad not in t and other in t
    assert r["Construcții vechi fără acte"] == "atentie" and "Construcții neradiate" not in r and r["C3 nu e în cartea funciară"] == "atentie"
    t, r = go(True, True)
    assert ins in t and rad in t and other not in t and r["Construcții neradiate"] == r["C3 nu e în cartea funciară"] == "grav"
    t, _ = go(False, True)
    assert ins in t and rad not in t and other in t


def test_construciile_barate_sunt_radiate(files):
    new = {**extras("200", "10/04/2026", ((1, 48.0), (2, 20.0), (3, 100.0))), "rol": "dupa"}
    for c in new["constructii"][:2]:
        c["radiat"] = True
    r = results([*files, new])
    assert r["Construcții radiate"]["nivel"] == "bine" and "C1, C2" in r["Construcții radiate"]["text"]
    assert "Construcții vechi fără acte" not in r and "Construcții neradiate" not in r
    files[0]["constructii"][1]["radiat"] = True                       # deja radiată dinainte: nu mai e nimic de ales, dar numărul ei nu se refolosește
    files[1]["contururi"][1]["eticheta"] = ""
    p = act.propose([files[0], files[1]])
    assert [o["nr"] for o in p["vechi"]] == [1] and [b["nr"] for b in p["constructii"]] == [3]
    k = form(files)
    k["constructii"][0]["nr"] = 2
    assert "Numere de construcții radiate" in {x["titlu"] for x in act.check(act.build(files, k))}


def test_executantul_e_completat_din_start(files):
    d = act.build(files, form(files))
    m = body(act.memoriu(d))
    name, (seria, nr) = act.EXECUTANT["executant"], act.EXECUTANT["autorizatie"].split()
    assert name in m and f"Aut. Seria {seria} Nr. {nr}" in m and "[DE COMPLETAT: executantul]" not in m
    assert "PFA" not in body(act.cerere(d)) and name.removeprefix("Ing. ").upper() in body(act.cerere(d))
    t = body(act.declaratie(d))
    assert "PFA" not in t and f"seria {seria} nr. {nr})" in t


def test_aparatura_dupa_foldere(tmp_path, files):
    """GPS dacă există Masuratori/GPS, stația totală dacă există Masuratori/TS, distomatul doar cu relevee atașate."""
    gps, ts, disto = "sistemul GPS South G1 cu SN", "stație totală South N6+", "Leica Disto D2"

    def memo(got, **k):                                           # (textul întreg, textul barat): aparatul nefolosit rămâne, barat
        docx = act.memoriu(act.build(got, form(got, **k)))
        return body(docx), struck(docx)

    def tree(*names):
        return {"tip": "dosar", "nume": "x", "lista": act.tree([{"path": "L/" + n} for n in names])}
    plain = [f for f in files if f["tip"] not in ("gps", "ts")]
    m, off = memo(files)
    assert gps in m and ts in m and disto in off and gps not in off and ts not in off
    m, off = memo([*plain, tree("Masuratori/GPS/P.jat")])
    assert gps in m and "ROMPOS" in m and ts in off and disto in off and "Carnet măsurători GPS" not in m
    m, off = memo([*plain, tree("Măsurători/TS/P.DAT")])
    assert ts in m and ts not in off and gps not in m and "ROMPOS" not in m
    got = [*files, tree("CP/a.cpxml", "Dosar/Releveu C3.pdf")]
    assert act.propose(got)["releveu"] is True and disto in memo(got)[0] and memo(got)[1] == ""
    assert act.propose([*files, tree("CP/a.cpxml", "Dosar/PAD.pdf")])["releveu"] is False
    assert "Masuratori/TS" in {x["titlu"] for x in act.check(act.build([*plain, tree("Masuratori/TS/P.DAT")], form(plain)))}


def test_corectiile_din_rw5(tmp_path, files):
    raw = RW5.format(n=N0 - 5, e=E0 - 5)
    assert "RTK Method" not in raw
    assert next(f for f in files if f["tip"] == "gps")["retea"] == [] and "Corecțiile RTK" in results(files)
    (tmp_path / "r.rw5").write_text(raw + "--RTK Method: RTCM V3.0, Device: Internal GSM, Network: NTRIP Nearest_4G\n" * 2, encoding="utf-8")
    got = [f for f in files if f["tip"] != "gps"] + [act.read(tmp_path / "r.rw5", "r.rw5")]
    text = "utilizând serviciul de poziționare în timp real ROMPOS, având corecții de la stația permanentă virtuală NTRIP Nearest_4G"
    assert act.propose(got)["corectii"] == text and f"prin metoda RTK, {text}." in body(act.memoriu(act.build(got, form(got))))
    assert "Corecțiile RTK" not in results(got)


def test_seria_scurtata_in_carnet_nu_e_nepotrivire(files):
    gps = next(f for f in files if f["tip"] == "gps")
    assert "Alt GPS decât cel obișnuit" in results(files)             # carnetul de probă are seria TEST
    gps["sn"] = act.APARATE["aparat_gps"].split("SN: ")[1].split(",")[0][:-3]
    assert "Alt GPS decât cel obișnuit" not in results(files)


def test_constructie_pe_stratul_terenului(tmp_path, files):
    """O construcție uitată pe „Imobil” se semnalează în planul cu pricina și e propusă tot ca o construcție."""
    def plan(name, layer, label="C3"):
        doc = ezdxf.new("R2010")
        for pts, la in ((LAND, "Imobil"), (HOUSE, layer), ([(-50, -50), (80, -50), (80, 80), (-50, 80)], "Cartus")):
            doc.modelspace().add_lwpolyline([(E0 + x, N0 + y) for x, y in pts], close=True, dxfattribs={"layer": la})
        if label:
            doc.modelspace().add_mtext(label, dxfattribs={"insert": (E0 + 10, N0 + 10)})
        doc.modelspace().add_mtext("Inventar de coordonate imobil Str. Test", dxfattribs={"insert": (E0 + 35, N0 + 10)})
        doc.saveas(tmp_path / name)
        return tmp_path / name
    bad = {**act._plan(plan("PAD.dxf", "Imobil")), "nume": "PAD.dwg", "rol": "pad"}
    r = results([*files, bad])
    assert r["Strat greșit în PAD.dwg"]["nivel"] == "atentie" and "C3 (100.0 mp) e pe stratul „Imobil”" in r["Strat greșit în PAD.dwg"]["text"]
    assert not any(k.startswith("Strat greșit") for k in results(files))
    p = act.propose([bad])                                          # doar PAD-ul, fără DXF-uri
    assert [(b["nr"], b["mp"]) for b in p["constructii"]] == [(3, 100.0)] and p["vecini"]["E"] == ""
    odd = {**act._plan(plan("e.dxf", "0", "")), "nume": "eTerra.dxf", "rol": "eterra"}
    assert "stratul „0”" in results([*files, odd])["Strat greșit în eTerra.dxf"]["text"]
