"""0.19.0: mai multe carnete de stație totală, numerele din PAD, stații fără carnet GPS, acte și buletine în formatele noi. Toate datele sunt inventate."""
import math
import re

import ezdxf
import pytest

from app import acte, buletin, carnete, cpgen, fiscal
from app import actualizare as act

from .test_actualizare import E0, N0, body, dxf, extras, files, form  # noqa: F401, F811
from .test_carnete import log


def book(job, day, stations):
    """stations: [(stația, (n, e), orientarea, (n, e), [(punct, n, e, cod)])]; vizele au unghiuri și distanțe adevărate."""
    out = ["N6+        v1", f"JOB     A:\\{job}.SMD,", "UNITS   M,G", f"DATE    {day}  09:00:00"]

    def xyz(n, e):
        return f"XYZ     {E0 + e:.3f},{N0 + n:.3f},10.000"
    for st, a, bs, b, shots in stations:
        out += [f"STN     {st},1.500,ST", xyz(*a), f"BS      {bs},1.500,ST", xyz(*b)]
        for p, n, e, cod in [(bs, *b, "ST"), *shots]:
            hz = math.atan2(e - a[1], n - a[0]) * 200 / math.pi % 400
            out += [f"SS      {p},1.500,{cod}", f"SD      {hz:.6f},100.0000,{math.hypot(n - a[0], e - a[1]):.4f}", xyz(n, e)]
    return "\r\n".join(out) + "\r\n"


def ts(tmp_path, name, *a):
    (tmp_path / name).write_bytes(book(*a).encode())
    return act.read(tmp_path / name, name, "ts")


OLD = ("TZ010224", "2024-02-01", [("S1", (-5, -5), "S2", (-5, 40), [("S3", 25, -5, "ST"), ("1", 0, 0, "LIM"), ("2", 0, 30, "LIM")]), ("S3", (25, -5), "S1", (-5, -5), [("3", 20, 30, "LIM")])])
NEW = ("TZ030326_2", "2026-03-03", [("S1", (-8, 10), "S2", (28, 10), [("1", 5, 5, "C"), ("2", 5, 15, "C")]), ("S2", (28, 10), "S1", (-8, 10), [("3", 15, 15, "C"), ("4", 15, 5, "C"), ("5", 20, 0, "LIM")])])
PAD = [("S1", -8, 10), ("S2", 28, 10), ("S3", 25, -5), ("1", 5, 5), ("2", 5, 15), ("3", 15, 15), ("4", 15, 5), ("5", 20, 0), ("6", 0, 0), ("7", 0, 30), ("8", 20, 30)]      # întâi carnetul nou, apoi cel vechi


@pytest.fixture
def books(tmp_path):
    return ts(tmp_path, "a_600.txt", *OLD), ts(tmp_path, "b_600.txt", *NEW)


def work(tmp_path, *more, pad=PAD):
    plan = {**dxf(tmp_path / "pad.dxf"), "rol": "pad", "nume": "PAD.dwg", "puncte": [{"n": n, "x": N0 + a, "y": E0 + b} for n, a, b in pad]}
    return [extras(), plan, *more]


