"""Reparațiile din auditul versiunii 0.16.0 (AUD-002 … AUD-006, AUD-009) și cele două mai vechi; toate datele sunt inventate."""
import io
import json
import zipfile

import pytest

from app import acte, actualizare as act, buletin, cloud, config, cpgen, secretbox

from .test_actualizare import dxf, extras, form
from .test_backup import windows  # noqa: F401
from .test_cpgen import FULL, build, cnp, made, person  # noqa: F401


def pt(n, x, y=0.0, z=1.0):
    return {"n": n, "x": x, "y": y, "z": z, "cod": "C"}


def join(ts, gps):
    return act._pick([{"tip": "ts", "nume": "t", "statii": [], "puncte": ts}, {"tip": "gps", "nume": "g", "puncte": gps}])


# ------------------------------------------------------------ AUD-003
@pytest.mark.parametrize("o", [0.0, 1234.567, 100000.0, 278000.123, 790000.777])
@pytest.mark.parametrize("name", ["1", "9"])
def test_pragul_de_50_mm(o, name):
    for mm, n in ((0, 1), (49, 1), (50, 1), (51, 2), (400, 2)):
        for dx, dy in ((mm, 0), (0, -mm), (mm * 0.6, mm * 0.8)):
            got = join([pt("1", o, o)], [pt(name, o + dx / 1000, o + dy / 1000, 55.0)])["puncte"]
            z = {p["n"]: p["z"] for p in got}
            assert len(got) == n and z["1"] == 1.0, (mm, dx, dy)
            assert n == 1 or set(z) == {"1", "GPS1" if name == "1" else "9"}


def test_prefixul_gps_ocupat_nu_pierde_puncte():
    d = join([pt("1", 0), pt("GPS1", 10), pt("GPS1_2", 20)], [pt("1", 10.3), pt("1", 40), pt("1", 40.02), pt("GPS1", 60), pt("2", 0.03)])
    got = {p["n"]: p["x"] for p in d["puncte"]}
    assert sorted(got.values()) == [0, 10, 10.3, 20, 40, 60] and len(got) == len(d["puncte"])      # nume unice, niciun punct distinct pierdut
    assert (got["1"], got["GPS1"], got["GPS1_2"]) == (0, 10, 20) and "1" in d["dublate"]              # numele din stația totală nu se schimbă


def test_acelasi_numar_de_doua_ori_in_acelasi_carnet():
    assert [p["x"] for p in join([pt("1", 0), pt("1", 0.3), pt("1", 0.04)], [])["puncte"]] == [0, 0.3]


# ------------------------------------------------------------ AUD-004
def offered(tmp_path, note, cp=None):
    pad = dxf(tmp_path / "q.dxf") | {"rol": "pad", "ocpi": "", "tabele": {"adresa": "", "teren": [], "scara": "", "constructii": [{"nr": 3, "destinatie": "CL", "mp": 100.0, "note": note}]}}
    files = [extras(), pad, *([cp] if cp else [])]
    return files, next(b for b in act.propose(files)["constructii"] if b["nr"] == 3)


@pytest.mark.parametrize("note,legal", [("Casa (P). Fără acte.", False), ("Casa (P). Fara acte.", False), ("Casa (P). FĂRĂ ACTE", False), ("Casa (P). Fãrã  acte.", False), ("Casa (P). Făra Acte", False), ("Casa (P).", True), ("Casa (P). Cu acte.", True)])
def test_fara_acte_oricum_ar_fi_scris(tmp_path, monkeypatch, note, legal):
    monkeypatch.setattr(act.extras, "owners", lambda d: d["proprietari"])
    assert offered(tmp_path, note)[1]["acte"] is legal


