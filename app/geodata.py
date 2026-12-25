"""Fișiere de lucru cadastrale, citite exact: CP (.cpxml, ANCPI), carnet Carlson/SurvCE (.rw5) și puncte Carlson (.crd).

Modelul primește un rezumat ordonat, cu suprafețele calculate din coordonate și cu nepotrivirile găsite, nu fișierul brut.
Peste tot X e spre nord și Y spre est, ca în PAD; în CP axele sunt invers și se întorc aici.
"""
import math
import re
import struct
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

from . import doctext, topo

EXT = {".cpxml", ".rw5", ".crd"}
MAX_SHOWN = 1500


class GeoError(ValueError):
    pass


def read(path: Path) -> dict:
    ext = path.suffix.lower()
    text, note = {".cpxml": cpxml, ".rw5": rw5, ".crd": crd}[ext](path)
    return {"text": text, "images": [], "note": note}


def _table(head: str, rows: list) -> list:
    more = [f"[… încă {len(rows) - MAX_SHOWN} rânduri]"] if len(rows) > MAX_SHOWN else []
    return [head, *(" | ".join(str(c) for c in r) for r in rows[:MAX_SHOWN]), *more]


def _points(n: int) -> str:
    return "un punct" if n == 1 else f"{n} puncte" if n % 100 < 20 and n % 100 or n == 0 else f"{n} de puncte"


# ============================================================ CP
def _val(e, tag: str) -> str:
    return (e.get(tag) or "").strip()


def _num(v: str) -> float | None:
    try:
        f = float(v)
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def _address(a: dict | None) -> str:
    if not a:
        return ""
    names = (("STREETTYPE", ""), ("STREETNAME", ""), ("POSTALNUMBER", "nr. "), ("BLOCK", "bl. "), ("ENTRY", "sc. "), ("FLOOR", "et. "), ("APNO", "ap. "), ("DESCRIPTION", ""))
    text = " ".join(p + _val(a, k) for k, p in names if _val(a, k))
    return ", ".join(x for x in (text, f"cod SIRUTA localitate {_val(a, 'SIRUTA')}" if _val(a, "SIRUTA") else "", "intravilan" if _val(a, "INTRAVILAN") == "true" else
                                 "extravilan" if _val(a, "INTRAVILAN") == "false" else "") if x)


def _contour(points: list, key: str, id_: str, what: str, warn: list) -> tuple:
    """Punctele unui teren sau ale unei construcții: (rânduri, suprafața calculată)."""
    p = []
    for q in points:
        if _val(q, key) == id_:
            east, north = _num(_val(q, "X")), _num(_val(q, "Y"))
            if east is None or north is None:
                warn.append(f"{what}: punctul {_val(q, 'NO')} nu are coordonate valide.")
                continue
            p.append({"n": _val(q, "NO"), "x": north, "y": east})
    p.sort(key=lambda q: (_num(q["n"]) is None, _num(q["n"]) or 0, q["n"]))
    if len(p) < 3:
        warn.append(f"{what}: conturul lipsește sau are mai puțin de 3 puncte.")
        return p, None
    if topo.crossings(p):
        warn.append(f"{what}: conturul se intersectează pe el însuși, deci suprafața nu se poate calcula.")
        return p, None
    return p, abs(topo.area(p))


def _contour_rows(p: list) -> list:
    return _table("Punct | X nord (m) | Y est (m) | Latura până la următorul (m)",
                  [(a["n"], f"{a['x']:.3f}", f"{a['y']:.3f}", f"{topo.dist(a, b):.3f}") for a, b in zip(p, p[1:] + p[:1])]) if len(p) > 2 else []


_SHOWN = {"Address", "Land", "Parcel", "Building", "Points", "Person", "Deed", "FileDescription"}


def cp_tables(path: Path) -> dict:
    """Tabelele CP-ului: {"Land": [{câmp: valoare}], "Building": [...], "Points": [...], …}"""
    raw = path.read_bytes()
    if b"<!DOCTYPE" in raw or "<!DOCTYPE".encode("utf-16-le") in raw or "<!DOCTYPE".encode("utf-16-be") in raw:
        raise GeoError("Fișierul CP conține definiții care nu au ce căuta într-un CP; nu îl citesc.")
    try:
        root = ElementTree.fromstring(raw)
    except (ElementTree.ParseError, ValueError, LookupError):
        raise GeoError("Fișierul CP e stricat: nu e XML valid.") from None
    t: dict = {}
    for e in root:
        t.setdefault(e.tag.rpartition("}")[2], []).append({c.tag.rpartition("}")[2]: (c.text or "") for c in e})
    if root.tag.rpartition("}")[2].upper() != "CPXML" or not (t.get("Land") or t.get("Points")):
        raise GeoError("Fișierul nu e un CP: lipsesc imobilul și punctele.")
    return t