# ------------------------------------------------------------ carnetele
def test_numerele_sunt_cele_din_pad(tmp_path, books, monkeypatch):
    monkeypatch.setattr(act.extras, "owners", lambda d: d["proprietari"])
    for order in (books, books[::-1]):
        d = act._pick(work(tmp_path, *order))
        assert [p["n"] for p in d["puncte"]] == ["S1", "S2", "S3", "S1-2", "S2-2", *"12345678"] and not d["dublate"]
        assert [f["job"] for f in d["carnete_ts"]] == ["TZ010224", "TZ030326_2"]
        at = {p["n"]: (round(p["x"] - N0), round(p["y"] - E0)) for p in d["puncte"]}
        assert all(at[n] == (a, b) for n, a, b in PAD) and at["S1-2"] == (-5, -5) and at["S2-2"] == (-5, 40)
    got = work(tmp_path, *books)
    p = form(got, verificat=True)
    assert p["job_ts"] == "TZ010224; TZ030326_2" and p["data_ts"] == "01.02.2024; 03.03.2026"
    assert p["statii"].startswith("În data de 01.02.2024 s-a staționat în punctul de stație S1-2 cu orientarea pe S2-2, de unde s-au radiat punctul de stație S3 și o parte din")
    assert "S-a trecut în punctul de stație S3 cu orientarea pe S1-2, de unde s-au radiat alte puncte de detaliu. În data de 03.03.2026 s-a staționat în punctul de stație S1 cu orientarea pe S2" in p["statii"]
    assert p["statii"].count("restul punctelor") == 1 and p["statii"].endswith("restul punctelor de detaliu.")
    d = act.build(got, p)
    r = {x["titlu"]: x["text"] for x in act.check(d)}
    assert "„TZ010224” au alte nume în inventar și în memoriu: S1 e S1-2, S2 e S2-2, 1–3 sunt 6–8." in r["Numerotarea din PAD"]
    assert "Vizele recalculate" in r and "0 mm" in r["Vizele recalculate"] and not any(k.startswith("Viza de control") for k in r)
    m = body(act.memoriu(d))
    assert "„TZ010224” din 01.02.2024; „TZ030326_2” din 03.03.2026" in m
    raw = body(act.carnet(d, "ts"))                                # carnetele rămân ca în teren, amândouă
    assert raw.index("TZ010224") < raw.index("TZ030326_2") and "S1-2" not in raw


def test_fara_pad_numerotarea_continua(books):
    d = act._pick([*books])
    assert [p["n"] for p in d["puncte"]] == ["S1", "S2", "S3", "S1-2", "S2-2", *"12345678"]
    assert [round(p["x"] - N0) for p in d["puncte"]][5:] == [0, 0, 20, 5, 5, 15, 15, 20] and not d["dublate"]
    assert carnete.runs(d["redenumite"][0]["nume"]) == "S1 e S1-2, S2 e S2-2, 1–5 sunt 4–8"
    one = act._pick([books[0]])
    assert [p["n"] for p in one["puncte"] if p["n"].isdigit()] == ["1", "2", "3"] and not one["redenumite"] and one["ts"] is books[0]
    assert len(act._pick([books[0], {**books[0], "nume": "copie"}])["carnete_ts"]) == 1


def test_numere_din_pad_care_nu_ajuta(tmp_path, books):
    twice = [*PAD[:3], ("1", 5, 5), ("1", 0, 0)]                   # același număr la două puncte: PAD-ul nu poate da numerotarea
    assert act._pick(work(tmp_path, *books, pad=twice))["din_pad"] is False
    far = [(n, a + 500, b) for n, a, b in PAD]
    assert act._pick(work(tmp_path, *books, pad=far))["din_pad"] is False
    same = [("1", 5, 5), ("2", 5, 5), ("3", 15, 15)]               # două puncte în același loc rămân două
    l = [{"tip": "ts", "job": "X", "data": "", "puncte": [{"n": n, "x": N0 + a, "y": E0 + b, "z": 1.0, "cod": ""} for n, a, b in same], "statii": [], "vize": [], "linii": ["x"]}]
    pad = [{"n": n, "x": N0 + a, "y": E0 + b} for n, a, b in (("11", 5, 5), ("12", 5, 5), ("13", 15, 15))]
    assert [p["n"] for p in carnete.rename(l, [], pad)[0][0]["puncte"]] == ["11", "12", "13"]


