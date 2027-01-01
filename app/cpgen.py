"""CP-ul (.cpxml) și cele două DXF-uri ale lucrării de actualizare.

CP-ul are exact forma scrisă de „Generare CP” 2.78 (ANCPI): aceleași câmpuri, aceeași ordine, aceeași numerotare a punctelor.
Aici doar se scrie fișierul; se deschide, se verifică și se salvează în programul ANCPI, înainte de depunere.
"""
import base64
import gzip
import io
import math
import re
import unicodedata
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, InvalidOperation
from xml.sax.saxutils import escape

VERSIUNE = "2.78.14.0"
# felurile de artere și de acte din dicționarul programului (Data/Dictionary.xml, ST și DOCT)
ARTERE = {"STR": "Strada", "AL": "Aleea", "BDUL": "Bulevardul", "CAL": "Calea", "CAREU": "Careul", "DRUMUL": "Drumul", "FND": "Fundătura", "FNDC": "Fundacul", "INTR": "Intrarea", "PREL": "Prelungirea",
          "PSJ": "Pasajul", "PTA": "Piața", "SOS": "Șoseaua", "SPLAIUL": "Splaiul", "STRADELA": "Stradela", "ZONA": "Zona"}
_PRESC = {"str": "STR", "bd": "BDUL", "bdul": "BDUL", "bul": "BDUL", "al": "AL", "cal": "CAL", "sos": "SOS", "spl": "SPLAIUL", "intr": "INTR", "fdt": "FND", "fnd": "FND", "prel": "PREL", "psj": "PSJ", "pta": "PTA", "dr": "DRUMUL"}
_ACTE = (("HOTARARE_JUDECATOREASCA", r"hotarare judec|sentint|decizi[ea] civil"), ("CERTIFICAT_GREFA1", r"gref"), ("ACTIUNE_INSTANTA", r"actiune|cerere de chemare"), ("ORDONANTA", r"ordonant"), ("SOMATIE", r"somati"),
         ("REGISTRU_CADASTRAL_AL_PROPRIETARILOR", r"registrul cadastral"), ("ACT_NORMATIV", r"act normativ|\blege|hotarare(a)? (de|a) guvern"), ("ACT_NOTARIAL", r"notarial|vanzare|mostenitor|donatie|partaj"),
         ("INSCRIS_SUB_SEMNATURA_PRIVATA", r"constatare|polit|asigurare|performant|sub semn"))


def plain(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s)) if not unicodedata.combining(c))


def whole(v) -> str:
    return str(Decimal(str(round(float(v), 4))).quantize(Decimal(1), ROUND_HALF_UP))


def tax(s: str) -> str:
    """Valoarea din certificatul fiscal, rotunjită mereu în sus: „61.204,37” → „61205”."""
    s = re.sub(r"(?i)[\s\u00a0]|lei|ron", "", str(s or ""))
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d{1,2})?|.*\..*,\d{3,}", s):      # „12,345” și „12,345.67” se pot citi în două feluri: nu se ghicește
        return ""
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):                    # „61.204”: punctul desparte miile
        s = s.replace(".", "")
    try:
        v = Decimal(s)
    except InvalidOperation:
        return ""
    return str(v.to_integral_value(ROUND_CEILING)) if v.is_finite() and 0 < v < 10 ** 12 else ""


def cnp_ok(s: str) -> bool:
    """Cifra de control a CNP-ului."""
    if not re.fullmatch(r"[1-9]\d{12}", s or ""):
        return False
    c = sum(int(a) * int(b) for a, b in zip(s, "279146358279")) % 11
    return int(s[12]) == (1 if c == 10 else c)


