"""Constatările din a doua reverificare: planurile comparate în ambele sensuri și CP-ul altui imobil. Toate datele sunt inventate."""
import io
import re
import zipfile

import pytest

from app import actualizare as act, cpgen  # noqa: F401

from .test_actualizare import cp, dxf, extras, form
from .test_audit import final, names, outlined, pt
from .test_audit2 import words
from .test_cpgen import FULL, build, made, person  # noqa: F401

SMALL = [(20, 5), (24, 5), (24, 8), (20, 8)]


# ------------------------------------------------------------ REV-004: PAD și DXF, în ambele sensuri
def plans(tmp_path, monkeypatch, more_in):
    monkeypatch.setattr(act.extras, "owners", lambda d: d["proprietari"])
    out = [extras()]
    for rol in ("plan", "pad"):
        out.append(dxf(tmp_path / f"{rol}.dxf", extra=[(SMALL, "Cladiri")] if rol in more_in else ()) | {"rol": rol, "nume": f"{rol}.dxf"})
    return out


@pytest.mark.parametrize("more_in,same", [((), True), (("plan", "pad"), True), (("pad",), False), (("plan",), False)])
def test_o_cladire_doar_intr_unul_din_planuri_opreste_tot(tmp_path, monkeypatch, more_in, same):
    d = build(plans(tmp_path, monkeypatch, more_in))
    res = act.check(d)
    assert (act.stopped(res) == {}) is same
    if not same:
        assert set(act.drafts(d, res)) == {"cp", "dxf", "word"} and final(names(d)) == [] and [n for n in words(d) if n.startswith("Documente/") and "Carnet" not in n] == []
        assert any("diferit" in r["titlu"] and "mp" in r["text"] for r in res if r["opreste"]) and not any("la fel cu" in r["titlu"] and "PAD" in r["titlu"] for r in res)


def test_padul_e_sursa_prioritara(tmp_path, monkeypatch):
    d = act._pick(plans(tmp_path, monkeypatch, ("pad",)))
    assert d["plan"]["rol"] == "pad"


def test_dxf_ul_eterra_vechi_doar_se_semnaleaza(tmp_path, monkeypatch):
    files = plans(tmp_path, monkeypatch, ("pad",))
    files[1]["rol"] = "eterra"
    res = act.check(build(files))
    assert act.stopped(res) == {} and any("eTerra" in r["titlu"] and r["nivel"] == "grav" for r in res)


# ------------------------------------------------------------ REV-002: CP-ul altui imobil nu schimbă nimic
def text(raw):
    return re.sub(r"<[^>]+>", " ", zipfile.ZipFile(io.BytesIO(raw)).read("word/document.xml").decode())


def test_cp_ul_strain_nu_influenteaza_nimic(tmp_path, monkeypatch):
    files = outlined(tmp_path, monkeypatch, [])
    files[0]["teren"] = [{"nr": "1", "categorie": "curti constructii", "mp": 600.0, "radiat": False}]
    (tmp_path / "a.cpxml").write_text(cp().replace("100001", "999999"), encoding="utf-8")
    other = act.read(tmp_path / "a.cpxml", "a.cpxml")
    other["terenuri"][0]["categorii"] = ["A"]
    f = form(files, **{**FULL, "cat": "CC", "anexe": True})
    a, b = act.build(files, f), act.build([*files, other], f)
    for one in (act.new_category, act.scope, act.ticks, act.new_address, cpgen.cpxml, lambda d: text(act.memoriu(d)), lambda d: text(act.cerere(d)), lambda d: text(act.declaratie(d)), lambda d: text(act.inventare(d))):
        assert one(a) == one(b)
    ra, rb = ([(r["titlu"], r["text"], r["opreste"]) for r in act.check(d) if "CP pentru alt imobil" not in r["titlu"] and "CP nu a fost" not in r["titlu"]] for d in (a, b))
    assert ra == rb and any(r["titlu"] == "CP pentru alt imobil" for r in act.check(b)) and "a.cpxml" in text(act.raport(b, act.check(b)))


def test_categoria_se_ia_din_pagina(tmp_path, monkeypatch):
    files = outlined(tmp_path, monkeypatch, [])
    files[0]["teren"] = [{"nr": "1", "categorie": "arabil", "mp": 600.0, "radiat": False}]
    for cat, want in (("CC", "arabil → curți construcții"), ("A", "")):
        assert act.new_category(act.build(files, form(files, **{**FULL, "cat": cat}))) == want


# ------------------------------------------------------------ hotărârile proprietarului despre măsurători
def field(made, *gps):  # noqa: F811
    ts = {"tip": "ts", "nume": "t", "statii": [], "puncte": [pt("S1", 0), pt("1", 5)], "vize": [], "job": "", "data": "", "linii": []}
    g = {"tip": "gps", "nume": "g", "puncte": list(gps), "metri": True, "sn": "", "aparat": "", "retea": ["x"], "job": "", "data": "", "linii": []}
    d = build([*made, ts, g])
    return d, {r["titlu"]: r for r in act.check(d)}


def test_statia_gps_nefolosita_nu_intra_nicaieri(made):  # noqa: F811
    d, res = field(made, {**pt("S1", 0), "cod": "ST", "fix": True}, {**pt("S9", 500), "cod": "ST", "fix": False}, {**pt("88", 20), "cod": "GARD", "fix": True})
    assert sorted(p["n"] for p in d["puncte"]) == ["1", "88", "S1"]
    assert "S9" in res["Stații GPS nefolosite"]["text"] and "Puncte GPS fără soluție fixă" not in res and "S9" not in text(act.inventare(d))


def test_gps_fara_solutie_fixa_avertizeaza_dar_nu_opreste(made):  # noqa: F811
    d, res = field(made, {**pt("S9", 500), "cod": "ST", "fix": False}, {**pt("88", 20), "cod": "GARD", "fix": False})
    r = res["Puncte GPS fără soluție fixă"]
    assert (r["nivel"], r["text"], r["opreste"]) == ("grav", "88", []) and act.stopped(act.check(d)) == {}