def test_carnetul_gps_al_altei_masuratori(tmp_path, books, monkeypatch):
    monkeypatch.setattr(act.extras, "owners", lambda d: d["proprietari"])
    old = log(tmp_path, "g.rw5", "TZ05062023", "06-05-2023", [("S1", -2, 60), ("S2", -20, 70)])
    got = work(tmp_path, *books, old)
    got.append({"tip": "dosar", "nume": "x", "lista": [{"path": "Masuratori/GPS/g.rw5", "rel": "Masuratori/GPS/g.rw5", "size": 1, "data": ""}]})
    p = form(got)
    d = act.build(got, p)
    assert d["gps"] is None and p["are_gps"] and p["job_gps"] == "" and "GPSS1" not in {q["n"] for q in d["puncte"]}
    r = {x["titlu"]: x["text"] for x in act.check(d)}
    assert "Nu intră în dosar" in r["Carnetul GPS „TZ05062023”"] and r["Stații fără carnet GPS"].startswith("S1, S2, S1-2 și S2-2 au coordonate") and "Masuratori/GPS" not in r
    m = body(act.memoriu(d))
    gps, tot = m.split("Puncte de stație determinate GPS")[1].split("Puncte de stație determinate cu stația totală")
    assert all(f"\n{s}\n" in gps for s in ("S1", "S2", "S1-2", "S2-2")) and "\nS3\n" in tot.split("În data")[0] and "JOB GPS" not in m
    used = log(tmp_path, "h.rw5", "TZ030326", "03-03-2026", [("S1", -8, 10.01), ("S2", 28, 10)])      # carnetul care se potrivește rămâne
    got = work(tmp_path, *books, old, used)
    d = act.build(got, form(got))
    assert [f["job"] for f in d["carnete"]] == ["TZ030326"] and [f["job"] for f in d["gps_strain"]] == ["TZ05062023"]


@pytest.mark.parametrize("job, day", [("TZ251226", "2026-12-25"), ("TZ251226-1", "2026-12-25"), ("TZ150827_2", "2027-08-15"), ("TZ09072021", "2021-07-09"), ("PUZ A99", None), ("TZ993326", None)])
def test_data_din_numele_lucrarii(job, day):
    assert (carnete.named_day(job).isoformat() if carnete.named_day(job) else None) == day


def test_data_gps_corecta_nu_se_inlocuieste(tmp_path, files):  # noqa: F811
    rest = [f for f in files if f["tip"] != "gps"]
    good, bad = log(tmp_path, "g.rw5", "TZ05062023", "06-05-2023", [("S1", -5, -5)]), log(tmp_path, "h.rw5", "JOB", "01-01-2001", [("S1", -5, -5)])
    t = next(f for f in files if f["tip"] == "ts")
    assert act.propose([*rest, good])["data_gps"] == "05.06.2023" and act.propose([*rest, bad])["data_gps"] == t["data"]


def test_orientarea_scrisa_cu_numele_statiei(tmp_path):
    text = book("T", "2026-03-03", NEW[2]).replace("SS      S2,1.500,ST", "SS      S1,1.500,ST", 1)
    (tmp_path / "x.txt").write_bytes(text.encode())
    f = act.read(tmp_path / "x.txt", "x.txt", "ts")
    assert f["vize"][0]["st"] == "S1" and f["vize"][0]["n"] == "S2" and [p["n"] for p in f["puncte"]].count("S1") == 1


def test_punctele_din_pad():
    doc = ezdxf.new("R2004")
    doc.layers.add("Masuratori")
    cpgen._points(doc, [{"n": "S1", "x": N0, "y": E0, "z": 1.0, "cod": "ST"}])
    doc.modelspace().add_blockref("Point", (E0, N0), dxfattribs={"layer": "0_pnt_symbols"}).add_attrib("NOPNT", "9", (E0, N0))      # colțul terenului, nu punct măsurat
    assert cpgen.measured(doc) == [{"n": "S1", "x": N0, "y": E0}]


# ------------------------------------------------------------ suprafața și împrejmuirea
def test_suprafata_deja_in_cartea_funciara():
    d = {"mp": 600.2, "mp_acte": 640.0, "ex": {"imobil": [{"suprafata": {"acte": 640.0, "masurata": 600.0}}]}}
    assert not act.new_area(d)
    assert act.new_area({**d, "mp": 602.0}) and act.new_area({**d, "ex": {"imobil": [{"suprafata": {"mp": 640.0}}]}}) and act.new_area({**d, "ex": None})
    assert not act.new_area({**d, "mp_acte": None, "ex": None})