def deed(line: str) -> dict:
    """„Fel nr. X din ZZ.LL.AAAA – Emitent” → câmpurile actului."""
    m = re.match(r"(.*?)\s*\bnr\.?\s*(\S+)\s+din\s+(\d{1,2})[./-](\d{1,2})[./-](\d{4})\s*(?:[–-]\s*(.*))?$", line.strip().rstrip(";. "), re.I)
    if not m and (p := re.match(r"plan\b.*?\bvizat\b.*?\s+din\s+(\d{1,2})[./-](\d{1,2})[./-](\d{4})\s*(?:[–-]\s*(.*))?$", line.strip().rstrip(";. "), re.I)):
        return {"text": line, "nr": "Plan vizat", "data": f"{p[3]}-{int(p[2]):02d}-{int(p[1]):02d}", "emitent": (p[4] or "").strip(), "tip": "ADMINISTRATIVE_1"}      # planul vizat nu are număr
    if not m:
        return {"text": line, "nr": "", "data": "", "emitent": "", "tip": ""}
    kind, who = plain(m[1]).lower().strip(), (m[6] or "").strip()
    t = next((c for c, rx in _ACTE if re.search(rx, kind)), "") or ("ACT_NOTARIAL" if re.match(r"B\.?\s?(I|N)\.?\s?(N|P)", who) else "" if kind == "act" else "ADMINISTRATIVE_1")
    who += "." if re.search(r"\b(S\.A|S\.R\.L|S\.A\.R|S\.P)$", who) else ""
    return {"text": line, "nr": m[2], "data": f"{m[5]}-{int(m[4]):02d}-{int(m[3]):02d}", "emitent": who, "tip": t}


def street(adresa: str) -> dict:
    """Artera și numărul din adresa scrisă în piese: „UAT X, Loc. Y, Str. Z Nr. 4”."""
    rest = ", ".join(x.strip() for x in adresa.split(",") if not re.match(r"\s*(UAT|Loc\.|Jud\.)", x))
    kinds = {**_PRESC, **{plain(v).lower(): k for k, v in ARTERE.items()}}
    first = re.match(r"([^\W\d]+(?:-[^\W\d]+)?)\.?\s+(?=\S)", rest.strip())                   # „Str.”, „B-dul”, „Aleea”
    code = kinds.get(plain(first[1]).lower().replace("-", ""), "") if first else ""
    if not code:                                                  # „Lot 5, Cvartal 9” nu e o stradă
        return {"tip": "", "nume": "", "nr": ""}
    m = re.match(r"(.*?)(?:[ ,]+Nr\.?\s*(.+))?$", rest.strip()[first.end():], re.I)
    return {"tip": code, "nume": m[1].strip(), "nr": (m[2] or "").strip()}


def described(adresa: str) -> str:
    """Adresa fără stradă, pentru câmpul de descriere: „Parcela A99/7/2”, „Lot 5, Cvartal 9”."""
    return "" if street(adresa)["nume"] else plain(", ".join(x.strip() for x in adresa.split(",") if x.strip() and not re.match(r"\s*(UAT|Loc\.|Jud\.)", x)))


def parcel(adresa: str) -> str:
    """„Parcela A99/7/2” → „99/7/2”"""
    m = re.search(r"\bparcela\s+(?:nr\.?\s*)?[a-z]{0,3}\s?(\d+(?:/\d+)*)\b", plain(adresa), re.I)
    return m[1] if m and len(m[1]) <= 50 else ""


def levels(regim: str) -> str:
    """P → 1, P+1E → 2, D+P+2E+M → 5; necunoscut → „”"""
    n = 0
    for x in re.split(r"\s*\+\s*", regim.strip().upper()):
        m = re.fullmatch(r"(\d*)\s*(P|D|S|M|E|ET|ETAJ|ETAJE|PARTER|MANSARDA|DEMISOL|SUBSOL)", plain(x))
        if not m:
            return ""
        n += int(m[1] or 1)
    return str(n) if n else ""


def parcels(d: dict) -> list:
    """Parcelele din tabelul A al PAD-ului, când sunt mai multe. Mențiunea comună se poate corecta în pagină; cele diferite rămân ca în PAD."""
    rows = (d.get("tabele") or {}).get("teren") or []
    same = len({r.get("note", "") for r in rows}) == 1
    return [{"nr": i, "cat": r["cat"], "mp": r.get("mp"), "mentiuni": d.get("mentiuni_teren") or r.get("note", "") if same else r.get("note", "")} for i, r in enumerate(rows, 1)] if len(rows) > 1 else []


