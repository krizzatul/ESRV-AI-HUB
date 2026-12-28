"""0.18.2: extrase cu adresa incompletă, numărul cadastral din fiecare act și memoriul din dosar. Toate datele sunt inventate."""
import textwrap
import unicodedata

import pytest

from app import actualizare as act

from .test_actualizare import body, files, form, text_pdf  # noqa: F401
from .test_carnete import field, two  # noqa: F401

ACTS = ["Extras de carte funciară pentru informare nr. 33 din 01.03.2026 – B.C.P.I. Test", "H.C.L. nr. 9 din 02.03.2026 – Primăria Loc. Test"]


def bare(files, tmp_path):
    """Extras din format vechi: adresa se oprește la localitate, iar parcela e doar în PAD."""
    got = field(files, tmp_path)
    got[0].update(adresa="Jud. Test, UAT Test", cf_vechi="555", cad_vechi="444")
    return got


def checks(got, **k):
    p = form(got, cat="A")
    return {x["titlu"]: x for x in act.check(act.build(got, {**p, **k}))}


# ------------------------------------------------------------ adresa incompletă
def test_adresa_se_ia_din_pad(tmp_path, files):
    got = bare(files, tmp_path)
    p = form(got, cat="A")
    d = act.build(got, p)
    assert p["adresa"] == "UAT TEST, Loc. Test, Parcela A99/7/2" and not act.new_address(d) and "adresei" not in act.scope(d)
    assert "Adresa imobilului: UAT TEST, Loc. Test, Parcela A99/7/2." in body(act.memoriu(d))
    r = checks(got)["Adresa incompletă în cartea funciară"]
    assert r["nivel"] == "atentie" and "nr. CF vechi 555, nr. cadastral vechi 444" in r["text"] and "„UAT Test”" in r["text"] and "„Loc. Test, Parcela A99/7/2”" in r["text"] and "nu cuprinde notarea adresei" in r["text"]


def test_adeverinta_de_nomenclator_noteaza_adresa(tmp_path, files):
    got = bare(files, tmp_path)
    k = {"adresa": "UAT TEST, Loc. Test, Str. Lungă Nr. 7", "acte": "\n".join([*ACTS, "Adeverință cu nomenclator stradal nr. 5 din 02.03.2026 – Primăria Loc. Test"])}
    assert "notarea adresei" in act.scope(act.build(got, {**form(got), **k}))
    assert checks(got, **k)["Adresa incompletă în cartea funciară"]["nivel"] == "info"
    k["acte"] = "\n".join(ACTS)
    assert "notarea adresei" not in act.scope(act.build(got, {**form(got), **k})) and checks(got, **k)["Adresa incompletă în cartea funciară"]["nivel"] == "atentie"


def test_cand_nu_se_atentioneaza(tmp_path, files):
    assert "Adresa incompletă în cartea funciară" not in checks(field(files, tmp_path))
    got = bare(files, tmp_path)
    assert "Completează adresa din PAD" in checks(got, adresa="UAT TEST")["Adresa incompletă în cartea funciară"]["text"]


@pytest.mark.parametrize("a,yes", [("Jud. T, UAT Test", True), ("UAT TEST, Loc. Test", True), ("", True), ("UAT TEST, Str. Lungă Nr. 4", False), ("UAT Test, Loc. Test, Sola 12, Parcela A 9", False)])
def test_adresa_fara_strada_si_parcela(a, yes):
    assert act._bare(a) is yes


def test_vecinul_scris_cu_nume():
    assert act._neighbour("vecin: Popescu Ion") and act._neighbour("Vecin Popescu Ion") and not act._neighbour("Popescu Ion")


# ------------------------------------------------------------ numărul din fiecare act
def test_fiecare_act_se_verifica_separat(tmp_path, files):
    def act_(nr, *cad):
        return {"tip": "act", "nume": f"{nr}-02032026.pdf", "nr": nr, "data": "02.03.2026", "stare": "citit", "fel": "Adeverință", "emitent": "", "impozit": [], "cad": list(cad)}
    base, title = field(files, tmp_path), "Numărul cadastral din acte"
    r = checks([*base, act_("9", "210001", "200002"), act_("77", "210001"), act_("10", "210001", "200001")])[title]      # actul 10 îndreaptă numărul
    assert r["nivel"] == "atentie" and "În 9 / 02.03.2026 și 77 / 02.03.2026 apare 210001, nu 200001. Numărul corect e în 10 / 02.03.2026" in r["text"]
    assert title not in checks([*base, act_("9", "200001", "210001"), act_("77", "345678")])
    assert title not in checks([*base, act_("9", "200009"), act_("10", "200001")])      # parcelă vecină din aceeași dezmembrare
    assert title not in checks([*base, act_("9", "210001")])      # niciun act cu numărul corect: rămâne avertismentul general
    assert "Numere cadastrale asemănătoare în plan și în acte" in checks([*base, act_("9", "210001")])