def test_pad_ul_nou_si_cp_ul_vechi_care_se_contrazic(tmp_path, monkeypatch):
    monkeypatch.setattr(act.extras, "owners", lambda d: d["proprietari"])
    sq = dxf(tmp_path / "s.dxf")["contururi"]
    land, house = (next(c for c in sq if c["strat"] == s) for s in ("Imobil", "Cladiri"))
    cp = {"tip": "cp", "nume": "vechi.cpxml", "persoane": [], "acte": [], "siruta": "", "sirsup": "",
          "terenuri": [{"puncte": land["puncte"], "cad": "100001", "strada": "", "strada_nume": "", "strada_nr": "", "categorii": ["CC"], "mentiuni": "", "mp": round(land["mp"]), "masurata": round(land["mp"]), "acte": 600}],
          "constructii": [{"nr": "3", "strada": "", "siruta": "", "puncte": house["puncte"], "acte": True, "mp": round(house["mp"]), "destinatie": "CL", "niveluri": "1", "note": "", "desfasurata": 100}]}
    files, b = offered(tmp_path, "Casa (P). Fără acte.", cp)
    assert b["acte"] is False                                      # nu se preia tacit din CP-ul vechi
    f = form(files, **FULL)
    res = act.check(act.build(files, f))
    assert any(r["titlu"] == "C3: situația juridică" for r in res)
    for x in f["constructii"]:
        x["acte"] = True                                           # omul bifează „cu acte”, împotriva PAD-ului
    stop = act.stopped(act.check(act.build(files, f)))
    assert any("mențiunea din PAD" in t for t in stop["cp"])


# ------------------------------------------------------------ AUD-005
def names(d, res=None):
    return [n for n in zipfile.ZipFile(io.BytesIO(act.archive(d, act.check(d) if res is None else res))).namelist() if not n.endswith(".docx")]


def final(ns):
    return [n for n in ns if "PROVIZORIU" not in n]


def outlined(tmp_path, monkeypatch, extra):
    monkeypatch.setattr(act.extras, "owners", lambda d: d["proprietari"])
    return [extras(), dxf(tmp_path / "g.dxf", extra=extra)]


def test_fara_probleme_piesele_sunt_finale(made):  # noqa: F811
    d = build(made)
    assert act.stopped(act.check(d)) == {} and len(final(names(d))) == 2


@pytest.mark.parametrize("extra,word", [
    ([([(11, 5), (16, 5), (16, 9), (11, 9)], "Cladiri")], "se suprapun"),
    ([([(20, 5), (28, 9), (28, 5), (20, 7)], "Cladiri")], "se intersectează")])
def test_geometria_gresita_opreste_tot(tmp_path, monkeypatch, extra, word):
    files = outlined(tmp_path, monkeypatch, extra)
    d = build(files)
    res = act.check(d)
    assert set(act.stopped(res)) >= {"cp", "dxf"} and any(word in r["titlu"] + r["text"] for r in res if r["opreste"])
    assert names(d) and final(names(d)) == []


def test_numerele_repetate_si_situatia_juridica(made):  # noqa: F811
    d = build(made)
    twin = {**d, "constructii": [d["constructii"][0], {**d["constructii"][0]}]}
    assert final(names(twin)) == [] and any("repetate" in t for t in act.stopped(act.check(twin))["dxf"])
    d["constructii"][0]["nota"] = "Casa (P). Fără acte." if d["constructii"][0]["acte"] else "Casa (P)."
    stop = act.stopped(act.check(d))
    assert set(stop) == {"cp"} and [n.split("/")[0] for n in final(names(d))] == ["Planuri"]              # DXF-ul nu e afectat
    raw = zipfile.ZipFile(io.BytesIO(act.archive(d, act.check(d))))
    cp = next(n for n in raw.namelist() if n.endswith(".cpxml"))
    assert b"<FILENAME>PROVIZORIU " in raw.read(cp) and "Raport de verificare (intern).docx" in raw.namelist()


def test_o_problema_grava_neprecizata_opreste_tot(made):  # noqa: F811
    assert final(names(build(made), [{"nivel": "grav", "titlu": "x", "text": "y"}])) == []