def missing(d: dict) -> list:
    """Ce împiedică scrierea CP-ului. Câmpurile sunt cele îngroșate (obligatorii) din programul ANCPI."""
    out = []
    if not re.fullmatch(r"\d+", d["nr_cp"]):
        out.append("numărul CP-ului")
    if not licence(d["autorizatie"]) or not d["executant"]:
        out.append("executantul și autorizația")
    if not re.search(r"\d{4}", d["data"]):
        out.append("data întocmirii")
    if not re.fullmatch(r"\d+", d["ie"]):
        out.append("identificatorul electronic")
    if not (re.fullmatch(r"\d{2,6}", d["sirsup"]) and re.fullmatch(r"\d{2,6}", d["siruta"])):
        out.append("localitatea imobilului, aleasă din listă")
    if not d["cat"]:
        out.append("categoria de folosință")
    if not d["mp_acte"]:
        out.append("suprafața din acte")
    s = street(d["adresa"])
    if long := [v for v in (s["nume"], s["nr"], *(p[k] for p in d["persoane"] for k in ("strada", "numar", "bloc", "scara", "etaj", "ap", "cnp", "serie"))) if len(v) > 50]:
        out.append(f"o variantă mai scurtă pentru „{long[0][:60]}…” (programul primește cel mult 50 de caractere)")
    if not d["persoane"]:
        out.append("proprietarii")
    for i, p in enumerate(d["persoane"], 1):
        who = " ".join(x for x in (p["familie"], p["prenume"]) if x) or f"persoana {i}"
        lack = [n for n, ok in (("numele", p["familie"]), ("prenumele", p["prenume"] or not p["fizica"]), ("localitatea de domiciliu, aleasă din listă", re.fullmatch(r"\d{2,6}", p["sirsup"]) and re.fullmatch(r"\d{2,6}", p["siruta"]))) if not ok]
        if p["fizica"] and not cnp_ok(p["cnp"]):
            lack.append("CNP-ul" if not p["cnp"] else "un CNP corect (cifra de control nu se potrivește)")
        elif not p["fizica"] and not p["cnp"]:
            lack.append("CUI-ul")
        if lack:
            out.append(f"{who}: {', '.join(lack)}")
    if not d["acte"]:
        out.append("actele")
    for a in map(deed, d["acte"]):
        lack = [n for n, k in (("numărul și data", "nr"), ("emitentul", "emitent"), ("felul", "tip")) if not a[k]]
        if lack:
            out.append(f"actul „{a['text'][:60]}”: {', '.join(lack)}")
    for b in d["constructii"]:
        lack = [n for n, ok in (("codul destinației", b["cod"]), ("regimul de înălțime", levels(b["regim"])), ("destinația", b["destinatie"])) if not ok]
        if lack:
            out.append(f"C{b['nr']}: {', '.join(lack)}")
    return out


def note(b: dict) -> str:
    """Mențiunea construcției: copiată întocmai din tabelul B al PAD-ului; fără PAD, alcătuită la fel."""
    if b.get("nota"):
        return b["nota"]
    s = f"{b['destinatie'][:1].upper()}{b['destinatie'][1:]} ({b['regim']}), supraf. constr. desf. = {b['desf']:.1f} mp".replace(".0 mp", " mp")
    s += f", {b['mentiuni']}" if b["mentiuni"] else ""
    return plain(s + "." + ("" if b["acte"] else " Fara acte."))


def licence(s: str) -> str:
    """„Aut. Seria RO-B-F Nr. 0001” sau „RO-B-F 0001” → „RO-B-F 0001”"""
    m = re.search(r"(RO-[A-Z]+(?:-[A-Z]+)*)[\s,]*(?:nr\.?)?\s*(\d+)", s, re.I)
    return f"{m[1].upper()} {m[2]}" if m else ""


