"""Extrasul de carte funciară: formular inventat, desenat ca al ANCPI (celule cu linii), cu nume și numere fictive."""
import io
import json

import openpyxl
import pytest

from app import extras
from app.config import DATA_DIR

from .test_atasamente import ready


class Pdf:
    """PDF minim, scris de mână: text Helvetica și linii."""
    def __init__(self):
        self.pages = [[]]

    def text(self, x, y, t):
        t = t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        self.pages[-1].append(f"BT /F1 9 Tf {x} {842 - y} Td ({t}) Tj ET")

    def row(self, y, xs, cells, h=None, cut=()):
        """cut: coloanele cu text barat, ca la construcțiile radiate."""
        n = max(len(c) if isinstance(c, list) else 1 for c in cells)
        h = h or 6 + 10 * n
        for x in xs:
            self.pages[-1].append(f"0.5 w {x} {842 - y} m {x} {842 - y - h} l S")
        for yy in (y, y + h):
            self.pages[-1].append(f"0.5 w {xs[0]} {842 - yy} m {xs[-1]} {842 - yy} l S")
        for x, c in zip(xs, cells):
            for i, ln in enumerate(c if isinstance(c, list) else [c]):
                if ln:
                    self.text(x + 3, y + 11 + 10 * i, ln)
                    if cells.index(c) in cut:
                        self.pages[-1].append(f"0.7 w {x + 3} {842 - y - 8 - 10 * i} m {x + 3 + 5.2 * len(ln)} {842 - y - 8 - 10 * i} l S")
        return y + h

    def new(self):
        self.pages.append([])

    def bytes(self):
        obj = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
        kids = []
        for p in self.pages:
            s = "\n".join(p)
            obj += [f"<< /Length {len(s)} >>\nstream\n{s}\nendstream", f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {len(obj) + 1} 0 R >>"]
            kids.append(f"{len(obj)} 0 R")
        obj[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
        out, at = b"%PDF-1.4\n", []
        for i, o in enumerate(obj, 1):
            at.append(len(out))
            out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
        x = len(out)
        out += f"xref\n0 {len(obj) + 1}\n0000000000 65535 f \n".encode() + "".join(f"{a:010d} 00000 n \n" for a in at).encode()
        return out + f"trailer << /Size {len(obj) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode()


def form(cota2="1/4", acte="", charges=True, extra=()) -> bytes:
    p = Pdf()
    for i, (a, b) in enumerate((("Nr. cerere", "12345"), ("Ziua", "05"), ("Luna", "11"), ("Anul", "2026"))):
        p.row(40 + 16 * i, [460, 510, 560], [a, b])
    p.text(120, 51, "Oficiul de Cadastru si Publicitate Imobiliara CONSTANTA")
    p.text(120, 67, "Biroul de Cadastru si Publicitate Imobiliara Mangalia")
    p.text(240, 112, "EXTRAS DE CARTE FUNCIARA")
    p.text(240, 126, "Carte Funciara Nr. 900001 Satu Nou")
    p.text(225, 145, "A. Partea I. Descrierea imobilului")
    p.text(65, 160, "TEREN Intravilan")
    p.text(400, 160, "Nr. CF vechi:777")
    p.text(65, 174, "Adresa: Jud. Constanta, UAT Satu Nou, Loc. Satu Nou, Str Teilor,")
    p.text(65, 184, "Nr. 7")
    y = p.row(195, [64, 90, 160, 250, 560], [["Nr.", "Crt"], ["Nr. cadastral Nr.", "topografic"], "Suprafata* (mp)", "Observatii / Referinte"])
    p.row(y + 4, [64, 90, 160, 250, 560], ["A1", "900001", acte.split("|") if acte else "1.250", ["Teren imprejmuit;", "gard din plasa intre pct. 1-2"]])
    p.text(236, 270, "B. Partea II. Proprietari si acte")
    x = [64, 100, 480, 560]
    p.row(280, [64, 480, 560], ["Inscrieri privitoare la dreptul de proprietate si alte drepturi reale", "Referinte"])
    p.text(65, 312, "501 / 02/03/2020")
    p.text(65, 324, "Act Notarial nr. 10, din 01/03/2020 emis de Notar Unu;")
    p.row(332, x, ["B1", ["Intabulare, drept de PROPRIETATE, dobandit prin Conventie, cota", "actuala 3/4"], "A1"])
    p.row(358, [64, 100, 560], ["", "1) FICTIV ION, casatorit"])
    p.row(374, [64, 100, 560], ["", "2) FICTIV ANA, in cota de 1/2"])
    p.row(390, x, ["B2", ["Intabulare, drept de PROPRIETATE, dobandit prin Succesiune, cota", f"actuala {cota2}"], "A1"])
    p.row(416, [64, 100, 560], ["", "1) INVENTAT MARIA"])
    p.text(65, 446, "777 / 04/05/2021")
    p.text(65, 458, "Act Administrativ nr. 5, din 03/05/2021 emis de Primaria Satu Nou;")
    p.row(466, x, ["B3", "Imobilul face obiectul reglementarilor urbanistice, PUZ aprobat prin HCL", "A1"])
    p.text(65, 830, "Document care contine date cu caracter personal Pagina 1 din 2")
    p.new()
    p.text(280, 20, "Carte Funciara Nr. 900001 Comuna/Oras/Municipiu: Satu Nou")
    p.row(30, x, ["B3", "nr. 9 din 2021", "A1"])
    p.text(236, 60, "C. Partea III. SARCINI .")
    p.row(66, [64, 480, 560], [["Inscrieri privind dezmembramintele dreptului de proprietate, drepturi reale", "de garantie si sarcini"], "Referinte"])
    if charges:
        p.text(65, 106, "888 / 06/07/2022")
        p.text(65, 118, "Act Notarial nr. 11, din 05/07/2022 emis de Notar Doi;")
        p.row(126, x, ["C1", "Intabulare, drept de IPOTECA, Valoare:150000 LEI", "A1"])
        p.row(142, [64, 100, 560], ["", "1) BANCA INVENTATA SA"])
        p.row(158, [64, 100, 560], ["", "OBSERVATII: rang I"])
    else:
        p.text(65, 106, "NU SUNT")
    p.text(236, 190, "Anexa Nr. 1 La Partea I")
    p.text(65, 200, "Date referitoare la teren")
    xt = [64, 84, 150, 190, 250, 310, 370, 430, 560]
    p.row(205, xt, [["Nr", "Crt"], ["Categorie", "folosinta"], ["Intra", "vilan"], ["Suprafata", "(mp)"], "Tarla", "Parcela", "Nr. topo", "Observatii / Referinte"])
    p.row(232, xt, ["1", ["curti", "constructii"], "DA", acte.split("|") if acte else "1.250", "12", "A1/2", "-", ""])
    p.text(65, 275, "Date referitoare la constructii")
    xc = [64, 100, 170, 260, 330, 400, 560]
    p.row(280, xc, ["Crt", "Numar", ["Destinatie", "constructie"], "Supraf. (mp)", ["Situatie", "juridica"], "Observatii / Referinte"])
    y = p.row(307, xc, ["A1.1", "900001-C1", ["constructii de", "locuinte"], "88", ["Fara", "acte"], "S. construita la sol:88 mp"], cut=range(6) if extra else ())
    for cells, cut in extra:
        y = p.row(y, xc, cells, cut=cut)
    k = y - 333 if extra else 0
    p.text(65, 350 + k, "Lungime Segmente")
    xs = [100, 200, 300, 420]
    p.row(360 + k, xs, [["Punct", "inceput"], ["Punct", "sfarsit"], ["Lungime segment", "(m)"]])
    for i, (a, b, m) in enumerate((("1", "2", "25.0"), ("2", "3", "50.005"), ("3", "4", "25.01"), ("4", "1", "50.0"))):
        p.row(387 + k + 16 * i, xs, [a, b, m])
    p.text(65, 480 + k, "Extrasul de carte funciara generat prin sistemul informatic")
    p.text(65, 492 + k, "Data si ora generarii,")
    p.text(65, 504 + k, "05/11/2026, 10:20")
    return p.bytes()


def test_citire_completa(tmp_path):
    (tmp_path / "x.pdf").write_bytes(form())
    d = extras.read(tmp_path / "x.pdf")
    assert (d["cf"], d["uat"], d["cerere"], d["data"], d["generat"]) == ("900001", "Satu Nou", "12345", "05/11/2026", "05/11/2026, 10:20")
    assert (d["fel"], d["zona"], d["cf_vechi"]) == ("teren", "intravilan", "777") and d["adresa"].endswith("Str Teilor, Nr. 7")
    assert d["imobil"][0]["suprafata"]["mp"] == 1250 and d["imobil"][0]["obs"] == "Teren imprejmuit; gard din plasa intre pct. 1-2"
    b1, b2, b3 = d["proprietari"]
    assert (b1["cota"], b1["mod"], b1["inreg"]) == ("3/4", "Conventie", "501 / 02/03/2020") and b1["act"].startswith("Act Notarial nr. 10")
    assert [(p["nume"], p["cota"], p["detalii"]) for p in b1["persoane"]] == [("FICTIV ION", "", "casatorit"), ("FICTIV ANA", "1/2", "")]
    assert b2["act"] == b1["act"] and b2["persoane"][0]["nume"] == "INVENTAT MARIA"
    assert b3["tip"] == "notare" and b3["text"].endswith("prin HCL nr. 9 din 2021")            # înscriere ruptă între pagini
    c = d["sarcini"][0]
    assert (c["tip"], c["valoare"], c["persoane"][0]["nume"], c["observatii"]) == ("ipoteca", "150000 LEI", "BANCA INVENTATA SA", "rang I")
    assert d["teren"][0]["categorie"] == "curti constructii" and d["teren"][0]["parcela"] == "A1/2" and d["constructii"][0]["mp"] == 88
    assert len(d["segmente"]) == 4 and d["perimetru"] == pytest.approx(150.015)
    a = " ".join(d["atentie"])
    assert "150000 LEI" in a and "fără acte" in a and "urbanistice" in a and "Cotele" not in a and "contur" not in a


def test_atentionari(tmp_path):
    (tmp_path / "x.pdf").write_bytes(form(cota2="1/8", acte="Din acte: 1.300|Masurata: 1.250", charges=False))
    d = extras.read(tmp_path / "x.pdf")
    a = " ".join(d["atentie"])
    assert "7/8, nu 1/1" in a and "1.300 mp" in a and "cu 50 mp" in a and d["sarcini"] == []


@pytest.mark.parametrize("t,v", [("22.470", 22470), ("1.234.567", 1234567), ("71,2", 71.2), ("23.9", 23.9), ("700", 700), ("-", None), ("1.050,5", 1050.5)])
def test_numere(t, v):
    assert extras.number(t) == v


def test_ruta_si_excel(user, anon):
    r = user.post("/api/cf", content=form(), headers={"Content-Type": "application/pdf"})
    assert r.status_code == 200 and r.json()["cf"] == "900001"
    assert not list(DATA_DIR.glob("tmp*.pdf"))
    assert user.post("/api/cf", content=b"MZ....").status_code == 400
    p = Pdf()
    p.text(60, 60, "Un document oarecare, care nu are nicio legatura cu cartea funciara. " * 2)
    assert "nu e un extras" in user.post("/api/cf", content=p.bytes()).json()["detail"]
    assert user.post("/api/cf", content=b"%PDF-1.4\nstricat").status_code == 400
    assert anon.post("/api/cf", content=form(), headers={"X-Hub-Request": "1"}).status_code == 401
    d = r.json()
    d["proprietari"][0]["persoane"][0]["nume"] = "=HYPERLINK(1)"
    b = user.post("/api/cf/xlsx", json={"items": [d]})
    w = openpyxl.load_workbook(io.BytesIO(b.content))
    assert w["Sinteză"]["A2"].value == "900001" and w["Sinteză"]["G2"].value == 1250 and w["Laturi"].max_row == 5
    c = next(c for row in w["Proprietari"] for c in row if c.value == "=HYPERLINK(1)")
    assert c.data_type == "s" or c.quotePrefix or w["Proprietari"]["D2"].data_type != "f"
    assert user.post("/api/cf/xlsx", json={"items": [{}]}).status_code == 400


def test_extras_atasat_in_chat(user, ollama):
    a = ready(user, "extras.pdf", form())
    assert "DATE CITITE DE PROGRAM" in json.dumps(a, ensure_ascii=False)
    user.post("/api/chat", json={"model": "llama3.1:8b", "messages": [{"role": "user", "content": "Cine e proprietar?", "attachments": [{"id": a["id"]}]}]})
    sent = json.dumps(ollama.last_chat, ensure_ascii=False)
    assert "FICTIV ION" in sent and "cota actuala 3/4" in sent


def test_text_barat_inseamna_radiat(tmp_path, user):
    """Construcțiile radiate rămân în extras cu textul barat; una activă și una barată în parte nu se confundă cu ele."""
    f = tmp_path / "x.pdf"
    f.write_bytes(form(extra=((["A1.2", "900001-C2", ["constructii", "anexa"], "20", ["Cu", "acte"], "anexa"], ()), (["A1.3", "900001-C3", ["constructii", "anexa"], "30", ["Cu", "acte"], "garaj"], (3,)))))
    d = extras.read(f)
    assert [(c["numar"][-2:], c["radiat"], c["barat_partial"]) for c in d["constructii"]] == [("C1", True, False), ("C2", False, False), ("C3", False, True)]
    assert "Construcția radiată (text barat): 900001-C1." in d["atentie"] and any("în parte la 900001-C3" in a for a in d["atentie"])
    assert not any("C1 e fără acte" in a for a in d["atentie"]) and not d["teren"][0]["radiat"] and not any(e["radiat"] for e in d["proprietari"])
    t = extras.summary(d)
    assert "900001-C1: RADIATĂ" in t and "900001-C2: constructii anexa" in t
    d = user.post("/api/cf", content=f.read_bytes()).json()
    ws = openpyxl.load_workbook(io.BytesIO(user.post("/api/cf/xlsx", json={"items": [d]}).content))
    assert [r[5].value for r in ws["Construcții"].iter_rows(min_row=2)] == ["RADIATĂ; Fara acte", "Cu acte", "Cu acte"]
    assert dict(zip([c.value for c in ws["Sinteză"][1]], [c.value for c in ws["Sinteză"][2]]))["Construcții"] == 2


def test_inscrieri_radiate():
    cut = extras.Cut
    e = {"cad": "1", "nr": "A1", "obs": "", "suprafata": {"acte": None, "masurata": None, "mp": 10.0}}
    base = {"persoane": [], "teren_apartament": False, "valoare": "", "text": ""}
    d = {"imobil": [e], "teren": [], "constructii": [], "segmente": [], "fel": "", "proprietari": [{**base, "nr": "B1", "tip": "proprietate", "cota": "1/1", **extras._cut([cut("B1"), cut("x")])},
         {**base, "nr": "B2", "tip": "proprietate", "cota": "1/1", **extras._cut(["B2", "x"])}], "sarcini": [{**base, "nr": "C1", "tip": "ipoteca", "cota": "", **extras._cut([cut("C1"), cut("x"), ""])}]}
    w = extras.warnings(d)
    assert [x["nr"] for x in extras.owners(d)] == ["B2"] and w == ["Înscrieri radiate (text barat): B1, C1."]


def test_cotele_terenului_si_ale_constructiei_nu_se_aduna():
    e = {"persoane": [], "teren_apartament": False, "valoare": "", "text": "", "tip": "proprietate"}
    d = {"imobil": [{"suprafata": {"acte": None, "masurata": None, "mp": 10.0}}], "teren": [], "constructii": [], "segmente": [], "fel": "", "sarcini": [],
         "proprietari": [{**e, "nr": "B1", "cota": "1/1", "ref": "A1"}, {**e, "nr": "B2", "cota": "1/1", "ref": "A1.1"}]}
    assert extras.warnings(d) == []
    d["proprietari"][1]["cota"] = "1/2"
    assert extras.warnings(d) == ["Cotele de proprietate pentru A1.1 însumează 1/2, nu 1/1."]
    d["proprietari"] = [{**e, "nr": "B1", "cota": "1/2", "ref": "A1, A1.1"}, {**e, "nr": "B2", "cota": "1/2", "ref": "A1 A1.1"}]
    assert extras.warnings(d) == []