def cp_data(path: Path) -> dict:
    """Terenul, construcțiile, persoanele și actele din CP, ca date."""
    t = cp_tables(path)
    addr, points, warn = {_val(a, "ADDRESSID"): a for a in t.get("Address", [])}, t.get("Points", []), []
    lands = [{"cad": _val(l, "PAPERCADNO"), "cf": _val(l, "PAPERLANDBOOKNO"), "mp": _num(_val(l, "MEASUREDAREA")), "acte": _num(_val(l, "PARCELLEGALAREA")),
              "strada": _val(addr.get(_val(l, "ADDRESSID"), {}), "STREETTYPE"), "strada_nume": _val(addr.get(_val(l, "ADDRESSID"), {}), "STREETNAME"),
              "strada_nr": _val(addr.get(_val(l, "ADDRESSID"), {}), "POSTALNUMBER"), "categorii": [_val(x, "USECATEGORY") for x in t.get("Parcel", []) if _val(x, "LANDID") == _val(l, "LANDID")],
              "mentiuni": next((_val(x, "NOTES") for x in t.get("Parcel", []) if _val(x, "LANDID") == _val(l, "LANDID") and _val(x, "NOTES")), ""), "puncte": _contour(points, "IMMOVABLEID", _val(l, "LANDID"), "Teren", warn)[0]} for l in t.get("Land", [])]
    blds = [{"nr": _val(b, "BUILDNO"), "destinatie": _val(b, "BUILDINGDESTINATION"), "acte": _val(b, "ISLEGAL") == "true", "niveluri": _val(b, "LEVELSNO"),
             "mp": _num(_val(b, "MEASUREDAREA")), "desfasurata": _num(_val(b, "TOTALAREA")), "mp_acte": _num(_val(b, "LEGALAREA")), "strada": _val(addr.get(_val(b, "ADDRESSID"), {}), "STREETTYPE"), "siruta": _val(addr.get(_val(b, "ADDRESSID"), {}), "SIRUTA"),
             "note": _val(b, "NOTES"), "puncte": _contour(points, "BUILDINGID", _val(b, "BUILDINGID"), "C" + _val(b, "BUILDNO"), warn)[0]} for b in t.get("Building", [])]
    people = []
    for x in t.get("Person", []):                             # FIRSTNAME ține numele de familie
        a = addr.get(_val(x, "ADDRESSID"), {})
        people.append({"familie": _val(x, "FIRSTNAME"), "prenume": _val(x, "LASTNAME"), "sirsup": _val(a, "SIRSUP"), "tip_strada": _val(a, "STREETTYPE"), "numar": _val(a, "POSTALNUMBER"),
                       "bloc": _val(a, "BLOCK"), "scara": _val(a, "ENTRY"), "etaj": _val(a, "FLOOR"), "ap": _val(a, "APNO"), "nume": " ".join(v for v in (_val(x, "FIRSTNAME"), _val(x, "LASTNAME")) if v), "fizica": _val(x, "ISPHYSICAL") != "false", "cnp": _val(x, "IDCODE"), "serie": _val(x, "IDCARDSERIALNO"),
                       "nrci": _val(x, "IDCARDNUMBER"), "tel": _val(x, "PHONE"), "email": _val(x, "EMAIL"), "siruta": _val(a, "SIRUTA"), "strada": _val(a, "STREETNAME"),
                       "nr": ", ".join([_val(a, "POSTALNUMBER"), *(f"{p} {_val(a, k)}" for k, p in (("BLOCK", "bl."), ("ENTRY", "sc."), ("FLOOR", "et."), ("APNO", "ap.")) if _val(a, k))]).strip(", ")})
    deeds = [{"nr": _val(x, "DEEDNUMBER"), "data": re.sub(r"^(\d{4})-(\d\d)-(\d\d).*", r"\3.\2.\1", _val(x, "DEEDDATE")), "tip": _val(x, "DEEDTYPE"), "emitent": _val(x, "AUTHORITY")} for x in t.get("Deed", [])]
    return {"terenuri": lands, "constructii": blds, "persoane": people, "acte": deeds, "siruta": next((_val(addr.get(_val(l, "ADDRESSID"), {}), "SIRUTA") for l in t.get("Land", [])), ""),
            "sirsup": next((_val(addr.get(_val(l, "ADDRESSID"), {}), "SIRSUP") for l in t.get("Land", [])), ""), "intravilan": next((_val(x, "INTRAVILAN") == "true" for x in t.get("Parcel", [])), True),
            "impozit": {_val(b, "BUILDNO"): _val(b, "TAXVALUE") for b in t.get("Building", [])}}