def filename(d: dict, full: bool = False) -> str:
    year = (re.search(r"\d{4}", d["data"]) or [""])[0]
    return ("PROVIZORIU " if d.get("provizoriu") and full else "") + f"{licence(d['autorizatie'])}_{year}_{d['nr_cp']}.cpxml"


def cpxml(d: dict) -> bytes:
    rows: list = []

    def row(table, *fields):
        rows.append(f"  <{table}>")
        for k, v in fields:
            if v is not None:                                    # None: câmpul nu se scrie deloc; „”: se scrie gol
                rows.append(f"    <{k}>{escape(str(v))}</{k}>" if v != "" else f"    <{k} />")
        rows.append(f"  </{table}>")

    def address(i, sup, sir, inside, kind, name, nr, block="", entry="", floor="", ap="", text=""):
        row("Address", ("ADDRESSID", i), ("SIRSUP", sup), ("SIRUTA", sir), ("INTRAVILAN", inside), ("STREETTYPE", kind), ("STREETNAME", plain(name) if name else name), ("POSTALNUMBER", nr), ("BLOCK", block), ("ENTRY", entry),
            ("FLOOR", floor), ("APNO", ap), ("ZIPCODE", ""), ("DESCRIPTION", text), ("SECTION", ""))
    yes = "true" if d["intravilan"] else "false"
    people, blds, s = d["persoane"], d["constructii"], street(d["adresa"])
    n = len(people)
    for i, p in enumerate(people, 1):
        address(i, p["sirsup"], p["siruta"], "true", (p["tip_strada"] or "STR") if p["strada"] else "", p["strada"], p["numar"], p["bloc"], p["scara"], p["etaj"], p["ap"])
    for i in range(n + 1, n + 2 + len(blds)):                      # terenul, apoi fiecare construcție, cu aceeași adresă
        address(i, d["sirsup"], d["siruta"], yes, s["tip"] if s["nume"] else None, s["nume"] or None, s["nr"], text=described(d["adresa"]))
    for i, b in enumerate(blds, 1):
        row("Building", ("BUILDINGID", i), ("LANDID", 1), ("ADDRESSID", n + 1 + i), ("BUILDNO", b["nr"]), ("MEASUREDAREA", whole(b["mp"])), ("TOTALAREA", whole(b["mp"] if abs(b["desf"] - b["mp"]) < 0.051 else b["desf"])), ("BUILDINGDESTINATION", b["cod"]),
            ("LEVELSNO", levels(b["regim"])), ("TAXVALUE", b["impozit"] or None if b["acte"] else None), ("NOTES", note(b)), ("ISLEGAL", "true" if b["acte"] else "false"), ("LEGALAREA", whole(b["mp_acte"]) if b["acte"] and b["mp_acte"] else None),
            ("TOPONO", ""), ("IUWITHLANDBOOK", 0))
    for i, a in enumerate(map(deed, d["acte"]), 1):
        row("Deed", ("DEEDID", i), ("DEEDNUMBER", a["nr"]), ("DEEDDATE", a["data"] + "T00:00:00Z"), ("DEEDTYPE", a["tip"]), ("AUTHORITY", a["emitent"]), ("FILEID", 1))
    who = re.sub(r"^(pfa|ing|dr|teh|sing)\.?\s+", "", d["executant"], flags=re.I)
    row("FileDescription", ("FILENAME", filename(d, True)), ("FILEVERSION", VERSIUNE), ("OPERATIONTYPE", "UPDATE_DATA_LAND"), ("LICENSEDNAME", who), ("LICENSENUMBER", licence(d["autorizatie"])), ("FILEID", 1))
    legal = sum(int(whole(b["mp_acte"])) for b in blds if b["acte"] and b["mp_acte"])
    row("Land", ("LANDID", 1), ("PAPERCADNO", d["ie"]), ("PAPERLANDBOOKNO", d["ie"]), ("TOPONO", ""), ("ADDRESSID", n + 1), ("MEASUREDAREA", whole(d["mp"])), ("PARCELLEGALAREA", whole(d["mp_acte"])), ("ISNEW", "false"),
        ("FILEID", 1), ("BUILDINGLEGALAREA", legal or None))
    for p in parcels(d) or [{"nr": 1, "cat": d["cat"], "mp": d["mp"], "mentiuni": d["mentiuni_teren"]}]:
        row("Parcel", ("PARCELID", p["nr"]), ("LANDID", 1), ("NUMBER", p["nr"]), ("MEASUREDAREA", whole(p["mp"])), ("USECATEGORY", p["cat"]), ("INTRAVILAN", yes), ("TITLENO", ""), ("LANDPLOTNO", ""), ("PARCELNO", parcel(d["adresa"])),
            ("NOTES", plain(p["mentiuni"])), ("TOPONO", ""))
    for i, p in enumerate(people, 1):
        row("Person", ("PERSONID", i), ("ADDRESSID", i), ("FIRSTNAME", p["familie"]), ("ISPHYSICAL", "true" if p["fizica"] else "false"), ("LASTNAME", p["prenume"]), ("IDCODE", p["cnp"]), ("PREVIOUSLASTNAME", ""),
            ("FATHERINITIAL", ""), ("CITIZENSHIPCOUNTRY", "RO"), ("IDCARDTYPE", "CI" if p["fizica"] else ""), ("IDCARDSERIALNO", p["serie"]), ("IDCARDNUMBER", p["nrci"][:6] if re.fullmatch(r"\d{7}", p["nrci"]) else p["nrci"]), ("PHONE", p["tel"]), ("EMAIL", p["email"]), ("FILEID", 1))
    k = 0                                                         # la persoane: programul de CP nu primește a 7-a cifră a buletinelor noi
    for ref, i, pts in [("IMMOVABLEID", 1, d["teren"]), *(("BUILDINGID", i, b["puncte"]) for i, b in enumerate(blds, 1))]:
        m = len(pts)
        for j in range(m):                                        # programul pornește de la al doilea vârf al poliliniei
            k += 1
            q = pts[(j + 1) % m]
            no = j + 1 if ref == "IMMOVABLEID" else (j + 1) % m + 1
            row("Points", ("POINTID", k), (ref, i), ("NO", no), ("X", f"{q['y']:.4f}".rstrip("0").rstrip(".")), ("Y", f"{q['x']:.4f}".rstrip("0").rstrip(".")))
    return ('<?xml version="1.0" standalone="yes"?>\r\n<CPXML>\r\n' + "\r\n".join(rows) + "\r\n</CPXML>").encode("utf-8")


