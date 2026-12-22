"""Calcule topografice exacte: suprafață, perimetru, distanțe, orientări și trecerea Stereo 70 ↔ coordonate geografice.

Le face programul, nu modelul AI, care greșește la cifre. Convenția e cea românească: X spre nord, Y spre est, orientări în
grade centezimale (gon) de la nord, în sensul acelor de ceasornic. Suprafața e cea din planul de proiecție Stereo 70.
"""
import functools
import math
import re

MAX_POINTS = 2000
X_RO, Y_RO = (220_000, 760_000), (110_000, 900_000)        # limitele României în Stereo 70
GEO_NOTE = ("Trecerea Stereo 70 ↔ geografice (ETRS89) e făcută cu parametri Helmert pentru toată țara, cu precizie de 1,5–3 m: "
            "bună pentru localizare pe hartă, nu pentru lucrări. Pentru lucrări folosește TransDatRO.")


class TopoError(ValueError):
    pass


def ro(v: float, dec: int = 2) -> str:
    """1234567.891 → 1.234.567,89"""
    return f"{v + 0.0:,.{dec}f}".replace(",", " ").replace(".", ",").replace(" ", ".")


# ============================================================ citirea coordonatelor
_NUM = re.compile(r"[-+]?\d[\d.,]*$")
_DMS = re.compile(r"(\d{1,3})\s*[°ºd]\s*(\d{1,2})\s*['’′]\s*(\d{1,2}(?:[.,]\d+)?)\s*(?:\"|”|″|'')?\s*([NSEVW])?", re.I)


