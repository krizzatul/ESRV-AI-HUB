"""CP (.cpxml), carnet .rw5 și puncte .crd: date inventate, dar în forma fișierelor reale."""
import random
import struct

import pytest

from app import attach, geodata, topo

from .test_atasamente import ask, curat, ready, up  # noqa: F401 — curat e aplicat automat


def cp(land=600, c1=100, kind="STR", extra="", pts=((0, 0), (30, 0), (30, 20), (0, 20))) -> str:
    def points(key, id_, xy, east=500000.0, north=300000.0):
        return "".join(f"<Points><{key}>{id_}</{key}><NO>{i}</NO><X>{east + x}</X><Y>{north + y}</Y></Points>" for i, (x, y) in reversed(list(enumerate(xy, 1))))
    return f"""<?xml version="1.0" standalone="yes"?><CPXML>
<Address><ADDRESSID>1</ADDRESSID><SIRUTA>123</SIRUTA><INTRAVILAN>true</INTRAVILAN><STREETTYPE>{kind}</STREETTYPE><STREETNAME>Fântânii</STREETNAME><POSTALNUMBER>7</POSTALNUMBER><BLOCK /></Address>
<Address><ADDRESSID>2</ADDRESSID><SIRUTA>123</SIRUTA><INTRAVILAN>true</INTRAVILAN><STREETTYPE>STR</STREETTYPE><STREETNAME>Fântânii</STREETNAME><POSTALNUMBER>7</POSTALNUMBER></Address>
<Building><BUILDINGID>1</BUILDINGID><LANDID>1</LANDID><ADDRESSID>1</ADDRESSID><BUILDNO>1</BUILDNO><MEASUREDAREA>{c1}</MEASUREDAREA><BUILDINGDESTINATION>CL</BUILDINGDESTINATION><ISLEGAL>false</ISLEGAL></Building>
<Deed><DEEDNUMBER>5</DEEDNUMBER><DEEDDATE>2026-02-03T00:00:00Z</DEEDDATE><DEEDTYPE>ACT_NOTARIAL</DEEDTYPE><AUTHORITY>BNP Test</AUTHORITY></Deed>
<Land><LANDID>1</LANDID><PAPERCADNO>100001</PAPERCADNO><ADDRESSID>1</ADDRESSID><MEASUREDAREA>{land}</MEASUREDAREA><PARCELLEGALAREA>610</PARCELLEGALAREA></Land>
<Parcel><LANDID>1</LANDID><NUMBER>1</NUMBER><MEASUREDAREA>600</MEASUREDAREA><USECATEGORY>CC</USECATEGORY><INTRAVILAN>true</INTRAVILAN></Parcel>
<Person><ADDRESSID>2</ADDRESSID><FIRSTNAME>Popescu</FIRSTNAME><LASTNAME>Ion</LASTNAME><IDCODE>1</IDCODE></Person>{extra}
{points("IMMOVABLEID", 1, pts)}{points("BUILDINGID", 1, ((5, 5), (15, 5), (15, 15), (5, 15)))}</CPXML>"""


RW5 = """JB,NMPROBA,DT03-15-2026,TM09:46:12
MO,AD0,UN1,SF1.00000000,EC0,EO0.0,AU0
--SurvCE Version 6.08
--Equipment:   South,  G1+, SN:TEST
BP,PNBAZA,LA43.483337011000,LN28.344822384800,EL53.6344,AG0.0000,PA0.0000,ATARP,SRROVER,--
LS,HR2.1095
GPS,PNS1,LA43.570000000000,LN28.380000000000,EL41.8447,--ST
--GS,PNS1,N {n:.4f},E {e:.4f},EL6.0767,--ST, colț
--Valid Readings: 300 of 300
--Fixed Readings: 290 of 300
--HSDV Avg: 0.0171 SD: 0.0035 Min: 0.0074 Max: 0.0249
--PDOP Avg: 1.2190 Min: 1.1662 Max: 1.3892
--Number of Satellites Avg: 16 Min: 16 Max: 18
GPS,PN2,LA43.570100000000,LN28.380100000000,EL41.9,--GARD
--GS,PN2,N 300010.0000,E 700010.0000,EL7.5,--GARD
--HSDV:0.021, VSDV:0.035, STATUS:FLOAT, SATS:9, AGE:1.0, PDOP:2.100
SP,PN100,N 300000.0000,E 700000.0000,EL10.0000,--PP
LS,HI1.660,HR1.600
SS,OPS1,FP3,AR114.0044,ZE86.0133,SD10.313750,--C
"""


def carnet() -> str:
    n, e = topo.to_stereo(43.95, 28 + 38 / 60)
    return RW5.format(n=n, e=e)


def crd(points, head=b"New CRD Format2") -> bytes:
    return (b"\0" * 8 + b"01-08-2026").ljust(72, b"\0") + head.ljust(32, b"\0") + b"".join(
        struct.pack("<3d", x, y, z) + c.encode("cp1250").ljust(32, b"\0") + n.encode().ljust(10, b"\0") for n, x, y, z, c in points)