def test_ruta_spune_ce_e_provizoriu(user, made):  # noqa: F811
    f = form(made, **FULL)
    for b in f["constructii"]:
        b.update({"cod": "CL", "destinatie": "casă", "regim": "P"})
    ok = user.post("/api/actualizare/zip", json={"fisiere": made, "date": f})
    assert ok.status_code == 200 and ok.headers["x-hub-provizoriu"] == ""
    f["constructii"] = f["constructii"] * 2
    bad = user.post("/api/actualizare/zip", json={"fisiere": made, "date": f})
    assert bad.headers["x-hub-provizoriu"] == "cp,dxf,word"
    assert set(user.post("/api/actualizare/verifica", json={"fisiere": made, "date": f}).json()["oprite"]) == {"cp", "dxf", "word"}


# ------------------------------------------------------------ AUD-006, parcele fără suprafață în tabelul A
def test_mai_multe_parcele_opresc_cp_ul(made):  # noqa: F811
    d = build(made)
    d["tabele"] = {**d["tabele"], "teren": [{"cat": "CC", "note": ""}, {"cat": "A", "note": ""}]}
    assert "Parcelele din tabelul A" in act.stopped(act.check(d))["cp"]


# ------------------------------------------------------------ AUD-007
SMALL = [(20, 5), (20.6, 5), (20.6, 5.6), (20, 5.6)]               # 0,36 mp


def test_constructia_foarte_mica_nu_se_pierde(tmp_path, monkeypatch):
    files = outlined(tmp_path, monkeypatch, [(SMALL, "Cladiri")])
    d = build(files)
    assert len(d["constructii"]) == 2 and files[1]["omise"] == [] and act.stopped(act.check(d)) == {}
    e = next(n for n in names(d) if "eTerra" in n)
    raw = zipfile.ZipFile(io.BytesIO(act.archive(d, act.check(d)))).read(e).decode("utf-8", "replace")
    assert raw.count("\nLWPOLYLINE") == 3 and cpgen.cpxml(d).count(b"<Building>") == 2


def test_conturul_nefolosit_se_semnaleaza(tmp_path, monkeypatch):
    files = outlined(tmp_path, monkeypatch, [(SMALL, "Cladiri")])
    f = form(files, **FULL)
    f["constructii"] = f["constructii"][:1]
    assert any(r["titlu"] == "Clădiri din plan nefolosite" for r in act.check(act.build(files, f)))


@pytest.mark.parametrize("draw,word", [
    (lambda m, x, y: m.add_lwpolyline([(x, y), (x + 3, y), (x + 3, y + 3)], dxfattribs={"layer": "Cladiri"}), "nu e închisă"),
    (lambda m, x, y: m.add_lwpolyline([(x, y), (x + 3, y)], close=True, dxfattribs={"layer": "Cladiri"}), "sub 3 vârfuri"),
    (lambda m, x, y: m.add_lwpolyline([(x, y), (x + 3, y), (x + 1.5, y)], close=True, dxfattribs={"layer": "Imobil"}), "aproape zero"),
    (lambda m, x, y: m.add_circle((x, y), 2, dxfattribs={"layer": "CLĂDIRI"}), "nu polilinie"),
    (lambda m, x, y: m.add_line((x, y), (x + 1, y), dxfattribs={"layer": "Imobil"}), "nu polilinie")])
def test_ce_nu_se_poate_citi_apare_si_opreste(tmp_path, monkeypatch, draw, word):
    import ezdxf

    from .test_actualizare import E0, N0
    files = outlined(tmp_path, monkeypatch, [])
    doc = ezdxf.readfile(tmp_path / "g.dxf")
    draw(doc.modelspace(), E0 + 20, N0 + 5)
    draw(doc.modelspace(), E0 + 20, N0 + 15) if word == "nu e închisă" else None
    doc.saveas(tmp_path / "h.dxf")
    files[1] = act.read(tmp_path / "h.dxf", "h.dxf")
    assert len(files[1]["omise"]) == (2 if word == "nu e închisă" else 1) and word in files[1]["omise"][0]["motiv"]
    d = build(files)
    assert final(names(d)) == [] and any(word in r["text"] and f"{N0 + 5:.2f}" in r["text"] for r in act.check(d) if r["opreste"])


