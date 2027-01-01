"""Documentația cadastrală de actualizare: citește extrasul CF, planul, CP-ul și măsurătorile, le compară între ele și scrie piesele în Word.

Cifrele și verificările le face programul, nu modelul AI. Ce nu se poate afla din fișiere (vecinătăți, destinații, ce s-a constatat pe teren)
se completează de om; nimic nu se afirmă în memoriu fără să fi fost bifat. Datele nu se păstrează pe server.
"""
import ctypes
import hashlib
import io
import math
import re
import zipfile
import zlib
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import acte, buletin, cad, carnete, cpgen, extras, fiscal, geodata, localitati, topo, word

EXT = {".pdf", ".dxf", ".dwg", ".cpxml", ".rw5", ".crd", ".txt", ".csv", ".dat", ".asc"}
MAX_POINTS = 5000
EXECUTANT = {"executant": "Ing. Ionescu Gabriel Mihai", "autorizatie": "RO-B-F 2146", "categorie": "A"}      # același la toate lucrările
ROLES = {"", "extras", "dupa", "plan", "eterra", "pad", "cp", "gps", "ts", "atasamente", "padpdf", "cereri", "ci", "incheiere"}
LUNI = "ianuarie februarie martie aprilie mai iunie iulie august septembrie octombrie noiembrie decembrie".split()
DEST = {"CL": "construcție locuință", "CAS": "construcție administrativă și social-culturală", "CIE": "construcție industrială și edilitară", "CA": "construcție anexă"}
# aparatura firmei, aceeași la toate lucrările; fiecare aparat se trece în memoriu doar dacă a fost folosit (vezi _used)
APARATE = {"aparat_gps": "sistemul GPS South G1 cu SN: SG1397126313416EDN, care asigură o precizie de ± 20 mm + 1 ppm RMS",
           "aparat_ts": "stație totală South N6+ cu SN: S160260, care asigură o precizie de măsurare a distanțelor de ±2 mm + 2 ppm * D și o precizie unghiulară de 2’’",
           "aparat_disto": "distomat electronic Leica Disto D2, care asigură o precizie de măsurare a distanțelor de ±1.5 mm / 100 m"}
POZITIONARE = "utilizând serviciul de poziționare în timp real ROMPOS"
MAX_ITEMS = 100                      # construcții, proprietari, acte: la fel în pagină, în rute și în piese
CP, DXF = ("cp",), ("dxf",)          # piesele pe care o problemă gravă le oprește
TOT = CP + DXF
INFO = ()                            # gravă, dar despre un fișier vechi sau despre măsurători: piesele noi nu ies din el
MAX_FILES = 2 * MAX_ITEMS + 50        # acte, buletine și restul fișierelor unei lucrări
FRAME = re.compile(r"cartu[sșş]|chenar", re.I)
CADASTRU = re.compile(r"imobil|cl[aă]diri", re.I)            # straturile din șablonul PAD care ajung în DXF-uri și în CP
MAX_PTS = 5000
COMUN = carnete.COMUN                 # un punct GPS la cel mult atâția metri de unul din stația totală e același punct
COLT, STATIE = 0.05, 0.02            # peste atâția metri, un colț „nu e măsurat”, respectiv două determinări ale stației „nu se potrivesc”
CATEG = {"A": "arabil", "CC": "curti constructii", "V": "vie", "VN": "vie", "VH": "vie", "L": "livada", "P": "pasune", "F": "faneata", "DR": "drum", "N": "neproductiv", "PD": "padure", "HR": "ape curgatoare", "HB": "ape statatoare", "CF": "cai ferate"}


class ActError(ValueError):
    pass


def ro(s: str) -> str:
    return str(s or "").translate(str.maketrans("şţŞŢ", "șțȘȚ")).strip()


def mp1(v) -> str:
    """80.14 → 80.1 (cu punct, ca în PAD și în extras); 73.0 → 73"""
    return f"{v:.1f}".removesuffix(".0")


# ============================================================ citirea fișierelor
def _limit(n: int, what: str) -> None:
    if n > MAX_POINTS:
        raise ActError(f"Fișierul are {n} de {what}, iar limita este de {MAX_POINTS}. Împarte-l în mai multe fișiere, ca să nu se piardă nimic.")


def _new(p: dict, kept: list) -> bool:
    """Punctul e la peste 5 cm de toate cele deja păstrate cu același nume, deci e altul."""
    return all(topo.dist(p, q) > COMUN + 1e-6 for q in kept)


def _ts(text: str) -> dict:
    """Carnetul stației totale South (exportul „_600”): STN/BS/SS urmate de SD (orizontal, zenital, înclinată) și XYZ (est, nord, cotă)."""
    job, day, stations, points, order, shots, last, st = "", "", [], {}, [], [], None, None
    for line in text.splitlines():
        tag, _, rest = line.strip().partition(" ")
        tag, rest = tag.upper(), rest.strip()
        f = [x.strip() for x in rest.split(",")]
        if tag == "JOB":
            job = re.split(r"[\\/]", f[0])[-1].rsplit(".", 1)[0]
        elif tag == "DATE" and (m := re.match(r"(\d{4})-(\d\d)-(\d\d)", rest)):
            day = day or f"{m[3]}.{m[2]}.{m[1]}"
        elif tag in ("STN", "BS", "SS") and len(f) >= 2:
            last = (tag, f[0], topo._num(f[1]), ",".join(f[2:]))
            if tag == "STN":
                st = {"n": f[0], "hi": last[2], "bs": "", "vize": 0, "noi": []}
                stations.append(st)
            elif tag == "BS" and st:
                st["bs"] = f[0]
        elif tag == "SD" and len(f) >= 3 and last and st:
            v = [topo._num(x) for x in f[:3]]
            if None not in v:
                shots.append({"st": st["n"], "hi": st["hi"], "n": last[1], "hr": last[2], "hz": v[0], "v": v[1], "sd": v[2]})
                st["vize"] += 1
        elif tag == "XYZ" and len(f) >= 3 and last:
            v = [topo._num(x) for x in f[:3]]
            if None in v:
                continue
            q = {"n": last[1], "x": v[1], "y": v[0], "z": v[2], "cod": last[3]}
            if last[0] == "SS" and st and last[1] == st["n"] and shots and shots[-1]["n"] == last[1] and (b := points.get(st["bs"])) and topo.dist(q, b[0]) <= 0.5:
                last = (last[0], st["bs"], *last[2:])                      # viza de orientare, scrisă din greșeală cu numele stației
                shots[-1]["n"] = q["n"] = st["bs"]
            if last[0] == "SS" and shots and shots[-1]["n"] == last[1]:
                shots[-1].update(x=v[1], y=v[0], z=v[2])
                if last[1] not in points and st:
                    st["noi"].append(last[1])
            if _new(q, points.setdefault(last[1], [])):               # același nume la altă poziție: se păstrează amândouă
                points[last[1]].append(q)
                order.append(q)
    if not points:
        raise ActError("Carnetul stației totale nu conține puncte.")
    known = {s["n"] for s in stations} | {s["bs"] for s in stations}
    order = [q for q in order if q["n"] not in known or q is points[q["n"]][0]]      # o stație vizată a doua oară e viză de control, semnalată separat
    _limit(len(order), "puncte")
    _limit(len(shots), "vize")
    return {"tip": "ts", "job": job, "data": day, "statii": [s for s in stations if s["vize"]], "puncte": order, "vize": shots,
            "linii": [x.rstrip() for x in text.splitlines()]}


def _points(text: str) -> dict:
    out, seen = [], {}
    for line in text.splitlines():
        f = [x.strip() for x in re.split(r"[;,\t]" if re.search(r"[;,\t]", line) else r"\s+", line.strip())]
        if len(f) < 3 or (a := topo._num(f[1])) is None or (b := topo._num(f[2])) is None or not topo._is_xy(a, b):
            continue
        q = {"n": f[0][:20], "x": a, "y": b, "z": topo._num(f[3]) if len(f) > 3 else None, "cod": f[4][:30] if len(f) > 4 else ""}
        if _new(q, seen.setdefault(f[0], [])):                    # la cel mult 5 cm e aceeași determinare; mai departe e alt punct
            seen[f[0]].append(q)
            out.append(q)
    if not out:
        raise ActError("Nu am găsit puncte: câte unul pe rând, ca număr, X nord, Y est, Z, cod.")
    if all(p["x"] > topo.X_RO[1] for p in out):                   # est, nord
        for p in out:
            p["x"], p["y"] = p["y"], p["x"]
    _limit(len(out), "puncte")
    return {"tip": "puncte", "puncte": out}


def _raw(path: Path) -> str:
    """Textul exact, cu spațiile lui: carnetele au coloane aliniate."""
    b = path.read_bytes()
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("cp1250", "replace")


def _text(path: Path) -> dict:
    t = _raw(path)
    if re.search(r"(?m)^STN\s+\S", t) and re.search(r"(?m)^XYZ\s+\S", t):
        return _ts(t)
    if t.startswith("_'") or re.search(r"_\*\S+_ [U?]\+", t[:3000]):
        raise ActError("E exportul „300” al stației totale. Alege exportul „600” (sau CSV), unde se văd și vizele, și coordonatele.")
    return _points(t)


def _gps(path: Path) -> dict:
    d = geodata.rw5_data(path)
    pts = []
    for n in d["order"]:
        kept: list = []
        for p in (*d["points"][n].get("vechi", []), d["points"][n]):      # un nume folosit de două ori în carnet
            if p.get("x") is None or p.get("y") is None or not _new(p, kept):
                continue
            kept.append(p)
            fx = p["s"].get("Fixed")
            pts.append({"n": n, "x": p["x"], "y": p["y"], "z": p.get("z"), "cod": p.get("code", ""), "fix": p["s"].get("STATUS", "FIXED") == "FIXED" and (not fx or fx[0] == fx[1])})
    _limit(len(pts), "puncte")
    head = "\n".join(d["head"])
    job, day, eq = re.search(r"Lucrarea ([^,\n]+)", head), re.search(r"data din aparat (\d\d\.\d\d\.\d{4})", head), re.search(r"Equipment:\s*([^,]+),\s*([^,]+),\s*SN:\s*([^,\s]+)", head)
    # „--RTK Method: RTCM V3.0, Device: Internal GSM, Network: NTRIP Nearest_4G”; poate apărea de mai multe ori
    net = list(dict.fromkeys(x.strip() for x in re.findall(r"RTK Method:[^\n]*?Network:\s*([^,\n]+)", _raw(path)) if x.strip()))
    start, days = _when(_raw(path))
    return {"tip": "gps", "retea": net[:5], "job": job[1].strip() if job else "", "data": day[1] if day else "", "zile": days or ([day[1]] if day else []), "start": start, "aparat": f"{eq[1].strip()} {eq[2].strip()}" if eq else "", "sn": eq[3] if eq else "",
            "metri": d["metres"], "puncte": pts, "linii": [x.rstrip() for x in _raw(path).splitlines() if x.strip()]}


def _when(raw: str) -> tuple:
    """(când a fost făcut carnetul, zilele în care s-a măsurat): un carnet deschis din nou primește un rând „--DT”; ziua contează doar dacă are și puncte."""
    start, day, days = "", "", []
    for x in raw.splitlines():
        if m := re.match(r"(?:JB,.*?|--)\bDT(\d\d)-(\d\d)-(\d{4})(?:,TM(\d\d:\d\d:\d\d))?", x):
            day = f"{m[2]}.{m[1]}.{m[3]}"
            start = start or f"{m[3]}-{m[1]}-{m[2]} {m[4] or ''}".strip()
        elif day and x.startswith("GPS,") and day not in days:
            days.append(day)
    return start, days


def _spot(e) -> dict:
    """Unde e o entitate, ca omul să o găsească în desen."""
    for k in ("start", "center", "insert", "vtx0"):
        if e.dxf.hasattr(k):
            v = e.dxf.get(k)
            return {"x": round(float(v.y), 2), "y": round(float(v.x), 2)}
    return {"x": 0.0, "y": 0.0}


def _neighbour(t: str) -> bool:
    """Textul din plan poate fi al unui vecin: „IE 100”, „DE 99/4”, „HC 12”, „A 99/3”, „vecin: Popescu Ion”."""
    return bool(re.search(r"\bIE\b|\bvecin|\bpropr|\bnr\.? ?cad|\bstr|drum|alee|canal|teren|domeniu|proprietat|\blot|cvartal|parcel", t, re.I)
                or re.search(r"\b(?:D[EeCcJjNn]|H[CcBbRr]|HCN|Hcn|CCN|C[Nn])\s?\d", t) or re.fullmatch(r"\s*(?:[AVPFLN]|V[Nn]|C[Cc]|L[Vv])\s?\d+(?:/\d+)+\s*", t))


def _plan(path: Path) -> dict:
    """Contururile închise și textele scurte din plan. X nord, Y est."""
    doc, out, seen, texts, lost, twice, many = cad._open(path), [], {}, [], [], [], False
    for e in doc.modelspace():
        k = e.dxftype()
        layer = str(e.dxf.layer) if e.dxf.is_supported("layer") else ""
        if k in ("LWPOLYLINE", "POLYLINE") and FRAME.search(layer):      # chenarul planșei nu e un contur
            continue
        ours = bool(CADASTRU.fullmatch(layer.strip()))            # straturile din care se fac piesele: nimic nu se lasă deoparte pe tăcute
        try:
            if ours and k in ("LINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE", "INSERT", "REGION", "MLINE", "3DFACE", "SOLID"):
                lost.append({"strat": layer, "motiv": f"e {k}, nu polilinie", **_spot(e)})
            elif k in ("LWPOLYLINE", "POLYLINE"):
                if not ours and len(out) >= 300:
                    many = True
                    continue
                curved = False
                if k == "LWPOLYLINE":
                    v = [(p[0], p[1]) for p in e.get_points("xy")]
                    curved, closed = any(abs(p[2]) > 1e-9 for p in e.get_points("xyb")), bool(e.closed)
                else:
                    v, closed = [(p.dxf.location.x, p.dxf.location.y) for p in e.vertices], bool(e.is_closed)
                    curved = bool(e.dxf.flags & 6) or any(abs(p.dxf.bulge) > 1e-9 for p in e.vertices)      # arce sau curbă netezită
                if len(v) > 3 and math.dist(v[0], v[-1]) < 0.0005:
                    v, closed = v[:-1], True
                v = [p for i, p in enumerate(v) if i == 0 or math.dist(p, v[i - 1]) >= 0.0005]
                p = [{"n": str(i), "x": round(float(b), 6), "y": round(float(a), 6)} for i, (a, b) in enumerate(v, 1)]      # mai puține zecimale ar rotunji de două ori până la milimetru
                key = frozenset((round(q["x"], 3), round(q["y"], 3)) for q in p), curved
                why = "polilinia nu e închisă" if not closed else "are sub 3 vârfuri" if len(p) < 3 else f"are {len(p)} de vârfuri, peste limita de {MAX_PTS}" if len(p) > MAX_PTS else \
                    "laturile se intersectează" if topo.crossings(p) else "are suprafața aproape zero" if abs(topo.area(p)) < (0.01 if ours else 0.5) else ""
                if why:
                    if ours:
                        lost.append({"strat": layer, "motiv": why, **(p[0] if p else {"x": 0.0, "y": 0.0})})
                    continue
                one = {"strat": layer, "puncte": p, "mp": abs(topo.area(p)), "arce": curved, "eticheta": ""}
                same = seen.setdefault(key, [])                   # același contur desenat de două ori
                if ours and any(c["strat"].strip().lower() == layer.strip().lower() for c in same):
                    twice.append({"strat": layer, "x": p[0]["x"], "y": p[0]["y"]})
                elif ours and (old := next((c for c in same if not CADASTRU.fullmatch(c["strat"].strip())), None)):
                    old.update(one)                               # rămâne cel de pe stratul din șablon
                elif ours or not same:
                    same.append(one)
                    out.append(one)
            elif k in ("TEXT", "MTEXT") and len(texts) < 3000:
                t = ro(e.plain_text() if k == "MTEXT" else e.dxf.text)
                if 0 < len(t) < 120:
                    texts.append({"t": re.sub(r"\s*\n\s*", ", ", t), "x": float(e.dxf.insert.y), "y": float(e.dxf.insert.x)})
        except (AttributeError, ValueError, TypeError):
            if ours:
                lost.append({"strat": layer, "motiv": f"{k} nu a putut fi citit", "x": 0.0, "y": 0.0})
            continue
    if not out:
        raise ActError("Planul nu are niciun contur închis (polilinie închisă) în modelspace.")
    if many and not any(CADASTRU.fullmatch(c["strat"].strip()) for c in out):
        raise ActError("Planul are peste 300 de contururi și niciunul pe straturile „Imobil” și „Cladiri”, deci nu se poate ști care contează.")
    for c in out:                                                 # „C5” scris în interiorul conturului
        c["eticheta"] = next((t["t"].upper() for t in texts if re.fullmatch(r"C\d{1,3}", t["t"].upper()) and _inside(t, c["puncte"])), "")
    out.sort(key=lambda c: -c["mp"])
    land = next((c for c in out if re.search(r"imobil|limita|teren|parcel", c["strat"], re.I)), None)
    return {"tip": "plan", "contururi": out, "omise": lost, "dublate": twice, "texte": [t for t in texts if land and not re.search(r"inventar|coordonate|suprafat|suprafaț", t["t"], re.I) and _near(t, land["puncte"]) < 60 and _neighbour(t["t"])][:60]}


def _outside(outlines: list, src, tables: dict | None) -> None:
    """La clădirile foarte mici numărul e scris lângă contur: se ia cel mai apropiat, dacă nu încape îndoială."""
    free = [c for c in outlines if BUILD.search(c["strat"]) and not c["eticheta"]]
    used, area = {c["eticheta"] for c in outlines}, {f"C{b['nr']}": b["mp"] for b in (tables or {}).get("constructii", [])}
    for e in src.modelspace().query("TEXT MTEXT") if free else ():
        t = ro(e.plain_text()).strip().upper()
        if not re.fullmatch(r"C\d{1,3}", t) or t in used:
            continue
        q = {"x": float(e.dxf.insert.y), "y": float(e.dxf.insert.x)}
        near = sorted(((_near(q, c["puncte"]), i) for i, c in enumerate(free) if not c["eticheta"] and (t not in area or abs(c["mp"] - area[t]) < 0.1)), key=lambda x: x[0])
        if near and near[0][0] < 5 and (len(near) == 1 or near[1][0] > 2 * near[0][0] + 0.5):
            free[near[0][1]].update({"eticheta": t, "alaturi": True})
            used.add(t)


def _inside(q: dict, p: list) -> bool:
    c = False
    for a, b in zip(p, p[1:] + p[:1]):
        if (a["y"] > q["y"]) != (b["y"] > q["y"]) and q["x"] < (b["x"] - a["x"]) * (q["y"] - a["y"]) / (b["y"] - a["y"]) + a["x"]:
            c = not c
    return c


def _side(q: dict, p: list) -> tuple:
    """(distanța până la contur, indicele laturii celei mai apropiate)"""
    best = (math.inf, 0)
    for i, (a, b) in enumerate(zip(p, p[1:] + p[:1])):
        dx, dy = b["x"] - a["x"], b["y"] - a["y"]
        u = max(0.0, min(1.0, ((q["x"] - a["x"]) * dx + (q["y"] - a["y"]) * dy) / ((dx * dx + dy * dy) or 1)))
        best = min(best, (math.hypot(q["x"] - a["x"] - u * dx, q["y"] - a["y"] - u * dy), i))
    return best


def _near(q: dict, p: list) -> float:
    return _side(q, p)[0]


# ============================================================ folderul lucrării
# La toate lucrările: CP, Documente, Dosar (ce se depune), Masuratori/GPS și TS, OCPI (ce vine după avizare), Planuri.
# PAD.dwg → PAD.pdf; „DXF …” se atașează în „CP, DXF, Masuratori.pdf”; „eTerra …” dă CP-ul și limitele încărcate în eTerra.
FOLDERS = {"cp", "documente", "dosar", "masuratori", "ocpi", "planuri"}


def _key(s: str) -> str:
    return ro(s).lower().translate(str.maketrans("ășțâî", "astai"))


def tree(items: list) -> list:
    """[{path, size, data}] cu căile pornind din folderul lucrării, indiferent ce folder a fost ales sau arhivat."""
    out, roots = [], set()
    for i in items:
        parts = str(i["path"]).replace("\\", "/").strip("/").split("/")
        k = next((k for k, x in enumerate(parts[:-1]) if _key(x) in FOLDERS), None)
        if k is not None:
            roots.add("/".join(parts[:k]))
            out.append({"path": "/".join(parts), "rel": "/".join(parts[k:]), "size": int(i.get("size") or 0), "data": str(i.get("data") or "")[:19]})
    if not out:
        raise ActError("Nu recunosc folderul: ar trebui să conțină CP, Documente, Dosar, Masuratori, OCPI și Planuri.")
    if len(roots) > 1:
        raise ActError(f"Aici sunt {len(roots)} lucrări. Alege folderul unei singure lucrări.")
    return out


def choose(items: list) -> list:
    """Ce fișiere se citesc și cu ce rol: [{path, rol}]."""
    out, pdfs = [], []
    for i in items:
        p = [_key(x) for x in i["rel"].split("/")]
        top, name, ext = p[0], p[-1], Path(p[-1]).suffix
        rol = ""
        if name.startswith("~$"):
            continue
        if top == "cp" and ext == ".cpxml":
            rol = "cp"
        elif top == "planuri" and ext == ".dxf":
            rol = "eterra" if name.startswith("eterra") else "plan"
        elif top == "planuri" and ext == ".dwg" and name.startswith("pad"):
            rol = "pad"
        elif top == "masuratori" and ext == ".rw5":
            rol = "gps"
        elif top == "masuratori" and ext == ".txt" and re.search(r"_600\.txt$", name):
            rol = "ts"
        elif top == "documente" and buletin.NAME.fullmatch(i["rel"].split("/")[-1].strip()):
            rol = "ci"
        elif top == "ocpi" and ext == ".pdf" and "extras" in name:
            rol = "dupa"
        elif top == "ocpi" and ext == ".pdf" and name.startswith("incheiere"):
            rol = "incheiere"
        elif top == "dosar" and ext == ".pdf" and len(p) == 2:            # „Semnate” are aceleași piese, semnate
            if re.match(r"cp\b.*masuratori", name):
                rol = "atasamente"
            elif name == "pad.pdf":
                rol = "padpdf"
            elif re.match(r"cereri\b", name):
                rol = "cereri"
            elif acte.PLAN_NAME.fullmatch(name) or not re.match(r"(pad|cerere|memoriu|releveu|planuri?)\b", name):
                pdfs.append(i)
        if rol:
            out.append({"path": i["path"], "rol": rol})
    named = [i for i in pdfs if re.search(r"/\d+-\d{6,8}\.pdf$", i["rel"]) or "extras" in _key(i["rel"]) or acte.PLAN_NAME.fullmatch(_key(i["rel"]).split("/")[-1])]
    acts = named or pdfs
    cards = sum(x["rol"] == "ci" for x in out)
    for n, most, what in ((len(acts), MAX_ITEMS, "acte în Dosar"), (cards, MAX_ITEMS, "buletine în Documente"), (len(out) - cards, MAX_FILES - 2 * MAX_ITEMS, "planuri, carnete și alte fișiere de citit")):
        if n > most:
            raise ActError(f"Folderul are {n} de {what}, iar limita este de {most}.")
    return [{"path": i["path"], "rol": "extras"} for i in acts] + out


def _attached(path: Path) -> dict:
    """Fișierele atașate în PDF („CP, DXF, Masuratori.pdf”), citite în memorie: numele din PDF nu ajung căi pe disc."""
    import tempfile

    import pypdfium2
    import pypdfium2.raw as R

    from . import archive
    pdf, out, total = pypdfium2.PdfDocument(path), [], 0
    try:
        found = [R.FPDFDoc_GetAttachment(pdf, i) for i in range(min(R.FPDFDoc_GetAttachmentCount(pdf), 50))]
        pages = [pdf[i] for i in range(min(len(pdf), 50))]
        for pg in pages:
            for i in range(min(R.FPDFPage_GetAnnotCount(pg), 200)):
                a = R.FPDFPage_GetAnnot(pg, i)
                if R.FPDFAnnot_GetSubtype(a) == R.FPDF_ANNOT_FILEATTACHMENT:
                    found.append(R.FPDFAnnot_GetFileAttachment(a))
        for f in found:
            n, size = R.FPDFAttachment_GetName(f, None, 0), ctypes.c_ulong()
            b = ctypes.create_string_buffer(max(n, 2))
            R.FPDFAttachment_GetName(f, ctypes.cast(b, ctypes.POINTER(R.FPDF_WCHAR)), n)
            R.FPDFAttachment_GetFile(f, None, 0, size)
            total += size.value
            if total > 300 * 1024 ** 2:
                raise ActError("Atașamentele din PDF sunt prea mari.")
            data = ctypes.create_string_buffer(size.value or 1)
            R.FPDFAttachment_GetFile(f, data, size.value, size)
            raw = data.raw[:size.value]
            one = {"nume": b.raw.decode("utf-16-le", "replace").rstrip("\0")[-200:], "sha": hashlib.sha256(raw).hexdigest(), "cuprins": None}
            try:
                if raw[:2] == b"PK":
                    one["cuprins"] = [[i.file_size, i.CRC] for i in zipfile.ZipFile(io.BytesIO(raw)).infolist() if not i.is_dir()][:3000]
                elif raw[:6] == b"Rar!\x1a\x07":
                    with tempfile.TemporaryDirectory(dir=path.parent) as w:
                        (Path(w) / "a.bin").write_bytes(raw)
                        one["cuprins"] = [list(x) for x in archive._rar_toc(Path(w) / "a.bin")[0]][:3000]
            except (zipfile.BadZipFile, ValueError):
                one["cuprins"] = []
            out.append(one)
    finally:
        pdf.close()
    return {"tip": "atasamente", "fisiere": out}