# ============================================================ DXF-urile
STRAT_PUNCTE = "Statii si elemente noi"
STRATURI = {"0": (7, 9), "Defpoints": (7, 9), "Imobil": (6, 30), "Cladiri": (3, 30), "Text": (7, 9), STRAT_PUNCTE: (1, 9)}      # culoarea și grosimea (sutimi de mm), ca în DXF-urile făcute de mână
LAYOUT = "PAD OCPI"


def _new():
    import ezdxf
    doc = ezdxf.new("R2004", units=6)
    for n, (color, weight) in STRATURI.items():
        if n not in doc.layers:
            if n in ("Text", STRAT_PUNCTE):
                continue                                          # doar în DXF-ul pentru OCPI
            doc.layers.add(n)
        doc.layers.get(n).color, doc.layers.get(n).dxf.lineweight = color, weight
    doc.layers.get("Defpoints").dxf.plot = 0
    return doc


def _bytes(doc) -> bytes:
    f = io.StringIO()
    doc.write(f)
    return doc.encode(f.getvalue())


def _outlines(doc, d: dict):
    for pts, layer in [(d["teren"], "Imobil"), *((b["puncte"], "Cladiri") for b in d["constructii"])]:
        doc.modelspace().add_lwpolyline([(p["y"], p["x"]) for p in pts], close=True, dxfattribs={"layer": layer})