def test_limita_de_varfuri(tmp_path, monkeypatch):
    import math
    ring = [(20 + 3 * math.cos(2 * math.pi * i / 1000), 10 + 3 * math.sin(2 * math.pi * i / 1000)) for i in range(1000)]
    files = outlined(tmp_path, monkeypatch, [(ring, "Cladiri")])
    assert files[1]["omise"] == [] and len(build(files)["constructii"]) == 2
    monkeypatch.setattr(act, "MAX_PTS", 999)
    assert "peste limita de 999" in outlined(tmp_path, monkeypatch, [(ring, "Cladiri")])[1]["omise"][0]["motiv"]


# ------------------------------------------------------------ AUD-009
@pytest.mark.parametrize("what", ["persoane", "acte", "constructii"])
def test_listele_nu_se_taie(made, what):  # noqa: F811
    for n in (31, 41, 61, act.MAX_ITEMS):
        f = form(made, **FULL)
        f[what] = "\n".join(f"Contract de vânzare nr. {i} din 01.01.2020 – B.I.N. X" for i in range(n)) if what == "acte" else [{**(f[what] or [person()])[0], **({"nr": i + 1} if what == "constructii" else {})} for i in range(n)]
        d = act.build(made, f)
        assert len(d[what]) == n
        tag = {"persoane": b"<Person>", "acte": b"<Deed>", "constructii": b"<Building>"}[what]
        assert cpgen.cpxml(d).count(tag) == n
    f[what] = f[what] + "\nact" if what == "acte" else [*f[what], f[what][0]]
    with pytest.raises(act.ActError, match="101 de"):
        act.build(made, f)


def test_folderul_cu_prea_multe_acte():
    def tree(n):
        return act.tree([{"path": f"L/Dosar/{i}-01022026.pdf", "size": 1} for i in range(n)] + [{"path": f"L/{x}", "size": 1} for x in ("Planuri/PAD.dwg", "CP/a.cpxml", "Masuratori/GPS/a.rw5", "Documente/x.docx")])
    assert len([c for c in act.choose(tree(act.MAX_ITEMS)) if c["rol"] == "extras"]) == act.MAX_ITEMS
    with pytest.raises(act.ActError):
        act.choose(tree(act.MAX_ITEMS + 1))


# ------------------------------------------------------------ AUD-002
def idc(fam, pre, **k):
    return {"nume": f"CI {fam} {pre}.pdf", "persoana": "", "stare": "citit", **dict.fromkeys(buletin.FIELDS, ""), "familie": fam, "prenume": pre, **k}


def who(fam, pre, **k):
    return {**dict.fromkeys(buletin.FIELDS, ""), "familie": fam, "prenume": pre, "nume": f"{fam} {pre}".upper(), "fizica": True, **k}


def test_campurile_scrise_sau_sterse_de_om():
    c = idc("Popescu", "Ana Maria", cnp=cnp(), serie="XX", strada="Florilor", tip_strada="AL", numar="7", loc="Tuzla (jud. Constanta)")
    p = who("Ana", "Popescu", sursa="extras", manual=["familie", "prenume", "cnp", "tip_strada"], tip_strada="SOS")
    r = buletin.fill([p], [c])
    got = r["persoane"][0]
    assert (got["familie"], got["prenume"], got["cnp"], got["tip_strada"]) == ("Ana", "Popescu", "", "SOS") and (got["serie"], got["strada"]) == ("XX", "Florilor")
    assert "CNP-ul" in r["diferente"][c["nume"]] and "numele și prenumele" in r["diferente"][c["nume"]]
    assert buletin.fill([who("Popescu", "Ana Maria", strada="Lungă")], [c])["persoane"][0]["numar"] == ""        # nu se amestecă două adrese
    free = buletin.fill([who("Popescu", "Ana Maria", sursa="extras")], [c])["persoane"][0]
    assert (free["tip_strada"], free["numar"]) == ("AL", "7")


