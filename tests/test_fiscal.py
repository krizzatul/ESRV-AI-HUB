"""Issue #38: numere citite pe jumătate, totaluri luate drept clădiri și valori pierdute. Toate datele sunt inventate."""
import pytest

from app import acte, cpgen, fiscal

from .test_acte import text_pdf
from .test_audit6 import FISCAL, after, got

V, T, FULL_T = "Valoare impunere cladire: ", "Total valoare imp. cladire: ", "Total valoare impunere cladire: "
BASE = "Pagina de continuare, text digital mai lung de optzeci de caractere, partea de jos contine un tabel scanat."


def certificate(tmp_path, *lines):
    text_pdf(tmp_path / "a.pdf", [[*FISCAL[:3], *lines]])
    r = got(tmp_path / "a.pdf")
    assert (r["stare"] == "citit") is not bool(r.get("motiv"))
    return r["stare"], r["impozit"], r.get("motiv", "")


# ------------------------------------------------------------ 1: numărul se ia întreg sau deloc
@pytest.mark.parametrize("n,up", [("12 345,67", "12346"), ("12 345", "12345"), ("1 234 567,89", "1234568"), ("12.345,67", "12346"), ("12345.67", "12346"), ("12.345", "12345"), ("12 345.67", "12346"), ("950", "950"), ("7", "7")])
@pytest.mark.parametrize("total", [T, FULL_T, ""])
def test_numarul_se_citeste_intreg(tmp_path, n, up, total):
    state, values, _ = certificate(tmp_path, V + n + " lei", *([total + n] if total else []))
    assert (state, values, [cpgen.tax(v) for v in values]) == ("citit", [n], [up])


def test_spatiile_speciale():
    for gap in "\u00a0\u202f\u2009":
        t = "\n".join([*FISCAL[:3], f"{V}12{gap}345,67", f"{T}12{gap}345,67"])
        r = acte.recognise([t])
        assert [cpgen.tax(v) for v in r["impozit"]] == ["12346"] and acte.doubt(r["fel"], t) == ""


@pytest.mark.parametrize("n", ["12,345", "12,345.67", "1000.500", "54 2000", "12 34", "1.23.456", "2OOO", "-", "1000; 2000", "1000 + 2000"])
def test_numarul_neclar_nu_se_ghiceste(tmp_path, n):
    state, values, why = certificate(tmp_path, V + n)
    assert (state, values) == ("partial", []) and "Verifică tu" in why


def test_rotunjirea_nu_ghiceste():
    assert [cpgen.tax(x) for x in ("12,345", "12,345.67", "1.234,567")] == ["", "", ""] and cpgen.tax("12 345,67") == "12346"


# ------------------------------------------------------------ 2: totalul nu e o clădire
@pytest.mark.parametrize("total", [T, FULL_T, "TOTAL VALOARE IMPUNERE CLADIRI: ", "Valoare totala impunere cladiri: ", "Total general valoare impozabila cladiri: ", "Total valori impunere cladiri: "])
def test_totalul_se_deosebeste_de_valori(tmp_path, total):
    assert certificate(tmp_path, V + "1000", V + "2000", total + "3000") == ("citit", ["1000", "2000"], "")
    state, values, why = certificate(tmp_path, V + "1000", V + "2000", total + "3500")
    assert (state, values) == ("partial", []) and "3000.00" in why and "3500.00" in why
    state, values, why = certificate(tmp_path, total + "3000")
    assert (state, values) == ("partial", []) and "totalul, dar nu" in why


@pytest.mark.parametrize("total", [T, FULL_T])
def test_totalul_din_imagine_ajunge_la_control(monkeypatch, total):
    r = after(monkeypatch, f"{V}2000\n{total}3000.50", base=BASE)
    assert (r["impozit"], r["partial"], r["motiv"], r["indoiala"]) == (["1000.50", "2000"], False, "", "")
    r = after(monkeypatch, f"{V}2000\n{total}4000.50", base=BASE)
    assert "4000.50" in r["indoiala"]
    r = after(monkeypatch, f"{total}3000.50", base=BASE)          # doar totalul: lipsește o clădire
    assert "3000.50" in r["indoiala"]