def cpxml(path: Path) -> tuple:
    t = cp_tables(path)
    lands, points = t.get("Land", []), t.get("Points", [])
    addr = {_val(a, "ADDRESSID"): a for a in t.get("Address", [])}
    warn, out = [], ["FIȘIER CP (ANCPI), citit exact de program"]
    for f in t.get("FileDescription", []):
        out.append(", ".join(x for x in (f"operațiune: {_val(f, 'OPERATIONTYPE')}", f"întocmit de {_val(f, 'LICENSEDNAME')}, autorizație {_val(f, 'LICENSENUMBER')}",
                                         f"versiunea programului {_val(f, 'FILEVERSION')}", f"nume fișier {_val(f, 'FILENAME')}") if x))
    streets: dict = {}
    for n, l in enumerate(lands, 1):
        lid, name = _val(l, "LANDID"), "Teren" if len(lands) == 1 else f"Teren {n}"
        a = addr.get(_val(l, "ADDRESSID"))
        p, area = _contour(points, "IMMOVABLEID", lid, name, warn)
        said, parcels = _num(_val(l, "MEASUREDAREA")), [x for x in t.get("Parcel", []) if _val(x, "LANDID") == lid]
        out += ["", name.upper(), f"nr. cadastral {_val(l, 'PAPERCADNO') or '–'}, carte funciară {_val(l, 'PAPERLANDBOOKNO') or '–'}, adresa: {_address(a) or '–'}",
                f"suprafața măsurată {_val(l, 'MEASUREDAREA') or '–'} mp, din acte {_val(l, 'PARCELLEGALAREA') or '–'} mp" + (f", calculată din coordonate {area:.2f} mp" if area else "")]
        out += _contour_rows(p)
        if area and said is not None and abs(area - said) > 1:
            warn.append(f"{name}: suprafața scrisă este {said:g} mp, dar din coordonate ies {area:.2f} mp.")
        if a:
            streets.setdefault((_val(a, "STREETNAME").lower(), _val(a, "POSTALNUMBER").lower()), set()).add(_val(a, "STREETTYPE"))
        if parcels:
            out += _table("Parcela | Categoria | Suprafața (mp) | Intravilan | Mențiuni", [(_val(x, "NUMBER"), _val(x, "USECATEGORY"), _val(x, "MEASUREDAREA"),
                          "da" if _val(x, "INTRAVILAN") == "true" else "nu", _val(x, "NOTES") or "–") for x in parcels])
            total = [_num(_val(x, "MEASUREDAREA")) for x in parcels]
            if None not in total and said is not None and abs(sum(total) - said) > 0.5:
                warn.append(f"{name}: suma parcelelor este {sum(total):g} mp, iar terenul are {said:g} mp.")
    for b in sorted(t.get("Building", []), key=lambda b: _num(_val(b, "BUILDNO")) or 0):
        name, a = f"Construcția C{_val(b, 'BUILDNO')}", addr.get(_val(b, "ADDRESSID"))
        p, area = _contour(points, "BUILDINGID", _val(b, "BUILDINGID"), name, warn)
        out += ["", name.upper(), f"destinația {_val(b, 'BUILDINGDESTINATION') or '–'}, {'cu acte' if _val(b, 'ISLEGAL') == 'true' else 'fără acte'}, niveluri {_val(b, 'LEVELSNO') or '–'}, "
                f"suprafața la sol {_val(b, 'MEASUREDAREA') or '–'} mp, desfășurată {_val(b, 'TOTALAREA') or '–'} mp" + (f", calculată din coordonate {area:.2f} mp" if area else "")]
        out += [f"mențiuni: {_val(b, 'NOTES')}"] if _val(b, "NOTES") else []
        out += _contour_rows(p)
        said = _num(_val(b, "MEASUREDAREA"))
        if area and said is not None and abs(area - said) > 1:
            warn.append(f"{name}: suprafața scrisă este {said:g} mp, dar din coordonate ies {area:.2f} mp.")
        if a:
            streets.setdefault((_val(a, "STREETNAME").lower(), _val(a, "POSTALNUMBER").lower()), set()).add(_val(a, "STREETTYPE"))
    for x in t.get("Person", []):                             # aceeași stradă scrisă „STR” la proprietar și „SPLAIUL” la imobil
        a = addr.get(_val(x, "ADDRESSID"))
        key = (_val(a, "STREETNAME").lower(), _val(a, "POSTALNUMBER").lower()) if a else None
        if key in streets:
            streets[key].add(_val(a, "STREETTYPE"))
    for (street, no), kinds in streets.items():
        if street and len(kinds) > 1:
            warn.append(f"Aceeași adresă ({street.title()} nr. {no.upper()}) apare cu tipuri diferite de stradă: {', '.join(sorted(kinds))}.")
    again = [k for k, n in Counter(_val(b, "BUILDNO") for b in t.get("Building", [])).items() if n > 1]
    if again:
        warn.append("Numere de construcție repetate: " + ", ".join(f"C{k}" for k in again) + ".")
    if t.get("Person"):
        # în fișierele ANCPI, FIRSTNAME ține numele de familie; le dăm împreună, fără să ghicim
        out += ["", "PERSOANE", *_table("Nume | CNP/CUI | Act de identitate | Adresa", [(" ".join(x_ for x_ in (_val(x, "FIRSTNAME"), _val(x, "LASTNAME")) if x_), _val(x, "IDCODE") or "–",
                " ".join(v for v in (_val(x, "IDCARDTYPE"), _val(x, "IDCARDSERIALNO"), _val(x, "IDCARDNUMBER")) if v) or "–", _address(addr.get(_val(x, "ADDRESSID"))) or "–") for x in t["Person"]])]
    if t.get("Deed"):
        out += ["", "ACTE", *_table("Nr. | Data | Tipul | Emitent", [(_val(x, "DEEDNUMBER"), re.sub(r"^(\d{4})-(\d\d)-(\d\d).*", r"\3.\2.\1", _val(x, "DEEDDATE")), _val(x, "DEEDTYPE"),
                _val(x, "AUTHORITY")) for x in t["Deed"]])]
    for tag, rows in t.items():                               # înscrieri, unități individuale etc.: nu se pierd, chiar dacă nu le ordonăm
        if tag not in _SHOWN:
            out += ["", tag.upper(), *("; ".join(f"{k}={v.strip()}" for k, v in r.items() if v.strip()) for r in rows[:200])]
    out += ["", "NEPOTRIVIRI GĂSITE DE PROGRAM", *(f"- {w}" for w in warn)] if warn else []
    note = "CP citit exact de program" + (f"; {len(warn)} {'nepotrivire' if len(warn) == 1 else 'nepotriviri'} de verificat" if warn else "")
    return "\n".join(out), note