def dxf_eterra(d: dict) -> bytes:
    doc = _new()
    _outlines(doc, d)
    return _bytes(doc)


def _window(src):
    """Funcția care spune dacă un punct din plan se vede în fereastra planșei „PAD OCPI”; None dacă planșa lipsește."""
    names = [n for n in src.layout_names() if n != "Model" and "PAD" in n.upper()]
    views = [v for n in sorted(names, key=lambda n: n != LAYOUT)[:1] for v in src.layouts.get(n).query("VIEWPORT") if v.dxf.id != 1 and v.dxf.height > 0]
    if not views:
        return None
    v = max(views, key=lambda v: v.dxf.width * v.dxf.height)
    t, c, h = v.dxf.view_target_point, v.dxf.view_center_point, v.dxf.view_height / 2
    w, a = h * v.dxf.width / v.dxf.height, math.radians(v.dxf.view_twist_angle)

    def seen(p) -> bool:
        x, y = p.x - t.x, p.y - t.y
        return abs(x * math.cos(a) - y * math.sin(a) - c.x) <= w and abs(x * math.sin(a) + y * math.cos(a) - c.y) <= h
    land = [e for e in src.modelspace().query("LWPOLYLINE") if e.dxf.layer == "Imobil"]
    from ezdxf.math import Vec2
    return seen if any(seen(Vec2(q)) for e in land for q in e.get_points("xy")) else None


def sheet(src) -> dict | None:
    """Tabelele A și B, adresa și suprafețele scrise pe planșa „PAD OCPI”, citite direct din desen."""
    name = next((n for n in sorted(src.layout_names(), key=lambda n: n != LAYOUT) if n != "Model" and "PAD" in n.upper()), None)
    if not name:
        return None
    items = []
    for e in src.layouts.get(name).query("TEXT MTEXT"):
        s = re.sub(r"\s+", " ", e.plain_text()).strip()
        if s:
            items.append((float(e.dxf.insert.x), float(e.dxf.insert.y), s))

    def rows(first: str, head: str):
        """Rândurile de sub antetul dat: ce e scris pe aceeași înălțime, de la stânga la dreapta."""
        top = next(((x, y) for x, y, s in items if re.fullmatch(head, s, re.I)), None)
        for x, y, s in sorted(items, key=lambda i: -i[1]):
            if top and abs(x - top[0]) < 6 and y < top[1] and re.fullmatch(first, s):
                yield [s, *(t for _, _, t in sorted(i for i in items if abs(i[1] - y) < 2 and i[0] > x + 1))]

    def number(s):
        return float(s.replace(",", ".")) if re.fullmatch(r"\d+(?:[.,]\d+)?", s) else None
    b = [{"nr": int(r[0][1:]), "destinatie": r[1].upper(), "mp": number(r[2]), "note": " ".join(r[3:])[:1000]} for r in rows(r"C\d{1,3}", "Cod") if len(r) > 2 and number(r[2])]
    a = [{"cat": r[1].upper(), "mp": number(r[2]), "note": " ".join(r[3:])[:1000]} for r in rows(r"\d{1,2}", r"Nr\. ?parcela") if len(r) > 2 and number(r[2])]
    if len(a) > 1 and not any(r["note"] for r in a):              # celula de mențiuni e unită: textul stă între rânduri și e al tuturor parcelelor
        top = next(i for i in items if re.fullmatch(r"Nr\. ?parcela", i[2], re.I))
        at = [y for x, y, s in items if abs(x - top[0]) < 6 and y < top[1] and re.fullmatch(r"\d{1,2}", s)]
        area = next((x for x, y, s in items if re.match(r"Suprafata \(mp\)", s, re.I) and abs(y - top[1]) < 2), None)
        common = [s for x, y, s in items if at and area and x > area + 1 and min(at) < y < max(at)]
        if len(common) == 1:
            a = [{**r, "note": common[0][:1000]} for r in a]
    text = " ".join(s for _, _, s in items)
    place = next((s for _, _, s in items if re.match(r"Loc\. .+, .+", s)), "")

    def said(rx):
        return float(m[1].replace(",", ".")) if (m := re.search(rx + r"\s*=\s*(\d+(?:[.,]\d+)?)", text, re.I)) else None
    scale = re.search(r"Scara\s*1\s*:\s*(\d+)", text, re.I)
    return {"adresa": place[:200], "constructii": b, "teren": a, "scara": scale[1] if scale else "", "masurata": said("masurata a imobilului"), "acte": said("din acte a imobilului")}