@pytest.mark.parametrize("note, corners, out", [
    ("Intre pct. 1-2-3 si 4-5-6-1 gard din plasa iar intre pct. 3-4 gard de lemn.", 6, "împrejmuit pe toate laturile"),
    ("Intre pct. 1-2-3 si 4-5-6-1 gard din plasa iar intre pct. 3-4 gard de lemn.", 7, ""),
    ("Intre pct. 1-2 gard metalic, pct. 2-3-4 limita drumului iar intre pct. 4-1 gard din plasa.", 4, "împrejmuit parțial"),
    ("Intre pct. 1-2 gard metalic, pct. 2-3-4-1 fara gard.", 4, "împrejmuit parțial"),
    ("Intre pct. 1-3 gard metalic.", 4, ""), ("Intre pct. 1-2-3-4-1 limita cladirii.", 4, ""), ("Pct. 1-2-3-1 zid.", 3, "împrejmuit pe toate laturile")])
def test_imprejmuirea_pe_laturi(note, corners, out):
    assert act._fence(note, corners) == out


# ------------------------------------------------------------ actele
HEAD = "ROMÂNIA\nJUDEȚUL TEST\nCOMUNA TUZLA\n"


def itl(an, mp, val, more=""):
    return (HEAD + "Anexa nr. 11\nCERTIFICAT DE ATESTARE FISCALĂ PENTRU PERSOANE FIZICE\nCladiri din care:\nImpozit Cladiri DETALII: Adresa:jud. TEST, An cladire: " + f"{an} , Suprafață: , Clădiri cu pereți din beton {mp} mp , "
            f"Suprafață construită desfășurată(total): {mp} (din care utilă: 36,20) , TOTAL valoarea impozabilă:{val} lei .\n{more}Terenuri din care:\nTerenuri Intravilan DETALII: TOTAL valoarea impozabilă:9.000,00 lei\nTermenul de valabilitate: 30 de zile de la data emiterii")


def test_certificatul_fiscal_itl():
    r = acte.recognise([itl(2021, "48,00", "61.204,37")])
    assert r["emitent"] == "Primăria Loc. Tuzla" and r["impozit"] == ["61.204,37"] and r["valabil"] == 30
    assert r["cladiri"] == [{"an": "2021", "mp": 48.0, "val": "61.204,37"}]
    two = acte.recognise([itl(2021, "48,00", "61.204,37", "Impozit Cladiri DETALII: An cladire: 2024 , desfășurată(total): 80,5 , TOTAL valoarea impozabilă:90.000,00 lei\n")])
    assert two["impozit"] == ["61.204,37", "90.000,00"] and [c["an"] for c in two["cladiri"]] == ["2021", "2024"]
    assert acte.recognise([HEAD + "AUTORIZAȚIE DE CONSTRUIRE\nNr. 5 din 1 mai 2024"])["emitent"] == "Primăria Loc. Tuzla"
    assert acte.recognise([HEAD.replace("TUZLA", "INEXISTENTA") + "AUTORIZAȚIE DE CONSTRUIRE\nNr. 5"])["emitent"] == ""


def test_valoarea_ajunge_la_cladirea_ei():
    a, b = ({"cladiri": acte.recognise([itl(*x)])["cladiri"]} for x in ((2021, "48,00", "61.204,37"), (2024, "80,50", "90.000,00")))
    blds = [{"nr": 1, "mp": 49.8, "mentiuni": "edificată în anul 2021"}, {"nr": 2, "mp": 80.4, "mentiuni": "edificată în anul 2024"}]
    assert fiscal.assign(blds, [a, b]) == {1: "61.204,37", 2: "90.000,00"} == fiscal.assign(blds, [b, a, a])
    assert fiscal.assign([{**blds[0], "mentiuni": ""}, blds[1]], [a, b]) == {2: "90.000,00"}                      # nici anul, nici suprafața nu o leagă
    assert fiscal.assign([blds[0], {**blds[1], "mentiuni": "edificată în anul 2021"}], [a, b]) == {}              # două clădiri din același an
    assert fiscal.assign(blds, [{"impozit": ["1"]}]) == {}