# ------------------------------------------------------------ memoriul din dosar
MEMO = ["ANEXA NR. 15 MEMORIU TEHNIC", "1. Adresa imobilului: UAT TEST, Loc. Test, Parcela A99/7/2.", "2. Tipul lucrarii: Documentatie", "3. supraf. teren = 600 mp.",
        "avand identificator electronic (IE) nr. 200001 cu", "Imobilul este detinut in proprietate de POPESCU ION.", "Situatia juridica a imobilului:",
        "- Extras de carte funciara pentru informare nr. 33 din 01.03.2026 - B.C.P.I. Test;", "- H.C.L. nr. 9 din 02.03.2026 - Primaria Loc. Test.", "5. Descrierea generala, localizarea",
        'Nume JOB GPS: "TZ180624-1" si "TZ180624-2" din', "18.06.2024, 19.06.2024 si 26.06.2024.", "Puncte de statie determinate GPS"]


def memo(tmp_path, files, two, *swap, **k):
    rows = MEMO
    for a, b in swap:
        rows = [x.replace(a, b) for x in rows]
        assert rows != MEMO
    text_pdf(tmp_path / "Cereri.pdf", [[], [], rows, []])
    got = [*field(files, tmp_path), *two, act.read(tmp_path / "Cereri.pdf", "Cereri.pdf", "cereri")]
    person = {**dict.fromkeys(act.PERSON, ""), "familie": "Popescu", "prenume": "Ion", "nume": "POPESCU ION", "fizica": True}
    r = checks(got, **{"acte": "\n".join(ACTS), "persoane": [person], **k})
    return r.get("Memoriul din „Cereri.pdf” diferă de lucrare", {}).get("text", ""), "Memoriul din „Cereri.pdf”" in r


def test_memoriul_din_dosar_e_la_fel(tmp_path, files, two):
    assert memo(tmp_path, files, two) == ("", True)


@pytest.mark.parametrize("a,b,said", [("A99/7/2", "A99/8/2", "Adresa e „uat test, loc. test, parcela a99/8/2”, iar aici „UAT TEST, Loc. Test, Parcela A99/7/2”"),
                                      ("nr. 200001", "nr. 200002", "Numărul cadastral e 200002, iar aici 200001"), ("POPESCU ION", "IONESCU DAN", "Proprietarul Popescu Ion lipsește"),
                                      ("nr. 9 din 02.03.2026", "nr. 9 din 03.03.2026", "Actul nr. 9 are data 03.03.2026, iar aici 02.03.2026"), ("nr. 9 din", "nr. 8 din", "actul nr. 8 / 02.03.2026 nu e în lucrare"),
                                      ("18.06.2024, 19.06.2024 si 26.06.2024", "18.06.2025", "Data măsurătorilor GPS e 18.06.2025, iar după carnete e „TZ180624-1” din 18.06.2024; „TZ180624-2” din 18.06.2024, 19.06.2024 și 26.06.2024"),
                                      ('"TZ180624-1" si ', "", "Lucrarea GPS „TZ180624-1” nu apare"), ("teren = 600", "teren = 700", "Terenul are 700 mp")])
def test_ce_ramane_din_alta_lucrare(tmp_path, files, two, a, b, said):
    text, good = memo(tmp_path, files, two, (a, b))
    assert said in text and not good


def test_memoriul_nu_opreste_piesele(tmp_path, files, two):
    text_pdf(tmp_path / "Cereri.pdf", [[], [], [x.replace("200001", "200002") for x in MEMO], []])
    got = [*field(files, tmp_path), *two, act.read(tmp_path / "Cereri.pdf", "Cereri.pdf", "cereri")]
    d = act.build(got, form(got, cat="A"))
    clean = act.build(got[:-1], form(got[:-1], cat="A"))
    assert list(act.drafts(d, act.check(d))) == list(act.drafts(clean, act.check(clean)))


def test_memoriul_facut_de_hub_trece(tmp_path, files, two):
    """Ce scrie Hub-ul în memoriu se recunoaște la controlul dosarului."""
    base = [*field(files, tmp_path), *two]
    k = {"acte": "\n".join(ACTS), "persoane": [{**dict.fromkeys(act.PERSON, ""), "familie": "Popescu", "prenume": "Ion", "nume": "POPESCU ION", "fizica": True}], "proprietari": "POPESCU ION"}
    d = act.build(base, form(base, cat="A", **k))
    rows = unicodedata.normalize("NFKD", body(act.memoriu(d))).translate(str.maketrans("–„”’", "-\"\"'")).encode("ascii", "ignore").decode().split("\n")
    rows = [y for x in rows for y in textwrap.wrap(x, 100)]
    text_pdf(tmp_path / "Cereri.pdf", [[], [], rows[:50], rows[50:], []])
    r = checks([*base, act.read(tmp_path / "Cereri.pdf", "Cereri.pdf", "cereri")], **k)
    assert "Memoriul din „Cereri.pdf” diferă de lucrare" not in r, r["Memoriul din „Cereri.pdf” diferă de lucrare"]["text"]
    assert r["Memoriul din „Cereri.pdf”"]["nivel"] == "bine"