def extract(src) -> str:
    """Din PAD: punctele măsurate și textele planului, fără cartuș, tabele, cote, hașuri și caroiaj. DXF comprimat, ca text."""
    from ezdxf.addons.importer import Importer
    ms, doc = src.modelspace(), _new()
    window = _window(src)
    lines = [e for e in ms.query("LINE") if e.dxf.layer == "Text"]              # chenarul tabelului de coordonate
    xs, ys = [v for e in lines for v in (e.dxf.start.x, e.dxf.end.x)], [v for e in lines for v in (e.dxf.start.y, e.dxf.end.y)]

    def in_table(p):
        if window:                                                # se văd pe planșă doar textele planului, nu și tabelele de alături
            return not window(p)
        return bool(xs) and min(xs) - 1 <= p.x <= max(xs) + 1 and min(ys) - 1 <= p.y <= max(ys) + 1
    keep = [e for e in ms if e.dxf.layer in ("Masuratori", STRAT_PUNCTE) and e.dxftype() in ("INSERT", "TEXT", "MTEXT", "LWPOLYLINE", "LINE", "POINT")]
    keep += [e for e in ms if e.dxf.layer == "Text" and (e.dxftype() in ("TEXT", "MTEXT") and not in_table(e.dxf.insert) or e.dxftype() in ("ELLIPSE", "CIRCLE") and not in_table(e.dxf.center))]
    if not keep:
        return ""
    imp = Importer(src, doc)
    imp.import_entities(keep[:20000])
    imp.finalize()
    known = "Masuratori" in doc.layers
    for n in ("Text", STRAT_PUNCTE):
        if n not in doc.layers:
            doc.layers.add(n)
        doc.layers.get(n).color, doc.layers.get(n).dxf.lineweight = STRATURI[n]
    for e in doc.modelspace():
        if e.dxf.layer == "Masuratori":
            e.dxf.layer = STRAT_PUNCTE
            for a in getattr(e, "attribs", []):
                a.dxf.layer = STRAT_PUNCTE
    if known:
        if not any(e.dxf.layer == "Masuratori" for b in doc.blocks for e in b):
            doc.layers.remove("Masuratori")
    return base64.b64encode(gzip.compress(_bytes(doc), 6)).decode()


def _ocpi(d: dict):
    import ezdxf
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(d["planuri"]["pad"]["ocpi"], validate=True))) as z:
        raw = z.read(60 * 1024 ** 2 + 1)
    if len(raw) > 60 * 1024 ** 2:
        raise ValueError("DXF prea mare")
    return ezdxf.read(io.StringIO(raw.decode("utf-8", "replace") if b"AC1018" not in raw[:400] else raw.decode("cp1252", "replace")))


def measured(doc) -> list:
    """Punctele măsurate desenate în PAD, cu numerele lor, în ordinea din desen."""
    out = []
    for e in doc.modelspace().query("INSERT"):
        tags = {a.dxf.tag: a.dxf.text.strip() for a in e.attribs}
        if e.dxf.layer in ("Masuratori", STRAT_PUNCTE) and tags.get("NOPNT"):
            out.append({"n": tags["NOPNT"][:20], "x": round(e.dxf.insert.y, 4), "y": round(e.dxf.insert.x, 4)})
    return out


