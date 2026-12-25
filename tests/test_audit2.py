"""Constatările din verificarea independentă a versiunii 0.16.1. Toate datele sunt inventate."""
import numpy as np
import pytest

from app import actualizare as act, buletin, cloud, localitati

from .test_actualizare import E0, HOUSE, LAND, N0, RW5, cp, form, ts_text
from .test_audit import final, names, outlined, pt
from .test_cpgen import FULL, build, made, person  # noqa: F401


def read(tmp_path, name, text, rol=""):
    (tmp_path / name).write_text(text, encoding="utf-8")
    return act.read(tmp_path / name, name, rol)


# ------------------------------------------------------------ #34, punctul 1: puncte pierdute la citire
def ts_with(*pts):
    """Un carnet valid, cu vize în plus: (nume, dx, dy, cod) față de S2."""
    rows = "".join(f"SS      {n},1.500,{c}\nSD      1.0000,100.0000,1.000\nXYZ     {E0 + y:.3f},{N0 + x:.3f},10.000\n" for n, x, y, c in pts)
    return ts_text().rstrip("\n") + "\n" + rows


@pytest.mark.parametrize("mm,n", [(0, 1), (49, 1), (50, 1), (51, 2), (3000, 2)])
def test_statia_totala_doua_pozitii_sub_acelasi_nume(tmp_path, mm, n):
    f = read(tmp_path, "a_600.txt", ts_with(("77", 10, 10, "GARD"), ("77", 10 + mm / 1000, 10, "GARD")))
    got = [p for p in act._pick([f])["puncte"] if p["n"].startswith("77")]
    assert len(got) == n and ("77" in act._pick([f])["dublate"]) is (n == 2)


def test_viza_de_control_nu_devine_punct(tmp_path):
    f = read(tmp_path, "a_600.txt", ts_with(("S1", 1, 1, "ST")))       # stația văzută greșit: se vede la vizele de control, nu ca punct nou
    assert [p["n"] for p in act._pick([f])["puncte"]].count("S1") == 1


@pytest.mark.parametrize("dx,n", [(0.04, 1), (2.0, 2)])
def test_fisierul_cu_puncte_doua_pozitii_sub_acelasi_nume(tmp_path, dx, n):
    f = read(tmp_path, "p.csv", f"5,{N0},{E0},1,G\n5,{N0 + dx},{E0},1,G\n")
    assert len(act._pick([f])["puncte"]) == n


@pytest.mark.parametrize("dx,n", [(0.04, 1), (2.0, 2)])
def test_gps_doua_pozitii_sub_acelasi_nume(tmp_path, dx, n):
    raw = RW5.format(n=N0 - 5, e=E0 - 5)
    gs = "".join(f"\n--GS,PN88,N {N0 + d:.4f},E {E0:.4f},EL7.5,--GARD" for d in (0, dx))
    f = read(tmp_path, "g.rw5", raw.rstrip("\n") + gs + "\n")
    got = act._pick([f])
    assert len([p for p in got["puncte"] if p["n"] == "88"]) == n and ("88" in got["dublate"]) is (n == 2)


def test_peste_limita_se_spune(tmp_path):
    rows = "\n".join(f"{i},{N0 + i % 100},{E0 + i // 100},1,G" for i in range(act.MAX_POINTS + 1))
    with pytest.raises(act.ActError, match="puncte"):
        read(tmp_path, "p.csv", rows)
    assert len(read(tmp_path, "q.csv", rows.rsplit("\n", 1)[0])["puncte"]) == act.MAX_POINTS


def test_statia_gps_lasata_deoparte_se_spune(made):  # noqa: F811
    ts, gps = {"tip": "ts", "nume": "t", "statii": [], "puncte": [pt("1", 0)], "vize": [], "job": "", "data": "", "linii": []}, {"tip": "gps", "nume": "g", "puncte": [{**pt("S9", 50), "cod": "ST", "fix": True}], "metri": True, "sn": "", "aparat": "", "retea": ["x"], "job": "", "data": "", "linii": []}
    d = build([*made, ts, gps])
    assert [p["n"] for p in d["puncte"]] == ["1"] and any(r["titlu"] == "Stații GPS nefolosite" and "S9" in r["text"] for r in act.check(d))


# ------------------------------------------------------------ punctul 2: o problemă gravă neclasificată
def test_problema_grava_neclasificata_opreste_tot(made, monkeypatch):  # noqa: F811
    monkeypatch.setattr(act, "_field", lambda d, add: add("grav", "Ceva nou", "Fără precizare."))
    d = build(made)
    assert set(act.stopped(act.check(d))) == {"cp", "dxf"} and final(names(d)) == []


def test_diferenta_fata_de_cp_ul_vechi_nu_opreste(made, monkeypatch):  # noqa: F811
    monkeypatch.setattr(act, "_field", lambda d, add: add("grav", "Doar informativ", "Față de CP-ul vechi.", ()))
    assert act.stopped(act.check(build(made))) == {}