# ============================================================ RW5
_FIELD = re.compile(r"(--|PN|OP|FP|BP|LA|LN|EL|HI|HR|AR|AL|DR|DL|AZ|BR|ZE|VA|CE|SD|HD|BS|BC|NM|DT|TM|UN|SF|AU|N |E )(.*)", re.S)
_STAT = re.compile(r"\b(HSDV|VSDV|HRMS|VRMS|PDOP|SATS|STATUS|AGE)\s*[:,]\s*([A-Z]+|-?[\d.]+)")
_AVG = re.compile(r"^(HSDV|VSDV|PDOP|Number of Satellites) Avg:\s*([\d.]+)")
_HEAD = ("User Defined", "Equipment", "Antenna Type", "Localization File", "Geoid Separation File", "Grid Adjustment File", "RTK Method", "SurvCE Version", "SurvPC Version", "GPS Scale",
         "Entered Rover HR")


def _fields(parts: list) -> dict:
    out: dict = {}
    for i, p in enumerate(parts):
        if m := _FIELD.match(p):
            if m[1] == "--":
                out["--"] = ",".join([m[2], *parts[i + 1:]]).strip()
                break
            out.setdefault(m[1].strip(), m[2].strip())
    return out


def _dms(v: str) -> str:
    """43.570378698 → 43°57'03,78698\""""
    m = re.fullmatch(r"(-?\d+)\.(\d\d)(\d\d)(\d*)", v)
    return f"{m[1]}°{m[2]}'{m[3]},{m[4][:5] or '0'}\"" if m else v