def test_asocierea_ambigua_o_face_omul():
    c, both = idc("Marin", "Ion", cnp=cnp()), [who("Marin", "Ion"), who("Ion", "Marin")]
    r = buletin.fill(both, [c])
    assert r["neclare"] == {c["nume"]: [0, 1]} and r["persoane"] == both and r["libere"] == []
    both[1]["ci"] = c["nume"]
    r = buletin.fill(both, [c])
    assert r["neclare"] == {} and [p["cnp"] for p in r["persoane"]] == ["", c["cnp"]] and r["persoane"][1]["familie"] == "Ion"


def test_actele_completate_raman():
    a = [{"nr": "5", "data": "01.02.2026", "fel": "Certificat de urbanism", "emitent": "Primăria Loc. Eforie"}]
    assert acte.fill(["Alt act nr. 5 din 01.02.2026 – primaria loc. eforie"], a) == ["Alt act nr. 5 din 01.02.2026 – primaria loc. eforie"]


# ------------------------------------------------------------ secretul necriptat și norul citit parțial
def test_secretul_necriptabil_nu_ajunge_pe_disc(admin, windows, monkeypatch):  # noqa: F811
    cfg = config.load_config()
    cfg["backup"] = {**cfg["backup"], "passphrase": "parola-inventata-1"}
    config.save_config(cfg)
    before = config.CONFIG_FILE.read_bytes()
    assert b"parola-inventata-1" not in before
    try:
        monkeypatch.setattr(secretbox, "_call", lambda *a: (_ for _ in ()).throw(OSError("refuzat")))
        with pytest.raises(secretbox.SecretError):
            config.save_config({**cfg, "backup": {**cfg["backup"], "passphrase": "parola-inventata-2"}})
        with pytest.raises(secretbox.SecretError):
            secretbox.users_for_disk({"u": {"totp": "SECRET"}})
        assert config.CONFIG_FILE.read_bytes() == before            # fișierul vechi rămâne întreg
    finally:
        monkeypatch.undo()
        cfg["backup"]["passphrase"] = ""
        config.save_config(cfg)


def test_ruta_spune_ca_nu_s_a_salvat(admin, monkeypatch):
    from app import main

    def fail(cfg):
        raise secretbox.SecretError("nu a fost salvată")
    monkeypatch.setattr(main, "save_config", fail)
    r = admin.post("/api/admin/settings", json={"system_prompt": "x"})
    assert r.status_code == 503 and "nu a fost salvată" in r.json()["detail"] and config.CONFIG["system_prompt"] != "x"


def cloud_file(tmp_path):
    from .test_atasamente import las
    p = tmp_path / "n.las"
    p.write_bytes(las())
    return p


def test_norul_citit_partial_e_refuzat(tmp_path, monkeypatch):
    import numpy as np
    p, out = cloud_file(tmp_path), tmp_path / "out"
    out.mkdir()
    rng = np.random.default_rng(1)

    def breaks(path):
        def gen():
            yield rng.random((5000, 3)) * 5
            raise OSError("bloc stricat")
        return 10000, gen()
    monkeypatch.setitem(cloud.READ, ".las", breaks)
    with pytest.raises(cloud.CloudError, match="parțial: 5.000 din 10.000"):
        cloud.analyse(p, out, lambda *a: None)


def test_fisierul_las_taiat_e_refuzat(tmp_path):
    p, out = cloud_file(tmp_path), tmp_path / "out"
    out.mkdir()
    raw = p.read_bytes()
    p.write_bytes(raw[:len(raw) - len(raw) // 3])
    with pytest.raises(cloud.CloudError):
        cloud.analyse(p, out, lambda *a: None)
    assert json.dumps([x.name for x in out.iterdir()]) == "[]"


def test_mii_de_puncte_merg_repede():
    import time
    a = [pt(str(i), 1000 + (i % 100) * 1.0, 2000 + i // 100) for i in range(5000)]
    t = time.time()
    got = join(a, [{**p, "n": "g" + p["n"], "x": p["x"] + (0.03 if i % 2 else 0.4)} for i, p in enumerate(a)])["puncte"]
    assert len(got) == 7500 and time.time() - t < 5