def test_constructia_veche_fara_alegere_opreste(made):  # noqa: F811
    f = form(made, **FULL)
    f["vechi"][0]["act"] = ""
    assert set(act.stopped(act.check(act.build(made, f)))) == {"cp", "dxf"}


# ------------------------------------------------------------ punctul 3: două parcele cu aceeași categorie
def test_doua_parcele_cu_aceeasi_categorie(tmp_path, monkeypatch):
    files = outlined(tmp_path, monkeypatch, [])
    one = {"nr": "1", "categorie": "curti constructii", "mp": 300.0, "radiat": False}
    files[0]["teren"] = [one, {**one, "radiat": True}]
    assert act.stopped(act.check(build(files))) == {}
    files[0]["teren"] = [one, {**one, "nr": "2"}]
    assert any("parcele" in t for t in act.stopped(act.check(build(files)))["cp"])


# ------------------------------------------------------------ punctul 4: arce și contururi duplicate
def drawing(tmp_path, monkeypatch, draw):
    import ezdxf
    files = outlined(tmp_path, monkeypatch, [])
    doc = ezdxf.new("R2004")
    ms = doc.modelspace()

    def old(pts, layer, **k):
        ms.add_polyline2d([(E0 + x, N0 + y, *r) for x, y, *r in pts], format="xyb" if any(len(p) > 2 for p in pts) else "xy", close=True, dxfattribs={"layer": layer})
    old(LAND, "Imobil")
    draw(old)
    ms.add_mtext("C3", dxfattribs={"insert": (E0 + 10, N0 + 10)})
    doc.saveas(tmp_path / "h.dxf")
    files[1] = act.read(tmp_path / "h.dxf", "h.dxf")
    return files


def test_polilinia_clasica_cu_arc(tmp_path, monkeypatch):
    d = build(drawing(tmp_path, monkeypatch, lambda p: p([(*HOUSE[0], 0.5), *HOUSE[1:]], "Cladiri")))
    assert any("arce" in t for t in act.stopped(act.check(d))["dxf"])


def test_acelasi_contur_pe_doua_straturi(tmp_path, monkeypatch):
    for first, second in (("0", "Cladiri"), ("Cladiri", "0")):
        files = drawing(tmp_path, monkeypatch, lambda p: (p(HOUSE, first), p(HOUSE, second)))
        assert [c["strat"] for c in files[1]["contururi"]] == ["Imobil", "Cladiri"] and len(build(files)["constructii"]) == 1
    files = drawing(tmp_path, monkeypatch, lambda p: (p(HOUSE, "Cladiri"), p(LAND, "Cladiri")))      # clădirea ocupă tot terenul
    assert sorted(c["strat"] for c in files[1]["contururi"]) == ["Cladiri", "Cladiri", "Imobil"]


def test_conturul_duplicat_se_semnaleaza(tmp_path, monkeypatch):
    d = build(drawing(tmp_path, monkeypatch, lambda p: (p(HOUSE, "Cladiri"), p(HOUSE[1:] + HOUSE[:1], "Cladiri"))))
    res = act.check(d)
    assert len(d["constructii"]) == 1 and any("de două ori" in r["titlu"] for r in res) and act.stopped(res) == {}


@pytest.mark.parametrize("move", [18, 200])
def test_cladirea_din_afara_terenului_se_semnaleaza(tmp_path, monkeypatch, move):
    d = build(drawing(tmp_path, monkeypatch, lambda p: (p(HOUSE, "Cladiri"), p([(x + move, y) for x, y in HOUSE], "Cladiri"))))
    assert any("afara terenului" in r["titlu"] for r in act.check(d) if r["nivel"] in ("grav", "atentie"))


# ------------------------------------------------------------ punctul 5: limita la încărcarea folderului
def folder(acts, cards):
    return act.tree([{"path": f"L/{x}", "size": 1} for x in ("Planuri/PAD.dwg", "Planuri/DXF a.dxf", "CP/a.cpxml", "Masuratori/GPS/a.rw5", "Masuratori/TS/a_600.txt", *(f"Dosar/{i}-01012026.pdf" for i in range(1, acts + 1)), *(f"Documente/CI Popescu Ana{i}.pdf" for i in range(cards)))])


def test_o_suta_de_acte_si_o_suta_de_buletine(user):
    got = act.choose(folder(100, 100))
    assert len(got) == 205
    r = user.post("/api/actualizare/propune", json={"fisiere": [{"tip": "eroare", "nume": str(i)} for i in range(205)]})
    assert "limita" not in str(r.json())
    for a, c, word in ((101, 1, "acte"), (1, 101, "buletine")):
        with pytest.raises(act.ActError, match=word):
            act.choose(folder(a, c))