def test_subtotaluri_si_totalul_lor(tmp_path):
    assert certificate(tmp_path, V + "1000", T + "1000", V + "2000", T + "2000") == ("citit", ["1000", "2000"], "")
    assert certificate(tmp_path, V + "1000", T + "1000", V + "2000", T + "2000", "Total general valoare imp. cladire: 3000") == ("citit", ["1000", "2000"], "")


# ------------------------------------------------------------ 3: aceeași valoare la două clădiri
def test_doua_cladiri_cu_aceeasi_valoare(tmp_path):
    assert certificate(tmp_path, V + "1000", V + "1000", T + "2000") == ("citit", ["1000", "1000"], "")
    assert certificate(tmp_path, V + "1000", V + "1.000,00", T + "1000") == ("citit", ["1000"], "")      # aceeași, scrisă de două ori
    state, values, why = certificate(tmp_path, V + "1000", T + "1000", V + "1000", T + "1000")
    assert (state, values) == ("partial", []) and "mai multora" in why


def test_doua_valori_egale_nu_se_propun_ca_una(user):
    line = "Certificat de atestare fiscală nr. 5 din 01.02.2026 – Primăria Test"
    for worth, want in ((["1000"], "1000"), (["1000", "1000"], ""), (["1000", "2000"], ""), ([], "")):
        a = {"tip": "act", "nume": "5-01022026.pdf", "nr": "5", "data": "01.02.2026", "fel": "Certificat de atestare fiscală", "emitent": "Primăria Test", "impozit": worth, "stare": "citit"}
        assert user.post("/api/actualizare/acte", json={"randuri": [line], "acte": [a]}).json()["impozit"] == want
        assert fiscal.single([a, {"impozit": []}]) == want
    assert fiscal.single([{"impozit": ["1000"]}, {"impozit": ["1.000,00"]}]) == "1000" and fiscal.single([{"impozit": ["1000"]}, {"impozit": ["2000"]}]) == ""


# ------------------------------------------------------------ 4: sume dintr-un tabel de clădiri
@pytest.mark.parametrize("said,base", [("C2 | 2000", BASE + "\nNr. 2000"), ("C2 | 90", BASE), ("C2 | 2000", BASE + "\nTaxa 2000 lei"), ("C2\n90", BASE), ("Clădirea C2 | 90,50", BASE), ("Construcția 2 | 90", BASE), ("2000", BASE + "\nNr. 2000"),
                                       ("90 lei", BASE), ("C2 | casă | 54 mp | 90", BASE)])
def test_suma_dintr_un_tabel_nu_se_pierde(monkeypatch, said, base):
    r = after(monkeypatch, said, base=base)
    assert r["partial"] is True and "nu le-am putut lega" in r["motiv"] and r["impozit"] == ["1000.50"]


@pytest.mark.parametrize("said", ["C2 | casă | 54 mp", "C2, nr. 90 din 02.03.2026", "Corp C1, an 2026", "program 08.00-16.00", "Nr. 2000", "Total 150,00"])
def test_ce_nu_e_suma_nu_da_alarma(monkeypatch, said):
    r = after(monkeypatch, said, base=BASE + "\nTotal 150,00")
    assert (r["partial"], r["motiv"], r["impozit"]) == (False, "", ["1000.50"])


def test_valoarea_fara_doua_puncte_si_alte_rubrici(tmp_path):
    assert certificate(tmp_path, "Valoare impunere teren: 500", V + "1000", "Valoare impozabila mijloace de transport: 700", "Valoarea impozabila se stabileste conform legii") == ("citit", ["1000"], "")
    assert certificate(tmp_path, "Valoare imp. cladire: 1000") == ("citit", ["1000"], "")
    assert certificate(tmp_path, V + "1000", "Valoare impozabila: 2000")[:2] == ("partial", [])
