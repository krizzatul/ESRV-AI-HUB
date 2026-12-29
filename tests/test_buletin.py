"""Datele din copiile de buletin; toate persoanele, seriile și CNP-urile sunt inventate."""
import pytest

from app import actualizare as act, buletin as b, cpgen, main

from .conftest import _FakeOllama
from .test_actualizare import text_pdf
from .test_atasamente import VL
from .test_cpgen import cnp


def optic(fam="POPESCUSCU", pre="ANA<MARIA", serie="XX", no="123456", n=None, end="340101", sex="F"):
    n = n or cnp("290010199999")
    birth, rest = n[1:7], n[0] + n[7:]
    two = f"{serie}{no}<{b._sum(serie + no + '<')}ROU{birth}{b._sum(birth)}{sex}{end}{b._sum(end)}{rest}0"
    return f"IDROU{fam}<<{pre}".ljust(36, "<") + "\n" + two


def card(home="Jud.CT Sat.Tuzla (Com.Tuzla)\nStr.Florilor nr.12B bl.T6 sc.A et.2 ap.10", n=None, up="", **k):
    n = n or cnp("290010199999")
    return (f"ROUMANIE ROMÂNIA\nCARTE DE IDENTITATE\nSERIA XX NR 123456\nCNP {up or n}\nNume/Nom/Last name\nPOPEȘCUȘCU\nPrenume/Prenom/First name\nANA-MARIA\nCetățenie/Nationalite/Nationality\n"
            f"Română / ROU\nLoc naștere/Lieu de naissance/Place of birth\nJud.AB Orș.Abrud\nDomiciliu/Adresse/Address\n{home}\nEmisă de/Delivree par/Issued by\nSPCLEP Mangalia\n"
            f"Valabilitate/Validite/Validity\n01.01.24-01.01.2034\n" + optic(n=n, **k))


def test_buletinul_clasic():
    r = b.recognise([card()], "Ana Maria Popeșcușcu")
    assert {k: r[k] for k in b.FIELDS} == {"familie": "Popeșcușcu", "prenume": "Ana-Maria", "cnp": cnp("290010199999"), "serie": "XX", "nrci": "123456", "loc": "Tuzla (jud. Constanta)",
                                          "tip_strada": "STR", "strada": "Florilor", "numar": "12B", "bloc": "T6", "scara": "A", "etaj": "2", "ap": "10"}
    assert r["semne"] == [] and r["expira"] == "2034-01-01" and b.complete(r)


@pytest.mark.parametrize("home,want", [
    ("Mun.București Sec.2\nBd.Unirii nr.1 et.P", {"loc": "Bucuresti Sectorul 2", "tip_strada": "BDUL", "strada": "Unirii", "numar": "1", "etaj": "P"}),
    ("Jud.CT Mun.Constanţa\nAle.Argeş nr.2", {"loc": "Constanta (jud. Constanta)", "tip_strada": "AL", "strada": "Argeș", "numar": "2"}),
    ("Jud.CT Sat.Tuzla (Com.Tuzla) nr.45", {"loc": "Tuzla (jud. Constanta)", "numar": "45"}),
    ("Jud.CT Sat.Inexistent (Com.Nicăieri)\nStr.X nr.1", {"tip_strada": "STR", "strada": "X", "numar": "1"}), ("", {})])
def test_domiciliul(home, want):
    assert b.address(card(home)) == want


def test_etichetele_amestecate_cu_valorile():
    t = "Loc naștere/Lieu de naissance\nDomiciliu/Adresse/Address\nJud.AB Orș.Abrud\n| Mun.București Sec.2\nEmisă de/Delivree par/issued by\n“ Str.Florilor nr.12\nValabilitate/Validite\n999 (C) B\nS.P.C.E.P. Sector 2"
    assert b.address(t) == {"loc": "Bucuresti Sectorul 2", "tip_strada": "STR", "strada": "Florilor", "numar": "12"}
    assert b.address("Loc naștere\nJud.AB Orș.Abrud\nDomiciliu/Adresse/Address\n") == {}          # nu se ia localitatea de naștere
    assert b.address("Loc naștere\nN\nDomiciliu/Adresse/Address\nJud.IS Mun.Iași\n„Jud,CT Szt Tu\nStr.Florilor nr.3") == {}      # rândul cu domiciliul nu s-a citit
    assert b.address("Loc naștere\nRepublica Moldova\nDomiciliu/Adresse/Address\nJud.IS Mun.Iași\nStr.Florilor nr.3")["loc"] == "Iasi (jud. Iasi)"


def test_ro_cei_reader():
    n = cnp("190010199999")
    r = b.recognise([f"Nume de familie: POPEȘCUȘCU\nPrenume: ION\nCetățenie: ROU\nSex: M\nCNP: {n}\nNumăr document: XX1234567\nLoc naștere: Jud.CT Mun.Constanța\nDomiciliu: Jud.CT Sat.Tuzla (Com.Tuzla) Str.Florilor nr.41\nEmis de: MAI"], "Popeșcușcu Ion")
    assert (r["familie"], r["prenume"], r["cnp"], r["serie"], r["nrci"], r["loc"], r["strada"], r["numar"]) == ("Popeșcușcu", "Ion", n, "XX", "1234567", "Tuzla (jud. Constanta)", "Florilor", "41")