def rw5_data(path: Path) -> dict:
    lines = [x.strip() for x in doctext._plain(path).splitlines() if x.strip()]
    recs = Counter(x.split(",", 1)[0].upper() for x in lines if re.match(r"[A-Za-z0-9]{2,3},", x))
    if not set(recs) & {"JB", "MO", "GPS", "SS", "TR", "OC", "SP", "BP"}:
        raise GeoError("Fișierul nu arată ca un carnet RW5 (Carlson/SurvCE).")
    head, points, order, shots, cur, metres, hr = [], {}, [], [], None, True, ""

    def point(n: str) -> dict:
        if n not in points:
            points[n] = {"n": n, "s": {}}
            order.append(n)
        return points[n]
    for x in lines:
        kind, _, rest = x.partition(",")
        note = x[2:].strip() if x.startswith("--") else ""
        if note:
            if note.startswith("GS,"):
                f = _fields(note.split(","))
                cur = point(f.get("PN", "?"))
                a, b = _num(f.get("N", "")), _num(f.get("E", ""))
                if None not in (a, b, cur.get("x"), cur.get("y")) and math.hypot(a - cur["x"], b - cur["y"]) > 0.05:      # același nume, alt loc: prima determinare nu se pierde
                    cur.setdefault("vechi", []).append({k: v for k, v in cur.items() if k != "vechi"})
                    cur["s"] = {}
                cur.update(x=_num(f.get("N", "")), y=_num(f.get("E", "")), z=_num(f.get("EL", "")), code=f.get("--", cur.get("code", "")), how="GPS")
            elif m := re.match(r"(Valid|Fixed) Readings:\s*(\d+) of (\d+)", note):
                if cur:
                    cur["s"][m[1]] = (int(m[2]), int(m[3]))
            elif m := _AVG.match(note):
                if cur:
                    cur["s"][{"Number of Satellites": "SATS"}.get(m[1], m[1])] = m[2]
            elif cur and (st := _STAT.findall(note)):
                cur["s"].update({{"HRMS": "HSDV", "VRMS": "VSDV"}.get(k, k): v for k, v in st})
            elif note.startswith(_HEAD) and note not in head:
                head.append(note)
            continue
        kind, f = kind.upper(), _fields(rest.split(","))
        if kind == "JB":
            d = re.fullmatch(r"(\d\d)-(\d\d)-(\d{4})", f.get("DT", ""))
            head.insert(0, f"Lucrarea {f.get('NM', '–')}, data din aparat {d[2]}.{d[1]}.{d[3]}" if d else f"Lucrarea {f.get('NM', '–')}, data din aparat {f.get('DT', '–')}")
        elif kind == "MO":
            metres = f.get("UN", "1") == "1"
            head.append(f"Unități: {'metri' if metres else 'PICIOARE'}; factor de scară {f.get('SF', '–')}")
        elif kind == "BP":
            head.append(f"Stația de bază {f.get('PN', '–')}: latitudine {_dms(f.get('LA', '–'))}, longitudine {_dms(f.get('LN', '–'))}")
        elif kind == "LS":
            hr = f.get("HR", "")
            if "HI" in f:
                shots.append(("LS", "înălțimea aparatului " + f["HI"], "înălțimea prismei " + (hr or "–"), "", "", ""))
        elif kind == "GPS":
            cur = point(f.get("PN", "?"))
            cur.update(la=f.get("LA", ""), ln=f.get("LN", ""), h=f.get("EL", ""), hr=hr, how="GPS")
            cur["code"] = f.get("--", cur.get("code", ""))
        elif kind in ("SP", "OC"):
            p = point(f.get("PN") or f.get("OP") or "?")
            if "x" not in p:
                p.update(x=_num(f.get("N", "")), y=_num(f.get("E", "")), z=_num(f.get("EL", "")), code=f.get("--", ""), how="introdus sau calculat")
        elif kind in ("SS", "TR", "BD", "BR", "FD", "FR", "BK"):
            ang = next((f"{k} {f[k]}" for k in ("AR", "AL", "AZ", "BR", "DR", "DL", "BS") if k in f), "–")
            ver = next((f"{k} {f[k]}" for k in ("ZE", "VA", "CE") if k in f), "–")
            dst = next((f"{k} {f[k]}" for k in ("SD", "HD") if k in f), "–")
            shots.append((kind, f"{f.get('OP', '–')} → {f.get('FP') or f.get('BP', '–')}", ang, ver, dst, f.get("--", "") or "–"))
    return {"head": head, "points": points, "order": order, "shots": shots, "metres": metres, "lines": lines}