def test_cp(user, ollama):
    r = ready(user, "proba.cpxml", cp())
    t = r["text"]
    assert "calculată din coordonate 600.00 mp" in t and "calculată din coordonate 100.00 mp" in t and "NEPOTRIVIRI" not in t
    assert "1 | 300000.000 | 500000.000 | 30.000\n2 | 300000.000 | 500030.000 | 20.000" in t            # X spre nord, punctele în ordine
    assert "STR Fântânii nr. 7" in t and "5 | 03.02.2026 | ACT_NOTARIAL | BNP Test" in t and "C1" in t
    ask(user, "Ce suprafață are terenul?", r)
    assert "calculată din coordonate 600.00 mp" in ollama.last_chat["messages"][-1]["content"]


def test_cp_nepotriviri(user):
    r = ready(user, "a.cpxml", cp(land=650, c1=90, kind="SPLAIUL", extra="<Registration><TYPE>INTAB</TYPE></Registration>"))
    t = r["text"]
    assert "Teren: suprafața scrisă este 650 mp, dar din coordonate ies 600.00 mp." in t and "C1: suprafața scrisă este 90 mp" in t
    assert "suma parcelelor este 600 mp, iar terenul are 650 mp" in t and "SPLAIUL, STR" in t and "TYPE=INTAB" in t
    assert "4 nepotriviri" in r["note"]
    t = ready(user, "a.cpxml", cp(pts=((0, 0), (30, 20), (30, 0), (0, 20))))["text"]
    assert "se intersectează" in t and "600.00" not in t


def test_rw5(user):
    r = ready(user, "a.rw5", carnet())
    t = r["text"]
    s1 = next(x for x in t.splitlines() if x.startswith("S1 | ") and "GPS" in x).split(" | ")
    n, e = topo.to_stereo(43.95, 28 + 38 / 60)                    # grade.minutesecunde, citite la fel ca Stereo 70 din fișier
    assert abs(float(s1[1]) - n) < 0.001 and abs(float(s1[2]) - e) < 0.001 and s1[4] == "ST, colț" and s1[8] == "0.0171"
    assert "43°57'00,00000\"" in t and "15.03.2026" in t and "metri" in t
    assert "Punctul S1: doar 290 din 300" in t and "Punctul 2: soluție FLOAT" in t
    assert "SS | S1 → 3 | AR 114.0044 | ZE 86.0133 | SD 10.313750 | C" in t and "100 | 300000.000 | 700000.000 | 10.000 | PP" in t
    assert "3 puncte, 2 vize; 2 de verificat" in r["note"]
    assert "PICIOARE" in ready(user, "b.rw5", carnet().replace("UN1", "UN2"))["text"]


def test_crd(user):
    pts = [("S1", 300000.1234, 700000.5, 6.0767, "stâlp"), ("PCT0000010", 300001, 700001, -1.5, "")]
    r = ready(user, "a.crd", crd(pts))
    assert "S1 | 300000.123 | 700000.500 | 6.077 | stâlp\nPCT0000010 | 300001.000 | 700001.000 | -1.500 | –" in r["text"]
    assert ready(user, "b.crd", "1,300000,700000,5,C")["text"].endswith("1,300000,700000,5,C")


@pytest.mark.parametrize("name,data,why", [
    ("a.cpxml", "<CPXML><Land>", "XML valid"), ("a.cpxml", "<html><a/></html>", "nu e un CP"), ("a.cpxml", "MZ\0", "XML valid"),
    ("a.cpxml", '<!DOCTYPE x [<!ENTITY a "aaaa">]><CPXML><Land><LANDID>&a;</LANDID></Land></CPXML>', "nu au ce căuta"),
    ("a.rw5", "un text oarecare\nfără înregistrări", "nu arată ca un carnet"), ("a.rw5", "JB,NMX\nMO,UN1", "nu conține măsurători"),
    ("a.crd", crd([("1", 1.0, 2.0, 3.0, "C")])[:-5], "incomplet"), ("a.crd", crd([]), "nu conține puncte"), ("a.crd", crd([("1", 1.0, 2.0, 3.0, "C")], b"Alt format"), "TXT ori CSV"),
    ("a.crd", crd([("1", float("nan"), 2.0, 3.0, "C")]), "stricat")])
def test_fisiere_nepotrivite(user, name, data, why):
    a = up(user, name, data)
    attach.run_pending("rest")
    d = user.get(f"/api/attach/{a['id']}").json()
    assert d["status"] == "eroare" and why in d["note"], d


def test_fisiere_stricate_nu_dau_erori_neasteptate(tmp_path):
    rnd = random.Random(1)
    for ext, good in ((".cpxml", cp().encode()), (".rw5", carnet().encode()), (".crd", crd([("S1", 1.0, 2.0, 3.0, "C")] * 5))):
        for _ in range(150):
            b = bytearray(good)
            for _ in range(rnd.randint(1, 8)):
                b[rnd.randrange(len(b))] = rnd.choice(b"0,.-<>N9\0\xff")
            f = tmp_path / f"x{ext}"
            f.write_bytes(b[:rnd.randint(1, len(b))] if rnd.random() < .5 else b)
            try:
                assert geodata.read(f)["text"]
            except geodata.GeoError:
                pass