def test_ce_nu_trece_de_cifrele_de_control_ramane_gol():
    good = cnp("290010199999")
    other = cnp("290010199998")
    r = b.recognise([card(up=other)], "Popeșcușcu Ana Maria")
    assert r["cnp"] == "" and "CNP-ul de sus" in r["semne"][0]                    # două CNP-uri valide, diferite
    assert b.recognise([card(up=good[:-1] + str((int(good[-1]) + 1) % 10))])["cnp"] == good
    bad = card().replace("XX123456<", "XX123457<")
    r = b.recognise([bad])
    assert r["nrci"] == "123456" and any("verificate" in s for s in r["semne"])   # rămâne cel de sus, cu atenționare
    assert any("expirat" in s for s in b.recognise([card(end="200101")])["semne"])
    assert any("numele fișierului" in s for s in b.recognise([card()], "Altcineva Dan")["semne"])
    assert not any(b.recognise([""], "X Y")[k] for k in b.FIELDS)


def test_numele_fara_diacritice_se_ia_din_numele_fisierului():
    r = b.recognise([optic(fam="POPESCUSCU", pre="ANA<MARIA")], "Ana Maria Popeșcușcu")
    assert (r["familie"], r["prenume"]) == ("Popeșcușcu", "Ana Maria")


def test_potrivirea_cu_proprietarii():
    c = {"nume": "CI A.pdf", "persoana": "Popeșcușcu Ana Maria", "stare": "citit", **b.recognise([card()])}
    empty = dict.fromkeys(b.FIELDS, "") | {"fizica": True}
    people = [empty | {"nume": "POPEŞCUŞCU ANA-MARIA", "familie": "Popeșcușcu", "prenume": "Ana-Maria", "strada": "", "tip_strada": "STR", "cnp": ""}, empty | {"nume": "ALTUL DAN", "familie": "Altul", "prenume": "Dan"}]
    r = b.fill(people, [c, {**c, "nume": "CI B.pdf", "familie": "Nimeni", "prenume": "Ion"}])
    got, free = r["persoane"], r["libere"]
    assert got[0]["cnp"] == c["cnp"] and got[0]["strada"] == "Florilor" and got[1] == people[1] and free == ["CI B.pdf"]
    typed = b.fill([people[0] | {"cnp": "scris de om"}], [c])["persoane"][0]
    assert typed["cnp"] == "scris de om" and b.differences(typed, c) == (["CNP-ul"], [])
    assert b.differences(got[0] | {"numar": "12A"}, c) == ([], ["numărul străzii"])
    assert b.match([people[0]], [c, {**c, "nume": "copie.pdf"}]) == ({}, {0: [0], 1: [0]})                 # două acte la fel: nu se ghicește


def test_fisierele_din_folder():
    t = act.tree([{"path": f"L/{x}", "size": 1} for x in ("Documente/CI Popeșcușcu Ana.pdf", "Documente/Memoriu.docx", "Documente/Cifre.pdf", "Dosar/CI Altul Dan.pdf", "Planuri/PAD.dwg", "CP/a.cpxml", "Masuratori/GPS/a.rw5")])
    assert [c["path"] for c in act.choose(t) if c["rol"] == "ci"] == ["L/Documente/CI Popeșcușcu Ana.pdf"]


def test_buletinul_scanat_prin_server(user, ollama, tmp_path, monkeypatch, caplog):
    p = tmp_path / "a.pdf"
    text_pdf(p, [[]])
    r = main._read_act(p, "CI Popeșcușcu Ana Maria.pdf", "ci")
    assert (r["tip"], r["stare"], r["persoana"], len(r["pagini"]), r["cnp"]) == ("ci", "scanat", "Popeșcușcu Ana Maria", 1, "")
    monkeypatch.setattr(_FakeOllama, "extra", [VL])
    monkeypatch.setattr(_FakeOllama, "page_text", card())
    a = user.post("/api/actualizare/buletin", json={"pagina": r["pagini"][0], "texte": [], "persoana": r["persoana"]}).json()
    assert a["gata"] and a["cnp"] == cnp("290010199999") and a["cnp"] not in caplog.text
    d = user.post("/api/actualizare/persoane", json={"persoane": [{"familie": "Popescuscu", "prenume": "Ana Maria", "fizica": True}], "buletine": [{**r, **a, "pagini": None}]}).json()
    assert d["persoane"][0]["nrci"] == "123456" and d["libere"] == []
    assert user.post("/api/actualizare/buletin", json={}).status_code == 400 and user.post("/api/actualizare/persoane", json={"persoane": 1}).status_code == 400
    assert main._read_act(p, "alt nume.pdf", "ci")["tip"] == "eroare"


def test_rutele_cer_autentificare(anon):
    for x in ("buletin", "persoane"):
        assert anon.post(f"/api/actualizare/{x}", json={}, headers={"x-hub-request": "1"}).status_code == 401


