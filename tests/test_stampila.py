"""0.18.0: ștampila cu semnătura pe memoriu și pe carnete. Imaginea din teste e un cerc desenat aici."""
import io
import re
import zipfile

import pytest
from PIL import Image, ImageDraw

from app import actualizare as act
from app import stampila, word

from .test_actualizare import body, files, form  # noqa: F401


def picture(size=(300, 280), kind="PNG", mode="RGBA") -> bytes:
    im = Image.new(mode, size, (255, 255, 255, 0) if mode == "RGBA" else "white")
    ImageDraw.Draw(im).ellipse((5, 5, size[0] - 5, size[1] - 5), outline="blue", width=6)
    f = io.BytesIO()
    im.save(f, kind)
    return f.getvalue()


@pytest.fixture(autouse=True)
def clean():
    stampila.remove()
    yield
    stampila.remove()


def part(docx: bytes, name: str) -> str:
    return zipfile.ZipFile(io.BytesIO(docx)).read(name).decode()


def stamped(docx: bytes) -> bool:
    return "word/media/stampila.png" in zipfile.ZipFile(io.BytesIO(docx)).namelist()


# ------------------------------------------------------------ documentele
def test_stampila_pe_fiecare_pagina(files):
    d, png = act.build(files, form(files)), picture()
    for b in (act.memoriu(d, png), act.carnet(d, "gps", png), act.carnet(d, "ts", png)):
        z = zipfile.ZipFile(io.BytesIO(b))
        assert z.testzip() is None and z.read("word/media/stampila.png") == png
        foot, doc = part(b, "word/footer1.xml"), part(b, "word/document.xml")
        assert 'behindDoc="1"' in foot and 'r:embed="rId1"' in foot and "media/stampila.png" in part(b, "word/_rels/footer1.xml.rels")
        assert doc.count("<w:sectPr>") == doc.count("<w:footerReference") and 'w:footer="0"' in doc      # și pe pagina cu două coloane; textul nu se scurtează
        assert 'Extension="png"' in part(b, "[Content_Types].xml") and "footer1.xml" in part(b, "word/_rels/document.xml.rels")
        cx, cy = map(int, re.search(r'<wp:extent cx="(\d+)" cy="(\d+)"', foot).groups())
        assert cx == 1444755 and abs(cx / cy - 300 / 280) < 0.001                      # 4 cm, nedeformată
    assert not stamped(act.memoriu(d)) and "footerReference" not in part(act.carnet(d, "gps"), "word/document.xml")
    b = act.inventare(d, png)
    foot = part(b, "word/footer1.xml")
    assert stamped(b) and "Stereografic 1970" in foot and foot.count("<w:drawing>") == 1
    top, height = int(re.search(r'relativeFrom="page"><wp:posOffset>(\d+)</wp:posOffset></wp:positionV>', foot)[1]), int(re.search(r'cy="(\d+)"', foot)[1])
    line = 29.7 - 0.8 - 0.55                                      # aici începe rândul din subsol
    assert 'w:footer="454"' in part(b, "word/document.xml") and (top + height) / 360000 <= line + 0.1
    assert not stamped(act.inventare(d)) and "drawing" not in part(act.inventare(d), "word/footer1.xml")


def test_subsolul_cu_text_ramane(files):
    w = word.Doc(footer="Text", stamp=picture())
    w.p("x")
    foot = part(w.save(), "word/footer1.xml")
    assert "Text" in foot and "<w:drawing>" in foot


def test_semnatura_sta_jos_cu_ultimul_rand(files):
    d = act.build(files, form(files, data="03.11.2026", executant="PFA Ionescu Gabriel Mihai"))
    b = act.memoriu(d)
    doc = part(b, "word/document.xml")
    p = re.findall(r"<w:p>.*?</w:p>", doc, re.S)
    text = ["".join(re.findall(r"<w:t [^>]*>([^<]*)</w:t>", x)) for x in p]
    assert text[-4:] == ["Data întocmirii:Executant,", "03 Noiembrie 2026Ing. Ionescu Gabriel Mihai", "Aut. Seria RO-B-F Nr. 2146", "Carnet măsurători GPS."]
    pins = [re.search(r"<w:framePr [^>]*/>", x) for x in p]
    assert [bool(x) for x in pins[-4:]] == [True, True, True, False] and not any(pins[:-4])
    assert len({x[0] for x in pins[-4:-1]}) == 1 and 'w:vAnchor="page"' in pins[-2][0]      # aceeași poziție, deci un singur bloc
    assert re.search(r"<w:i/>.*?Aut\. Seria", p[-2], re.S) and 'w:ascii="Times New Roman"' in part(b, "word/styles.xml")


def test_ordinea_elementelor_din_paragraf():
    """Word refuză documentul dacă proprietățile paragrafului nu sunt în ordinea din standard."""
    w = word.Doc()
    w.p("x", num="-", tabs=(("left", 2),), pin=20, page=True, keep=True, align="center", rule=True)
    pr = re.search(r"<w:pPr>(.*?)</w:pPr>", w.body[0], re.S)[1]
    order = ["w:keepNext", "w:pageBreakBefore", "w:framePr", "w:numPr", "w:pBdr", "w:tabs", "w:spacing", "w:ind", "w:jc"]
    at = [pr.index(f"<{k}") for k in order]
    assert at == sorted(at)