def test_ruta_actelor_cu_mai_multe_cladiri(user):
    a = {"tip": "act", "nr": "7", "data": "01.12.2026", **acte.recognise([itl(2021, "48,00", "61.204,37")])}
    d = {"randuri": ["Act nr. 7 din 01.12.2026"], "acte": [a], "constructii": [{"nr": "1", "mp": "49.8", "mentiuni": "edificată în anul 2021"}, {"nr": "2", "mp": "80", "mentiuni": "2024"}]}
    r = user.post("/api/actualizare/acte", json=d)
    assert r.status_code == 200 and r.json()["impozite"] == {"1": "61.204,37"}
    for bad in ("x", [1], [{"nr": "1", "mp": "abc"}], [{}] * 101):
        assert user.post("/api/actualizare/acte", json={**d, "constructii": bad}).status_code == 400


def test_date_gresite_si_termene(files):  # noqa: F811
    assert acte.recognise(["CERTIFICAT de atestare a edificării construcției\nproces - verbal nr. 6 din 05.12.04.2024"])["date_rele"] == ["05.12.04.2024"]
    assert "date_rele" not in acte.recognise(["AUTORIZAȚIE DE CONSTRUIRE\nNr. 6 din 12.04.2024, tel. 0200.000.000"])
    a = {"tip": "act", "nr": "7", "data": "01.12.2026", "fel": "Certificat de atestare fiscală", "emitent": "", "impozit": [], "valabil": 30, "date_rele": ["05.12.04.2024"]}

    def said(day):
        return {x["titlu"]: x["text"] for x in act.check(act.build([*files, a], form([*files, a], data=day)))}
    r = said("02.01.2027")
    assert "nr. 7 din 01.12.2026 e valabil 30 de zile, până la 31.12.2026." in r["Certificate ieșite din termen"] and "„05.12.04.2024”" in r["Dată scrisă greșit în acte"]
    assert "Certificate ieșite din termen" not in said("31.12.2026")


def test_auditorul_energetic():
    t = "CERTIFICAT DE PERFORMANTA ENERGETICA\nelaborat in conformitate cu Metodologia\nAuditor energetic\n"
    assert acte.recognise([t + "123_27.01.2025_EXEMPLU_V._ANDREI_CA_01234_55_CPE"])["emitent"] == "Auditor energetic Exemplu V. Andrei"
    assert acte.recognise([t])["emitent"] == ""


# ------------------------------------------------------------ buletinul nou
def test_cardul_nou_cu_doua_fete():
    cnp = "1800101420015"
    cnp = next(cnp[:12] + str(k) for k in range(10) if cpgen.cnp_ok(cnp[:12] + str(k)))
    front = "ROMÂNIA CARTE DE IDENTITATE\nNume /Surname\nEXEMPLU\nPrenume / Given names\nANA-MARIA\nNr. document / Document no.\nMB1234567"
    k = buletin._sum
    back = f"IDROUMB1234567{k('MB1234567')}{cnp}<<\n800101{k('800101')}F351201{k('351201')}ROU<<<<<<<<<<<5\nEXEMPLU<<ANA<MARIA<<<<<<<<<<<"
    r = buletin.recognise([front, "Nume de familie: EXEMPLU\nPrenume: ANA-MARIA\nNumăr document: MB1234567"], "Exemplu Ana Maria")
    assert (r["familie"], r["prenume"], r["nrci"]) == ("Exemplu", "Ana Maria", "1234567") and r["semne"]
    r = buletin.recognise([front + "\n" + back], "Exemplu Ana Maria")
    assert (r["familie"], r["prenume"], r["serie"], r["nrci"], r["cnp"], r["expira"], r["semne"]) == ("Exemplu", "Ana Maria", "MB", "1234567", cnp, "2035-12-01", [])
    bad = buletin.mrz(back.replace("MB1234567", "MB1234568", 1))
    assert "nrci" not in bad and re.fullmatch(r"\d{13}", bad["cnp"])
