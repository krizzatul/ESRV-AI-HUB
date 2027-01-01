"""0.19.6: străzile și prenumele se scriu cu diacritice în piese, deși PAD-ul și extrasele nu le au. Toate numele sunt inventate."""
import pytest

from app import cpgen, scriere
from app import actualizare as act
from .test_actualizare import body, dxf, extras, files, form  # noqa: F401


@pytest.mark.parametrize("t,want", [
    ("UAT COBADIN, Loc. Cobadin, Str. Ciresilor Nr. 9", "UAT COBADIN, Loc. Cobadin, Str. Cireșilor Nr. 9"),
    ("str. Vîntului nr. 9", "str. Vântului nr. 9"), ("Str. CIRESILOR Nr. 9", "Str. CIREȘILOR Nr. 9"),
    ("Loc. Costinesti, Str. Stefan cel Mare Nr. 1", "Loc. Costinești, Str. Ștefan cel Mare Nr. 1"), ("Sos. Constantei Nr. 2", "Șos. Constanței Nr. 2"),
    ("Str. Mihail Kogalniceanu Nr. 4", "Str. Mihail Kogălniceanu Nr. 4"), ("Str. Nicolae Balcescu, Ciresilor", "Str. Nicolae Bălcescu, Ciresilor"),
    ("Str. Marii Uniri Nr. 3", "Str. Marii Uniri Nr. 3"), ("Str. Teilor Nr. 9A", "Str. Teilor Nr. 9A"), ("Str. Necunoscuta Nr. 1", "Str. Necunoscuta Nr. 1"), ("Parcela A1/2", "Parcela A1/2")])
def test_strazile(t, want):
    assert scriere.text(t) == want and scriere.text(want) == want


@pytest.mark.parametrize("t,want", [("propr. Popescu Stefana", "propr. Popescu Ștefana"), ("propr. POPESCU IONUT", "propr. POPESCU IONUȚ"), ("propr. Saracu Ioana", "propr. Saracu Ioana"),
                                    ("IE 200001 (Str. Garii)", "IE 200001 (Str. Gării)"), ("Teren C.L. Costinesti", "Teren C.L. Costinești"), ("IE 200001 Stefan", "IE 200001 Stefan")])
def test_vecinii(t, want):
    """Numele de familie nu se ghicesc."""
    assert scriere.vecin(t) == want


def test_numele_stiute_au_diacritice_si_apar_o_data():
    for known in (scriere.STRAZI, scriere.PRENUME):
        words = known.replace("\n", " ").split(", ")
        assert all(not w.strip().isascii() for w in words) and len({scriere._key(w.strip()) for w in words}) == len(words)


def test_memoriul_are_diacritice_iar_cp_ul_nu(files):  # noqa: F811
    for f in files:
        if f["tip"] == "extras":
            f["adresa"] = "Loc. Test, Str. Fantanii Nr. 7, Jud. Constanta"
        for t in f.get("texte", []):
            t["t"] = t["t"].replace("IE 3", "propr. Popescu Stefan")
    d = act.build(files, form(files, nr_cp="1"))
    m = body(act.memoriu(d))
    assert "Str. Fântânii Nr. 7" in m and "propr. Popescu Ștefan" in m and "Fantanii" not in m
    assert "Fântânii" not in cpgen.cpxml(d).decode()
    assert "Fântânii" not in cpgen.plan_name(d["adresa"])


@pytest.mark.parametrize("adresa", ["Loc. Test, Parcela A1/2", "Loc. Test"])
def test_cp_fara_strada(files, adresa):  # noqa: F811
    assert "None<" not in cpgen.cpxml({**act.build(files, form(files, nr_cp="1")), "adresa": adresa}).decode()