def _pages(path: Path) -> list:
    import pypdfium2
    pdf = pypdfium2.PdfDocument(path)
    try:
        return [pg.get_textpage().get_text_bounded().replace("\r", "") for pg in [pdf[i] for i in range(min(len(pdf), 200))]]
    finally:
        pdf.close()


def _ruling(path: Path) -> dict:
    """Încheierea OCPI: actele pe care se bazează, imobilul, proprietarii și dacă cererea a fost admisă."""
    raw = "\n".join(_pages(path))
    head = re.search(r"(?i)[iî]ncheiere\s+nr\.?\s*(\d+)\s*/\s*(\d\d)-(\d\d)-(\d{4})", raw)
    # titlul și subsolul se repetă pe fiecare pagină, uneori în mijlocul listei de acte
    t = re.sub(r"\s+", " ", re.sub(r"(?im)^(?:[iî]ncheiere nr\. \d+ / [\d-]+|document care con[tț]ine date|autenticitatea documentului|document semnat cu).*$", "", raw))
    said = m[1] if (m := re.search(r"(?i)[iî]n baza ?:(.*?)(?:tariful achitat|pentru serviciul|v[aă]z[aâ]nd |dispune\b)", t)) else ""
    who = m[1] if (m := re.search(r"(?i)propriet(?:arii|arul|ar) ?: ?(.*?);", t)) else ""
    return {"tip": "incheiere", "nr": head[1] if head else "", "data": f"{head[2]}.{head[3]}.{head[4]}" if head else "", "text": len(t.strip()) > 80,
            "acte": [{"nr": a, "data": b.replace("-", ".")} for a, b in re.findall(r"\bnr\. ?((?i:plan vizat)|\S+?) ?/ ?(\d\d-\d\d-\d{4})", said)][:200], "cad": list(dict.fromkeys(re.findall(r"(?i)nr\. cadastral (\d+)", t)))[:50],
            "proprietari": [x.strip() for x in re.sub(r"(?i)\s*[iî]n cota de .*?de sub B\.\d+(?:(?:,| si| și) ?B\.\d+)*", "", who).split(",") if x.strip()][:MAX_ITEMS],
            "admis": True if re.search(r"(?i)admiterea cererii", t) else False if re.search(r"(?i)respingerea cererii", t) else None}


def _padpdf(path: Path) -> dict:
    """Datele scrise în PAD.pdf: suprafețele, construcțiile cu destinațiile lor, scara."""
    pages = _pages(path)
    t = re.sub(r"\s+", " ", " ".join(pages))                       # rândurile din PDF nu sunt în ordinea de pe foaie, deci nu ne bazăm pe ele

    def one(rx):
        m = re.search(rx, t, re.I)
        return topo._num(m[1]) if m else None
    b = [{"nr": int(m[1]), "destinatie": m[2], "mp": topo._num(m[3]), "note": ro(m[4])[:200]} for m in re.finditer(r"\bC(\d{1,3}) (C[A-Z]{1,3}) (\d+(?:[.,]\d+)?)(?= |$)(.*?)(?=\bC\d{1,3} C[A-Z]{1,3} \d|$)", t)]
    scale = re.search(r"Scara\s*1\s*:\s*(\d+)", t, re.I)
    place = re.search(r"\bLoc\. ([^,]{2,40}), ((?:Str|Bd|Aleea|Calea|Splaiul|Drumul|Intrarea|Stradela|Prelungirea|Pia[tțţ]a|Fund[aă]tura|[SȘŞ]os)\b\.? [^,]{2,60}?),? Nr\. ?(\d+\s?[A-Z]?(?:/\d+)?)(?= |$)", t)      # de lângă dată, cu adresa nouă
    return {"tip": "padpdf", "adresa": f"Loc. {ro(place[1])}, {ro(place[2])} Nr. {place[3].strip()}" if place else "", "pagini": len(pages), "text": len(t.strip()) > 100, "masurata": one(r"masurata a imobilului\s*=\s*([\d.,]+)"), "acte": one(r"din acte a imobilului\s*=\s*([\d.,]+)"),
            "constructii": b, "teren": [{"cat": m[1].upper(), "mp": topo._num(m[2]), "note": ro(m[3]).strip()[:400]} for m in re.finditer(r"\b\d+ (Cc|CC|A|V|VN|VH|L|P|F|DR|Dr|N|PD|HR|HB|CF) (\d+(?:[.,]\d+)?) (?!mp)(.*?)(?= ?\b\d{1,2} (?:Cc|CC|A|V|VN|VH|L|P|F|DR|Dr|N|PD|HR|HB|CF) \d+(?:[.,]\d+)? | Data:| ANEXA| C\d{1,3} C[A-Z]| Total|$)", t)][:5],
            "scara": scale[1] if scale else "", "releveu": sum(bool(re.search(r"\breleveu", _key(p))) for p in pages)}


# ce conține „Cereri si Anexe Lucrare.pdf”, în ordine; cererea, declarația și actele de identitate sunt scanate, deci fără text
PIECES = {"memoriu": "memoriul tehnic", "contur": "inventarul punctelor de contur", "calcul": "calculul analitic", "masurate": "inventarul punctelor măsurate", "gps": "carnetul GPS", "ts": "carnetul stației totale"}
_TITLE = {"memoriu": r"^(anexa\s*nr\.? ?\d+ )?memoriu tehnic(?!;)", "contur": r"inventar de coordonate puncte de contur p", "calcul": r"calculu?l? analitic al suprafetei p", "masurate": r"inventar de coordonate puncte masurate p",
          "gps": r"^carnet de (masuratori|teren) gps", "ts": r"^carnet de (masuratori|teren) (ts|statie|cu statia)"}


def _cereri(path: Path) -> dict:
    out, full = [], ""
    for p in _pages(path):
        t = re.sub(r"\s+", " ", _key(p)).strip()
        k = next((k for k, rx in _TITLE.items() if re.search(rx, t[:300])), "" if len(t) > 40 else "scan")
        if k == "" and out and out[-1] != "scan":
            k = out[-1]
        out.append(k or "altele")
        full += t + " " if k == "memoriu" else ""
    m = re.search(r"supraf\. teren = (\d+(?:[.,]\d+)?) ?mp", full)
    jobs = full[full.find("nume job"):] if "nume job" in full else ""
    jobs = re.split(r"puncte de statie|s-a stationat|limitele imobilului|in urma consultarii", jobs)[0]
    gps, _, ts = jobs.partition("nume job statie")
    acts = m2[1] if (m2 := re.search(r"situatia juridica a imobilului ?:(.*?)descrierea generala", full)) else ""

    def one(rx):
        return m[1].strip() if (m := re.search(rx, full)) else ""
    memo = {"adresa": one(r"adresa imobilului ?: ?(.{3,200}?)\.? ?(?:2\.)? ?tipul lucrarii"), "ie": one(r"\(ie\) nr\. ?(\d+)"), "proprietari": one(r"in proprietate de (.{3,1500}?)\.? situatia juridica"),
            "acte": [list(x) for x in re.findall(r"\bnr\. ?(\S+) din (\d\d\.\d\d\.\d{4})", acts)][:MAX_ITEMS], "gps": gps[:1500], "ts": ts[:1500]} if full else None
    return {"tip": "cereri", "memoriu": memo, "pagini": out, "teren": topo._num(m[1]) if m else None, "corpuri": [[int(n), topo._num(v)] for n, v in re.findall(r"supraf\. corp c(\d+) = (\d+(?:[.,]\d+)?)", full)][:60]}


def read(path: Path, name: str, rol: str = "") -> dict:
    raw = path.read_bytes()
    return {**_read(path, name, rol), "nume": name, "rol": rol, "sha": hashlib.sha256(raw).hexdigest(), "crc": [len(raw), zlib.crc32(raw)]}


def _read(path: Path, name: str, rol: str) -> dict:
    ext = Path(name).suffix.lower()
    if rol == "ci":
        return buletin.read(path, name)
    if rol in ("atasamente", "padpdf", "cereri"):
        return {"atasamente": _attached, "padpdf": _padpdf, "cereri": _cereri}[rol](path)
    if rol == "incheiere":
        return _ruling(path)
    if ext == ".pdf":
        try:
            r = {"tip": "extras", **extras.read(path)}
        except Exception:                                         # orice alt act din Dosar: „număr-ZZLLAAAA.pdf”
            if not rol and (r := _ruling(path))["nr"]:            # încheierea încărcată fără folder
                return r
            if rol != "extras" or not (r := acte.read(path, name)):
                raise
    elif ext == ".cpxml":
        r = {"tip": "cp", **geodata.cp_data(path)}
    elif ext == ".rw5":
        r = _gps(path)
    elif ext == ".dxf":
        r = _plan(path)
    elif ext == ".dwg":
        import tempfile
        with tempfile.TemporaryDirectory(dir=path.parent) as w:
            dxf = cad.dwg_to_dxf(path, Path(w))
            r = _plan(dxf)
            if rol == "pad":
                try:
                    src = cad._open(dxf)
                    r["tabele"] = cpgen.sheet(src)
                    r["puncte"] = cpgen.measured(src)[:MAX_POINTS]
                    _outside(r["contururi"], src, r["tabele"])
                    r["ocpi"] = cpgen.extract(src)                # pentru DXF-ul cerut de OCPI; DWG-ul nu se păstrează
                except Exception:                                 # planul rămâne bun pentru verificări; lipsa DXF-ului apare la verificare
                    r.setdefault("ocpi", "")
    elif ext == ".crd":
        rows = [x.split(" | ") for x in geodata.crd(path)[0].splitlines()[2:]]
        r = {"tip": "puncte", "puncte": [{"n": q[0], "x": float(q[1]), "y": float(q[2]), "z": float(q[3]), "cod": q[4].strip("–")} for q in rows if len(q) == 5]}
    elif ext in EXT:
        r = _text(path)
    else:
        raise ActError("Tipul acesta de fișier nu se folosește aici.")
    return r