def test_strada_goala_nu_are_fel():
    from .test_cpgen import FULL, person
    d = {**dict.fromkeys(("mp", "mp_acte"), 1), **FULL, "sirsup": "1", "siruta": "1", "adresa": "Loc. X", "intravilan": True, "constructii": [], "teren": [{"x": 0, "y": 0}], "persoane": [person(strada="", tip_strada="STR") | {"sirsup": "1", "siruta": "1"}], "acte": []}
    assert b"<STREETTYPE />" in cpgen.cpxml(d)


def test_decuparea_nu_taie_domiciliul():
    """0.19.1: în fișa RO CEI Reader un singur rând trece mult în dreapta; marginile foii și liniile trase nu lărgesc decuparea."""
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.load_default(60)

    def sheet(edge):
        pic = Image.new("RGB", (2500, 3500), "white")
        d = ImageDraw.Draw(pic)
        for i in range(12):
            d.text((250, 400 + 110 * i), "Nume de familie:   EXEMPLU", fill="black", font=font)
        d.text((250, 400 + 110 * 12), "Domiciliu:   Mun.Exemplu Sec.1 Str.Foarte Lunga nr.21", fill="black", font=font)
        end = pic.convert("L").point(lambda v: 255 * (v < 128)).getbbox()
        if edge:
            d.line((60, 100, 2440, 100, 2440, 3440), fill="black", width=12)
            d.rectangle((0, 0, 14, 3500), fill="black")
        return pic, end
    (plain, (x0, y0, x1, y1)), (framed, _) = sheet(False), sheet(True)
    a, c = b._card(plain), b._card(framed)
    m = 3500 // 60
    assert x1 - x0 + m <= a.width <= x1 - x0 + 2 * m + 60 and y1 - y0 + m <= a.height <= y1 - y0 + 2 * m + 60
    assert abs(a.width - c.width) <= 40 and abs(a.height - c.height) <= 40


def test_fisa_scrisa_ca_tabel():
    r = b.recognise(["<table><tr><td>Nume de familie:</td><td>EXEMPLU</td></tr>\n<tr><td>Domiciliu:</td><td>Mun.București Sec.1 Str.Exemplului nr.8</td></tr></table>"])
    assert (r["loc"], r["tip_strada"], r["strada"], r["numar"]) == ("Bucuresti Sectorul 1", "STR", "Exemplului", "8")


def _mrz(no, birth, sex, end, name, cnp=""):
    k = b._sum
    return f"IDROU{no}{k(no)}{(cnp or '').ljust(15, '<')}\n{birth}{k(birth)}{sex}{end}{k(end)}ROU<<<<<<<<<<<5\n{name.ljust(30, '<')}"


def test_cele_trei_feluri_de_buletine():
    """Adresa e pe față (tipul vechi), pe verso (cardul nou simplu) sau pe fișa atașată (cardul electronic)."""
    cnp = next("280010142001" + str(k) for k in range(10) if cpgen.cnp_ok("280010142001" + str(k)))
    front = f"ROMÂNIA CARTE DE IDENTITATE\nNume /Surname\nEXEMPLU\nPrenume / Given names\nANA-MARIA\nData nașterii / Date of birth\n01 01 1980\nCNP / PIN\n{cnp}\nNr. document / Document no.   Data expirării / Date of expiry\nCI1234567   01 12 2035\n"
    back = "Data emiterii / Date of issue\n02 12 2025\nAutoritatea emitentă / Issuing authority\nSPCEP S6 compart. nr.1\n"
    home = "Domiciliu / Address\nMun.București Sec.6\nȘos.Exemplului nr.12-14 bl.C7\nsc.3 et.2 ap.50\n00012345\n"
    want = {"familie": "Exemplu", "prenume": "Ana-Maria", "cnp": cnp, "serie": "CI", "nrci": "1234567", "loc": "Bucuresti Sectorul 6", "tip_strada": "SOS", "strada": "Exemplului", "numar": "12-14", "bloc": "C7", "scara": "3", "etaj": "2", "ap": "50"}
    r = b.recognise([front + back + home + _mrz("CI1234567", "800101", "F", "351201", "EXEMPLU<<ANA<MARIA")], "Exemplu Ana Maria")
    assert {k: r[k] for k in want} == want and r["semne"] == [] and r["expira"] == "2035-12-01" and b.complete(r)
    r = b.recognise([front + back + home], "Exemplu Ana Maria")                      # fără rândurile optice se citește tot, dar se spune că nu e verificat
    assert {k: r[k] for k in want} == want and any("nu au putut fi verificate" in x for x in r["semne"])
    r = b.recognise([front + back + _mrz("CI1234567", "800101", "F", "351201", "EXEMPLU<<ANA<MARIA", cnp)], "Exemplu Ana Maria")
    assert r["cnp"] == cnp and not r["loc"] and not b.complete(r)                       # adresa e pe pagina a doua, deci se citește și ea
    r = b.recognise([front.replace(cnp, f"{cnp} 2800101420999")], "Exemplu Ana Maria")
    assert r["cnp"] == cnp