def rw5(path: Path) -> tuple:
    d = rw5_data(path)
    head, points, order, shots, metres = d["head"], d["points"], d["order"], d["shots"], d["metres"]
    warn = [] if metres else ["Distanțele și coordonatele din fișier sunt în picioare, nu în metri."]
    rows = []
    for n in order:
        p, s = points[n], points[n]["s"]
        fixed, valid = s.get("Fixed"), s.get("Valid")
        if s.get("STATUS", "FIXED") != "FIXED":
            warn.append(f"Punctul {n}: soluție {s['STATUS']}, nu FIXED.")
        elif fixed and fixed[0] < fixed[1]:
            warn.append(f"Punctul {n}: doar {fixed[0]} din {fixed[1]} citiri au soluție fixă.")

        def c(v):
            return f"{v:.3f}" if v is not None else "–"
        rows.append((n, c(p.get("x")), c(p.get("y")), c(p.get("z")), p.get("code") or "–", p.get("how", "–"), s.get("STATUS") or ("FIXED" if fixed and fixed[0] == fixed[1] else "–"),
                     f"{(fixed or valid)[0]}" if fixed or valid else "–", s.get("HSDV", "–"), s.get("VSDV", "–"), s.get("PDOP", "–"), s.get("SATS", "–"), p.get("hr") or "–"))
    out = ["CARNET DE MĂSURĂTORI RW5 (Carlson/SurvCE), citit exact de program", *head]
    if rows:
        out += ["", f"PUNCTE ({len(rows)})", *_table("Punct | X nord (m) | Y est (m) | Z (m) | Cod | Sursa | Soluția | Citiri | Precizie orizontală (m) | Precizie verticală (m) | PDOP | Sateliți | Înălțimea antenei (m)", rows)]
        geo = [(n, _dms(points[n]["la"]), _dms(points[n]["ln"]), points[n]["h"]) for n in order if points[n].get("la")]
        if geo:
            out += ["", *_table("Punct | Latitudine | Longitudine | Înălțime elipsoidală (m)", geo)]
    if shots:
        out += ["", "VIZE CU STAȚIA TOTALĂ (unghiurile sunt scrise ca în fișier)", *_table("Tip | Stație → punct | Orizontal | Vertical | Distanța | Cod", shots)]
    if not rows and not shots:
        raise GeoError("Carnetul RW5 nu conține măsurători.")
    out += ["", "DE VERIFICAT", *(f"- {w}" for w in warn)] if warn else []
    return "\n".join(out), f"carnet citit exact: {_points(len(rows))}" + (f", {len(shots)} vize" if shots else "") + (f"; {len(warn)} de verificat" if warn else "")


# ============================================================ CRD
_CRD_HEAD, _CRD_REC = 104, 66        # nord, est, cotă (double) + descriere (32) + nume (10); verificat pe fișiere reale


def crd(path: Path) -> tuple:
    raw = path.read_bytes()
    if raw[72:87] != b"New CRD Format2":
        if b"\0" not in raw[:4096]:                           # alte programe scriu .crd ca text
            return "PUNCTE (.crd text)\n" + doctext._plain(path), ""
        raise GeoError("Acest .crd e în varianta veche sau cu puncte numerotate, pe care nu o pot citi sigur. Exportă punctele din SurvCE sau Carlson ca TXT ori CSV.")
    body = raw[_CRD_HEAD:]
    if len(body) % _CRD_REC:
        raise GeoError("Fișierul .crd e incomplet sau stricat.")
    rows = []
    for i in range(0, len(body), _CRD_REC):
        x, y, z = struct.unpack_from("<3d", body, i)
        code, name = (b.split(b"\0", 1)[0].decode("cp1250", "replace").strip() for b in (body[i + 24:i + 56], body[i + 56:i + 66]))
        if not all(math.isfinite(v) and abs(v) < 1e8 for v in (x, y, z)):
            raise GeoError("Fișierul .crd e incomplet sau stricat.")
        if name:
            rows.append((name, f"{x:.3f}", f"{y:.3f}", f"{z:.3f}", code or "–"))
    if not rows:
        raise GeoError("Fișierul .crd nu conține puncte.")
    return "\n".join([f"PUNCTE DIN FIȘIER CRD (Carlson/SurvCE), citite exact de program: {len(rows)}", *_table("Punct | X nord (m) | Y est (m) | Z (m) | Cod", rows)]), f"citit exact: {_points(len(rows))}"