def _num(t: str):
    t = t.strip()
    if not _NUM.match(t):
        return None
    t = t.rstrip(".,")
    c, p = t.rfind(","), t.rfind(".")
    if c >= 0 and p >= 0:                                    # ultimul semn e cel zecimal, celălalt desparte miile
        t = t.replace("." if c > p else ",", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def _split(line: str) -> list:
    line = re.sub(r"\b[XYZHNE]\s*[=:]\s*", " ", line, flags=re.I)
    line = re.sub(r"(?<=\d)\s*m\b", " ", line)
    if re.search(r"[;\t|]", line):
        parts = re.split(r"[;\t|]", line)
        parts = [q for x in parts for q in x.split()]
    else:
        parts = line.split()
        if len(parts) == 1 or any(x.strip(",").count(",") > 1 for x in parts):
            parts = [q for x in parts for q in x.split(",")]           # CSV: 1,305123.45,789456.12
    return [x.strip(" ,()[]") for x in parts if x.strip(" ,()[]")]


def _is_xy(a, b) -> bool:
    lo, hi = min(X_RO[0], Y_RO[0]), max(X_RO[1], Y_RO[1])
    return lo <= a <= hi and lo <= b <= hi


def _is_geo(a, b) -> bool:
    return (43 <= a <= 49 and 20 <= b <= 30) or (43 <= b <= 49 and 20 <= a <= 30)


def _line(line: str):
    """(nume, a, b, z) dintr-un rând sau None."""
    dms = _DMS.findall(line)
    if len(dms) == 2:
        v = [int(d) + int(m) / 60 + float(s.replace(",", ".")) / 3600 for d, m, s, _ in dms]
        head = _split(line[:_DMS.search(line).start()])
        return (head[0] if head else ""), v[0], v[1], None
    parts = _split(line)
    vals = [_num(p) for p in parts]
    name = ""
    if len(parts) >= 3 and (vals[0] is None or (vals[1] is not None and vals[2] is not None and re.fullmatch(r"\d{1,6}\.?", parts[0])
                                                 and (_is_xy(vals[1], vals[2]) or _is_geo(vals[1], vals[2]) or len(parts) == 4))):
        name, vals = parts[0].rstrip("."), vals[1:]
    if len(vals) < 2 or vals[0] is None or vals[1] is None:
        return None
    return name[:20], vals[0], vals[1], vals[2] if len(vals) > 2 else None


def parse(text: str, strict: bool = False) -> dict:
    """Punctele dintr-un text lipit. strict (în chat): doar rânduri care sunt sigur coordonate din România."""
    pts, notes, swapped, bad = [], [], None, 0
    for line in str(text or "").replace("\r", "\n").split("\n"):
        if not line.strip():
            continue
        r = _line(line)
        if r is None or (strict and not (_is_xy(r[1], r[2]) or _is_geo(r[1], r[2]))):
            h = re.findall(r"\b([XYNE])\b", line.upper())
            if not pts and len(h) >= 2 and {h[0], h[1]} in ({"X", "Y"}, {"N", "E"}):
                swapped = h[0] in "YE"                        # antetul spune ordinea coloanelor
            elif re.search(r"\d{3}", line):
                bad += 1
            continue
        pts.append(r)
        if len(pts) > MAX_POINTS:
            raise TopoError(f"Cel mult {MAX_POINTS} de puncte odată.")
    if not pts:
        return {"points": [], "system": "", "notes": []}
    if bad and not strict:
        notes.append(f"{bad} {'rând nu a fost înțeles și a fost sărit' if bad == 1 else 'rânduri nu au fost înțelese și au fost sărite'}.")
    if all(_is_geo(p[1], p[2]) for p in pts):
        system = "geo"
        pts = [(n, *((a, b) if a > b else (b, a)), z) for n, a, b, z in pts]                   # latitudinea e mereu mai mare în România
    elif all(_is_xy(p[1], p[2]) for p in pts):
        system = "stereo70"
        if swapped is None and all(p[1] > X_RO[1] for p in pts) and all(p[2] <= X_RO[1] for p in pts):
            swapped = True
            notes.append("Prima coloană nu poate fi X (nord) în Stereo 70, deci am citit coloanele ca Y (est), X (nord).")
        elif swapped is None:
            notes.append("Am citit coloanele ca X (nord), Y (est). Dacă sunt invers, suprafața și distanțele rămân bune, dar orientările nu.")
    else:
        system = "local"
        if len(pts) > 1 and all(not n and z is not None for n, _, _, z in pts) and all(b[1] - a[1] == 1 and a[1] % 1 == 0 for a, b in zip(pts, pts[1:])):
            pts = [(str(int(a)), b, z, None) for _, a, b, z in pts]      # 1, 2, 3… în prima coloană: numere de punct, nu X
            notes.append("Prima coloană (1, 2, 3…) am citit-o ca număr de punct.")
        if swapped is None:
            notes.append("Coordonate locale, citite ca X (nord), Y (est).")
    if swapped and system != "geo":
        pts = [(n, b, a, z) for n, a, b, z in pts]
    out = [{"n": n or str(i + 1), "x": a, "y": b, "z": z} for i, (n, a, b, z) in enumerate(pts)]
    return {"points": out, "system": system, "notes": notes}


# ============================================================ transformarea
@functools.lru_cache(maxsize=2)
def _tr(to_geo: bool):
    import pyproj
    pyproj.network.set_network_enabled(False)
    a, b = ("EPSG:3844", "EPSG:4258") if to_geo else ("EPSG:4258", "EPSG:3844")
    return pyproj.Transformer.from_crs(a, b, always_xy=True)


def to_geo(x: float, y: float) -> tuple:
    lon, lat = _tr(True).transform(y, x)
    return lat, lon


def to_stereo(lat: float, lon: float) -> tuple:
    y, x = _tr(False).transform(lon, lat)
    return x, y


# ============================================================ calcule
def orientation(a: dict, b: dict) -> float:
    return math.degrees(math.atan2(b["y"] - a["y"], b["x"] - a["x"])) / 0.9 % 400


def dist(a: dict, b: dict) -> float:
    return math.hypot(b["x"] - a["x"], b["y"] - a["y"])


def area(p: list) -> float:
    """Suprafața (Gauss), cu originea mutată în primul punct ca să nu se piardă cifre."""
    x0, y0 = p[0]["x"], p[0]["y"]
    q = [(a["x"] - x0, a["y"] - y0) for a in p]
    return math.fsum(q[i][0] * q[(i + 1) % len(q)][1] - q[(i + 1) % len(q)][0] * q[i][1] for i in range(len(q))) / 2


def crossings(p: list) -> list:
    """Laturile care se taie: ordinea punctelor e greșită și suprafața nu are sens."""
    def side(a, b, c):
        return (b["x"] - a["x"]) * (c["y"] - a["y"]) - (b["y"] - a["y"]) * (c["x"] - a["x"])
    n, out = len(p), []
    if n > 400:
        return out
    for i in range(n):
        a, b = p[i], p[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            c, d = p[j], p[(j + 1) % n]
            if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
                out.append((f"{a['n']}–{b['n']}", f"{c['n']}–{d['n']}"))
    return out


def compute(text: str, strict: bool = False) -> dict:
    r = parse(text, strict)
    p, notes = r["points"], r["notes"]
    if not p:
        return r
    if r["system"] == "geo":
        for q in p:
            q["lat"], q["lon"] = q["x"], q["y"]
            q["x"], q["y"] = to_stereo(q["lat"], q["lon"])
        notes.append(GEO_NOTE)
    elif r["system"] == "stereo70":
        for q in p:
            q["lat"], q["lon"] = to_geo(q["x"], q["y"])
        if not strict:
            notes.append(GEO_NOTE)
    if len(p) > 3 and dist(p[0], p[-1]) < 0.0005:
        p.pop()
        notes.append("Ultimul punct e același cu primul; l-am luat o singură dată.")
    twice = [f"{a['n']} și {b['n']}" for a, b in zip(p, p[1:]) if dist(a, b) < 0.0005]
    if twice:
        notes.append("Puncte suprapuse, unul după altul: " + "; ".join(twice[:5]) + ".")
    closed = len(p) >= 3
    pairs = list(zip(p, p[1:] + p[:1])) if closed else list(zip(p, p[1:]))
    r["sides"] = [{"a": a["n"], "b": b["n"], "d": dist(a, b), "t": orientation(a, b) if dist(a, b) > 0 else None} for a, b in pairs]
    r["length"] = math.fsum(s["d"] for s in r["sides"])
    r["area"] = None
    if closed:
        x = crossings(p)
        if x:
            notes.insert(0, "Conturul se intersectează pe el însuși (laturile " + ", ".join(" cu ".join(q) for q in x[:3])
                         + "): ordinea punctelor e greșită, iar suprafața nu e valabilă.")
        else:
            r["area"] = abs(area(p))
    return r


# ============================================================ în chat
RULES = ("Sub întrebare primești «CALCULE EXACTE», făcute de program din coordonatele utilizatorului și deja afișate lui. "
         "Folosește cifrele exact cum sunt date. Nu recalcula suprafața, distanțele, orientările sau coordonatele și nu repeta tabelul.")


def for_chat(text: str):
    """(ce vede utilizatorul, ce primește modelul) sau None când mesajul nu conține o listă de coordonate."""
    try:
        r = compute(text, strict=True)
    except TopoError:
        return None
    p = r["points"]
    if len(p) < 2:
        return None
    head = []
    if r["area"] is not None:
        head.append(f"suprafață **{ro(r['area'])} m²** ({ro(r['area'] / 10_000, 4)} ha)")
    head.append(f"{'perimetru' if len(p) > 2 else 'distanță'} **{ro(r['length'])} m**")
    if len(p) == 2 and r["sides"][0]["t"] is not None:
        head.append(f"orientare **{ro(r['sides'][0]['t'], 4)}ᵍ**")
    rows = "\n".join(f"| {s['a']}–{s['b']} | {ro(s['d'], 3)} | {ro(s['t'], 4) if s['t'] is not None else '–'} |" for s in r["sides"][:60])
    show = f"**Calcul exact** ({len(p)} puncte): " + " · ".join(head) + "\n\n"
    if len(p) > 2:
        show += "| Latura | Distanța (m) | Orientarea (gon) |\n|---|---|---|\n" + rows + "\n\n"
    if len(r["sides"]) > 60:
        show += "Sunt afișate primele 60 de laturi; toate sunt în Calcule.\n\n"
    if r["notes"]:
        show += "\n".join(f"- {n}" for n in r["notes"]) + "\n\n"
    geo = "\n".join(f"{q['n']}: lat {q['lat']:.6f}, lon {q['lon']:.6f}" for q in p[:20]) if r["system"] != "local" else ""
    model = "CALCULE EXACTE\n" + show + (f"Coordonate geografice aproximative (±3 m, doar pentru localizare):\n{geo}" if geo else "")
    return show + "---\n\n", model


def dxf(r: dict) -> bytes:
    """Conturul și punctele, în metri (est pe axa X a desenului, nord pe Y)."""
    import io

    import ezdxf
    doc = ezdxf.new("R2004")
    doc.header["$INSUNITS"] = 6
    for name, color in (("Contur", 1), ("Puncte", 5), ("Numere", 7)):
        doc.layers.add(name, color=color)
    ms, p = doc.modelspace(), r["points"]
    ms.add_lwpolyline([(q["y"], q["x"]) for q in p], close=len(p) >= 3, dxfattribs={"layer": "Contur"})
    h = max(0.2, min(2.0, r["length"] / max(len(p), 1) / 20))
    for q in p:
        ms.add_point((q["y"], q["x"], q["z"] or 0), dxfattribs={"layer": "Puncte"})
        ms.add_text(q["n"], height=h, dxfattribs={"layer": "Numere", "insert": (q["y"] + h / 2, q["x"] + h / 2)})
    f = io.StringIO()
    doc.write(f)
    return f.getvalue().encode("utf-8")
