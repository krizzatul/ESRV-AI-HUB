"""0.19.5: localitățile se scriu cu diacritice în piese, deși extrasele și nomenclatorul ANCPI nu le au."""
import pytest

from app import acte, cpgen, localitati


def test_numele_sunt_din_nomenclator():
    names = {localitati._key(x[0]) for x in localitati._all()} | {localitati._key(x[1]) for x in localitati._all()} | {"bucuresti"}
    assert set(localitati._SPELL) <= names
    assert all(not v.isascii() for v in localitati._SPELL.values())


@pytest.mark.parametrize("text, want", [("UAT COSTINESTI, Loc. Costinesti, Str. Costinesti Nr. 4", "UAT COSTINEȘTI, Loc. Costinești, Str. Costinesti Nr. 4"), ("Loc. Hârsova", "Loc. Hârșova"), ("UAT MIHAIL KOGALNICEANU, Loc. Palazu Mic", "UAT MIHAIL KOGĂLNICEANU, Loc. Palazu Mic"),
                                        ("Teren C.L. Costinesti, IE 200001", "Teren C.L. Costinești, IE 200001"), ("Primăria Loc. Poarta Alba", "Primăria Loc. Poarta Albă"), ("UAT TUZLA, Loc. Tuzla", "UAT TUZLA, Loc. Tuzla"),
                                        ("Loc. Valenii de Munte", "Loc. Valenii de Munte"), ("UAT COSTINEŞTI", "UAT COSTINEȘTI"), ("Loc. Negru  Voda", "Loc. Negru Vodă"), ("Loc. Constanta-Sud", "Loc. Constanta-Sud")])
def test_scrierea_cu_diacritice(text, want):
    assert localitati.spelled(text) == want and localitati.spelled(want) == want


def test_emitentul_si_cp():
    a = acte.recognise(["ROMANIA\nJUDETUL CONSTANTA\nPRIMARIA COMUNEI COSTINESTI\nADEVERINTA\nNr. 5"])
    assert a["emitent"] == "Primăria Loc. Costinești"
    assert cpgen.plan_name("UAT COSTINEȘTI, Loc. Costinești, Str. Lungă Nr. 4") == "Costinesti, Str. Lunga Nr. 4"