def test_varianta_provizorie_ramane_nestampilata(files, monkeypatch):
    d, png = act.build(files, form(files)), picture()

    def got(stop):
        monkeypatch.setattr(act, "drafts", lambda d, r: stop)
        z = zipfile.ZipFile(io.BytesIO(act.archive(d, [], png)))
        return {n.rsplit("/", 1)[-1]: stamped(z.read(n)) for n in z.namelist() if n.endswith(".docx")}
    ok, draft = got({}), got({"word": ["x"]})
    assert {k for k, v in ok.items() if v} == {"Memoriu Tehnic [Ordin 600].docx", "Inventare si calcul analitic.docx", "Carnet de masuratori GPS.docx", "Carnet de masuratori TS.docx"}
    assert {k for k, v in draft.items() if v} == {"Carnet de masuratori GPS.docx", "Carnet de masuratori TS.docx"}


# ------------------------------------------------------------ imaginea de pe server
def test_incarcarea_imaginii(admin):
    url = "/api/admin/stampila"
    assert admin.get(url).status_code == 404
    assert admin.post(url, content=picture()).json() == {"ok": True}
    r = admin.get(url)
    assert r.headers["content-type"] == "image/png" and Image.open(io.BytesIO(r.content)).size == (300, 280)
    assert admin.post(url, content=picture((3000, 1500), "JPEG", "RGB")).status_code == 200      # se micșorează și devine PNG
    im = Image.open(io.BytesIO(stampila.load()))
    assert (im.format, im.size) == ("PNG", (1200, 600))
    for bad in (b"nu e imagine", picture((50, 50)), picture(kind="GIF", mode="RGB"), picture()[:200]):
        assert admin.post(url, content=bad).status_code == 400
    assert Image.open(io.BytesIO(stampila.load())).size == (1200, 600)       # o încercare greșită nu strică ce era
    assert admin.post(url, content=b"x" * (stampila.MAX + 1)).status_code == 413
    assert admin.post(url, content=b"").status_code == 200 and stampila.load() is None


def test_doar_administratorul(user, anon):
    for c, code in ((user, 403), (anon, 401)):
        assert c.get("/api/admin/stampila").status_code == code
        assert c.post("/api/admin/stampila", content=picture(), headers={"X-Hub-Request": "1"}).status_code == code
    assert stampila.load() is None


def test_descarcarea_pieselor(admin, user, files):
    def got(c, **k):
        r = c.post("/api/actualizare/zip", json={"fisiere": files, "date": form(files, **k)})
        z = zipfile.ZipFile(io.BytesIO(r.content))
        return r.headers["x-hub-stampila"], stamped(z.read("Documente/Carnet de masuratori GPS.docx"))
    assert got(admin) == ("lipsa", False)
    admin.post("/api/admin/stampila", content=picture())
    assert got(admin) == ("da", True)
    assert got(admin, autorizatie="RO-B-F 9999") == ("altul", False)
    assert got(user) == ("rol", False)


def test_stampila_intra_in_copia_de_siguranta():
    from app import backup
    stampila.save(picture())
    assert "data/stampila.png" in [n for n, _ in backup._data_files()]


def test_toate_documentele_au_acelasi_font(files):
    d = act.build(files, form(files))
    for b in (act.cerere(d), act.declaratie(d), act.memoriu(d), act.inventare(d), act.carnet(d, "gps"), act.carnet(d, "ts"), act.raport(d, act.check(d))):
        xml = "".join(part(b, n) for n in zipfile.ZipFile(io.BytesIO(b)).namelist() if n.endswith(".xml"))
        fonts = set(re.findall(r'w:(?:ascii|hAnsi|cs|eastAsia)="([^"]+)"', xml))
        assert "Times New Roman" in fonts and fonts <= {"Times New Roman", "Segoe UI Symbol"}
        other = [re.sub(r"<[^>]+>", "", r) for r in re.findall(r"<w:r>.*?</w:r>", part(b, "word/document.xml"), re.S) if "Segoe UI Symbol" in r]
        assert set("".join(other)) <= set("☐☒ ")                  # Times New Roman nu are căsuțele de bifat


def test_numarul_anexei_e_scris_mic(files):
    """„ANEXA NR. 13/14/15” doar spune ce anexă e documentul: 9 puncte (18 jumătăți) în toate trei."""
    d = act.build(files, form(files))
    for nr, b in (("13", act.cerere(d)), ("14", act.declaratie(d)), ("15", act.memoriu(d))):
        run = next(r for r in re.findall(r"<w:r>.*?</w:r>", part(b, "word/document.xml"), re.S) if f"ANEXA NR. {nr}" in r)
        assert '<w:sz w:val="18"/>' in run


def test_tabelul_nu_se_rupe_fara_date():
    """Antetul stă pe aceeași pagină cu primul rând de date, iar rândul final cu ultimul; restul se poate împărți."""
    def kept(rows, **k):
        w = word.Doc()
        w.table(rows, (3, 3), **k)
        return ["<w:keepNext/>" in r for r in re.findall(r"<w:tr>.*?</w:tr>", part(w.save(), "word/document.xml"), re.S)]
    head, data = ["A", "B"], [["1", "2"]] * 3
    assert kept([head, *data]) == [True, False, False, False]
    assert kept([head, *data], last="S = 1 mp") == [True, False, False, True, False]
    assert kept([head, *data[:1]], last="S = 1 mp") == [True, True, False]
    assert kept([head]) == [False]                                  # fără date, antetul nu se leagă de ce urmează după tabel