# ------------------------------------------------------------ punctul 6: nor text cu număr exact declarat
@pytest.mark.parametrize("ext,head", [("ply", "ply\nformat ascii 1.0\nelement vertex {n}\nproperty float x\nproperty float y\nproperty float z\nend_header\n"), ("pts", "{n}\n")])
def test_norul_text_incomplet(tmp_path, ext, head):
    rows = "".join(f"{x:.3f} {y:.3f} {z:.3f}\n" for x, y, z in np.random.default_rng(1).random((600, 3)) * 5)
    p = tmp_path / f"n.{ext}"

    def count(n, text):
        p.write_text(head.format(n=n) + text)
        return sum(len(b) for b in cloud.READ[f".{ext}"](p)[1])
    assert count(600, rows) == 600
    for text in ("\n".join(rows.split("\n")[:300]) + "\n", rows[:len(rows) // 2]):
        with pytest.raises(cloud.CloudError, match="parțial"):
            count(600, text)
    q = tmp_path / "n.xyz"                                          # fără număr declarat nu e nimic de comparat
    q.write_text(rows[:len(rows) // 2])
    assert sum(len(b) for b in cloud.READ[".xyz"](q)[1]) > 250


# ------------------------------------------------------------ REV-001: numele de pe buletin
def ci(fam, pre, **k):
    return {"tip": "ci", "nume": "CI x.pdf", "persoana": "", "stare": "citit", "semne": [], **dict.fromkeys(buletin.FIELDS, ""), "familie": fam, "prenume": pre, **k}


@pytest.mark.parametrize("fam,pre,blocked", [("Ionescu", "Dan", True), ("Popescu", "Dan", True), ("Popescu", "Ana", False), ("POPESCU", "Ană", False), ("Popescu", "Ana Maria", False), ("Ana", "Popescu", False)])
def test_buletinul_altei_persoane_opreste_cp_ul(made, fam, pre, blocked):  # noqa: F811
    f = form(made, **FULL)
    f["persoane"] = [person(familie="Popescu", prenume="Ana", ci="CI x.pdf", manual=["familie", "prenume"])]
    res = act.check(act.build([*made, ci(fam, pre)], f))
    assert any("buletin" in t for t in act.stopped(res).get("cp", [])) is blocked
    if (fam, pre) in (("Popescu", "Ana Maria"), ("Ana", "Popescu")):
        assert any("buletin" in r["titlu"] and r["nivel"] == "atentie" for r in res)


# ------------------------------------------------------------ REV-002: CP pentru alt imobil
def test_datele_altui_imobil_nu_se_preiau(tmp_path, monkeypatch):
    files = outlined(tmp_path, monkeypatch, [])
    (tmp_path / "a.cpxml").write_text(cp().replace("100001", "999999"), encoding="utf-8")
    other = act.read(tmp_path / "a.cpxml", "a.cpxml")
    assert other["terenuri"][0]["cad"] == "999999"
    alone, got = act.propose(files), act.propose([*files, other])
    assert {k: v for k, v in got.items() if k not in ("fisiere",)} == {k: v for k, v in alone.items() if k not in ("fisiere",)}
    assert any(r["titlu"] == "CP pentru alt imobil" for r in act.check(build([*files, other])))


# ------------------------------------------------------------ AUD-001: codul localității urmează localitatea scrisă
def test_codul_localitatii_nu_ramane_cel_vechi(made):  # noqa: F811
    a, b = [x[5] for x in localitati._all()[:2]]
    f = form(made, **FULL)
    f["persoane"] = [person(loc=b) | dict(zip(("sirsup", "siruta"), localitati.codes(a)))]
    assert (lambda p: (p["sirsup"], p["siruta"]))(act.build(made, f)["persoane"][0]) == localitati.codes(b)
    f["persoane"][0]["loc"] = "Localitate Inexistentă"
    assert any("localitatea" in r["text"] for r in act.check(act.build(made, f)) if "cp" in r["opreste"])


# ------------------------------------------------------------ REV-003: piesele Word, când planul are probleme grave
def words(d):
    import io
    import zipfile
    return [n for n in zipfile.ZipFile(io.BytesIO(act.archive(d, act.check(d)))).namelist() if n.endswith(".docx")]


@pytest.mark.parametrize("dxf_too", [True, False])
def test_piesele_word_sunt_provizorii_cand_planul_e_gresit(made, dxf_too):  # noqa: F811
    d = {**build(made), "anexe": True, "gen_dxf": dxf_too}
    assert final(words(d)) == words(d) and act.drafts(d, act.check(d)) == {}
    only_cp = {**d, "nr_cp": ""}                                  # lipsește ceva doar pentru CP: Word-urile rămân finale
    assert set(act.drafts(only_cp, act.check(only_cp))) == {"cp"} and final(words(only_cp)) == words(only_cp)
    bad = {**d, "constructii": [d["constructii"][0], {**d["constructii"][0]}]}
    got = words(bad)
    assert [n for n in got if n.startswith("Documente/") and "Carnet" not in n] == [] and sum(n.startswith(act.DRAFT) for n in got) == 4
    assert "Raport de verificare (intern).docx" in got and ("word" in act.drafts(bad, act.check(bad)))