# ============================================================ punerea laolaltă
def _day(s: str) -> date | None:
    m = re.search(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", s or "")
    try:
        return date(int(m[3]), int(m[2]), int(m[1])) if m else None
    except ValueError:
        return None


def _fmt(d: date | None) -> str:
    return f"{d:%d.%m.%Y}" if d else ""


def _no_acts(note: str) -> bool:
    """„Fără acte” în mențiunea din PAD, oricum ar fi scris."""
    return bool(re.search(r"\bfara\s+acte\b", cpgen.plain(note).lower()))


def _station(p: dict) -> bool:
    return bool(re.match(r"ST\b", p.get("cod") or "", re.I))


def _combine(by: dict) -> tuple:
    """(punctele din stația totală și GPS puse la un loc, numerele date la două puncte diferite, stațiile GPS nefolosite).

    Stația totală are întâietate: un punct GPS la cel mult 5 cm în plan de unul al ei e același punct, orice nume ar avea.
    Același nume la altă poziție: punctul GPS primește prefixul GPS. Niciun punct aflat la peste 5 cm nu se pierde.
    """
    def same(p, q):
        return topo.dist(p, q) <= COMUN + 1e-6                    # la coordonate mari, 50 mm exact iese 0,05000000004
    def cell(p):
        return round(p["x"] / 0.2), round(p["y"] / 0.2)

    def common(p):                                                # doar punctele din jur, ca să meargă repede și cu mii de puncte
        a, b = cell(p)
        return any(same(p, q) for i in (-1, 0, 1) for j in (-1, 0, 1) for q in grid.get((a + i, b + j), ()))
    seen = {p["n"] for f in by.get("ts", []) for p in f["puncte"]}
    taken = {p["n"] for k in ("ts", "puncte", "gps") for f in by.get(k, []) for p in f["puncte"]}
    out, clash, idle, named = [], [], [], {}                       # named: numele din carnet → punctele păstrate cu el
    grid, fixed = {}, set()                                        # punctele și numele din stația totală
    for f in (*by.get("ts", []), *by.get("puncte", []), *by.get("gps", [])):
        gps = f["tip"] == "gps"
        for p in f["puncte"]:
            if gps and seen and p["n"] not in seen and _station(p):
                idle.append(p["n"])                               # stație GPS nefolosită aici: același fișier GPS servește des mai multe lucrări
                continue
            if gps and common(p) or any(same(p, q) for q in named.get(p["n"], ())):
                continue
            q = p
            if p["n"] in named:                                   # același număr dat la două puncte diferite: se păstrează amândouă
                clash.append(p["n"])
                if gps and p["n"] in fixed:
                    name, i = f"GPS{p['n']}", 1
                    while name in taken:
                        i += 1
                        name = f"GPS{p['n']}_{i}"
                    taken.add(name)
                    q = {**p, "n": name}
            named.setdefault(p["n"], []).append(q)
            out.append(q)
        if not gps:
            fixed = {q["n"] for q in out}
            for q in out:
                grid.setdefault(cell(q), []).append(q)
    return out, clash, idle


def _logs(files: list, renumber: bool = True) -> tuple:
    """(carnetele GPS în ordinea în care s-a măsurat, ce s-a renumerotat).

    Când două carnete folosesc aceleași numere pentru puncte diferite, numerotarea continuă: 1-70 în primul, apoi de la 71 în al doilea. Numele cu litere (S1) nu se schimbă.
    """
    files = [f for _, f in sorted(enumerate(files), key=lambda x: (carnete.first_day(x[1]), x[1].get("start") or "9999", x[0]))]
    files = [f for i, f in enumerate(files) if not f.get("linii") or all(f["linii"] != g.get("linii") for g in files[:i])]      # același carnet, copiat de două ori
    out, moved, spots, top = [], [], {}, 0

    def known(p):
        return any(topo.dist(p, q) <= COMUN + 1e-6 for q in spots.get(p["n"], ()))
    for f in files:
        own = [p for p in f["puncte"] if re.fullmatch(r"\d{1,7}", p["n"])]
        if renumber and out and top and any(p["n"] in spots and not known(p) for p in own):
            ids = {id(p) for p in own if not known(p)}            # un punct cu același număr și același loc e același punct
            f = {**f, "puncte": [{**p, "n": str(int(p["n"]) + top), "carnet": p["n"]} if id(p) in ids else p for p in f["puncte"]]}
            new = [p for p in f["puncte"] if "carnet" in p]
            moved.append({"job": f["job"] or f.get("nume", ""), "de": new[0]["carnet"], "la": new[-1]["carnet"], "nou_de": new[0]["n"], "nou_la": new[-1]["n"]})
        for p in f["puncte"]:
            spots.setdefault(p["n"], []).append(p)
        top = max([top, *(int(p["n"]) for p in f["puncte"] if re.fullmatch(r"\d{1,7}", p["n"]))])
        out.append(f)
    return out, moved


def _together(logs: list) -> dict | None:
    """Toate carnetele GPS ca unul singur, pentru ce privește lucrarea întreagă."""
    if len(logs) < 2:
        return logs[0] if logs else None
    return {**logs[0], "puncte": [p for f in logs for p in f["puncte"]], "linii": [x for f in logs for x in f["linii"]], "retea": list(dict.fromkeys(x for f in logs for x in f.get("retea") or [])),
            "metri": all(f["metri"] for f in logs), "nume": ", ".join(f.get("nume", "") for f in logs)}


def _pick(files: list) -> dict:
    """Fișierele pe feluri. Extrasul din Dosar e cel de lucru, cel din OCPI e cel de după avizare; încărcate fără folder, le desparte data."""
    by: dict = {}
    for f in files:
        by.setdefault(f["tip"], []).append(f)
    ex = sorted(by.get("extras", []), key=lambda e: _day(e.get("data", "")) or date.min)
    late = [e for e in ex if e.get("rol") == "dupa"]
    first = [e for e in ex if e.get("rol") != "dupa"]
    plans = {p.get("rol") or "plan": p for p in reversed(by.get("plan", []))}
    books, pad = carnete.in_order(by.get("ts", [])), (plans.get("pad") or {}).get("puncte") or []
    near, away = carnete.relevant(books, by.get("gps", []), pad)
    pad = carnete.drawn(pad, [*books, *near])
    logs, moved = _logs(near, not pad)
    books, logs, named = carnete.rename(books, logs, pad)
    pts, clash, idle = _combine({**by, "ts": books, "gps": logs})
    cp, ex0 = (by.get("cp") or [None])[0], first[0] if first else None
    after = late[-1] if late else first[-1] if len(first) > 1 else None
    ruling = sorted(by.get("incheiere", []), key=lambda r: (bool(after) and r["nr"] == after.get("cerere"), _day(r["data"]) or date.min))      # a cererii din extrasul nou, altfel ultima
    alien = cp if _foreign(ex0, cp) else None                     # CP-ul altui imobil rămâne doar ca să se spună că e acolo
    known = {s["n"] for f in books for s in f["statii"]} | {s["bs"] for f in books for s in f["statii"] if not logs} | {p["n"] for f in logs for p in f["puncte"]}
    rank = {p["n"]: i for i, p in reversed([*enumerate(pad)])} if named else {}
    pts = sorted(pts, key=lambda p: (p["n"] not in known, rank.get(p["n"], len(pad))))      # stațiile întâi, restul în ordinea din carnet sau, când numerele sunt din PAD, în cea de acolo
    return {"ex": first[0] if first else None, "dupa": after, "incheiere": ruling[-1] if ruling else None, "plan": plans.get("pad") or plans.get("plan") or plans.get("eterra"),      # PAD-ul e originalul; DXF-urile din folder au ieșit din el
            "planuri": plans, "acte_pdf": by.get("act", []), "buletine": by.get("ci", []), "tabele": (plans.get("pad") or {}).get("tabele") or (by.get("padpdf") or [None])[0] or {}, "atasamente": (by.get("atasamente") or [None])[0], "padpdf": (by.get("padpdf") or [None])[0], "cereri": (by.get("cereri") or [None])[0], "lista": (by.get("dosar") or [{}])[0].get("lista") or [], "erori": by.get("eroare", []), "cp": None if alien else cp, "cp_strain": alien,
            "ts": carnete.together(books), "carnete_ts": books, "gps": _together(logs), "carnete": logs, "gps_strain": away, "renumerotate": moved, "redenumite": named, "din_pad": bool(rank), "puncte": pts, "dublate": sorted(set(clash)), "nefolosite": idle}


def _no(s: str) -> int | None:
    m = re.search(r"C(\d+)\s*$", str(s), re.I)
    return int(m[1]) if m else None


def _numbered(p: list) -> list:
    return [{**a, "n": str(i)} for i, a in enumerate(p, 1)]


def _clockwise(p: list) -> list:
    """Sens orar, pornind din același punct. X nord, Y est: suprafața pozitivă înseamnă sens orar."""
    return _numbered(p if topo.area(p) > 0 else [p[0], *reversed(p[1:])])


def _same_street(a: str, b: str) -> bool:
    """Strada și numărul din a apar în b, indiferent de prescurtări și diacritice."""
    x, y = (set(re.findall(r"[a-z]+|\d+", _key(v))) - {"str", "strada", "nr", "uat", "loc", "jud", "bd", "aleea", "splaiul"} for v in (a, b))
    return x <= y


def _bare(adr: str) -> bool:
    """Adresa se oprește la localitate, ca în cărțile funciare din format vechi."""
    return not "".join(x for x in adr.split(",") if not re.match(r"\s*(UAT|Loc\.|Jud\.)", x, re.I)).strip()


def _same_parcel(a: str, b: str) -> bool:
    """Aceeași parcelă, fără stradă: „Parcela A99/7/2” și „Sola 12, Parcela A 99/7/2”. Tarlaua contează doar dacă o au amândouă."""
    x, y = (re.search(r"\bparcela\s+(?:nr\.?\s*)?([a-z]{0,3})\s?(\d+(?:/\d+)*)(?![\d/])", _key(v)) for v in (a, b))
    s, t = (re.search(r"\b(?:sola|tarla(?:ua)?)\s+([a-z]{0,2}\s?\d+(?:/\d+)*)", _key(v)) for v in (a, b))
    return bool(x and y and x[2] == y[2] and (not x[1] or not y[1] or x[1] == y[1]) and (not s or not t or s[1] == t[1]) and not cpgen.street(a)["nume"] and not cpgen.street(b)["nume"])


ALTUNDEVA = 500.0                                               # metri; un punct nedesenat și mai departe de teren e din altă lucrare
POINTS = "Punctele măsurate din DXF-ul pentru OCPI"             # pagina pune întrebarea la rezultatul cu acest titlu
TIP = "Documentație de actualizare informații cadastrale"                     # ce anume se actualizează scrie la punctul 4 din memoriu
PERSON = ("familie", "prenume", "cnp", "serie", "nrci", "loc", "tip_strada", "strada", "numar", "bloc", "scara", "etaj", "ap", "tel", "email")
WHO = ("nume", "localitate", "strada", "nr", "serie", "nrci", "cnp", "tel", "email")


def _jobs(names: str, dates: str) -> list:
    """Lucrările și datele lor din formular, despărțite prin „;”: [(lucrare, date)]. O singură dată e a tuturor; numere diferite: [] și le potrivește omul."""
    a, b = ([x.strip() for x in s.split(";") if x.strip()] for s in (names, dates))
    if len(b) == 1:
        b *= len(a)
    return [] if b and len(a) != len(b) else list(zip(a, b or [""] * len(a)))


def _and(items: list) -> str:
    return ", ".join(items[:-1]) + (" și " if len(items) > 1 else "") + items[-1] if items else ""


def _who(p: dict) -> dict:
    return {f"c_{k}": p.get(k, "") for k in WHO}


def _used(d: dict) -> dict:
    """Ce aparate s-au folosit: folderele GPS și TS din Masuratori, respectiv releveele atașate. Fără folder, hotărăsc fișierele încărcate."""
    rel = [_key(str(i.get("rel", ""))) for i in d["lista"]]
    pad = d["padpdf"] or {}
    return {"are_gps": bool(d["gps"]) or any(x.startswith("masuratori/gps/") for x in rel), "are_ts": bool(d["ts"]) or any(x.startswith("masuratori/ts/") for x in rel),
            "relevee": bool(pad.get("releveu")) or any(re.match(r"(planuri|dosar)/(?!semnate/).*relev", x) for x in rel)}


def _foreign(ex: dict | None, cp: dict | None) -> bool:
    cad = ((cp or {}).get("terenuri") or [{}])[0].get("cad", "")
    return bool(ex and cad and ex["cf"] and cad != ex["cf"])


def _fate(old: list, blds: list, drawn: dict | None) -> None:
    """Propune ce se întâmplă cu fiecare construcție din cartea funciară: rămâne, dacă în plan are același număr, aceeași suprafață și aceeași situație a actelor; se radiază, dacă planul nu o mai are. Restul alege omul."""
    now = {b["nr"]: b for b in blds}
    for o in old if drawn is not None else []:
        b = now.get(o["nr"])
        if b is None and o["nr"] not in drawn:
            o["act"] = "radiere"
        elif b and o["mp"] and round(b["mp"]) == round(o["mp"]) and b["acte"] == ("fara" not in _key(o["situatie"])):
            o["act"] = "ramane"


def propose(files: list) -> dict:
    """Ce se poate completa singur; omul corectează în pagină."""
    d = _pick(files)
    ex, plan, cp = d["ex"], d["plan"], d["cp"]
    old = [{"nr": _no(c["numar"]), "mp": c["mp"], "destinatie": ro(c["destinatie"]), "situatie": ro(c["situatie"]), "act": ""} for c in (ex or {}).get("constructii", []) if _no(c["numar"]) and not c.get("radiat")]
    outlines, used = [], {_no(c["numar"]) for c in (ex or {}).get("constructii", [])} - {None}      # nici numerele celor radiate nu se dau din nou
    if plan:
        cs, land = plan["contururi"], None
        for want in (r"^imobil", r"imobil|limita|teren|parcel"):
            land = land or next((c for c in cs if re.search(want, c["strat"], re.I)), None)
        for c in cs:
            inside = land is not None and c is not land and all(_inside(p, land["puncte"]) or _near(p, land["puncte"]) < 0.5 for p in c["puncte"])
            outlines.append({**c, "eticheta": "" if c is land else c["eticheta"], "rol": "teren" if c is land else "constructie" if inside and (BUILD.search(c["strat"]) or c["eticheta"] and LAND.search(c["strat"])) else ""})
    elif cp and cp["terenuri"]:
        t = cp["terenuri"][0]
        outlines = [{"strat": "CP", "eticheta": e, "puncte": p, "mp": abs(topo.area(p)), "arce": False, "rol": r}
                    for p, r, e in [(t["puncte"], "teren", ""), *((b["puncte"], "constructie", f"C{b['nr']}") for b in cp["constructii"])] if len(p) > 2]
    blds, nxt = [], max(used, default=0) + 1
    drawn = {b["nr"]: b for b in d["tabele"].get("constructii", [])}
    codes = {int(b["nr"]): b for b in (cp or {}).get("constructii", []) if str(b["nr"]).isdigit()}
    todo = [i for i, c in enumerate(outlines) if c["rol"] == "constructie"]
    todo.sort(key=lambda i: _no(outlines[i]["eticheta"]) or 999)
    for i in todo:
        c = outlines[i]
        n = _no(c["eticheta"])
        if n is None:
            while nxt in used:
                nxt += 1
            n = nxt
        used.add(n)
        b, q = codes.get(n, {}), drawn.get(n, {})
        said = re.match(r"(.+?)\s*\(([^)]+)\)", q.get("note", ""))         # „Constructie spatiu comercial (P), …” din PAD
        note = re.sub(r"(?i)\b(fara|cu) acte\.?", "", re.sub(r"(?i)^.*?desf\.?\s*=\s*[\d.,]+\s*mp[.,]?\s*", "", q.get("note") or b.get("note") or "")).strip(" .,;")
        blds.append({"nr": n, "contur": i, "mentiuni": _dia(note) if len(note) > 3 else "", "mp": round(c["mp"], 1), "destinatie": _dia(said[1]) if said else DEST.get(q.get("destinatie") or b.get("destinatie", ""), ""), "regim": said[2] if said else "P" if str(b.get("niveluri", "")) in ("", "1") else "",
                     "desf": topo._num(m[1]) if (m := re.search(r"desf\.?\s*=\s*([\d.,]+)", q.get("note", ""))) else round(c["mp"], 1), "mp_acte": b.get("mp_acte") or "", "acte": not _no_acts(q["note"]) if q.get("note") else bool(b.get("acte")),      # PAD-ul nou hotărăște; un CP care spune altceva apare la verificare
                     "cod": q.get("destinatie") if q.get("destinatie") in DEST else b.get("destinatie", "") if b.get("destinatie") in DEST else "", "impozit": ((cp or {}).get("impozit") or {}).get(str(n), "")})
    land = next((c["puncte"] for c in outlines if c["rol"] == "teren"), None)
    near = {"N": [], "E": [], "S": [], "V": []}
    if land and plan:
        p = _clockwise(land)
        for t in plan["texte"]:
            if _inside(t, p):
                continue
            i = _side(t, p)[1]
            w = (topo.orientation(p[i], p[(i + 1) % len(p)]) + 300) % 400         # în sens orar, exteriorul e la stânga laturii
            k = "NESV"[int(((w + 50) % 400) // 100)]
            if t["t"] not in near[k]:
                near[k].append(t["t"])
    adr = ro((ex or {}).get("adresa", ""))
    adr = re.sub(r"^Jud\.[^,]*,\s*", "", adr)
    adr = re.sub(r"\bUAT ([^,]+)", lambda m: "UAT " + m[1].upper(), re.sub(r"\bStr (?=\S)", "Str. ", adr))
    adr = re.sub(r",\s*Nr\.", " Nr.", adr)
    t = ((cp or {}).get("terenuri") or [{}])[0]
    if t.get("strada_nume") and not _same_street(f"{t['strada_nume']} {t['strada_nr']}", (ex or {}).get("adresa", "")):      # adresa nouă, care se notează acum în cartea funciară
        kind = {"STR": "Str.", "BDUL": "Bd.", "SOS": "Șos."}.get(t["strada"].upper().rstrip("."), cpgen.ARTERE.get(t["strada"].upper(), t["strada"].capitalize()))
        adr = ", ".join([*re.findall(r"(?:UAT|Loc\.) [^,]+", adr), f"{kind} {ro(t['strada_nume'])}" + (f" Nr. {t['strada_nr']}" if t["strada_nr"] else "")])
    if not cp and (new := d["tabele"].get("adresa")) and not _same_street(new.partition(", ")[2], adr):
        adr = ", ".join([*re.findall(r"UAT [^,]+", adr), new])
    elif (new := d["tabele"].get("adresa")) and (_same_parcel(new, adr) or _bare(adr)):      # aceeași parcelă, scrisă ca în PAD
        adr = ", ".join([*re.findall(r"UAT [^,]+", adr), new])
    soil = (d["tabele"].get("teren") or [{}])[0]             # parcela din tabelul A al PAD-ului
    said = soil.get("note", "") or t.get("mentiuni", "")          # mențiunile parcelei din PAD; CP-ul doar când PAD-ul nu le are
    ts, gps = d["ts"], d["gps"]
    when_ts = [x for f in d["carnete_ts"] for x in map(_day, carnete.days(f)) if x]

    def wrong(f):                                                 # fără dată în nume și cu ceasul GPS-ului dat peste cap: data vine de la stația totală
        a = _day(f["data"])
        return bool(a and when_ts and all(abs((a - b).days) > 365 for b in when_ts) and not carnete.named(f))
    when_gps = "; ".join(_fmt(when_ts[0]) if wrong(f) else ", ".join(carnete.days(f)) for f in d["carnete"])
    acts = [f"Extras de carte funciară pentru informare nr. {ex['cerere']} din {ex['data'].replace('/', '.')}" + (f" – B.C.P.I. {ro(ex['birou'])}" if ex.get("birou") else "")] if ex else []
    acts += [f"{'Act notarial' if 'NOTARIAL' in a['tip'].upper() else 'Poliță de asigurare obligatorie' if re.search('asigur', a['emitent'], re.I) else 'Act'} nr. {a['nr']} din {a['data']}" + (f" – {ro(a['emitent'])}" if a["emitent"] else "") for a in (cp or {}).get("acte", []) if not ex or a["nr"] != ex["cerere"]]
    if ex and not (cp or {}).get("acte"):                         # fără CP, numerele și datele actelor vin din numele fișierelor din Dosar
        for i in d["lista"]:
            m = re.fullmatch(r"dosar/(\d+)-(\d\d)(\d\d)(\d{4})\.pdf", _key(str(i.get("rel", ""))))
            if m and m[1] != ex["cerere"]:
                acts.append(f"Act nr. {m[1]} din {m[2]}.{m[3]}.{m[4]}")
        acts += [f"{acte.PLAN} din {x}" for x in _visas(d)]
    acts = [re.sub(r"^Act nr\. (?i:plan vizat) din", f"{acte.PLAN} din", x) for x in acts]
    acts = [localitati.spelled(x) for x in acte.fill(acts, d["acte_pdf"], True)]
    for b in blds:
        if not b["acte"]:
            b["impozit"] = ""
    legal = [b for b in blds if b["acte"]]
    if len(legal) == 1 and not legal[0]["impozit"]:               # o singură clădire cu acte și o singură valoare: nu încape îndoială
        legal[0]["impozit"] = fiscal.single(d["acte_pdf"])
    _fate(old, blds, drawn if plan else None)
    got = fiscal.assign(legal, d["acte_pdf"])
    areas = acte.legal_areas(legal, d["acte_pdf"])
    for b in legal:
        b["impozit"] = b["impozit"] or got.get(b["nr"], "")
        b["mp_acte"] = b["mp_acte"] or areas.get(b["nr"], "") or next((o["mp"] for o in old if o["nr"] == b["nr"] and o["act"] == "ramane"), "")      # rămâne cum e înscrisă
    people = buletin.fill(_owners(d, adr), d["buletine"])["persoane"]
    inside, cat = cp["intravilan"] if cp and "intravilan" in cp else _zone(ex) != "NU", (t.get("categorii") or [soil.get("cat", "")])[0]
    zone = new_zone({**d, "intravilan": inside, "cat": cat})
    return {"adresa": localitati.spelled(adr), "ie": (ex or {}).get("cf", "") or ((cp or {}).get("terenuri") or [{}])[0].get("cad", ""), "cat": cat, "intravilan": inside, "mentiuni_teren": said if len({r.get("note", "") for r in d["tabele"].get("teren") or []}) < 2 else "", "parcele": cpgen.parcels(d),
            "loc": _place(ex, cp, adr), "nr_cp": "", "gen_cp": cp is None, "gen_dxf": not (d["planuri"].get("plan") and d["planuri"].get("eterra")), "proprietari": ", ".join(_names(ex)),
            "mp_acte": d["tabele"].get("acte") or _legal(ex), "acte": "\n".join(acts), "persoane": people, "ocpi": ro((ex or {}).get("ocpi", "")), "bcpi": ro((ex or {}).get("birou", "")), **_who(people[0] if people else {}), "vechi": old, "contururi": outlines, "constructii": blds, "vecini": {k: localitati.spelled(", ".join(v)) for k, v in near.items()},
            "rol": d["plan"].get("rol", "") if plan else "", "job_gps": "; ".join(f["job"] for f in d["carnete"] if f["job"]), "job_ts": (ts or {}).get("job", ""), "data_gps": when_gps, "data_ts": "; ".join(", ".join(carnete.days(f)) for f in d["carnete_ts"]),
            **APARATE, **(use := _used(d)), "corectii": POZITIONARE + (f", având corecții de la stația permanentă virtuală {' și '.join(gps['retea'])}" if gps and gps.get("retea") else ""), "statii": _stations(d["carnete_ts"]), "fisiere": {k: d[k]["nume"] if d[k] else "" for k in ("ex", "dupa", "plan", "cp", "ts", "gps")},
            "puncte": len(d["puncte"]), "scara": d["tabele"].get("scara") or "200", "releveu": use["relevee"], **EXECUTANT, "imprejmuire": _fence(said, len(land or [])) if len({r.get("note", "") for r in d["tabele"].get("teren") or []}) < 2 else "", "op": [] if zone else [OPS[-1]], "tip": TIP, "data": f"{date.today():%d.%m.%Y}"}


def _dia(s: str) -> str:
    """Textele din PAD sunt fără diacritice; în piese le punem la cuvintele obișnuite."""
    words = {"in": "în", "intre": "între", "si": "și", "edificata": "edificată", "detine": "deține", "performanta": "performanță", "energetica": "energetică", "imprejmuit": "împrejmuit", "neimprejmuit": "neîmprejmuit", "plasa": "plasă", "metalica": "metalică", "metalici": "metalici",
             "partial": "parțial", "stalpi": "stâlpi", "constructie": "construcție", "locuinta": "locuință", "spatiu": "spațiu", "anexa": "anexă", "bucatarie": "bucătărie", "vara": "vară", "hala": "hală", "gospodareasca": "gospodărească", "administrativa": "administrativă"}
    def one(m):
        w = words.get(m[0].lower(), m[0])
        return w[:1].upper() + w[1:] if m[0][:1].isupper() else w
    s = re.sub(r"[A-Za-z]+", one, s.strip())
    return s[:1].lower() + s[1:]


def _unmarked(note: str) -> bool:
    """„Limitele terenului nu sunt materializate.”: fără gard pe nicio latură."""
    return bool(re.fullmatch(r"limitele( terenului| imobilului| de proprietate)? nu sunt materializate( (in|pe) teren)?\.?", _key(note).strip()))


def _sides(note: str, corners: int) -> str:
    """„între pct. 1-2-3 și 4-1 gard din plasă, iar între pct. 3-4 limita clădirii” → „împrejmuit parțial”; cu gard peste tot, „împrejmuit pe toate laturile”."""
    parts = [*re.finditer(r"\d+(?:\s*-\s*\d+)+(?:\s*(?:,|si|,\s*si)\s*(?:intre\s+)?(?:pct\.?\s*)?\d+(?:\s*-\s*\d+)+)*", note)]
    fenced = set()
    for m, nxt in zip(parts, [*parts[1:], None]):
        what = note[m.end():nxt.start() if nxt else None]
        for run in re.findall(r"\d+(?:\s*-\s*\d+)+", m[0]):
            p = [int(x) for x in re.findall(r"\d+", run)]
            for a, b in zip(p, p[1:]):
                side = a if b == a % corners + 1 else b if a == b % corners + 1 else 0
                if not side or not 1 <= a <= corners:             # punctele nu sunt colțuri vecine: hotărăște omul
                    return ""
                if re.search(r"\b(gard|zid|imprejmuit)\b", what) and not re.search(r"\b(fara|nu)\b", what):
                    fenced.add(side)
    return "împrejmuit pe toate laturile" if corners and len(fenced) == corners else "împrejmuit parțial" if fenced else ""


def _fence(note: str, corners: int = 0) -> str:
    """Împrejmuirea din mențiunile parcelei, cum intră în „Terenul … este …”."""
    if _unmarked(note):
        return "neîmprejmuit"
    s = re.sub(r"(?i)^(teren(ul)?|imobil(ul)?|parcela)\s+(este\s+)?", "", note.strip())
    s = _dia(s) if s else ""
    if re.match(r"(între )?pct\b", s):
        return _sides(_key(s), corners)
    return s.rstrip(".") if re.match(r"(ne)?împrejmuit", s) else ""


def _place(ex: dict | None, cp: dict | None, adr: str) -> str:
    """Localitatea imobilului, din adresă; fără o potrivire sigură, cea din CP."""
    full = (ex or {}).get("adresa", "")

    def part(rx, s):
        return m[1] if (m := re.search(rx, s, re.I)) else ""
    got = localitati.place(part(r"\bJud\.?\s*([^,]+)", full), part(r"\bUAT\s+([^,]+)", adr) or (ex or {}).get("uat", ""), part(r"\bLoc\.\s*([^,]+)", adr))
    return got or ((localitati.by_code((cp or {}).get("siruta", "")) or [""] * 6)[5])


FIRMA = re.compile(r"\b(S\.?C|S\.?R\.?L|S\.?A|P\.?F\.?A|COMUNA|ORA[ȘS]UL|MUNICIPIUL|JUDE[ȚT]UL|STATUL)\b", re.I)


def _names(ex: dict | None) -> list:
    """Proprietarii din extras, fiecare o dată: „ION ANA-MARIA”, „ION ANA -MARIA” și „ION ANA MARIA” sunt aceeași persoană. Se scriu fără cratimă; firmele rămân cum sunt."""
    out: dict = {}
    for e in extras.owners(ex) if ex else []:
        for q in e["persoane"]:
            n = ro(q["nume"])
            n = n if FIRMA.search(n) else buletin.plain(n)
            if k := " ".join(re.findall(r"\w+", buletin._flat(n))) or n.strip():
                out[k] = max(out.get(k, n), n, key=lambda s: sum(ord(c) > 127 for c in s))      # rămâne scrierea cu diacritice
    return list(out.values())


def _owners(d: dict, adr: str) -> list:
    """Persoanele din CP, pentru cerere și declarație. Localitatea se știe doar când domiciliul e în localitatea imobilului."""
    cp = d["cp"] or {}
    if not cp.get("persoane"):                                    # din extras se știe doar numele; restul e pe actele de identitate
        return [{**dict.fromkeys((*PERSON, "localitate", "nr"), ""), "sursa": "extras", "fizica": not FIRMA.search(n), "nume": n.upper(), "familie": (n if FIRMA.search(n) else n.split()[0]).title(),
                 "prenume": "" if FIRMA.search(n) else " ".join(n.split()[1:]).title()} for n in _names(d["ex"])]
    here = m[1].strip() if (m := re.search(r"Loc\.\s*([^,]+)", adr)) else ""
    out = []
    for p in cp.get("persoane", []):
        x = localitati.by_code(p["siruta"])
        out.append({**p, "nume": ro(p["nume"]).upper(), "loc": x[5] if x else "", "localitate": here if p["siruta"] and p["siruta"] == cp.get("siruta") else x[0] if x else "", "strada": ro(p["strada"])})
    return out


def _legal(ex: dict | None):
    s = ((ex or {}).get("imobil") or [{}])[0].get("suprafata") or {}
    return s.get("acte") or s.get("mp")


def _visas(d: dict) -> list:
    """Datele planurilor vizate din Dosar, după numele fișierului."""
    return [".".join(m.groups()) for i in d["lista"] if (m := re.fullmatch(r"dosar/(.+)", _key(str(i.get("rel", ""))))) and (m := acte.PLAN_NAME.fullmatch(m[1]))]


def _ungraphed(d: dict) -> bool:
    """Extrasul unui teren fără detalii liniare: imobilul nu are grafică în aplicația eTerra."""
    return bool(d["ex"] and d["ex"].get("fel") == "teren" and not d["ex"].get("segmente"))


def _refused(d: dict) -> tuple:
    """(rândul notei de respingere, rândul planului vizat) dintre actele lucrării, ca {nr, data, emitent}."""
    got = [(a, cpgen.deed(a)) for a in d["acte"]]
    return next((x for a, x in got if _key(a).startswith("nota de respingere") and x["nr"]), None), next((x for _, x in got if x["nr"] == acte.PLAN_NR), None)


def _own(d: dict, land: list, books: bool) -> dict:
    """Punctele lucrării sunt cele desenate în PAD pe stratul „Masuratori” și stațiile folosite. Cele nedesenate intră doar dacă omul le cere din carnete, iar cele de departe, niciodată.

    Un PAD fără niciun punct măsurat nu spune nimic despre ele: inventarul se face atunci din carnete.
    """
    every, no = d["puncte"], []
    if every and (d["planuri"].get("pad") or {}).get("ocpi"):
        try:
            no = cpgen.undrawn(d)
        except Exception:                                         # desen necitibil: rămân toate
            no = []
    if len(no) == len(every):
        return {"puncte": every, "puncte_toate": every, "departe": [], "nedesenate": no}
    from shapely.geometry import Point, Polygon
    area, used = Polygon([(q["x"], q["y"]) for q in land]), set(_used_stations(d))
    far = [p for p in no if p["n"] not in used and area.distance(Point(p["x"], p["y"])) > ALTUNDEVA]
    away = {id(p) for p in far}
    near = [p for p in no if id(p) not in away]
    out = away if books else away | {id(p) for p in near if p["n"] not in used}
    return {"puncte": [p for p in every if id(p) not in out], "puncte_toate": every, "departe": far, "nedesenate": near}


def _stations(books: list) -> str:
    """Descrierea drumuirii, în ordinea reală din carnete."""
    books, texts = [f for f in books if f["statii"]], []
    for k, ts in enumerate(books):
        st, names, out = ts["statii"], {s["n"] for s in ts["statii"]}, []
        for i, s in enumerate(st):
            new = [n for n in s["noi"] if n in names and n not in {x["n"] for x in st[:i + 1]}]
            how = f"în punctul de stație {s['n']}" + (f" cu orientarea pe {s['bs']}" if s["bs"] else "")
            only = len(books) == 1 and len(st) == 1
            rest = "punctele de detaliu necesare întocmirii planului de amplasament și delimitare a imobilului" if only else "o parte din punctele de detaliu necesare întocmirii planului de amplasament și delimitare a imobilului" if i == k == 0 \
                else "restul punctelor de detaliu" if i == len(st) - 1 and k == len(books) - 1 else "alte puncte de detaliu"
            went = f"{'punctul de stație' if len(new) == 1 else 'punctele de stație'} {', '.join(new)} și " if new else ""
            go = "S-a trecut " if i else f"În data de {_and(carnete.days(ts))} s-a staționat " if len(books) > 1 and carnete.days(ts) else "S-a staționat "
            out.append((go + how + f", de unde s-au radiat {went}{rest}.").replace("s-au radiat o parte", "s-a radiat o parte").replace("s-au radiat restul", "s-a radiat restul"))
        texts.append(" ".join(out))
    return " ".join(texts)


# ============================================================ datele finale
def _bounded(form: dict) -> dict:
    """Listele din formular, întregi. Peste limită se refuză tot, ca să nu iasă piese cu elemente lipsă."""
    got = {k: form.get(k) or [] for k in ("constructii", "vechi", "persoane")} | {"acte": [x for x in str(form.get("acte") or "").splitlines() if x.strip()]}
    for k, name in (("constructii", "construcții"), ("vechi", "construcții în cartea funciară"), ("persoane", "proprietari"), ("acte", "acte")):
        if not isinstance(got[k], list):
            raise ActError("Date incomplete.")
        if len(got[k]) > MAX_ITEMS:
            raise ActError(f"Lucrarea are {len(got[k])} de {name}, iar limita este de {MAX_ITEMS}. Nu am făcut nicio piesă, ca să nu lipsească ceva din ele.")
    return {**form, **got}


def build(files: list, form: dict) -> dict:
    """Fișierele + ce a completat omul = tot ce trebuie pentru verificări și piese."""
    d, outlines = _pick(files), propose(files)["contururi"]

    def s(k, n=600):
        return re.sub(r"[ \t]+", " ", ro(str(form.get(k) or "")))[:n].strip()

    def number(v):
        v = topo._num(str(v if v is not None else ""))
        return v if v is not None and 0 <= v < 1e8 else None
    drawn = {b["nr"]: b.get("note", "") for b in d["tabele"].get("constructii", [])}
    lands = [int(i) for i in [form.get("teren")] if str(i).isdigit() and int(i) < len(outlines)]
    if not lands:
        raise ActError("Alege care contur din plan este terenul.")
    land, blds, old = _numbered(outlines[lands[0]]["puncte"]), [], []        # ordinea din plan, ca numerele să fie cele din PAD
    form = _bounded(form)
    for b in form["constructii"]:
        i, n = str(b.get("contur", "")), str(b.get("nr", ""))
        if not i.isdigit() or int(i) >= len(outlines) or not n.isdigit():
            raise ActError("Fiecare construcție are nevoie de număr și de contur.")
        blds.append({"nr": int(n), "puncte": _numbered(outlines[int(i)]["puncte"]), "mp": outlines[int(i)]["mp"], "desf": number(b.get("desf")) or outlines[int(i)]["mp"],
                     "destinatie": ro(b.get("destinatie"))[:120], "mentiuni": ro(b.get("mentiuni"))[:400].strip(" .;"), "regim": ro(b.get("regim"))[:20], "acte": b.get("acte") is True, "cod": b.get("cod") if b.get("cod") in DEST else "", "impozit": cpgen.tax(b.get("impozit")) if b.get("acte") is True else "", "mp_acte": number(b.get("mp_acte")), "nota": drawn.get(int(n), ""), "alaturi": outlines[int(i)].get("alaturi"), "arce": outlines[int(i)].get("arce")})
    blds.sort(key=lambda b: b["nr"])
    used = {str(b.get("contur")) for b in form["constructii"]}
    left = [c for i, c in enumerate(outlines) if c["rol"] == "constructie" and str(i) not in used and i != lands[0]]
    from shapely.geometry import Polygon

    def flat(p):
        return Polygon([(q["y"], q["x"]) for q in p]).buffer(0)
    away = [{**c, "taie": flat(c["puncte"]).intersection(flat(land)).area > 0.05} for i, c in enumerate(outlines) if c["rol"] == "" and BUILD.search(c["strat"]) and str(i) not in used and i != lands[0]]
    ex = {_no(c["numar"]): c for c in (d["ex"] or {}).get("constructii", [])}
    for o in form["vechi"]:
        n = int(o["nr"]) if str(o.get("nr", "")).isdigit() else None
        if n in ex:
            old.append({"nr": n, "mp": ex[n]["mp"], "act": o.get("act") if o.get("act") in ("radiere", "ramane", "modificare") else "", "acte": "fara" not in ro(ex[n]["situatie"]).lower().replace("ă", "a")})
    stay = {o["nr"] for o in old if o["act"] == "ramane"}
    for b in blds:                                                # deja înscrisă și neschimbată: certificatul fiscal nu e obligatoriu, iar fără el valoarea e 0
        if b["acte"] and not b["impozit"] and b["nr"] in stay:
            b["impozit"] = "0"
    people = []
    for p in form["persoane"]:
        people.append({"ci": str(p.get("ci") or "")[:200], **{k: re.sub(r"\s+", " ", ro(str(p.get(k) or "")))[:120] for k in PERSON}, "fizica": p.get("fizica") is not False})
        people[-1]["sirsup"], people[-1]["siruta"] = localitati.codes(people[-1]["loc"])
        people[-1]["tip_strada"] = people[-1]["tip_strada"] if people[-1]["tip_strada"] in cpgen.ARTERE else ""
    whole = {}                                                    # numărul de 7 cifre al buletinului nou, când din CP au venit doar primele 6
    for i, card in buletin.match(people, d["buletine"])[0].items():
        if buletin.cut(people[i], card):
            whole[people[i]["nrci"]] = people[i]["nrci"] = card["nrci"]
    place = localitati.codes(str(form.get("loc") or "")[:120])
    v = form.get("vecini") if isinstance(form.get("vecini"), dict) else {}
    return {**d, **_used(d), **_own(d, land, form.get("puncte_carnet") == "da"), "teren": land, "mp": abs(topo.area(land)), "arce": outlines[lands[0]].get("arce"), "nefolosite_contur": left, "din_afara": away, "constructii": blds, "vechi": old, "mp_acte": number(form.get("mp_acte")),
            "vecini": {k: ro(str(v.get(k) or ""))[:300] for k in "NSEV"}, "verificat": form.get("verificat") is True, "prezenta": form.get("prezenta") is True, "releveu": form.get("releveu") is True, "interior": form.get("interior") is True, "anexe": form.get("anexe") is True,
            "persoane": people, "gen_cp": form.get("gen_cp") is True, "gen_dxf": form.get("gen_dxf") is True, "puncte_carnet": form.get("puncte_carnet") if form.get("puncte_carnet") in ("da", "nu") else "", "intravilan": form.get("intravilan") is not False, "cat": form.get("cat") if form.get("cat") in CATEG else next((p["cat"] for p in cpgen.parcels(d) if p["cat"] in CATEG), ""),
            "sirsup": place[0], "siruta": place[1],
            **{k: s(k) for k in ("nr_cp", "loc", "mentiuni_teren", "tip", "adresa", "ie", "imprejmuire", "job_gps", "job_ts", "data_gps", "data_ts", "aparat_gps", "aparat_ts", "aparat_disto", "corectii", "scara", "data", "executant", "autorizatie", "categorie", "ocpi", "bcpi", "contract", "data_contract",
                              "comunicare", "plata", "suma", "cod", "notarea", "radierea", *(f"c_{x}" for x in WHO))},
            "op": [x for x in OPS if x in (form.get("op") or [])], "decl": [x for x in DECL if x in (form.get("decl") or [])],
            "c_nrci": whole.get(s("c_nrci"), s("c_nrci")),
            "c_localitate": localitati.dia(s("c_localitate")), "proprietari": s("proprietari", 2000), "statii": s("statii", 3000), "scop": s("scop", 3000), "acte": [ro(x)[:400].rstrip(";. ") for x in form["acte"]]}


def _list(items: list) -> str:
    return ", ".join(f"C{b['nr']}" for b in items)


def _docs(items: list) -> str:
    a = {bool(b["acte"]) for b in items}
    return "" if len(a) > 1 else " (edificate cu acte)" if a == {True} else " (edificate fără acte)"


def scope(d: dict) -> str:
    """Scopul lucrării, din ce s-a ales pentru fiecare construcție și din suprafețe."""
    gone, changed = [o for o in d["vechi"] if o["act"] == "radiere"], {o["nr"] for o in d["vechi"] if o["act"] in ("modificare", "ramane")}
    new, upd = [b for b in d["constructii"] if b["nr"] not in changed], [b for b in d["constructii"] if b["nr"] in {o["nr"] for o in d["vechi"] if o["act"] == "modificare"}]

    def one(items, verb):
        return f"{verb} {'construcției' if len(items) == 1 else 'construcțiilor'} {_list(items)}{_docs(items)}"
    legal, rest = [b for b in new if b["acte"]], [b for b in new if not b["acte"]]
    parts = ([one(gone, "radierea")] if gone else []) + ([f"înscrierea {'corpului' if len(legal) == 1 else 'corpurilor'} de construcție {_list(legal)}"] if legal else [])
    parts += ([one(rest, "notarea")] if rest else []) + ([one(upd, "actualizarea formei și suprafeței")] if upd else [])
    if new_area(d):
        parts.append("modificarea suprafeței imobilului")
    parts += (["notarea adresei"] if new_address(d) else []) + (["schimbarea destinației terenului din " + zone.replace(" → ", " în ")] if (zone := new_zone(d)) else ["schimbarea categoriei de folosință a terenului"] if new_category(d) else [])
    if _ungraphed(d):
        parts.append("introducerea grafică în aplicația eTerra")
    return ("cu " + (", ".join(parts[:-1]) + " și " if len(parts) > 1 else "") + parts[-1]) if parts else ""


def new_area(d: dict) -> bool:
    """Suprafața se modifică față de cea măsurată din cartea funciară; dacă acolo nu e una măsurată, față de cea înscrisă, apoi de cea din acte."""
    now = (((d["ex"] or {}).get("imobil") or [{}])[0].get("suprafata") or {}).get("masurata") or _legal(d["ex"]) or d["mp_acte"]
    return bool(now) and round(d["mp"]) != round(now)


def new_address(d: dict) -> bool:
    """Strada și numărul din piese nu sunt cele din extrasul inițial. Un extras fără adresă completă nu înseamnă o adresă nouă: se notează doar cu adeverința de nomenclator."""
    street = ", ".join(x for x in d["adresa"].split(",") if not re.match(r"\s*(UAT|Loc\.|Jud\.)", x))
    if not d["ex"] or not street.strip() or _same_street(street, d["ex"]["adresa"]):
        return False
    return not _bare(d["ex"]["adresa"]) or any("nomenclat" in _key(a) for a in d["acte"])


def _zone(ex: dict | None) -> str:
    """„DA”, „NU” (extravilan) sau „” când extrasul nu spune ori are parcele de ambele feluri."""
    got = {str(t.get("intravilan") or "").strip().upper() for t in (ex or {}).get("teren", []) if not t.get("radiat")}
    return got.pop() if len(got) == 1 and got <= {"DA", "NU"} else ""


def _soil(d: dict) -> tuple:
    """Categoriile de folosință dinainte și cele din piese, ca text."""
    old, _, now = new_category(d).partition(" → ")
    old = old or _cats({_key(t["categorie"]) for t in (d["ex"] or {}).get("teren", []) if t.get("categorie") and not t.get("radiat")})
    return old, now or old


def new_zone(d: dict) -> str:
    """„extravilan arabil → intravilan arabil”, când terenul nu mai e unde era în extrasul inițial."""
    old = _zone(d["ex"])
    if not old or (old == "DA") == d["intravilan"]:
        return ""
    a, b = _soil(d)
    return f"{'intravilan' if old == 'DA' else 'extravilan'} {a}".strip() + " → " + f"{'intravilan' if d['intravilan'] else 'extravilan'} {b}".strip()


def _yard(ex: dict | None) -> float | None:
    """Suprafața de curți construcții din extras: din coloana ei sau, când e goală, din observații („s.mas - 120,50 mp”). None dacă nu e sigură."""
    out = []
    for t in (ex or {}).get("teren", []):
        if _key(t.get("categorie") or "") == CATEG["CC"] and not t.get("radiat"):
            said = re.findall(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*mp\b", t.get("obs") or "")
            out.append(t.get("mp") or (topo._num(said[0]) if len(said) == 1 else None))
    return sum(out) if out and all(out) else None


def _cats(x: set) -> str:
    return ", ".join(sorted(x)).replace("curti constructii", "curți construcții").replace("livada", "livadă").replace("pasune", "pășune").replace("faneata", "fâneață").replace("padure", "pădure")


def new_category(d: dict) -> str:
    """„arabil → curți construcții”, când categoria aleasă în pagină (sau cele din PAD ori din CP, dacă sunt mai multe) nu e cea din extrasul inițial."""
    got = [p["cat"] for p in cpgen.parcels(d)] or (((d["cp"] or {}).get("terenuri") or [{}])[0]).get("categorii") or []
    if len(got) < 2 and d.get("cat"):
        got = [d["cat"]]
    old = {_key(t["categorie"]) for t in (d["ex"] or {}).get("teren", []) if t.get("categorie") and not t.get("radiat")}
    now = {CATEG.get(c.upper(), "") for c in got}
    return f"{_cats(old)} → {_cats(now)}" if old and now and "" not in now and old != now else ""


# ============================================================ verificările
def check(d: dict) -> list:
    """[(nivel, titlu, text)]; nivel: grav, atentie, info, bine."""
    out: list = []

    def add(level, title, text, stop=TOT):                         # gravă fără precizare: oprește tot
        out.append({"nivel": level, "titlu": title, "text": text, "opreste": list(stop)})      # stop: piesele care nu pot fi finale cât timp e așa
    ex, cp, land, area = d["ex"], d["cp"], d["teren"], d["mp"]
    # --- suprafața terenului
    if d["mp_acte"]:
        diff = round(area) - round(d["mp_acte"])
        add("info" if diff else "bine", "Suprafața terenului", f"Din coordonate ies {area:.2f} mp, deci {round(area)} mp; din acte sunt {mp1(d['mp_acte'])} mp"
            + (f" (diferență {diff:+d} mp, {diff / d['mp_acte'] * 100:+.1f}%)." if diff else "."))
    else:
        add("atentie", "Suprafața terenului", f"Din coordonate ies {area:.2f} mp. Suprafața din acte nu e completată.")
    mine = (d["planuri"].get("pad") or {}).get("tabele") or {}
    wrong = [f"suprafața {what} e {mp1(mine[k])} mp, iar {where} {mp1(v)} mp" for k, what, where, v in (("masurata", "măsurată", "din coordonate ies", round(area)), ("acte", "din acte", "în pagină sunt", d["mp_acte"]))
             if mine.get(k) is not None and v and abs(mine[k] - v) > 0.5]
    if wrong:                                                     # greșeală de scris în PAD: celelalte piese folosesc valorile bune
        add("grav", "Suprafața scrisă în PAD.dwg", "În tabelul din PAD, " + "; ".join(wrong) + ". Corectează PAD-ul și scoate din nou PDF-ul.", INFO)
    if d["mp_acte"] and (v := _legal(ex)) and abs(v - d["mp_acte"]) > 0.5:
        add("atentie", "Suprafața din acte", f"{'În PAD' if mine.get('acte') is not None and abs(mine['acte'] - d['mp_acte']) <= 0.5 else 'Aici'} sunt {mp1(d['mp_acte'])} mp, iar în extrasul de carte funciară {mp1(v)} mp. În memoriu și în CP e {mp1(d['mp_acte'])} mp; verifică în actul de proprietate.")
    for src in [d["plan"], *(p for rol, p in d["planuri"].items() if rol != "eterra" and p is not d["plan"])]:
        if lost := (src or {}).get("omise"):
            add("grav", "Contururi necitite în plan", f"În „{src['nume']}”: " + "; ".join(f"pe „{x['strat']}”, lângă X {x['x']:.2f}, Y {x['y']:.2f}: {x['motiv']}" for x in lost[:20]) + (f" și încă {len(lost) - 20}" if len(lost) > 20 else "")
                + ". Corectează-le în PAD, altfel piesele ar ieși fără ele.", TOT)
    for what, bad in [("Terenul", d["arce"]), *((f"C{b['nr']}", b["arce"]) for b in d["constructii"])]:
        if bad:
            add("grav", f"{what}: contur cu arce", "Polilinia are segmente curbe. Suprafața e calculată pe coarde, deci nu corespunde cu cea din AutoCAD. Transformă arcele în segmente drepte.", TOT)
    if same := (d["plan"] or {}).get("dublate"):
        add("atentie", "Contururi desenate de două ori", "; ".join(f"pe „{x['strat']}”, lângă X {x['x']:.2f}, Y {x['y']:.2f}" for x in same[:20]) + ". L-am folosit o singură dată; șterge copia din PAD, ca să nu ajungă în DXF-uri.")
    if off := d.get("din_afara"):
        cut = [c for c in off if c["taie"]]
        add("grav" if cut else "atentie", "Clădiri în afara terenului", ", ".join(f"{c['eticheta'] or 'fără număr'} ({c['mp']:.1f} mp, lângă X {c['puncte'][0]['x']:.2f}, Y {c['puncte'][0]['y']:.2f})" for c in off[:20])
            + (": sunt pe stratul clădirilor și trec peste limita terenului." if cut else ": sunt pe stratul clădirilor, dar în afara terenului. Nu intră în CP."))
    if left := d.get("nefolosite_contur"):
        add("atentie", "Clădiri din plan nefolosite", ", ".join(f"{c['eticheta'] or 'fără număr'} ({c['mp']:.1f} mp)" for c in left[:20]) + ": sunt în plan, în interiorul terenului, dar nu și în lista de construcții. Nu intră în CP și în DXF-uri.")
    # --- construcții în afara terenului, suprapuse, numere
    for b in d["constructii"]:
        off = max((0.0 if _inside(p, land) else _near(p, land)) for p in b["puncte"])
        if off > 0.01:
            add("grav", f"C{b['nr']} iese din teren", f"Un colț e la {off:.2f} m în afara limitei imobilului.", TOT)
        if not b["destinatie"]:
            add("atentie", f"C{b['nr']}: destinația lipsește", "Completează destinația; în memoriu apare loc de completat.")
    from shapely.geometry import Polygon
    shapes = [(b["nr"], Polygon([(p["y"], p["x"]) for p in b["puncte"]])) for b in d["constructii"]]
    for what, shape in [("Terenul", Polygon([(p["y"], p["x"]) for p in land])), *((f"C{n}", x) for n, x in shapes)]:
        if not shape.is_valid:
            add("grav", f"{what}: contur care se intersectează", "Laturile poliliniei se încrucișează sau un vârf se repetă, deci suprafața nu e sigură. Refă conturul în PAD.", TOT)
    shapes = [(n, x) for n, x in shapes if x.is_valid]
    for i, (n, a) in enumerate(shapes):
        for m, b in shapes[i + 1:]:
            if (common := a.intersection(b).area) > 0.05:
                add("grav", f"C{n} și C{m} se suprapun", f"Suprafața comună este de {common:.2f} mp.", TOT)
    nums = [b["nr"] for b in d["constructii"]]
    if twice := sorted({n for n in nums if nums.count(n) > 1}):
        add("grav", "Numere de construcție repetate", ", ".join(f"C{n}" for n in twice) + " apar de mai multe ori în planul nou.", TOT)
    for o in d["vechi"]:
        if not o["act"]:
            add("grav", f"C{o['nr']} din cartea funciară", f"Are {mp1(o['mp'])} mp și nu ai ales ce se întâmplă cu ea: se radiază, rămâne sau i se modifică forma.")
        if o["act"] == "radiere" and o["nr"] in nums:
            add("grav", f"C{o['nr']} e și veche, și nouă", "Construcția se radiază, dar același număr e dat unei construcții din planul nou. Construcția nouă ia următorul număr liber.", CP)
        if o["act"] in ("ramane", "modificare") and o["nr"] not in nums:
            add("grav", f"C{o['nr']} lipsește din plan", "Ai ales că rămâne în cartea funciară, dar planul nou nu are un contur cu acest număr.", TOT)
        if o["act"] == "ramane" and o["mp"] and (b := next((b for b in d["constructii"] if b["nr"] == o["nr"]), None)) and abs(b["mp"] - o["mp"]) > 1:
            add("atentie", f"C{o['nr']}: altă suprafață", f"În cartea funciară are {mp1(o['mp'])} mp, iar în plan {b['mp']:.1f} mp. Dacă i s-a schimbat forma, alege „se modifică”.")
    if free := [o for o in d["vechi"] if o["act"] == "radiere" and not o["acte"]]:
        add("info", "Radierea construcțiilor fără acte", f"{_list(free)} {'e înscrisă' if len(free) == 1 else 'sunt înscrise'} fără acte, deci nu trebuie autorizație de desființare și nici proces-verbal de recepție. Verifică doar că nu mai {'există' if len(free) == 1 else 'există niciuna'} pe teren.")
    if gone := [o for o in d["vechi"] if o["act"] == "radiere" and o["acte"]]:      # cea fără acte se radiază fără niciun act
        have = [_key(x) for x in [*d["acte"], *(a.get("fel", "") for a in d["acte_pdf"])]]
        if lack := [name for name, rx in (("autorizația de desființare", r"desfiint|demol"), ("procesul-verbal de recepție la terminarea lucrărilor", r"proces.verbal.*recept")) if not any(re.search(rx, x) for x in have)]:
            add("atentie", "Radierea construcțiilor cu acte", f"{_list(gone)} {'e înscrisă' if len(gone) == 1 else 'sunt înscrise'} cu acte și se radiază, dar din dosar {'lipsește' if len(lack) == 1 else 'lipsesc'} {_and(lack)}.")
    fresh = [n for n in nums if n in {o["nr"] for o in d["vechi"] if not o["act"]}]
    if again := sorted(set(nums) & {_no(c["numar"]) for c in (ex or {}).get("constructii", []) if c.get("radiat")}):
        add("grav", "Numere de construcții radiate", ", ".join(f"C{n}" for n in again) + ": numărul a fost al unei construcții radiate (text barat în extras). Construcția nouă ia următorul număr liber.", CP)
    if fresh:
        add("atentie", "Numere deja folosite", ", ".join(f"C{n}" for n in fresh) + " există deja în cartea funciară.")
    # --- CP
    if alien := d.get("cp_strain"):
        add("grav", "CP pentru alt imobil", f"CP-ul din folder e pentru {alien['terenuri'][0]['cad']}, iar extrasul pentru {ex['cf']}. Nu l-am folosit la nimic; scoate-l din listă sau pune-l pe cel potrivit.", INFO)
    if cp and cp["terenuri"]:
        t = cp["terenuri"][0]
        _compare("Terenul", t["puncte"], land, add)
        own = abs(topo.area(t["puncte"])) if len(t["puncte"]) > 2 else area
        if t["mp"] is not None and 0.51 < abs(t["mp"] - area) <= 1.01 and abs(t["mp"] - own) <= 0.51:
            add("info", "Suprafața terenului în CP", f"În CP scrie {t['mp']:g} mp, iar în plan {round(area)} mp. Diferența vine doar din rotunjirea coordonatelor la milimetru: din cele din CP ies {own:.2f} mp, din cele din plan {area:.2f} mp.")
        elif t["mp"] is not None and abs(t["mp"] - area) > 0.51:
            add("grav", "Suprafața terenului în CP", f"În CP scrie {t['mp']:g} mp, iar din coordonate ies {area:.2f} mp.", INFO)
        if t["acte"] is not None and d["mp_acte"] and abs(t["acte"] - d["mp_acte"]) > 0.5:
            add("grav", "Suprafața din acte în CP", f"În CP scrie {t['acte']:g} mp, iar aici sunt {mp1(d['mp_acte'])} mp.", INFO)
        got = {int(b["nr"]): b for b in cp["constructii"] if str(b["nr"]).isdigit()}
        for b in d["constructii"]:
            c = got.pop(b["nr"], None)
            if not c:
                add("grav", f"C{b['nr']} lipsește din CP", "Construcția e în plan, dar nu și în CP.", INFO)
                continue
            _compare(f"C{b['nr']}", c["puncte"], b["puncte"], add)
            if c["mp"] is not None and abs(c["mp"] - b["mp"]) > 0.51:
                add("grav", f"C{b['nr']}: suprafața din CP", f"În CP scrie {c['mp']:g} mp, iar din coordonate ies {b['mp']:.2f} mp.", INFO)
            if c["acte"] != b["acte"]:
                add("grav", f"C{b['nr']}: situația juridică", f"În CP e {'cu' if c['acte'] else 'fără'} acte, iar aici ai ales {'cu' if b['acte'] else 'fără'} acte.", INFO)
            if (code := _dest(b["destinatie"])) and c["destinatie"] in DEST and code != c["destinatie"]:
                add("grav", f"C{b['nr']}: destinația din CP", f"În CP e {c['destinatie']} ({DEST[c['destinatie']]}), dar „{b['destinatie']}” se încadrează la {code}.", INFO)
        for n in got:
            add("grav", f"C{n} e doar în CP", "Construcția e în CP, dar nu și în planul nou.", INFO)
        kinds = {x["strada"].upper().rstrip(".") for x in (t, *cp["constructii"]) if x["strada"]}
        if len(kinds) > 1:
            add("atentie", "Tipul străzii în CP", "Aceeași adresă apare cu tipuri diferite: " + ", ".join(sorted(kinds)) + ".")
        said = re.search(r"\b(Str|Strada|Splaiul|Bd|Bdul|Bulevardul|Aleea|Calea|Drumul|Intrarea|Șos|Soseaua|Șoseaua)\b", d["adresa"], re.I)
        if said and len(kinds) == 1 and said[1][:2].upper() != next(iter(kinds))[:2]:
            add("atentie", "Tipul străzii", f"În CP e „{next(iter(kinds))}”, iar în adresă „{said[1]}”.")
    # --- colțuri față de punctele măsurate
    if odd := [b for b in d["constructii"] if b.get("alaturi")]:
        add("atentie", "Număr scris lângă construcție", f"{_list(odd)}: numărul nu e în interiorul conturului, așa că l-am dat celui mai apropiat. Verifică.")
    if d["puncte"]:
        far = [(p["n"], min(topo.dist(p, q) for q in d["puncte_toate"])) for p in land]
        far = [(n, m) for n, m in far if m > COLT]
        if far:
            add("info", "Colțuri de teren fără punct măsurat", f"{len(far)} din {len(land)}: " + "; ".join(f"{n} la {m:.2f} m de cel mai apropiat punct" for n, m in far)
                + ". E normal dacă limita vine din planul vechi sau din prelungirea aliniamentelor; verifică dacă așa ai vrut.")
        else:
            add("bine", "Colțurile terenului", "Toate coincid cu puncte măsurate.")
        for b in d["constructii"]:
            bad = [(p["n"], m) for p in b["puncte"] if (m := min(topo.dist(p, q) for q in d["puncte_toate"])) > COLT]
            shut = _closes(b["puncte"], bad[0][0]) if len(bad) == 1 else None
            if shut is not None and shut <= COLT:
                add("info", f"C{b['nr']}: un colț dedus", f"Colțul {bad[0][0]} nu are punct măsurat (cel mai apropiat e la {bad[0][1]:.2f} m), dar se potrivește cu celelalte trei: abaterea e de {shut * 100:.0f} cm.")
            elif bad:
                add("atentie" if max(m for _, m in bad) > 2 * COLT else "info", f"C{b['nr']}: colțuri fără punct măsurat", "; ".join(f"colțul {n} la {m:.2f} m" for n, m in bad) + " de cel mai apropiat punct măsurat.")
            else:
                add("bine", f"C{b['nr']}", f"Toate cele {len(b['puncte'])} colțuri coincid cu puncte măsurate.")
        if d["dublate"]:
            add("atentie", "Același număr la puncte diferite", ", ".join(d["dublate"][:20]) + ": numărul apare de două ori, la poziții diferite. În inventar sunt trecute amândouă, iar cel din GPS are prefixul GPS (de exemplu GPS1).")
        for m in d["redenumite"]:
            add("info", "Numerotarea din PAD" if d["din_pad"] else "Numerotare continuă", f"Punctele din carnetul „{m['job']}” au alte nume în inventar și în memoriu: {carnete.runs(m['nume'])}. În carnet rămân cele din teren.")
        for m in d["renumerotate"]:
            add("info", "Numerotare continuă", f"Carnetul „{m['job']}” folosește aceleași numere ca unul dinainte, pentru alte puncte. În inventar, punctele lui {m['de']}–{m['la']} sunt {m['nou_de']}–{m['nou_la']}; în carnet rămân numerele din teren.")
        pairs = [(p["n"], q["n"]) for i, p in enumerate(d["puncte"][:1500]) for q in d["puncte"][i + 1:1500] if abs(p["x"] - q["x"]) < 0.002 and abs(p["y"] - q["y"]) < 0.002]
        if pairs:
            add("info", "Puncte măsurate de două ori", "; ".join(f"{a} și {b}" for a, b in pairs[:20]) + " au aceleași coordonate.")
    else:
        add("atentie", "Puncte măsurate", "Nu e niciun fișier cu puncte măsurate, deci inventarul punctelor măsurate și carnetele lipsesc.")
    if new_address(d):
        add("info", "Adresa se notează în cartea funciară", f"În extras e „{re.sub(r'^Jud[.][^,]*, *', '', ro(ex['adresa']))}”, iar în piese „{d['adresa']}”.")
    if c := new_category(d):
        add("info", "Categoria de folosință se schimbă", c + ".")
    if z := new_zone(d):
        add("info", "Destinația terenului se schimbă", z + ".")
    elif _zone(ex) == "NU" and (said := [a for a in d["acte_pdf"] if a.get("intravilan") and d["ie"] in (a.get("cad") or [])]):
        add("atentie", "Extravilan sau intravilan", f"În extras terenul e în extravilan, dar {_and([a['nr'] + ' / ' + a['data'] for a in said])} spune că IE {d['ie']} a trecut în intravilan. Dacă asta se cere, bifează „Terenul este în intravilan”.")
    if (ex := d["ex"]) and _bare(ex["adresa"]):
        old = [f"{w} {ex[k]}" for k, w in (("cf_vechi", "nr. CF vechi"), ("cad_vechi", "nr. cadastral vechi")) if ex.get(k)]
        have = ", ".join(x.strip() for x in d["adresa"].split(",") if not re.match(r"\s*UAT", x)) if not _bare(d["adresa"]) else ""
        noted = new_address(d)
        add("info" if noted else "atentie", "Adresa incompletă în cartea funciară", f"În extras scrie doar „{re.sub(r'^Jud[.][^,]*, *', '', ro(ex['adresa'])) or '–'}”" + (f" (format vechi: {', '.join(old)})" if old else "") + ". "
            + (f"În piese e „{have}”. " if have else "Completează adresa din PAD. ") + ("Notarea adresei e în scop, pentru că ai adeverința cu nomenclator stradal." if noted else
            "Scopul nu cuprinde notarea adresei. Dacă vrei s-o notezi cu această lucrare, scrie tu scopul și completează câmpul „notarea” din cerere."))
    _numbers(d, add)
    _papers(d, add)
    _cross(d, add)
    _blocks(d, add)
    _graphics(d, add)
    _acts(d, add)
    _field(d, add)
    _files(d, add)
    # --- extrasul de după recepție
    if d["dupa"]:
        _after(d, lambda level, title, text, stop=INFO: add(level, title, text, stop))      # lucrarea e deja depusă: piesele de atunci nu se mai opresc
    if d["incheiere"]:
        _decision(d, lambda level, title, text: add(level, title, text, INFO))
    # --- ce mai trebuie completat
    miss = [n for n, v in (("vecinătățile", all(d["vecini"].values())), ("împrejmuirea", d["imprejmuire"]), ("proprietarii", d["proprietari"]), ("adresa", d["adresa"]), ("executantul", d["executant"]), ("autorizația", d["autorizatie"]),
                         ("GPS-ul", d["aparat_gps"] or not d["are_gps"]), ("corecțiile RTK", d["corectii"] or not d["are_gps"]), ("stația totală", d["aparat_ts"] or not d["are_ts"]),
                         ("distomatul", d["aparat_disto"] or not (d["releveu"] or d["interior"]))) if not v]
    if miss:
        add("atentie", "De completat în memoriu", "Lipsesc: " + ", ".join(miss) + ". În document apar ca loc de completat.")
    if d["gen_cp"]:
        if lack := cpgen.missing(d):
            add("grav", "CP-ul nu se poate face încă", "Lipsesc: " + "; ".join(lack) + ".", CP)
        else:
            add("bine", "CP-ul", f"{cpgen.filename(d)} are toate câmpurile obligatorii. Deschide-l în Generare CP, apasă „Validare” și salvează-l de acolo.")
        drawn, had = d["tabele"].get("teren") or [], [t for t in (ex or {}).get("teren", []) if not t.get("radiat")]
        if drawn and len(drawn) < len(had):
            add("atentie", "Parcele mai puține decât în cartea funciară", f"Extrasul are {len(had)} parcele, iar tabelul A al PAD-ului {len(drawn)}. Dacă le-ai unit, e în regulă.")
        if rows := cpgen.parcels(d):
            bad = [f"la parcela {p['nr']} nu s-a citit " + ("categoria de folosință" if p["cat"] not in CATEG else "suprafața") for p in rows if p["cat"] not in CATEG or not p["mp"]]
            if not bad and (total := sum(round(p["mp"]) for p in rows)) != round(area):
                bad = [f"parcelele însumează {total} mp, iar terenul are {round(area)} mp"]
            what = "; ".join(f"{p['nr']}{p['cat'].capitalize()} – {mp1(p['mp'] or 0)} mp" for p in rows)
            if bad:
                add("grav", "Parcelele din tabelul A", f"{_and(bad).capitalize()} ({what}). Corectează tabelul A din PAD.", CP)
            else:
                add("bine", "Parcelele din tabelul A", f"{what}. Suma e suprafața terenului, iar CP-ul are câte un rând pentru fiecare.")
            yard, was = [p["mp"] for p in rows if p["cat"] == "CC" and p["mp"]], _yard(ex)
            if new_area(d) and yard and was:                      # diferența de suprafață o iau celelalte categorii
                if abs(round(sum(yard)) - round(was)) > 0:
                    add("atentie", "Suprafața de curți construcții", f"Suprafața terenului diferă de cea intabulată. Curțile construcții rămân cu suprafața din cartea funciară, {mp1(was)} mp, și se modifică celelalte categorii; în tabelul A au {mp1(sum(yard))} mp.")
                else:
                    add("bine", "Suprafața de curți construcții", f"A rămas cea din cartea funciară ({mp1(was)} mp); diferența de suprafață e la celelalte categorii.")
            if blank := [str(p["nr"]) for p in rows if not p["mentiuni"]]:
                if len(blank) < len(rows):
                    add("atentie", "Mențiunile parcelelor", f"În tabelul A nu am găsit mențiuni la parcela {_and(blank)}. Dacă celula e comună mai multor parcele, completează-le în Generare CP.")
        elif len(drawn or had) > 1 or not (drawn or had) and cp and len((cp.get("terenuri") or [{}])[0].get("categorii") or []) > 1:
            add("grav", "Mai multe parcele", "Imobilul are mai multe parcele sau categorii de folosință, iar CP-ul făcut aici ar avea una singură. Completează parcelele în Generare CP.", CP)
    sure, maybe = buletin.match(d["persoane"], d["buletine"])
    if (d["buletine"] or d["lista"]) and not any(e.get("rol") == "ci" for e in d["erori"]):
        seen = {*sure, *(i for who in maybe.values() for i in who)}
        if lack := [f"{p['familie']} {p['prenume']}".strip() for i, p in enumerate(d["persoane"]) if i not in seen and p["fizica"] and (p["familie"] or p["prenume"])]:
            add("atentie", "Buletinul proprietarului", f"În Documente nu e buletinul pentru: {', '.join(lack)}." + (f" Sunt doar: {', '.join(c['nume'] for c in d['buletine'])}." if d["buletine"] else " Numele fișierului trebuie să fie „CI Nume Proprietar.pdf”."))
    for i, card in sure.items():
        if p := d["persoane"][i]:
            who, (ident, home) = f"{p['familie']} {p['prenume']}".strip(), buletin.differences(p, card)
            if card.get("nrci") and (buletin.cut(p, card) or p["nrci"] == card["nrci"] and re.fullmatch(r"\d{7}", p["nrci"])):
                add("info", "Numărul buletinului nou", f"La {who}, numărul are 7 cifre ({card['nrci']}). Generare CP primește doar 6, deci în CP rămâne {card['nrci'][:6]}; în cerere și în declarație se scrie întreg.")
            if ident:
                both = [f"{w}: aici {p[k] or 'lipsește'}, pe buletin {card[k]}" for k, w in (("serie", "seria"), ("nrci", "numărul actului")) if w in ident]
                rest = [x for x in ident if x not in ("seria", "numărul actului")]
                add("grav", "Datele din buletin", f"La {who} nu se potrivesc cu buletinul: {'; '.join(rest + both)}. Corectează persoana; dacă buletinul e al altcuiva sau a fost citit greșit, scoate-l din lista de fișiere.", CP)
            if buletin.name_gap(p, card) == "scris altfel":
                add("atentie", "Numele din buletin", f"La {who}, numele și prenumele sunt împărțite sau scrise altfel decât în „{card['nume']}”.")
            if home:
                add("atentie", "Domiciliul din buletin", f"La {who} nu se potrivesc cu buletinul: {', '.join(home)}.")
    if d["cp"]:
        a, b = localitati.by_code(d["cp"].get("siruta", "")), localitati.by_code(d["siruta"])
        if a and b and a != b:
            add("grav", "Localitatea din CP", f"CP-ul are {a[0]} (SIRUTA {a[4]}), iar imobilul e în {b[0]} (SIRUTA {b[4]}).", INFO)
        s = cpgen.street(d["adresa"])["tip"]
        spots = [("teren", (d["cp"].get("terenuri") or [{}])[0].get("strada", "")), *((f"C{b['nr']}", b.get("strada", "")) for b in d["cp"].get("constructii", []))]
        if s and (odd := [f"„{cpgen.ARTERE[t.upper()]}” la {who}" for who, t in spots if t.upper() in cpgen.ARTERE and t.upper() != s]):
            add("atentie", "Artera din CP", f"CP-ul are {', '.join(odd)}, iar adresa imobilului are „{cpgen.ARTERE[s]}”.")
    if d["gen_cp"]:                                               # regulile din „Validare” (Data/ValidariCP.xml) pe care programul doar le semnalează
        if free := [b for b in d["constructii"] if b["acte"] and not b["impozit"]]:      # la o clădire fără acte nu se trece
            add("info", "Valoarea de impozitare", f"Se ia din certificatul fiscal, rotunjită în sus. Lipsește la {_list(free)}. Generare CP va atenționa, dar lasă CP-ul să fie salvat.")
        if zero := [b for b in d["constructii"] if b["impozit"] == "0"]:
            add("info", "Valoarea de impozitare 0", f"{_list(zero)} {'e deja înscrisă' if len(zero) == 1 else 'sunt deja înscrise'} în cartea funciară și {'rămâne neschimbată' if len(zero) == 1 else 'rămân neschimbate'}, deci certificatul fiscal nu e obligatoriu. În CP, valoarea de impozitare e 0.")
        if free := [b for b in d["constructii"] if b["acte"] and not b["mp_acte"]]:
            add("atentie", "Suprafața din acte a construcțiilor", f"Lipsește la {_list(free)}. Se ia din actele beneficiarului; fără ea, Generare CP va atenționa.")
        if odd := [b for b in d["constructii"] if b["nota"] and _no_acts(b["nota"]) == b["acte"]]:
            add("grav", "„Cu acte” și mențiunea din PAD", f"La {_list(odd)}, bifa „Cu acte” nu se potrivește cu mențiunea din tabelul B al PAD-ului.", CP)
        if d["tabele"].get("constructii") and (odd := [b for b in d["constructii"] if not b["nota"]]):
            add("grav", "Construcții lipsă din tabelul B", f"{_list(odd)} nu apar în tabelul B al PAD-ului, de unde se copiază mențiunile.", CP)
        if d["constructii"] and not d["intravilan"]:
            add("atentie", "Construcții în extravilan", "Generare CP atenționează că un imobil cu construcții trebuie să fie în intravilan.")
        if sum(b["mp"] for b in d["constructii"]) > d["mp"]:
            add("grav", "Construcțiile depășesc terenul", "Suma suprafețelor construite e mai mare decât terenul; Generare CP nu validează CP-ul.", TOT)
        if d["mp_acte"] and abs(d["mp"] - d["mp_acte"]) / d["mp_acte"] > 0.02:
            p = (round(d["mp"]) - round(d["mp_acte"])) / d["mp_acte"] * 100
            add("atentie" if new_area(d) else "info", "Diferența față de acte", f"Suprafața măsurată diferă cu {p:+.1f}% față de acte{'' if new_area(d) else ', dar e deja cea din cartea funciară, deci nu se modifică'}. Generare CP atenționează peste 2%" + (", iar la minus peste 5% recomandă o declarație scrisă a beneficiarului." if p < -5 else ", respectiv peste 5%."))
    if d["gen_cp"] and not cpgen.street(d["adresa"])["nume"] and (where := cpgen.described(d["adresa"])):
        add("info", "Adresa din CP", f"Fără stradă, adresa e trecută la descriere: „{where}”" + (f", iar parcela are numărul {no}." if (no := cpgen.parcel(d["adresa"])) else "."))
    elif d["gen_cp"] and not cpgen.street(d["adresa"])["nume"]:
        add("atentie", "Adresa din CP", "În adresă nu apare o stradă, deci în CP câmpurile străzii rămân goale. Dacă imobilul are adresă nouă, trece-o la „Adresa, cum apare în piese”.")
    if d["gen_dxf"] and not (d["planuri"].get("pad") or {}).get("ocpi"):
        add("atentie", "DXF-ul pentru OCPI", "Nu se poate face fără PAD.dwg citit cu ODA File Converter: de acolo vin punctele și textele. DXF-ul pentru eTerra se face oricum.")
    if d["departe"]:
        m = min(min(topo.dist(p, q) for q in land) for p in d["departe"])
        add("info", "Puncte din altă lucrare", f"{', '.join(p['n'] for p in d['departe'][:20])}{' …' if len(d['departe']) > 20 else ''}: nu sunt desenate în PAD și sunt la cel puțin {m:.0f} m de teren, deci nu intră în inventar și în DXF. În carnet rămân, fiindcă el e fișierul aparatului.")
    no, every = d["nedesenate"], len(d["puncte_toate"]) - len(d["departe"])
    if no and (d["gen_dxf"] or len(d["puncte"]) < every):
        n = len(no)
        what = "Niciun punct măsurat nu e desenat în PAD" if n == every else f"{n} din {every} puncte măsurate nu sunt desenate în PAD ({', '.join(p['n'] for p in no[:8])}{' …' if n > 8 else ''})"
        if d["puncte_carnet"] == "da":
            add("info", POINTS, f"{what}. În DXF și în inventar intră din carnetele de teren, cu aceleași numere.")
        else:
            add("atentie", POINTS, f"{what}, pe stratul „Masuratori”, deci {'lipsesc' if n > 1 else 'lipsește'} și din DXF{', și din inventarul punctelor măsurate' if len(d['puncte']) < every else ''}. "
                + ("Ai ales să rămână ca în PAD." if d["puncte_carnet"] else "Alege dacă se iau din carnetele de teren."))
    if not d["verificat"]:
        add("atentie", "Verificarea în eTerra și Geoportal", "Nu ai bifat că ai făcut-o, deci memoriul nu afirmă că limitele se potrivesc cu ale vecinilor.")
    order = {"grav": 0, "atentie": 1, "info": 2, "bine": 3}
    return sorted(out, key=lambda x: order[x["nivel"]])


def _closes(p: list, n: str) -> float | None:
    """Cu cât se abate colțul „n” al unei clădiri cu patru colțuri de la locul dat de celelalte trei, când laturile opuse sunt paralele."""
    if len(p) != 4:
        return None
    i = next(i for i, q in enumerate(p) if q["n"] == n)
    a, b, o = p[i - 1], p[(i + 1) % 4], p[(i + 2) % 4]
    return topo.dist(p[i], {"x": a["x"] + b["x"] - o["x"], "y": a["y"] + b["y"] - o["y"]})


def _blocks(d: dict, add) -> None:
    """Blocul „I7” citit „17”: se compară cu aceeași adresă din celelalte acte. Nu se schimbă nimic singur; hotărăște omul, cu buletinul în față."""
    for p in d["persoane"]:
        mine = {k: str(p.get(k) or "").strip().upper() for k in ("numar", "bloc", "ap")}
        if not mine["bloc"] or not mine["numar"]:
            continue
        who = f"{p.get('familie') or ''} {p.get('prenume') or ''}".strip()
        same = [(a, h["bloc"]) for a in d["acte_pdf"] for h in a.get("adrese") or [] if h["numar"] == mine["numar"] and h["ap"] == mine["ap"] and h["bloc"].translate(buletin.SHAPE) == mine["bloc"].translate(buletin.SHAPE)]
        other: dict = {}
        for a, b in same:
            if b != mine["bloc"]:
                other.setdefault(b, []).append(f"{a.get('fel') or 'actul'} nr. {a['nr']}")
        if other:
            add("atentie", f"Blocul de la {who}", f"Aici e {mine['bloc']}, dar " + ", ".join(f"{b} în {_and(l)}" for b, l in other.items()) + ". Litera I seamănă cu cifra 1, iar O cu 0: compară cu buletinul.")
        elif not same and re.fullmatch(r"1\d{1,2}", mine["bloc"]) and any(c.get("bloc") == mine["bloc"] and c.get("numar") == mine["numar"] for c in d["buletine"]):
            add("info", f"Blocul de la {who}", f"Din buletin s-a citit {mine['bloc']}. Poate fi și I{mine['bloc'][1:]}, fiindcă litera I seamănă cu cifra 1: compară cu buletinul.")


def _cross(d: dict, add) -> None:
    """Actele între ele: datele autorizației și ale recepției, suprafețele construcțiilor, expertiza. Autorizația și procesul-verbal nu sunt obligatorii în dosar, deci lipsa lor nu se semnalează."""
    named = lambda a: f"{a.get('fel') or 'actul'} nr. {a['nr']} / {a['data']}"  # noqa: E731
    said: dict = {}
    for a in d["acte_pdf"]:
        if a.get("fel") in acte.CITED:
            said.setdefault((a["fel"], a["nr"].lstrip("0")), {}).setdefault(a["data"], []).append("actul din Dosar")
        for c in a.get("citate") or []:
            said.setdefault((c["fel"], c["nr"]), {}).setdefault(c["data"], []).append(named(a))
    odd = []
    for (fel, nr), by in said.items():
        days = sorted(by, key=lambda x: _day(x) or date.min)
        # numerele se reiau în fiecare an: două date din ani diferiți sunt două acte, afară de cazul când diferă doar anul
        if any(x[6:] == y[6:] or x[:5] == y[:5] for i, x in enumerate(days) for y in days[i + 1:]):
            odd.append(f"{fel} nr. {nr}: " + ", ".join(f"{x} în {_and(by[x])}" for x in days))
    if odd:
        add("atentie", "Acte citate cu altă dată", "; ".join(odd[:20]) + ". Verifică actele; dacă așa e scris, emitentul îl poate îndrepta.")
    near = lambda v, mine: abs(v - round(mine, 1)) <= 0.1001 or v == round(v) == round(mine)  # noqa: E731
    odd, tax = [], fiscal.linked([{**b, "mp": b["desf"]} for b in d["constructii"] if b["acte"]], d["acte_pdf"])
    for b in d["constructii"]:
        off = [f"{mp1(c['sol'])} mp la sol în {named(a)}" for a in d["acte_pdf"] for c in a.get("corpuri") or [] if c["nr"] == b["nr"] and not near(c["sol"], b["mp"])]
        off += [f"{mp1(c['desf'])} mp desfășurată în {named(a)}" for a in d["acte_pdf"] for c in a.get("corpuri") or [] if c["nr"] == b["nr"] and c.get("desf") and not near(c["desf"], b["desf"])]
        if (c := tax.get(b["nr"])) and c["mp"] and not near(c["mp"], b["desf"]):
            off.append(f"{mp1(c['mp'])} mp desfășurată în certificatul fiscal")
        if off:
            odd.append(f"C{b['nr']} are în plan {mp1(b['mp'])} mp la sol și {mp1(b['desf'])} mp desfășurată, dar {_and(off)}")
    if odd:
        add("atentie", "Suprafața construcțiilor în acte", "; ".join(odd) + ".")
    for a in d["acte_pdf"]:                                       # suprafața pentru care proprietarul își dă acordul în fața notarului
        if got := a.get("suprafete"):
            lack = [f"{mp1(v)} mp {what}" for v, what in ((round(d["mp"]), "din măsurători"), (d["mp_acte"], "din acte")) if v and not any(round(x) == round(v) for x in got)]
            if not lack:
                add("bine", "Suprafețele din declarație", f"{named(a)} are aceeași suprafață din măsurători și din acte ca piesele.")
            elif len(got) > 1 or lack[0].endswith("din măsurători"):
                add("atentie", "Suprafețele din declarație", f"În {named(a)} scrie {_and([mp1(x) for x in got])} mp, dar în piese sunt {_and(lack)}.")
    has = lambda rx: any(re.search(rx, _key(x)) for x in d["acte"])  # noqa: E731
    if need := [a for a in d["acte_pdf"] if a.get("expertiza") and not any(c["fel"].startswith("Autoriza") for c in a.get("citate") or [])]:
        if not has(r"expertiz"):
            add("grav", "Expertiza tehnică", f"Construcția e atestată în baza unei expertize tehnice ({_and([named(a) for a in need])}), iar expertiza nu e printre acte. Ea e obligatorie la dosar, împreună cu certificatul de edificare.", INFO)
    if has(r"expertiz") and not has(r"edific"):
        add("grav", "Certificatul de edificare", "Printre acte e o expertiză tehnică, dar nu și certificatul de atestare a edificării. La dosar trebuie amândouă.", INFO)


def _graphics(d: dict, add) -> None:
    """Imobil fără grafică în eTerra și cu limite nematerializate: coordonatele se cer la OCPI; dacă nu le are, la dosar se depun nota de respingere și planul vizat de primărie."""
    nota, plan = _refused(d)
    if _ungraphed(d) and not _unmarked(d["mentiuni_teren"]):
        add("info", "Imobil fără grafică în eTerra", "Extrasul nu are detalii liniare. Memoriul nu mai spune că datele imobilului au fost exportate din eTerra.")
    elif _ungraphed(d):
        if lack := [x for x, got in (("nota de respingere a cererii de coordonate", nota), ("planul de situație vizat spre neschimbare de primărie („Plan Vizat - ZZLLAAAA.pdf”)", plan)) if not got]:
            add("atentie", "Imobil fără grafică în eTerra", f"Extrasul nu are detalii liniare, iar limitele nu sunt materializate. La dosar lipsește {_and(lack)}. Dacă OCPI ți-a dat coordonatele punctelor de contur, nu e nevoie.")
        else:
            add("bine", "Imobil fără grafică în eTerra", "Extrasul nu are detalii liniare, iar limitele nu sunt materializate. Nota de respingere și planul vizat sunt printre acte.")
    for a in d["acte_pdf"]:
        if a.get("fel") != acte.PLAN:
            continue
        if a.get("viza") is False:
            add("atentie", "Viza de pe planul de situație", f"În „{a['nume']}” n-am găsit ștampila „Vizat spre neschimbare”. Verifică dacă e vizat.")
        spots = [{"x": x, "y": y} for _, x, y in a.get("coord") or []]
        if len(spots) < 3:
            continue
        odd = [p["n"] for p in d["teren"] if min(max(abs(round(p["x"], 3) - q["x"]), abs(round(p["y"], 3) - q["y"])) for q in spots) > 0.0015]
        if odd or len(spots) != len(d["teren"]):
            add("atentie", "Planul vizat față de PAD", f"În planul vizat am citit {len(spots)} puncte de contur, iar terenul are {len(d['teren'])}" + (f"; {'punctele' if len(odd) > 1 else 'punctul'} {', '.join(odd[:20])} din PAD nu {'au' if len(odd) > 1 else 'are'} aceleași coordonate acolo" if odd else "") + ". Compară-le: scanarea poate fi și citită greșit.")
        else:
            add("bine", "Planul vizat față de PAD", f"Toate cele {len(spots)} puncte de contur au aceleași coordonate.")


def _papers(d: dict, add) -> None:
    """Ce se vede în act că va fi întrebat la OCPI: o dată imposibilă sau un certificat ieșit din termen."""
    name = lambda a: f"{a.get('fel') or 'Actul'} nr. {a['nr']} din {a['data']}"  # noqa: E731
    if odd := [f"{name(a)}: „{x}”" for a in d["acte_pdf"] for x in a.get("date_rele") or []]:
        add("atentie", "Dată scrisă greșit în acte", "; ".join(odd[:20]) + ". Verifică actul; dacă așa e scris, emitentul îl poate corecta.")
    today, late = _day(d["data"]) or date.today(), []
    for a in d["acte_pdf"]:
        if (n := a.get("valabil")) and (x := _day(a["data"])) and today > (end := x + timedelta(days=n)):
            late.append(f"{name(a)} e valabil {n} de zile, până la {_fmt(end)}")
    if late:
        add("atentie", "Certificate ieșite din termen", "; ".join(late[:20]) + ".")


def _numbers(d: dict, add) -> None:
    """Numerele cadastrale din plan față de cele din acte: unul care diferă printr-o singură cifră poate fi scris greșit."""
    ours = {"imobilul": [d["ie"]]} | {f"vecinul de la {n}": re.findall(r"(?<!\d)\d{5,6}(?!\d)", " ".join(re.findall(r"\bIE\b[\s.:]*(?:nr\.?\s*)?(\d{5,6})(?!\d)", d["vecini"][k], re.I))) for k, n in (("N", "nord"), ("S", "sud"), ("E", "est"), ("V", "vest"))}
    known, near, far = {n for l in ours.values() for n in l}, [], []

    def twins(n, nums):
        return sorted(x for x in nums if x not in known and len(x) == len(n) and sum(p != q for p, q in zip(x, n)) == 1)
    # imobilul se caută în fiecare act: un act de îndreptare nu le repară neapărat și pe celelalte
    right, wrong = [a for a in d["acte_pdf"] if d["ie"] in (a.get("cad") or [])], {}
    for a in d["acte_pdf"]:
        if a not in right and d["ie"]:
            for x in twins(d["ie"], a.get("cad") or []):
                wrong.setdefault(x, []).append(f"{a['nr']} / {a['data']}")
    if right and (wrong := {x: v for x, v in wrong.items() if abs(int(x) - int(d["ie"])) >= 100}):
        add("atentie", "Numărul cadastral din acte", "; ".join(f"în {_and(v)} apare {x}, nu {d['ie']}" for x, v in wrong.items()).capitalize() + f". Numărul corect e în {_and([a['nr'] + ' / ' + a['data'] for a in right])}. "
            "Dacă acela e un act de îndreptare, verifică dacă le acoperă și pe celelalte; altfel OCPI poate cere completări, iar emitentul poate da actul corectat.")
    said = {n for a in d["acte_pdf"] for n in a.get("cad") or []}
    for who, l in ours.items():
        for n in l:
            if not n or n in said:
                continue
            for x in twins(n, said):
                where = _and([f"{a['nr']} / {a['data']}" for a in d["acte_pdf"] if x in (a.get("cad") or [])])
                (near if abs(int(x) - int(n)) < 100 else far).append(f"{who} e {n}, iar în {where} apare {x}")
    for level, l in (("atentie", far), ("info", near)):           # numerele apropiate sunt de obicei parcele din aceeași dezmembrare
        if l:
            add(level, "Numere cadastrale asemănătoare în plan și în acte", "; ".join(l[:20]) + ". Diferă printr-o singură cifră: verifică în eTerra care e corect sau dacă sunt imobile diferite.")


def _dest(text: str) -> str:
    t = text.lower()
    return ("CL" if re.search(r"locuin", t) else "CAS" if re.search(r"comercial|administrativ|social|cultural|birou|hotel|pensiune|magazin", t) else
            "CIE" if re.search(r"industrial|edilitar|hală|hala|atelier", t) else "CA" if re.search(r"anex|garaj|magazie|bucătărie de vară", t) else "")


def _compare(what: str, a: list, b: list, add) -> None:
    """Același contur în CP și în plan, indiferent de punctul de pornire și de sens."""
    if len(a) != len(b):
        add("grav", f"{what}: CP diferit de plan", f"CP-ul are {len(a)} puncte, iar planul {len(b)}.", INFO)
        return
    worst = max(min(topo.dist(p, q) for q in b) for p in a)
    if worst > 0.0015:
        add("grav", f"{what}: CP diferit de plan", f"Coordonatele diferă cu până la {worst:.3f} m.", INFO)
    elif what == "Terenul" and any(topo.dist(p, q) > 0.0015 for p, q in zip(a, b)):
        add("info", "Numerotarea punctelor de contur", "CP-ul și planul au aceleași coordonate, dar numerotate altfel: programul de CP pornește din alt punct. Inventarul folosește numerele din plan.")
    else:
        add("bine", f"{what}: CP la fel cu planul", "Coordonatele sunt identice.")


def _acts(d: dict, add) -> None:
    """Actele din CP trebuie să fie și în Dosar, ca „număr-ZZLLAAAA.pdf”, și invers."""
    if plain := [a for a in d["acte"] if re.match(r"Act nr", a)]:
        add("atentie", "Felul actelor", f"La {'un act' if len(plain) == 1 else f'{len(plain)} acte'} nu se știe ce sunt, pentru că CP-ul nu spune: {', '.join(_short(plain))}. Alege felul lor în pagină.")
    if not (d["cp"] and d["cp"].get("acte") and d["lista"]):
        return
    have = {("plan vizat", x.replace(".", "")): f"Plan vizat / {x}" for x in _visas(d)} | {(m[1].lstrip("0"), m[2]): m[0] for i in d["lista"] if (m := re.fullmatch(r"(\d+)-(\d{8})\.pdf", str(i.get("rel", "")).partition("/")[2])) and _key(str(i["rel"])).startswith("dosar/")}
    want = {(a["nr"].strip().lstrip("0").lower(), a["data"].replace(".", "")): f"{a['nr']} / {a['data']}" for a in d["cp"]["acte"]}
    lost, extra = [v for k, v in want.items() if k not in have], [v for k, v in have.items() if k not in want]
    if lost:
        add("atentie", "Acte din CP fără fișier în Dosar", ", ".join(lost) + ". Le-am căutat după nume, ca „număr-ZZLLAAAA.pdf”.")
    if extra:
        add("atentie", "Acte din Dosar care nu sunt în CP", ", ".join(extra) + ".")
    if have and not lost and not extra:
        add("bine", "Actele", f"Toate cele {len(want)} acte din CP sunt în Dosar, cu același număr și aceeași dată." if len(want) > 1 else "Actul din CP e în Dosar.")


def _used_stations(d: dict) -> list:
    """Stațiile folosite de stația totală. Cele doar vizate contează când lipsește carnetul GPS: altfel nu s-ar mai ști de unde pornesc măsurătorile."""
    st = d["ts"]["statii"] if d["ts"] else []
    return list(dict.fromkeys([s["n"] for s in st] + ([s["bs"] for s in st if s["bs"]] if not d["gps"] else [])))


def _known(d: dict) -> list:
    """Stațiile cu coordonate puse în aparat, nu măsurate cu stația totală; în practică vin din GPS."""
    shot = {n for s in d["ts"]["statii"] for n in s["noi"]} if d["ts"] else set()
    used = set(_used_stations(d)) - shot
    return list(dict.fromkeys(p["n"] for p in d["puncte"] if p["n"] in used)) if d["are_gps"] else []


def _field(d: dict, add) -> None:
    ts, gps = d["ts"], d["gps"]
    for f in d["gps_strain"]:
        add("atentie", f"Carnetul GPS „{f['job'] or f.get('nume', '')}”", f"Nu intră în dosar: niciun punct al lui ({', '.join(p['n'] for p in f['puncte'][:6])}{' …' if len(f['puncte']) > 6 else ''}) nu e desenat în PAD și niciunul nu e folosit de stația totală. Dacă trebuie depus, desenează-i punctele în PAD.")
    if base := _known(d) if ts and d["are_gps"] and not gps else []:
        add("atentie", "Stații fără carnet GPS", f"{_and(base)} {'au' if len(base) > 1 else 'are'} coordonate cunoscute dinainte de stația totală, dar în folder nu e carnetul GPS din care {'vin' if len(base) > 1 else 'vine'}. În memoriu {'sunt trecute' if len(base) > 1 else 'e trecută'} la stațiile determinate GPS, fără numele lucrării.")
    for on, f, folder, need in ((d["are_gps"], gps, "GPS", "fișierul .rw5"), (d["are_ts"], ts, "TS", "exportul _600.TXT")):
        if on and not f and not (folder == "GPS" and (d["gps_strain"] or base)):
            add("atentie", f"Masuratori/{folder}", f"Folderul există, dar {need} lipsește sau nu s-a citit. Aparatul e trecut în memoriu, însă fără carnet și fără puncte.")
    if gps and not gps.get("retea"):
        add("atentie", "Corecțiile RTK", "Fișierul .rw5 nu are rândul „RTK Method … Network”, deci nu se știe de unde au venit corecțiile. Completează în pagină.")
    many = len(d["carnete"]) > 1
    for gps_ in d["carnete"]:
        of = f" „{gps_['job'] or gps_.get('nume', '')}”" if many else ""
        if not gps_["metri"]:
            add("grav", "Unitățile din carnetul GPS" + of, "Fișierul e în picioare, nu în metri.")
        idle = set(d["nefolosite"])                               # stațiile altor lucrări nu se folosesc, deci nici nu se verifică
        if bad := [p.get("carnet", p["n"]) for p in gps_["puncte"] if not p["fix"] and not (p["n"] in idle and _station(p))]:
            add("grav", "Puncte GPS fără soluție fixă" + (f" în{of}" if many else ""), ", ".join(bad), INFO)
        if gps_["sn"] and d["aparat_gps"] and (m := re.search(r"SN:?\s*([A-Z0-9]+)", d["aparat_gps"], re.I)) and not m[1].upper().startswith(gps_["sn"].upper()):      # carnetul scurtează seria
            add("atentie", "Alt GPS decât cel obișnuit", f"În memoriu e seria {m[1]}, iar în carnet{of} {gps_['aparat']}, seria {gps_['sn']}. Dacă ai măsurat cu alt aparat, schimbă-l în pagină.")
    if ts:
        spots: dict = {}
        for p in ts["puncte"]:
            spots.setdefault(p["n"], []).append(p)
        by, worst, n = {k: l[0] for k, l in spots.items()}, (0.0, ""), 0
        for v in ts["vize"]:
            s = by.get(v["st"])
            if not s or v.get("x") is None or v["hi"] is None or v["hr"] is None:
                continue
            z, h = v["v"] * math.pi / 200, v["hz"] * math.pi / 200
            q = (s["x"] + v["sd"] * math.sin(z) * math.cos(h), s["y"] + v["sd"] * math.sin(z) * math.sin(h), s["z"] + v["hi"] + v["sd"] * math.cos(z) - v["hr"])
            worst, n = max(worst, (max(abs(q[0] - v["x"]), abs(q[1] - v["y"]), abs(q[2] - v["z"])), v["n"])), n + 1
        if n:
            add("bine" if worst[0] <= 0.01 else "grav", "Vizele recalculate", f"Am recalculat {n}{' de' if n % 100 >= 20 or n % 100 == 0 else ''} vize din unghiuri și distanțe; cea mai mare diferență față de coordonatele din carnet este de {worst[0] * 1000:.0f} mm (punctul {worst[1]}).", INFO)
        for v in ts["vize"]:                                      # viza de control pe un punct deja cunoscut
            p = min(spots.get(v["n"], []), key=lambda q: math.hypot(q["x"] - v["x"], q["y"] - v["y"]), default=None) if v.get("x") is not None else None
            if p and (m := math.hypot(p["x"] - v["x"], p["y"] - v["y"])) > 0.0005:
                add("atentie" if m > 0.03 else "info", f"Viza de control {v['st']} → {v['n']}", f"Diferență de {m * 100:.1f} cm în plan" + (f" și {abs(p['z'] - v['z']) * 100:.1f} cm pe cotă" if p["z"] is not None and v["z"] is not None else "") + ".")
    if d["nefolosite"]:
        add("info", "Stații GPS nefolosite", ", ".join(d["nefolosite"]) + ": sunt în fișierul GPS, dar nu apar în carnetul stației totale, deci nu le-am trecut în inventarul punctelor măsurate.")
    if ts and gps:
        g = {p["n"]: p for p in gps["puncte"]}
        for p in ts["puncte"]:
            if (q := g.get(p["n"])) and STATIE < (m := topo.dist(p, q)) and (m <= 0.5 or p["n"] in {s["n"] for s in ts["statii"]}):
                add("grav", f"Stația {p['n']}", f"Coordonatele din GPS și din stația totală diferă cu {m:.3f} m.", INFO)
    for what, logs, names, dates in (("stației totale", d["carnete_ts"], d["job_ts"], d["data_ts"]), ("GPS-ului", d["carnete"], d["job_gps"], d["data_gps"])):
        pairs = _jobs(names, dates)
        if len(logs) > 1 and len(pairs) != len(logs):
            add("atentie", f"Lucrările {what.replace('GPS-ului', 'GPS')} din memoriu", f"Sunt {len(logs)} carnete ({', '.join(f['job'] or f.get('nume', '') for f in logs)}). Trece-le pe toate, cu datele lor, în aceeași ordine și despărțite prin „;”.")
            continue
        for i, f in enumerate(logs):
            of = f"{what}, „{f['job'] or f.get('nume', '')}”" if len(logs) > 1 else what
            real, said = carnete.days(f), re.findall(r"\d{1,2}[./-]\d{1,2}[./-]\d{4}", pairs[i][1] if len(logs) > 1 else dates)
            a, b = _day(real[0]) if real else None, _day(said[0]) if said else None
            j, clock = carnete.named(f), carnete.device_days(f)
            have, want = [x for x in map(_day, said) if x], [x for x in map(_day, real) if x]
            if a and b and not j and abs((a - b).days) > 365:
                add("info", f"Ceasul {of}", f"În carnet data e {_fmt(a)}, deci ceasul aparatului nu e reglat. În memoriu e {_fmt(b)}.")
            elif a and b and set(have) != set(want):
                add("atentie", f"Data măsurătorilor {of}", f"În memoriu e {_and([*map(_fmt, have)])}, iar {'numele fișierului arată' if j else 'în carnet s-a măsurat în'} {_and([*map(_fmt, want)])}." + ("" if j else " Carnetul se depune la dosar, deci diferența se vede."))
            elif b and j and clock and _fmt(j) not in clock:
                add("info", f"Ceasul {of}", f"Aparatul are {_and(clock)}, iar numele fișierului {_fmt(j)}. În memoriu e data din nume."
                    + (" Carnetul are mai multe zile: dacă ai măsurat în toate, trece-le tu." if len(clock) > 1 else ""))
            if a and b is None:
                add("atentie", f"Data măsurătorilor {of}", "Nu e completată în memoriu.")


PLANS = {"plan": "DXF-ul pentru OCPI", "eterra": "DXF-ul pentru eTerra", "pad": "PAD.dwg"}


LAND, BUILD = re.compile(r"imobil|limita|teren|parcel", re.I), re.compile(r"cladir|clădir|constr|corp", re.I)


def _same(a: list, b: list) -> bool:
    return len(a) == len(b) and max(min(topo.dist(p, q) for q in b) for p in a) <= 0.0015


def _layers(d: dict, add) -> None:
    """O construcție desenată pe stratul terenului (sau pe altul) ajunge greșit în DXF-uri și în CP."""
    for rol, plan in d["planuri"].items():
        bad: dict = {}
        for c in plan["contururi"]:
            if BUILD.search(c["strat"]) or _same(c["puncte"], d["teren"]):
                continue
            known = next((f"C{b['nr']}" for b in d["constructii"] if _same(c["puncte"], b["puncte"])), "")
            inside = c["mp"] < d["mp"] and all(_inside(p, d["teren"]) or _near(p, d["teren"]) < 0.01 for p in c["puncte"])
            if known or inside and LAND.search(c["strat"]):
                bad.setdefault(c["strat"], []).append(f"{known or c['eticheta'] or 'un contur fără număr'} ({c['mp']:.1f} mp)")
        for layer, l in bad.items():
            add("atentie", f"Strat greșit în {plan['nume']}", f"{', '.join(l)} {'e' if len(l) == 1 else 'sunt'} pe stratul „{layer}”, nu pe „Cladiri”. Mută pe stratul corect înainte să scoți DXF-urile.")


def _files(d: dict, add) -> None:
    """Planurile între ele, atașamentele din PDF-ul depus și datele fișierelor."""
    main = d["plan"]
    _layers(d, add)
    for rol, other in d["planuri"].items():
        if other is main:
            continue
        a, b = PLANS.get(main.get("rol") or "plan", "planul"), PLANS.get(rol, rol)
        mine = [("terenul", d["teren"], d["mp"]), *((f"C{x['nr']}", x["puncte"], x["mp"]) for x in d["constructii"])]
        ours, theirs = ([c for c in p["contururi"] if CADASTRU.fullmatch(c["strat"].strip()) or BUILD.search(c["strat"])] for p in (main, other))
        mine += [(c["eticheta"] or "o clădire fără număr", c["puncte"], c["mp"]) for c in ours if not any(_same(c["puncte"], p) for _, p, _ in mine)]
        bad, shifted = [], []
        for what, pts, mp in mine:                                # ce e în planul folosit și lipsește din celălalt
            near = [max(min(topo.dist(p, q) for q in c["puncte"]) for p in pts) for c in other["contururi"] if len(c["puncte"]) == len(pts)]
            if not near or min(near) > 0.0015:
                moved = near and min(near) < 5
                bad.append(f"{what} (până la {min(near):.3f} m)" if moved else f"{what}, {mp:.1f} mp (nu e în „{other['nume']}”)")
                if moved:
                    shifted.append(min((c for c in other["contururi"] if len(c["puncte"]) == len(pts)), key=lambda c: max(min(topo.dist(p, q) for q in c["puncte"]) for p in pts))["puncte"])
        for c in theirs:                                          # și invers
            if not any(_same(c["puncte"], p) for _, p, _ in mine) and not any(_same(c["puncte"], x["puncte"]) for x in main["contururi"]) and c["puncte"] not in shifted:
                bad.append(f"{c['eticheta'] or 'un contur'} de pe „{c['strat']}”, {c['mp']:.1f} mp (e doar în „{other['nume']}”)")
        if bad:
            stop = TOT if "pad" in (main.get("rol"), rol) and "eterra" not in (main.get("rol"), rol) else INFO      # DXF-ul vechi pentru eTerra se face oricum din nou
            add("grav", f"{b} diferit de {a}", "Nu coincid: " + "; ".join(bad[:20]) + f". Piesele se fac din {a}; dacă „{other['nume']}” e o variantă veche, scoate-l din lista de fișiere.", stop)
        else:
            add("bine", f"{b} la fel cu {a}", "Terenul și construcțiile au aceleași coordonate.")
    for e in d["erori"]:
        add("info", f"{e['nume']} nu a fost comparat", e["text"])
    _pdfs(d, add)
    if att := d["atasamente"]:
        have, inside = {f["sha"] for f in att["fisiere"]}, {tuple(x) for f in att["fisiere"] for x in f["cuprins"] or []}
        packs = [f for f in att["fisiere"] if f["cuprins"] is not None]
        ends = [f["nume"].lower().rsplit(".", 1)[-1] for f in att["fisiere"]]
        good = []
        for what, f, ext, where in (("CP-ul", d["cp"], "cpxml", "CP"), ("DXF-ul", d["planuri"].get("plan"), "dxf", "Planuri")):
            if ext not in ends:
                add("grav", f"{what} lipsește din „{att['nume']}”", "Atașează-l înainte de depunere.", INFO)
            elif f and f["sha"] not in have:
                add("grav", f"{what} atașat e altul", f"În „{att['nume']}” e altă variantă decât „{f['nume']}” din {where}. Refă PDF-ul.", INFO)
            elif f:
                good.append(what)
        if not packs:
            add("grav", f"Măsurătorile lipsesc din „{att['nume']}”", "Nu e nicio arhivă cu fișierele brute atașată.", INFO)
        else:
            lost = [f["nume"] for f in (*d["carnete"], *d["carnete_ts"]) if tuple(f["crc"]) not in inside]
            if lost:
                add("grav", "Măsurătorile atașate sunt altele", f"În arhiva din „{att['nume']}” lipsesc sau diferă: {', '.join(lost)}.", INFO)
            elif d["gps"] or d["ts"]:
                good.append("măsurătorile")
        if good:
            add("bine", f"„{att['nume']}”", "Atașate și identice cu cele din foldere: " + ", ".join(good) + ".")

    def when(rx):
        t = [x for x in (_stamp(i.get("data")) for i in d["lista"] if re.search(rx, _key(str(i.get("rel", ""))))) if x]
        return max(t) if t else None
    dwg, pdf, dx, cp = when(r"^planuri/pad[^/]*\.dwg$"), when(r"^dosar/pad\.pdf$"), when(r"^planuri/eterra[^/]*\.dxf$"), when(r"^cp/[^/]*\.cpxml$")
    if dwg and pdf and (dwg - pdf).total_seconds() > 7200:               # DWG-ul se salvează de obicei imediat după ce se scoate PDF-ul
        add("atentie", "PAD.pdf mai vechi decât PAD.dwg", f"PDF-ul e din {pdf:%d.%m.%Y %H:%M}, iar DWG-ul a fost salvat în {dwg:%d.%m.%Y %H:%M}. Dacă ai schimbat ceva în plan, scoate din nou PDF-ul.")
    if dx and cp and (dx - cp).total_seconds() > 300:
        add("atentie", "CP mai vechi decât DXF-ul pentru eTerra", f"CP-ul e din {cp:%d.%m.%Y %H:%M}, iar DXF-ul din {dx:%d.%m.%Y %H:%M}. Generează din nou CP-ul.")


def _pdfs(d: dict, add) -> None:
    """PAD.pdf și „Cereri si Anexe Lucrare.pdf”: au ce trebuie și spun același lucru ca planul?"""
    if p := d["padpdf"]:
        name, bad = p["nume"], []
        if not p["text"]:
            add("info", f"{name} nu a fost comparat", "E scanat sau textele sunt desenate ca linii.")
        else:
            if p["masurata"] is not None and round(p["masurata"]) != round(d["mp"]):
                bad.append(f"suprafața măsurată e {mp1(p['masurata'])} mp, iar în plan {round(d['mp'])} mp")
            if p["acte"] is not None and d["mp_acte"] and abs(p["acte"] - d["mp_acte"]) > 0.5:
                bad.append(f"suprafața din acte e {mp1(p['acte'])} mp, iar aici {mp1(d['mp_acte'])} mp")
            mine, his = {b["nr"]: b for b in d["constructii"]}, {b["nr"]: b for b in p["constructii"]}
            if his:
                bad += [f"C{n} lipsește" for n in sorted(mine.keys() - his.keys())] + [f"C{n} e doar în PAD" for n in sorted(his.keys() - mine.keys())]
                bad += [f"C{n} are {mp1(his[n]['mp'])} mp, iar în plan {mine[n]['mp']:.1f} mp" for n in sorted(mine.keys() & his.keys()) if abs(his[n]["mp"] - mine[n]["mp"]) > 0.11 and round(mine[n]["mp"]) != his[n]["mp"]]
            if p["scara"] and d["scara"] and p["scara"] != d["scara"]:
                bad.append(f"scara e 1:{p['scara']}, iar în memoriu 1:{d['scara']}")
            add("grav" if bad else "bine", f"{name} diferit de plan" if bad else f"{name} la fel cu planul", ("; ".join(bad) + "." if bad else "Suprafața terenului și construcțiile din tabel sunt aceleași." if his or not mine else
                "Suprafața terenului e aceeași. Tabelul construcțiilor nu l-am putut citi, deci verifică-l tu."), INFO)
            for b in (d["cp"] or {}).get("constructii", []):
                q = his.get(int(b["nr"])) if str(b["nr"]).isdigit() else None
                if q and q["destinatie"] in DEST and b["destinatie"] in DEST and q["destinatie"] != b["destinatie"] and _dest((mine.get(q["nr"]) or {}).get("destinatie", "")) in ("", b["destinatie"]):
                    add("grav", f"C{b['nr']}: destinația din CP față de PAD", f"În PAD e {q['destinatie']}, iar în CP e {b['destinatie']}.", INFO)
        if d["releveu"] and p["pagini"] < 2:
            add("grav", f"Relevee lipsă din {name}", "Lucrarea are planuri releveu, dar PDF-ul are o singură pagină.", INFO)
        elif not d["releveu"] and p["pagini"] > 1:
            add("info", f"{name} are {p['pagini']} pagini", "Dacă sunt relevee, bifează „Lucrarea are și planuri releveu”, ca să apară și în memoriu.")
    if not (c := d["cereri"]):
        return
    name, pages = c["nume"], c["pagini"]
    if all(x == "scan" for x in pages):
        add("info", f"„{name}” nu a fost verificat", "Toate paginile sunt scanate, fără text.")
        return
    want = [k for k in PIECES if not (k == "gps" and not d["gps"] or k == "ts" and not d["ts"] or k == "masurate" and not d["puncte"])]
    order = list(dict.fromkeys(x for x in pages if x in PIECES))
    lost = [PIECES[k] for k in want if k not in order]
    first = next((i for i, x in enumerate(pages) if x != "scan"), 0)
    tail = next((i for i, x in enumerate(reversed(pages)) if x != "scan"), 0)
    lost += ["cererea și declarația semnate (la început)"] if first < 2 else []
    lost += ["copiile actelor de identitate sau CUI și actul constitutiv (la final)"] if not tail else []
    if lost:
        add("grav", f"Lipsesc din „{name}”", "; ".join(lost) + ".", INFO)
    elif order != [k for k in PIECES if k in order]:
        add("atentie", f"Ordinea din „{name}”", "Acum e: " + ", ".join(PIECES[k] for k in order) + ".")
    else:
        add("bine", f"„{name}”", f"Are toate piesele, în ordine ({len(pages)} pagini). Cererea, declarația și actele de identitate sunt scanate, deci conținutul lor nu l-am verificat.")
    bad = [f"terenul are {mp1(c['teren'])} mp, iar în plan {round(d['mp'])} mp"] if c["teren"] is not None and round(c["teren"]) != round(d["mp"]) else []
    his, mine = dict(c["corpuri"]), {b["nr"]: b["mp"] for b in d["constructii"]}
    if his and his.keys() != mine.keys():
        bad.append(f"construcțiile sunt {', '.join(f'C{n}' for n in sorted(his))}, iar în plan {', '.join(f'C{n}' for n in sorted(mine)) or 'niciuna'}")
    bad += [f"C{n} are {mp1(his[n])} mp, iar în plan {mine[n]:.1f} mp" for n in sorted(his.keys() & mine.keys()) if his[n] is not None and abs(his[n] - mine[n]) > 0.51]
    bad += _memo(d, c.get("memoriu") or {})
    if bad:
        text = "; ".join(bad)
        add("grav", f"Memoriul din „{name}” diferă de lucrare", text[0].upper() + text[1:] + ". Corectează memoriul și refă PDF-ul.", INFO)
    elif c.get("memoriu") and c["memoriu"]["ie"]:
        add("bine", f"Memoriul din „{name}”", "Adresa, numărul cadastral, suprafața, proprietarii, actele și datele măsurătorilor sunt cele din lucrare.")


def _memo(d: dict, m: dict) -> list:
    """Ce scrie altfel memoriul din dosar: textele copiate dintr-o lucrare asemănătoare rămân ușor cu datele ei."""
    bad = []
    if (a := m.get("adresa")) and not _bare(d["adresa"]) and not (_same_parcel(a, d["adresa"]) or _same_street(a, d["adresa"]) or _same_street(d["adresa"], a)):
        bad.append(f"adresa e „{a}”, iar aici „{d['adresa']}”")
    if m.get("ie") and d["ie"] and m["ie"] != d["ie"]:
        bad.append(f"numărul cadastral e {m['ie']}, iar aici {d['ie']}")
    if m.get("proprietari"):
        words = buletin._words(m["proprietari"])
        bad += [f"proprietarul {n} lipsește" for p in d["persoane"] if (n := f"{p['familie']} {p['prenume']}".strip()) and not buletin._words(n) <= words]

    def key(nr):
        return _key(nr).strip().lstrip("0")
    his, mine = {}, {}
    for nr, day in m.get("acte") or []:
        his.setdefault(key(nr), []).append(day)
    for x in map(cpgen.deed, d["acte"]):
        if x["nr"] and x["data"]:
            mine.setdefault(key(x["nr"]), []).append(".".join(reversed(x["data"].split("-"))))
    if his and mine:
        bad += [f"actul nr. {n} lipsește" for n in mine if n not in his] + [f"actul nr. {n} / {_and(v)} nu e în lucrare" for n, v in his.items() if n not in mine]
        bad += [f"actul nr. {n} are data {_and(his[n])}, iar aici {_and(v)}" for n, v in mine.items() if n in his and set(his[n]) != set(v)]
    for k, logs, names, dates, what in (("gps", d["carnete"], d["job_gps"], d["data_gps"], "GPS"), ("ts", d["carnete_ts"], d["job_ts"], d["data_ts"], "stației totale")):
        text = m.get(k) or ""
        have, want = (sorted({_fmt(x) for x in map(_day, re.findall(r"\d{1,2}[./-]\d{1,2}[./-]\d{4}", t)) if x}, key=_day) for t in (text, dates))
        if logs and text and have and want and have != want:
            bad.append(f"data măsurătorilor {what} e {_and(have)}, iar după carnete e {_said(names, dates)}")
        if logs and text and (lost := [n for n in (x.strip() for x in names.split(";")) if n and _key(n) not in text]):
            bad.append(f"lucrarea {what} {_and([f'„{x}”' for x in lost])} nu apare")
    return bad


def _stamp(s) -> datetime | None:
    try:
        return datetime.strptime(str(s or "")[:16].replace("T", " "), "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def _decision(d: dict, add) -> None:
    """Încheierea OCPI față de lucrare: greșelile de scriere de acolo se îndreaptă la cerere."""
    r, fix = d["incheiere"], " Dacă greșeala e în încheiere, se poate cere îndreptarea ei."
    name = f"Încheierea OCPI{' nr. ' + r['nr'] if r['nr'] else ''}"
    if not r["text"] or not r["nr"]:
        add("info", name, f"„{r['nume']}” e scanată sau scrisă altfel decât de obicei, deci n-am comparat-o cu lucrarea.")
        return
    if d["ie"] and r["cad"] and d["ie"] not in r["cad"]:
        add("grav", f"{name}: alt imobil", f"E pentru {', '.join(r['cad'])}, iar lucrarea pentru {d['ie']}.")
        return
    if r["admis"] is False:
        add("grav", f"{name}: cerere respinsă", "Citește motivele din încheiere.")
        return
    def key(nr):
        return nr.strip().upper().lstrip("0")
    mine, optional = {}, set()
    for a in map(cpgen.deed, d["acte"]):
        if a["nr"]:
            mine.setdefault(key(a["nr"]), []).append(".".join(reversed(a["data"].split("-"))))
            optional |= {key(a["nr"])} if re.match(r"extras", _key(a["text"])) else set()      # extrasul CF nu se trece în încheiere
    said, odd = {key(a["nr"]) for a in r["acte"]}, []
    if mine and r["acte"]:
        odd += [f"actul nr. {a['nr']} are data {a['data']}, iar la tine {_and(mine[key(a['nr'])])}" for a in r["acte"] if key(a["nr"]) in mine and a["data"] not in mine[key(a["nr"])]]
        new = [a for a in r["acte"] if key(a["nr"]) not in mine]
        later = [a for a in new if (_day(a["data"]) or date.min) > (_day(r["data"]) or date.max)]      # cu dată de după cerere: depus la completare
        odd += [f"actul nr. {a['nr']} / {a['data']} nu e printre actele lucrării" for a in new if a not in later]
        if later:
            add("info", f"{name}: acte depuse ulterior", ", ".join(f"{a['nr']} / {a['data']}" for a in later) + ". Au dată de după înregistrarea cererii și nu sunt printre actele lucrării.")
        if lost := [f"{n} / {_and(x)}" for n, x in mine.items() if n not in said and n not in optional]:
            add("info", f"{name}: acte nepomenite", ", ".join(lost) + ". Sunt în lucrare, dar nu și în încheiere.")
    ours = [n for p in d["persoane"] if (n := f"{p['familie']} {p['prenume']}".strip())]
    if ours and r["proprietari"]:
        def same(a, b):
            x, y = buletin._words(a), buletin._words(b)
            return bool(x and y) and (x <= y or y <= x)
        odd += [f"proprietarul {x} nu e în lucrare" for x in r["proprietari"] if not any(same(x, y) for y in ours)]
        odd += [f"proprietarul {y} din lucrare lipsește" for y in ours if not any(same(x, y) for x in r["proprietari"])]
    if odd:
        text = "; ".join(odd)
        add("grav", f"{name}: diferă de lucrare", text[0].upper() + text[1:] + "." + fix)
    else:
        what = [w for w, on in (("imobilul", r["cad"] and d["ie"]), ("proprietarii", ours and r["proprietari"]), ("actele", mine and r["acte"])) if on]
        if what:
            add("bine", name, f"Din {r['data']}. Se potrivesc cu lucrarea: {_and(what)}.")


def _after(d: dict, add) -> None:
    new = d["dupa"]
    if d["ex"] and new["cf"] != d["ex"]["cf"]:
        add("grav", "Extrase pentru imobile diferite", f"{d['ex']['cf']} și {new['cf']}.", TOT)
        return
    left = {_no(c["numar"]): c for c in new["constructii"] if not c.get("radiat")}
    if done := [o for o in d["vechi"] if o["act"] == "radiere" and o["nr"] in {_no(c["numar"]) for c in new["constructii"] if c.get("radiat")}]:
        add("bine", "Construcții radiate", f"{_list(done)}: textul e barat în extrasul nr. {new['cerere']} din {new['data'].replace('/', '.')}.")
    still = [o for o in d["vechi"] if o["act"] == "radiere" and o["nr"] in left]
    if legal := [o for o in still if o["acte"]]:
        add("grav", "Construcții neradiate", f"În extrasul nr. {new['cerere']} din {new['data'].replace('/', '.')}, {_list(legal)} {'e încă înscrisă' if len(legal) == 1 else 'sunt încă înscrise'}, deși {'are' if len(legal) == 1 else 'au'} acte și ai cerut radierea.")
    if plain := [o for o in still if not o["acte"]]:
        add("atentie", "Construcții vechi fără acte", f"{_list(plain)}: în extrasul nr. {new['cerere']} textul nu e barat, deci sunt încă active, deși nu mai sunt în plan. La cele fără acte, scoaterea se face grafic, în eTerra.")
    for b in d["constructii"]:
        c = left.get(b["nr"])
        if not c:
            add("grav" if b["acte"] else "atentie", f"C{b['nr']} nu e în cartea funciară", f"Lipsește din extrasul nr. {new['cerere']}." + ("" if b["acte"] else " Construcția e fără acte, deci apare doar dacă a fost introdusă grafic în eTerra."))
        elif c["mp"] and abs(c["mp"] - b["mp"]) > 0.51:
            add("atentie", f"C{b['nr']} în cartea funciară", f"E înscrisă cu {mp1(c['mp'])} mp, iar în plan are {b['mp']:.1f} mp.")
    for b in (d["cp"] or {}).get("constructii", []):
        c = left.get(int(b["nr"])) if str(b["nr"]).isdigit() else None
        if c and b["destinatie"] in DEST and (code := _dest(ro(c["destinatie"]))) and code != b["destinatie"]:
            add("atentie", f"C{b['nr']}: destinația din cartea funciară", f"E înscrisă la {code} („{ro(c['destinatie'])}”), iar în CP e {b['destinatie']} ({DEST[b['destinatie']]}).")
    codes = (((d["cp"] or {}).get("terenuri") or [{}])[0]).get("categorii") or []
    cat, now = {CATEG.get(c.upper(), "") for c in codes}, {_key(t["categorie"]) for t in new.get("teren", []) if t.get("categorie") and not t.get("radiat")}
    if cat and "" not in cat and now and cat != now:
        add("grav", "Categoria de folosință din cartea funciară", f"După avizare e {', '.join(sorted(now))}, iar în CP {', '.join(sorted(cat))}.")
    if new_zone(d) and _zone(new):
        ok = not new_zone({**d, "ex": new})
        add("bine" if ok else "grav", "Destinația din cartea funciară", f"Terenul e înscris în {'intravilan' if d['intravilan'] else 'extravilan'}." if ok else f"Schimbarea nu a fost înscrisă: în extrasul nou terenul e tot în {'intravilan' if _zone(new) == 'DA' else 'extravilan'}.")
    if new_address(d):
        ok = not new_address({**d, "ex": new})
        add("bine" if ok else "grav", "Adresa din cartea funciară", "Adresa nouă a fost notată." if ok else f"Adresa nouă nu a fost notată: în extrasul nou e tot „{re.sub(r'^Jud[.][^,]*, *', '', ro(new['adresa']))}”.")
    s = (new["imobil"][0].get("suprafata") or {})
    if s.get("mp") and round(s["mp"]) != round(d["mp"]):
        add("grav", "Suprafața din cartea funciară", f"După recepție e {mp1(s['mp'])} mp, iar în plan {round(d['mp'])} mp.")
    fence, segs, land = ro(new["imobil"][0].get("obs", "")), [x["m"] for x in new.get("segmente", [])], d["teren"]
    mine = [topo.dist(p, q) for p, q in zip(land, land[1:] + land[:1])]
    if len(segs) == len(mine) and all(abs(a - b) < 0.01 for a, b in zip(sorted(segs), sorted(mine))) and any(abs(a - b) > 0.01 for a, b in zip(segs, mine)):
        refs = re.search(r"\bpct\b|\bpunct|\d\s*-\s*\d", fence, re.I)
        add("atentie" if refs else "info", "Numerotarea punctelor în cartea funciară", f"Laturile sunt aceleași, dar numerotate altfel: în cartea funciară latura 1-2 are {segs[0]:.3f} m, iar în plan {mine[0]:.3f} m."
            + (f" Mențiunea despre împrejmuire („{fence[:160]}{'…' if len(fence) > 160 else ''}”) trimite la numere de puncte, deci poate arăta alte laturi." if refs else ""))
    if re.search(r"neimprejmuit|neîmprejmuit", fence, re.I) and re.search(r"împrejmuit|imprejmuit", d["imprejmuire"], re.I) and not re.search(r"neîmprejmuit|neimprejmuit", d["imprejmuire"], re.I):
        add("atentie", "Împrejmuirea", f"În memoriu terenul e „{d['imprejmuire']}”, iar în extrasul nou „teren neîmprejmuit”.")


def ticks(d: dict) -> list:
    """Ce ar trebui bifat în cerere, după operațiunile din memoriu.

    Construcțiile fără acte nu se înscriu și nu se radiază la cerere: sunt doar figurate pe PAD și introduse grafic în eTerra.
    De aceea bifele pentru construcții vin numai din cele cu acte, iar restul intră la „alte informații tehnice”."""
    nums, legal = {o["nr"] for o in d["vechi"] if o["act"] in ("ramane", "modificare")}, {b["nr"] for b in d["constructii"] if b["acte"]}
    new = [b for b in d["constructii"] if b["nr"] not in nums]
    changed = [o for o in d["vechi"] if o["act"] in ("radiere", "modificare")]
    big = [o for o in changed if o["acte"] or o["act"] == "modificare" and o["nr"] in legal]
    out = ["actualizare informații cadastrale"]
    out += ["înscriere construcții"] if any(b["acte"] for b in new) else []
    out += ["extindere / radiere construcții"] if big else []
    out += ["alte informații tehnice cu privire la imobil"] if any(not b["acte"] for b in new) or len(changed) > len(big) else []
    out += ["modificarea suprafeței imobilului"] if new_area(d) else []
    out += ["actualizare categorii de folosință / destinații"] if new_category(d) or new_zone(d) else []
    return [x for x in OBJECT[0] if x in out or x in d["op"]]


# ce scrie în Anexa 13, partea I; a doua listă e coloana din dreapta. Rândurile cu * sunt sub titlul de deasupra lor
OBJECT = (["prima înregistrare în sistemul integrat de cadastru și carte funciară", "*recepție cadastrală și înființare carte funciară", "*recepție cu alocare număr cadastral", "*înființare carte funciară",
           "*recepție cadastrală și înființare carte funciară pentru imobile situate în regiunile de carte funciară supuse Decretului-lege nr. 115/1938", "actualizare informații cadastrale", "înscriere construcții",
           "extindere / radiere construcții", "modificarea limitei de proprietate", "modificarea suprafeței imobilului", "actualizare categorii de folosință / destinații", "repoziționare", "anulare operațiuni cadastrale",
           "alte informații tehnice cu privire la imobil", "înregistrarea în planul cadastral a imobilelor situate în regiunile de carte funciară supuse Decretului-lege nr. 115/1938", "*înregistrarea în planul cadastral"],
          ["*înregistrarea în planul cadastral și efectuarea altor operațiuni", "*înregistrarea în planul cadastral și înscriere construcție", "*înregistrarea în planul cadastral și extindere / radiere construcție",
           "documentația de identificare a amplasamentului imobilului situat pe un alt UAT", "documentație de atribuire număr cadastral", "documentație pentru dezlipire / alipire teren", "documentație de prima înregistrare UI",
           "documentație pentru apartamentare", "documentație pentru dezlipire/alipire UI", "documentație pentru reapartamentare", "documentație pentru mansardare",
           "documentație pentru descrierea dezmembrămintelor dreptului de proprietate", "documentație pentru reconstituirea cărții funciare pierdute, distruse sau sustrase", "îndreptarea erorii materiale a persoanei autorizate"])
_UPD = OBJECT[0].index("actualizare informații cadastrale")
OPS = OBJECT[0][_UPD + 1:_UPD + 9]
DECL = ("limite", "suprafata", "incerta", "informati", "fara_litigiu")


# ============================================================ piesele
GAP = "[DE COMPLETAT: {}]"


def _or(v, what: str):
    return (v, {}) if v else (GAP.format(what), {"bold": True, "color": "C00000"})


def _said(names: str, dates: str) -> str:
    """„A” din 18.06.2024 și „B” din 18.06.2024 și 19.06.2024; cu aceeași dată: „A” și „B” din 18.06.2024."""
    def on(t):
        return f" din {_and([x.strip() for x in t.split(',') if x.strip()])}" if t.strip(" ,") else ""
    pairs = _jobs(names, dates)
    if not pairs:
        return _and([f"„{x.strip()}”" for x in names.split(";") if x.strip()]) + on(dates.replace(";", ","))
    if len({t for _, t in pairs}) == 1:
        return _and([f"„{n}”" for n, _ in pairs]) + on(pairs[0][1])
    return "; ".join(f"„{n}”" + on(t) for n, t in pairs)


def memoriu(d: dict, stamp: bytes | None = None) -> bytes:
    w = word.Doc(line=1.5, stamp=stamp)
    b = {"bold": True}
    body = {"left": 0.63, "first": 0.63, "align": "both"}
    w.p("ANEXA NR. 15", align="right", size=9)
    w.p("MEMORIU TEHNIC", align="center", bold=True, size=12, after=6)

    def h(title, *rest):
        w.p((title, b), *rest, num="1.", left=0.63, first=-0.63, align="both", keep=not rest)

    def li(*t, left=2.5, before=0):
        w.p(*t, num="-", left=left, first=-0.63, align="both", before=before)
    h("Adresa imobilului: ", _or(d["adresa"], "adresa"), ".")
    h("Tipul lucrării: ", (d["tip"] or TIP).rstrip(". ") + ".")
    h("Suprafața planului supus recepției: ", f"supraf. teren = {round(d['mp'])} mp" + "".join(f", supraf. corp C{x['nr']} = {mp1(x['mp'])} mp" for x in d["constructii"]) + ".")
    h("Scurtă prezentare a scopului întocmirii lucrării și a situației tehnice și juridice:")
    what = d["scop"] or scope(d)
    w.p("Prin prezenta lucrare se dorește actualizarea documentației cadastrale și cărții funciare pentru imobilul situat la adresa mai sus menționată având identificator electronic (IE) nr. ",
        _or(d["ie"], "IE"), " ", _or(what, "operațiunile cerute"), ".", **body)
    w.p("Imobilul este deținut în proprietate de ", _or(d["proprietari"], "proprietarii"), ".", **body)
    w.p("Situația juridică a imobilului:", keep=True, **body)
    for i, a in enumerate(d["acte"] or [""]):
        li(_or(a, "actele"), "." if i >= len(d["acte"]) - 1 else ";", left=1.75)
    h("Descrierea generală, localizarea și identificarea imobilului, descrierea construcției:")
    if d["prezenta"]:
        w.p("Pentru identificarea imobilului a fost solicitată proprietarului prezența pe teren pentru stabilirea limitelor de proprietate și o copie după documentația cadastrală existentă."
            + ("" if _ungraphed(d) else " Cu ajutorul aplicației eTerra au fost exportate și apoi introduse în GPS datele imobilului pentru o localizare exactă."), **body)
    if _ungraphed(d):
        w.p(_missing_graphics(d), **body)
    v, open_ = d["vecini"], re.match(r"(?i)ne[îi]mprejmuit\b", d["imprejmuire"])
    same = d["mp_acte"] and round(d["mp_acte"]) == round(d["mp"])
    w.p(*([f"Terenul are o suprafață atât din măsurători, cât și din acte de {round(d['mp'])} mp, "] if same else
          [f"Terenul are o suprafață din măsurători de {round(d['mp'])} mp și din acte de ", _or(mp1(d["mp_acte"]) if d["mp_acte"] else "", "suprafața din acte"), " mp, "]), "nu este împrejmuit" + d["imprejmuire"][open_.end():] if open_ else "este ", "" if open_ else _or(d["imprejmuire"], "împrejmuirea"),
        " și are următoarele vecinătăți: la N – ", _or(v["N"], "vecinul de la nord"), ", la S – ", _or(v["S"], "vecinul de la sud"), ", la E – ", _or(v["E"], "vecinul de la est"), " iar la V – ", _or(v["V"], "vecinul de la vest"), ".", **body)
    n = len(d["constructii"])
    if n:
        w.p("Pe teren există " + ("o construcție:" if n == 1 else f"{ {2: 'două', 3: 'trei', 4: 'patru', 5: 'cinci', 6: 'șase'}.get(n, n) } construcții:"), keep=True, **body)
        for i, x in enumerate(d["constructii"], 1):
            floors = f" ({x['regim']})" if x["regim"] else ""
            li(f"C{x['nr']} - ", _or(x["destinatie"], "destinația"), floors + ("" if abs(x["mp"] - x["desf"]) < 0.06 else f", supraf. constr. la sol = {mp1(x['mp'])} mp") + f", supraf. constr. desf. = {mp1(x['desf'])} mp" + (f", {x['mentiuni']}" if x["mentiuni"] else "")
               + ("" if x["acte"] else ". Fără acte") + ("." if i == n else ";"))
    else:
        w.p("Pe teren nu există construcții.", **body)
    h("Operațiuni de specialitate realizate:")
    inner = d["releveu"] or d["interior"]
    tools = [(d[k] if on else APARATE[k], what, on) for k, what, on in (("aparat_gps", "GPS-ul", d["are_gps"]), ("aparat_ts", "stația totală", d["are_ts"]), ("aparat_disto", "distomatul", inner)) if on or k != "aparat_gps"]
    if not any(on for _, _, on in tools):
        tools = [("", "aparatura", True)]
    w.p("Pentru întocmirea planului de amplasament și delimitare" + (" și a planurilor releveu" if d["releveu"] or d["interior"] else "") + " s-au executat măsurători topografice cu următoarea aparatură:", keep=True, **body)
    for i, (x, what, on) in enumerate(tools, 1):                  # aparatul nefolosit rămâne în listă, cu textul barat
        end = "." if i >= len(tools) else ";"
        li(*(_or(x.rstrip(";. "), what), end) if on else ((x.rstrip(";. ") + end, {"strike": True}),))
    jobs = [f"nume JOB {k}: " + _said(n_, t) for k, n_, t in (("GPS", d["job_gps"], d["data_gps"]), ("stație totală", d["job_ts"], d["data_ts"])) if n_]
    if d["are_gps"]:
        w.p("Determinările cinematice s-au realizat prin metoda RTK, ", _or(d["corectii"].rstrip(". "), "serviciul de poziționare folosit"), ".", before=6, **body)
    if jobs:
        w.p((", ".join(jobs) + ".")[0].upper() + (", ".join(jobs) + ".")[1:], **body)
    names, sat = _used_stations(d), {p["n"] for p in d["gps"]["puncte"]} if d["gps"] else set(_known(d))
    base = [p for p in d["puncte"] if p["n"] in sat and p["n"] in names]      # punctele de detaliu nu se trec aici, doar stațiile folosite de stația totală
    more = [p for p in d["puncte"] if p["n"] in names and p["n"] not in sat]
    if d["are_ts"] and not d["ts"]:                               # carnetul stației totale lipsește, deci stațiile nu se știu
        w.p(_or("", "punctele de stație"), **body)
    elif d["gps"] or d["ts"]:
        for title, pts, gap in (("Puncte de stație determinate GPS", base, 8), ("Puncte de stație determinate cu stația totală", more, 12)):      # titlul al doilea desparte tabelele, fără rând gol
            w.p(title, align="center", italic=True, under=True, before=gap, after=4, line=1, keep=True)
            w.table([["Nume Stație", "X(m)", "Y(m)", "Z(m)", "Cod"], *(_rows(pts) or [["-"] * 5])], (2.4, 3, 3, 2.2, 2))
        w.p("", line=1)
    if d["statii"]:
        w.p(d["statii"], **body)
    limits = "Limitele imobilului nu sunt materializate în teren; ele au fost verificate" if _unmarked(d["mentiuni_teren"]) else "Limitele imobilului măsurate în teren au fost verificate"
    there = " față de imobilele învecinate din Geoportalul ANCPI și din aplicația eTerra, nefiind constatate suprapuneri. " if _ungraphed(d) else " cu cele existente în Geoportalul ANCPI și în aplicația eTerra, nefiind constatate diferențe sau suprapuneri cu imobilele învecinate. "
    w.p((limits + there if d["verificat"] else "")
        + "Toate punctele de detaliu au primit coordonate în sistem de proiecție STEREO 70, cotă de referință Marea Neagră 1975, încadrându-se în toleranțele specificate prin ODG 600/2023."
        + (" Interioarele construcțiilor au fost măsurate cu distomatul electronic, planurile releveu nu au fost atașate prezentei documentații." if d["interior"] and not d["releveu"] else ""), **body)
    w.p("Calcule topografice", bold=True, before=6, keep=True, **body)
    w.p("Prelucrarea datelor s-a efectuat pe calculator, folosind programe pentru toate fazele de calcul. Rezultatele acestor calcule s-au stocat în fișiere de date, în vederea prelucrării ulterioare: "
        "întocmirea planurilor, calculul suprafețelor și redactarea lucrării.", **body)
    w.p("Redactarea lucrării", bold=True, before=6, keep=True, **body)
    w.p(f"Planurile topografice au fost întocmite exclusiv după schițele și măsurătorile din teren, folosindu-se semnele convenționale conform metodologiei și instrucțiunilor existente la scara 1:{d['scara'] or '…'}, "
        "respectându-se ODG 600/2023.", **body)
    w.p("Piese desenate:", before=6, left=0.63, first=0.63, keep=True)
    li(f"Plan de amplasament și delimitare a imobilului (scara 1:{d['scara'] or '…'})" + (";" if d["releveu"] else "."))
    if d["releveu"]:
        li("Planuri releveu.")
    w.p("Piese scrise:", before=6, left=0.63, first=0.63, keep=True)
    lst = ["Memoriu tehnic", "Inventar de coordonate puncte de contur", "Calcul analitic al suprafeței"] + (["Inventar de coordonate puncte măsurate"] if d["puncte"] else [])
    lst += (["Carnet măsurători TS"] if d["ts"] else []) + (["Carnet măsurători GPS"] if d["gps"] else [])
    for x in lst[:-1]:
        li(x + ";")
    # Semnătura stă jos, lângă ștampilă, pe pagina ultimului rând din listă: blocul se ține de paragraful scris după el.
    t = _day(d["data"])
    aut = re.sub(r"^(RO-[A-Z-]+)\s+(\d+)$", r"Aut. Seria \1 Nr. \2", d["autorizatie"])
    sign = {"left": 1.27, "tabs": (("left", 2.54), ("center", 14.8)), "pin": 24.6}
    w.p("Data întocmirii:\tExecutant,", **{**sign, "tabs": (("center", 14.8),)})
    w.p("\t" + (f"{t.day:02d} {LUNI[t.month - 1].capitalize()} {t.year}" if t else ""), "\t", _or(re.sub(r"^PFA\b\.?", "Ing.", d["executant"], flags=re.I), "executantul"), **sign)
    w.p("\t\t", _or(aut, "autorizația"), italic=True, size=9, **sign)
    li(lst[-1] + ".")
    return w.save()


GDPR = ("Prin semnarea prezentei cereri mă oblig să respect dispozițiile Legii nr. 190/2018 privind măsuri de punere în aplicare a Regulamentului (UE) 2016/679 și ale Regulamentului (UE) nr. 679/2016 al Parlamentului European și al Consiliului "
        "din 27 aprilie 2016 privind protecția persoanelor fizice în ceea ce privește prelucrarea datelor cu caracter personal și privind libera circulație a acestor date și de abrogare a Directivei 95/46/CE (Regulamentul general privind protecția "
        "datelor), în sensul nedivulgării informațiilor cu caracter personal despre care am luat cunoștință. Notă: Oficiul de Cadastru și Publicitate Imobiliară, instituție publică cu personalitate juridică aflată în subordinea Agenției Naționale "
        "de Cadastru și Publicitate Imobiliară, prelucrează date cu caracter personal furnizate de dumneavoastră: nume, prenume, serie și număr act de identitate, cod numeric personal, adresa poștală etc.",
        "Datele cu caracter personal sunt prelucrate de către operator în vederea îndeplinirii competențelor legale privind evidențele de cadastru și carte funciară și pot fi comunicate numai destinatarilor abilitați prin acte normative (Codul civil, "
        "Codul de procedură civilă, Codul fiscal, alte legi speciale), inclusiv organelor de poliție, parchetelor, instanțelor sau altor autorități publice, în condițiile legii. În acest sens vă informăm și vă asigurăm că am luat măsuri tehnice și "
        "organizatorice adecvate pentru protejarea datelor dumneavoastră. În exercitarea drepturilor dumneavoastră prevăzute de Regulamentul nr. 679/2016 privind protecția persoanelor fizice în ceea ce privește prelucrarea datelor cu caracter "
        "personal și privind libera circulație a acestor date, dar și pentru orice alte informații suplimentare legate de protecția datelor cu caracter personal vă puteți adresa responsabilului cu protecția datelor")
CONTACT = {"constanta": ", la adresa rpd_constanta@ancpi.ro, formulând o cerere scrisă, datată și semnată sau la telefon: 0241/488625 tasta 3."}


def _box(on: bool) -> tuple:
    return ("☒ " if on else "☐ ", {"font": "Segoe UI Symbol"})


def _dots(v, n: int = 20) -> tuple:
    """Valoarea sau puncte, ca să se poată completa de mână."""
    return (f" {v}", {"bold": True}) if v else (" " + "." * n, {})


def _office(w, d: dict, anexa: str) -> None:
    w.p(f"ANEXA NR. {anexa}", align="right", size=9)
    w.p("OFICIUL DE CADASTRU ȘI PUBLICITATE IMOBILIARĂ", _dots(d["ocpi"].upper()), align="center", bold=True)
    w.p("BIROUL DE CADASTRU ȘI PUBLICITATE IMOBILIARĂ", _dots(d["bcpi"].upper()), align="center", bold=True)


def _name(d: dict) -> str:
    return re.sub(r"^(pfa|ing|dr|teh|sing)\.?\s+", "", d["executant"], flags=re.I).upper()


JUDETE = dict(zip("ARGES BACAU BISTRITA-NASAUD BOTOSANI BRASOV BRAILA BUZAU CARAS-SEVERIN CALARASI CONSTANTA DAMBOVITA GALATI IALOMITA IASI MARAMURES MEHEDINTI MURES NEAMT SALAJ TIMIS VALCEA BUCURESTI".split(),
                  "Argeș Bacău Bistrița-Năsăud Botoșani Brașov Brăila Buzău Caraș-Severin Călărași Constanța Dâmbovița Galați Ialomița Iași Maramureș Mehedinți Mureș Neamț Sălaj Timiș Vâlcea București".split()))


def _missing_graphics(d: dict) -> str:
    """De unde vin limitele unui imobil fără grafică în eTerra."""
    nota, plan = _refused(d)
    s = "Imobilul nu are reprezentare grafică în aplicația eTerra."
    if not nota or not plan:
        return s
    who = JUDETE.get(_key(d["ocpi"]).upper().replace(" ", "-"), d["ocpi"].title())
    act = next((a for a in d["acte_pdf"] if a.get("fel") == acte.NOTA and a["nr"].lstrip("0") == nota["nr"].lstrip("0")), {})
    why = " din lipsa planului parcelar recepționat" if "parcelar" in _key(act.get("cauza") or "") else ""
    return (f"{s} Prin cererea nr. {nota['nr']} din {'.'.join(reversed(nota['data'].split('-')))} s-au solicitat la O.C.P.I. {who} coordonatele punctelor de contur, cererea fiind respinsă{why}. "
            "Pe baza documentației cadastrale existente, a schițelor și planurilor parcelare vechi, a informațiilor disponibile în Geoportalul ANCPI și în aplicația eTerra, precum și a măsurătorilor efectuate în teren, "
            f"a fost întocmit planul de situație necesar obținerii vizei „Vizat spre neschimbare” de la {plan['emitent'].replace('Primăria Loc. ', 'Primăria ') or 'primărie'}.")


def _short(acts: list) -> list:
    """„Extras … nr. 50 din 01.03.2026 – BCPI” → „50 / 01.03.2026”"""
    return [f"{m[1]} / {m[2]}" if (m := re.search(r"nr\.?\s*(\S+)\s+din\s+([\d./-]+)", a, re.I)) else a for a in acts]


def _gdpr(w, d: dict, tail: tuple = ()) -> None:
    w.p(GDPR[0], size=6.5, align="both", before=6)
    w.p(GDPR[1] + CONTACT.get(_key(d["ocpi"]), "."), *tail, size=6.5, align="both")


def cerere(d: dict) -> bytes:
    """Anexa 13. Ce nu se știe rămâne cu puncte, de completat de mână; semnăturile și ștampila le pun oamenii."""
    w, on = word.Doc(size=9.5, margin=1.4), set(ticks(d))
    _office(w, d, "13")
    w.p("Nr. de înregistrare ......................../................", align="right", before=6)
    w.p("CERERE DE RECEPȚIE ȘI ÎNSCRIERE", align="center", bold=True, size=11, before=6, after=6)
    w.p("Subsemnatul(a)", _dots(d["c_nume"], 40), ", domiciliat(ă) în localitatea", _dots(d["c_localitate"]), ", str.", _dots(d["c_strada"], 26), " nr.", _dots(d["c_nr"], 8), ", legitimat(ă) cu CI/BI seria", _dots(d["c_serie"], 6), " nr.",
        _dots(d["c_nrci"], 14), ", CNP", _dots(d["c_cnp"], 30), ", tel./fax", _dots(d["c_tel"], 18), ", e-mail:", _dots(d["c_email"], 26), ", împuternicesc persoana fizică/", ("juridică", {"strike": True}), _dots(_name(d), 34),
        ", conform contract/angajament nr.", _dots(d["contract"], 8), " data", _dots(d["data_contract"], 16), ", pentru înregistrarea documentației la OCPI și vă rog să dispuneți:", align="both", first=1.2, line=1.15)
    w.p("I. OBIECTUL RECEPȚIEI:", bold=True, under=True, before=6, after=2)

    def column(items, right):
        def write():
            for i, x in enumerate(items):
                sub = x.startswith("*") or not right and x in OPS
                w.p(_box(x in on), x.lstrip("*"), left=1.5 if sub else 0.6, first=-0.5, size=9)
        return write
    w.cells([[column(OBJECT[0], False), column(OBJECT[1], True)]], (9.2, 9))
    w.p("II. OBIECTUL ÎNSCRIERII:", bold=True, under=True, before=6, after=2)
    for x, v in (("intabularea", ""), ("înscrierea provizorie", ""), ("notarea", d["notarea"] or ("adresa" if new_address(d) else "")), ("radierea", d["radierea"]), ("îndreptarea erorii materiale", "")):
        w.p(_box(bool(v)), x + " ", _dots(v, 90), left=1.4, first=-0.5)
    uat = m[1].strip() if (m := re.search(r"UAT\s+([^,]+)", d["adresa"])) else ""
    loc = m[1].strip() if (m := re.search(r"Loc\.\s*([^,]+)", d["adresa"])) else ""
    rest = ", ".join(x.strip() for x in d["adresa"].split(",") if not re.match(r"\s*(UAT|Loc\.|Jud\.)", x))
    st = re.match(r"(.*?)(?:[ ,]+Nr\.?\s*(.+))?$", rest)
    st = ["", "–", m[1]] if (m := re.fullmatch(r"Parcela\s+(\S.*)", rest)) else st      # fără stradă: parcela are coloana ei
    w.p("IMOBILUL: UAT", _dots(uat, 40), bold=True, before=8, after=4)
    w.table([["Localitate", "Strada (Tarla)", "Număr (Parcelă)", "Bloc", "Scara", "Etaj", "Ap.", "Nr. CF / Nr. cad (IE)"], [loc, st[1], st[2] or "", "–", "–", "–", "–", d["ie"]]], (3, 4, 2.4, 1.3, 1.3, 1.3, 1.3, 3.4), size=9)
    w.p("ACTUL JURIDIC care justifică cererea, anexat în original sau în copie legalizată:", _dots("; ".join(_short(d["acte"])), 120), before=8, after=6)

    def answer():
        w.p("Solicit comunicarea răspunsului:")
        for x in ("prin poștă", "la sediul biroului teritorial", "online"):
            w.p(_box(d["comunicare"] == x), x, left=0.8)

    def sign(a, b=""):
        def write():
            w.p(a, align="center", bold=True, under=True)
            w.p(b, align="center", bold=True, italic=True, after=16)
            w.p("." * 44, align="center")
        return write
    w.cells([[answer, sign("Semnătura și ștampila", "(persoana autorizată)"), sign("Semnătura proprietarului")]], (6, 6.1, 6.1))
    w.p("", size=5)
    w.table([["Serviciu achitat cu chitanța nr.", "Data", "Suma", "Cod serviciu"], [d["plata"], d["data"] if d["plata"] else "", d["suma"], d["cod"]]], (7, 3.4, 3.4, 4), size=9)
    _gdpr(w, d, ((" MENȚIUNE: Originalul sau copia legalizată a înscrisurilor certificate în condițiile art. 28¹ alin. (2) din Legea nr. 7/1996 se păstrează permanent de către proprietar.", {"bold": True, "size": 8}),))
    return w.save()


def declaratie(d: dict) -> bytes:
    """Anexa 14. E declarația proprietarului pe propria răspundere: se bifează doar ce s-a ales, nimic din start."""
    w, on = word.Doc(size=10.5, margin=1.6), d["decl"]
    _office(w, d, "14")
    w.p("DECLARAȚIE", align="center", bold=True, size=12, before=14, after=12)
    k = {"line": 1.4, "align": "both"}
    aut = re.search(r"(RO-[A-Z]+(?:-[A-Z]+)*)\s*,?\s*(?:nr\.?)?\s*(\d+)", d["autorizatie"], re.I)
    place = re.sub(r"^UAT [^,]+,\s*", "", d["adresa"])
    w.p("Subsemnatul(a),", _dots(d["c_nume"], 40), ", domiciliat(ă) în localitatea", _dots(d["c_localitate"]), ", str.", _dots(d["c_strada"], 26), " nr.", _dots(d["c_nr"], 8), ", legitimat(ă) cu CI/BI seria", _dots(d["c_serie"], 6), " nr.",
        _dots(d["c_nrci"], 14), ", CNP", _dots(d["c_cnp"], 30), ", prin prezenta declar pe propria răspundere, în calitate de proprietar/posesor/persoană interesată al imobilului situat în", _dots(place, 60),
        ", sub sancțiunile prevăzute de codul penal, cu privire la falsul în declarații, că:", first=1.2, **k)
    b = {"left": 1.8, "first": -0.6, **k}
    w.p(_box("limite" in on), "am indicat persoanei autorizate limitele și vecinii imobilului, în vederea întocmirii documentației cadastrale;", **b)
    w.p(_box("suprafata" in on), "am fost informat(ă) și solicit înscrierea în evidențele de cadastru și carte funciară a suprafeței rezultate din măsurători de", _dots(str(round(d["mp"])), 10), " mp, comunicată de persoana autorizată;", **b)
    w.p(_box("incerta" in on), "am fost informat(ă) și sunt de acord cu poziționarea incertă a imobilului și a consecințelor ce decurg din acest lucru;", **b)
    w.p(_box("informati" in on), "am adus la cunoștința tuturor proprietarilor informațiile mai sus menționate, aceștia fiind de acord cu întocmirea documentației și înregistrarea ei la OCPI;", **b)
    calm = "fara_litigiu" in on
    w.p(_box(calm), "imobilul nu se află în litigiu / ", ("se află în litigiu", {"strike": calm}), " - cu imobilul ID ..................., nr. dosar .............................., instanța ......................... obiect ............................................................;", **b)
    w.p(_box(False), "titularii drepturilor reale asupra imobilelor vecine, " + "." * 90 + ", au fost convocați și nu s-au prezentat la convocare.", **b)
    who = [_dots(re.sub(r"^(pfa|ing|dr|teh|sing)\.?\s+", "", d["executant"], flags=re.I), 34), " (autorizație categoria", _dots(d["categorie"], 5), " seria", _dots(aut[1] if aut else "", 12), " nr.", _dots(aut[2] if aut else "", 10), ")"]
    w.p("Îmi asum întreaga răspundere pentru punerea la dispoziția persoanei autorizate", *who, " a următoarelor acte doveditoare ale dreptului de proprietate:", first=1.2, before=10, **k)
    for x in [*d["acte"], *[""] * max(0, 6 - len(d["acte"]))]:
        w.p(x or "." * 120, num="-", left=1.8, first=-0.6, line=1.3)
    w.p("în vederea identificării limitelor bunului imobil măsurat, pentru executarea documentației cadastrale, participând la măsurătoare.", before=10, **k)
    w.p("Data ", _dots(d["data"], 20), before=10, after=10, left=1.2)

    def sign(a, b_):
        def write():
            w.p(a, align="center", after=18)
            w.p("." * 50, align="center")
            w.p(b_, align="center")
        return write
    w.cells([[sign("Proprietar:", "(semnătura)"), sign("Semnătura și ștampila", "(persoana autorizată)")]], (9, 9))
    _gdpr(w, d)
    return w.save()


def _z(v: float) -> str:
    """Rotunjire ca în Excel: 9.125 → 9.13 (Python ar da 9.12)."""
    return str(Decimal(f"{v:.3f}").quantize(Decimal("0.01"), ROUND_HALF_UP))


def _rows(pts: list) -> list:
    return [[p["n"], f"{p['x']:.3f}", f"{p['y']:.3f}", _z(p["z"]) if p.get("z") is not None else "", p.get("cod") or ""] for p in pts]


def inventare(d: dict, stamp: bytes | None = None) -> bytes:
    # ștampila stă în chenar, deasupra rândului din subsol
    w = word.Doc(size=11, margin=1.6, footer="Sistem de proiecție utilizat: Stereografic 1970", border=True, stamp=stamp, stamp_at=(15.8, 24.4), foot=0.8)
    land, where = d["teren"], d["adresa"] or GAP.format("adresa")

    def title(a, b, page):
        w.p(a, align="center", bold=True, size=16, page=page)
        w.p(b, align="center", size=14)
        w.p(where, align="center", size=14, after=12)
    title("Inventar de coordonate", "puncte de contur pentru imobilul situat în", False)
    w.table([["Nr. Pct.", "X [m]", "Y [m]"], *([p["n"], f"{p['x']:.3f}", f"{p['y']:.3f}"] for p in land)], (2, 3.2, 3.2))
    title("Calculul analitic al suprafeței", "pentru imobilul situat în", True)
    w.table([["Nr. Pct.", "X [m]", "Y [m]", "Lungimi laturi D(i,i+1)"], *([p["n"], f"{p['x']:.3f}", f"{p['y']:.3f}", f"{topo.dist(p, q):.3f}"] for p, q in zip(land, land[1:] + land[:1]))],
            (2, 3.2, 3.2, 3.2), last=f"S = {round(d['mp'])} mp")
    if d["puncte"]:
        title("Inventar de coordonate", "puncte măsurate pentru imobilul situat în", True)
        w.table([["Punct", "X [m]", "Y [m]", "Z [m]", "Cod"], *_rows(d["puncte"])], (1.9, 2.3, 2.3, 1.7, 2.7), size=10)      # lățimea lasă loc ștampilei pe paginile pline
    return w.save()


def carnet(d: dict, kind: str, stamp: bytes | None = None) -> bytes:
    w = word.Doc(stamp=stamp)
    w.p(f"Carnet de măsurători {kind.upper()}", bold=True, line=1.5)
    w.p(d["adresa"] or GAP.format("adresa"), bold=True, line=1.5, rule=True, after=6)
    if kind == "ts":
        w.columns(2)
    for x in d[kind]["linii"][:20000]:
        w.p(re.sub(r"\t", "    ", x), size=8, line=1)
    return w.save()


NIVEL = {"grav": ("De rezolvat", "C00000"), "atentie": ("De verificat", "9C5700"), "info": ("De știut", "1F4E79"), "bine": ("În regulă", "1E6B3A")}


def raport(d: dict, res: list) -> bytes:
    w = word.Doc(margin=2, line=1.1)
    w.p("Raport de verificare", bold=True, size=16)
    w.p(d["adresa"], after=2)
    w.p("Document intern, nu face parte din dosar. " + "Fișiere comparate: " + ", ".join(d[k]["nume"] for k in ("ex", "dupa", "incheiere", "plan", "cp", "cp_strain", "ts", "gps", "padpdf", "cereri", "atasamente") if d[k]) + ".", italic=True, after=8)
    for k, why in drafts(d, res).items():
        if d["gen_cp" if k == "cp" else "gen_dxf"]:
            w.p(({"cp": "CP-ul nu e final: ", "dxf": "DXF-urile nu sunt finale: ", "word": "Memoriul și inventarele nu sunt finale: "}[k], {"bold": True}), "; ".join(why) + ". Nu se depune varianta provizorie din arhivă.", after=4)
    for k, (name, color) in NIVEL.items():
        rows = [r for r in res if r["nivel"] == k]
        if rows:
            w.p(f"{name} ({len(rows)})", bold=True, size=13, color=color, before=10, after=3, keep=True)
            for r in rows:
                w.p((r["titlu"] + ": ", {"bold": True}), r["text"], num="-", left=0.63, first=-0.63, after=3)
    w.p("Ce se bifează în cerere, după operațiunile din memoriu", bold=True, size=13, before=10, after=3, keep=True)
    for x in ticks(d):
        w.p(x, num="-", left=0.63, first=-0.63)
    if new_address(d):
        w.p("partea II, notarea: adresa", num="-", left=0.63, first=-0.63)
    if any(not b["acte"] for b in [*d["constructii"], *(o for o in d["vechi"] if o["act"] == "radiere")]):
        w.p("Construcțiile fără acte nu se înscriu și nu se radiază la cerere: se figurează pe PAD și se introduc grafic în eTerra.", before=4)
    w.p("Ce intră în PDF-urile din Dosar", bold=True, size=13, before=10, after=3, keep=True)
    order = ["cererea semnată (Anexa 13)", "declarația semnată (Anexa 14)", *(v for k, v in PIECES.items() if not (k in ("gps", "ts") and not d[k] or k == "masurate" and not d["puncte"])), "copiile buletinelor sau CUI și actul constitutiv, la firme"]
    for a, b in (("Cereri si Anexe Lucrare.pdf", ", ".join(order)), ("CP, DXF, Masuratori.pdf", "CP-ul, DXF-ul cu prefixul „DXF” și arhiva cu măsurătorile GPS și de stație totală, atașate"),
                 ("PAD.pdf", "planul de amplasament și delimitare" + (" și planurile releveu" if d["releveu"] else ""))):
        w.p((a + ": ", {"bold": True}), b + ".", num="-", left=0.63, first=-0.63, after=3)
    return w.save()


DRAFT = "NU SE DEPUNE - provizoriu/PROVIZORIU "


def stopped(res: list) -> dict:
    """{piesa: [problemele care o opresc]}. O problemă gravă fără precizare oprește tot."""
    out: dict = {}
    for r in res:
        for k in r.get("opreste", TOT) if r["nivel"] == "grav" else ():
            out.setdefault(k, []).append(r["titlu"])
    return out


def drafts(d: dict, res: list) -> dict:
    """Ce iese doar ca variantă provizorie, din ce s-a cerut. Memoriul și inventarele au aceleași suprafețe și coordonate ca DXF-urile, deci merg împreună."""
    stop = stopped(res)
    return {k: v for k, v in (("cp", stop.get("cp") if d["gen_cp"] else None), ("dxf", stop.get("dxf") if d["gen_dxf"] else None), ("word", stop.get("dxf"))) if v}


def ours(d: dict) -> bool:
    """Piesele sunt semnate de executantul a cărui ștampilă e pe server, nu de altcineva trecut în formular."""
    return bool(d["autorizatie"]) and cpgen.licence(d["autorizatie"]) == cpgen.licence(EXECUTANT["autorizatie"])


def archive(d: dict, res: list, stamp: bytes | None = None) -> bytes:
    """stamp: ștampila cu semnătura, pentru memoriu, inventare și carnete; varianta provizorie a primelor două nu se ștampilează."""
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        stop = drafts(d, res)
        seal = None if "word" in stop else stamp
        docs = DRAFT if "word" in stop else "Documente/"          # carnetele sunt măsurătorile brute: rămân cum sunt
        if d["anexe"]:
            z.writestr(docs + "Cerere de receptie si inscriere [Anexa 13].docx", cerere(d))
            z.writestr(docs + "Declaratie proprietar [Anexa 14].docx", declaratie(d))
        z.writestr(docs + "Memoriu Tehnic [Ordin 600].docx", memoriu(d, seal))
        z.writestr(docs + "Inventare si calcul analitic.docx", inventare(d, seal))
        for k, n in (("gps", "GPS"), ("ts", "TS")):
            if d[k]:
                z.writestr(f"Documente/Carnet de masuratori {n}.docx", carnet(d, k, stamp))
        if d["gen_dxf"]:
            name, at = cpgen.plan_name(d["adresa"]), DRAFT if "dxf" in stop else "Planuri/"
            z.writestr(f"{at}eTerra {name}.dxf", cpgen.dxf_eterra(d))
            if (d["planuri"].get("pad") or {}).get("ocpi"):
                z.writestr(f"{at}DXF {name}.dxf", cpgen.dxf_ocpi(d))
        if d["gen_cp"] and not cpgen.missing(d):
            d = {**d, "provizoriu": "cp" in stop}
            z.writestr(("" if d["provizoriu"] else "CP/") + (DRAFT if d["provizoriu"] else "") + cpgen.filename(d), cpgen.cpxml(d))
        z.writestr("Raport de verificare (intern).docx", raport(d, res))
    return f.getvalue()


if __name__ == "__main__":                                       # proces separat: un fișier stricat nu poate opri Hub-ul
    import json
    import sys
    try:
        res = read(Path(sys.argv[1]), sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
    except (ActError, extras.ExtrasError, geodata.GeoError, cad.CadError) as e:
        res = {"error": str(e)}
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))
