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


def test_se_completeaza_singur_ce_e_in_fisiere(files):
    p = act.propose(files)
    assert p["vecini"] == {"N": "IE 1 (Drum)", "E": "IE 2", "S": "IE 3", "V": "IE 4"}
    assert [(b["nr"], b["mp"], b["destinatie"]) for b in p["constructii"]] == [(3, 100.0, "construcție locuință")]
    assert [(o["nr"], o["act"]) for o in p["vechi"]] == [(1, ""), (2, "")]             # ce se radiază hotărăște omul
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
    assert [p["n"] for p in act._pick(files)["puncte"]].count("2") == 2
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
    assert "15.03.2026" in r["Data măsurătorilor stației totale"]["text"] and "01.04.2026" in r["Data măsurătorilor stației totale"]["text"]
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
    assert "C1, C2 sunt încă înscrise" in r["Construcții neradiate"]["text"] and "168 mp" in r["Construcții neradiate"]["text"]
    assert r["Numerotarea punctelor în cartea funciară"]["nivel"] == "atentie" and "Împrejmuirea" in r
    ok = extras("200", "10/04/2026", ((3, 100.0),), {"text": "", "acte": 610.0, "masurata": 600.0, "mp": 600.0}, topo_sides(files))
    r = results([*files, ok])
    assert "Construcții neradiate" not in r and "Numerotarea punctelor în cartea funciară" not in r


def topo_sides(files):
    p = act.build(files, form(files))["teren"]
    return [topo.dist(a, b) for a, b in zip(p, p[1:] + p[:1])]


def test_piesele(files):
    d = act.build(files, form(files, acte="Extras nr. 100\nDeclarație <b>&\x01", imprejmuire="împrejmuit", executant="Ing. Test"))
    z = zipfile.ZipFile(io.BytesIO(act.archive(d, act.check(d))))
    assert z.namelist() == ["Documente/Memoriu Tehnic [Ordin 600].docx", "Documente/Inventare si calcul analitic.docx", "Documente/Carnet de masuratori GPS.docx", "Documente/Carnet de masuratori TS.docx", "Raport de verificare (intern).docx"]
    t = {n.replace("Documente/", "").replace(" [Ordin 600]", ""): body(z.read(n)) for n in z.namelist()}
    m = t["Memoriu Tehnic.docx"]
    assert "cu radierea construcțiilor C1, C2 (edificate fără acte), notarea construcției C3 (edificate fără acte) și modificarea suprafeței imobilului." in m
    assert "supraf. teren = 600 mp, supraf. corp C3 = 100 mp" in m and "[DE COMPLETAT: autorizația]" in m and "&lt;b&gt;&amp;" in m
    assert "Geoportal" not in m and "solicitată proprietarului" not in m                 # nebifat, deci neafirmat
    i = t["Inventare si calcul analitic.docx"]
    assert "S = 600 mp" in i and "10.13" in i                                             # 10.125 se rotunjește ca în Excel
    assert "SD      " in t["Carnet de masuratori TS.docx"]
    d = act.build(files, form(files, verificat=True, prezenta=True))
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
        assert got == {("cp", "CP/RO 1.cpxml"), ("extras", "Dosar/50-01032026.pdf"), ("extras", "Dosar/13-01022026.pdf"), ("atasamente", "Dosar/CP, DXF, Masuratori.pdf"), ("gps", "Masuratori/GPS/P.rw5"),
                       ("ts", "Masuratori/TS/P_600.TXT"), ("dupa", "OCPI/Extras informare.pdf"), ("plan", "Planuri/DXF Test.dxf"), ("eterra", "Planuri/eTerra Test.dxf"), ("pad", "Planuri/PAD.dwg")}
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
    assert r.status_code == 200 and len(r.json()["alese"]) == 10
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