def undrawn(d: dict) -> list:
    """Punctele măsurate care nu sunt desenate în PAD; același punct, determinat și cu GPS și cu stația totală, diferă cu cel mult 50 mm."""
    near, names = set(), {}
    for e in _ocpi(d).modelspace().query("INSERT POINT"):
        if e.dxf.layer == STRAT_PUNCTE:
            q = e.dxf.insert if e.dxftype() == "INSERT" else e.dxf.location
            near |= {(round(q.x * 100) + i, round(q.y * 100) + j) for i in (-1, 0, 1) for j in (-1, 0, 1)}
            for a in getattr(e, "attribs", []):
                if a.dxf.tag == "NOPNT":
                    names.setdefault(a.dxf.text.strip().upper(), []).append((q.x, q.y))
    return [p for p in d["puncte"] if (round(p["y"] * 100), round(p["x"] * 100)) not in near
            and not any(math.dist((p["y"], p["x"]), q) <= 0.05 for q in names.get(p["n"].upper(), []))]


def _points(doc, points: list) -> None:
    """Punctele desenate ca în planurile făcute de mână: blocul „Point” cu număr, cotă și cod, plus numărul și codul scrise lângă el."""
    ms, tags = doc.modelspace(), (("NOPNT", 0.0, "NoPnt="), ("COTE", -2.5, "Z="), ("COD", -5.0, "Cod="))
    if "ARIAL" not in doc.styles:
        doc.styles.add("ARIAL", font="arial.ttf")
    if "Point" not in doc.blocks:
        b = doc.blocks.new("Point")
        b.add_point((0, 0), dxfattribs={"layer": "0"})
        for tag, dy, ask in tags:
            b.add_attdef(tag, (1.4, dy), height=1.5, dxfattribs={"layer": "0", "prompt": ask, "flags": 1})
    layer = {"layer": STRAT_PUNCTE}
    text = {**layer, "height": 0.36, "width": 0.85, "style": "ARIAL"}
    for p in points:
        x, y, n, cod = p["y"], p["x"], p["n"], p.get("cod") or ""
        ins = ms.add_blockref("Point", (x, y), dxfattribs=layer)
        for (tag, dy, _), v in zip(tags, (n, "" if p.get("z") is None else f"{p['z']:.3f}", cod)):
            ins.add_attrib(tag, v, (x + 1.4, y + dy), dxfattribs={"layer": "0", "height": 1.5, "flags": 1})
        ms.add_text(n, dxfattribs={**text, "insert": (x + 0.3, y - 0.18)})
        if cod:
            ms.add_text(cod, dxfattribs={**text, "insert": (x + 0.32, y - 0.78)})
        ms.add_lwpolyline([(x + 0.055, y - 0.083), (x + 0.2, y - 0.3), (x + 0.4 + 0.24 * len(n), y - 0.3)], dxfattribs=layer)


def dxf_ocpi(d: dict) -> bytes:
    """Punctele și textele sunt cele din PAD, neschimbate. Punctele măsurate care lipsesc de acolo se iau din carnete doar dacă omul a spus da."""
    doc = _ocpi(d)
    _outlines(doc, d)
    if d["puncte_carnet"] == "da":
        _points(doc, undrawn(d))
    doc.header["$PDMODE"], doc.header["$PDSIZE"] = 32, 0.16            # punctul se vede ca un cerculeț, ca în PAD
    return _bytes(doc)


def plan_name(adresa: str) -> str:
    """„UAT X, Loc. Z, Str. Y Nr. 4” → „Z, Str. Y Nr. 4”"""
    adresa = re.sub(r"(?<=\d)/(?=\d)", "-", adresa)                # „Parcela A99/7/2” → „Parcela A99-7-2”
    s = ", ".join(x.strip().removeprefix("Loc. ") for x in adresa.split(",") if not re.match(r"\s*(UAT|Jud\.)", x))
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", plain(s)).strip()[:120] or "imobil"
