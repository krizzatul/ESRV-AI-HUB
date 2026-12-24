"""CP-ul (.cpxml) și cele două DXF-uri ale lucrării de actualizare.

CP-ul are exact forma scrisă de „Generare CP” 2.78 (ANCPI): aceleași câmpuri, aceeași ordine, aceeași numerotare a punctelor.
Aici doar se scrie fișierul; se deschide, se verifică și se salvează în programul ANCPI, înainte de depunere.
"""
import base64
import gzip
import io
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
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


def cnp_ok(s: str) -> bool:
    """Cifra de control a CNP-ului."""
    if not re.fullmatch(r"[1-9]\d{12}", s or ""):
        return False
    c = sum(int(a) * int(b) for a, b in zip(s, "279146358279")) % 11
    return int(s[12]) == (1 if c == 10 else c)


def deed(line: str) -> dict:
    """„Fel nr. X din ZZ.LL.AAAA – Emitent” → câmpurile actului."""
    m = re.match(r"(.*?)\s*\bnr\.?\s*(\S+)\s+din\s+(\d{1,2})[./-](\d{1,2})[./-](\d{4})\s*(?:[–-]\s*(.*))?$", line.strip().rstrip(";. "), re.I)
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


def levels(regim: str) -> str:
    """P → 1, P+1E → 2, D+P+2E+M → 5; necunoscut → „”"""
    n = 0
    for x in re.split(r"\s*\+\s*", regim.strip().upper()):
        m = re.fullmatch(r"(\d*)\s*(P|D|S|M|E|ET|ETAJ|ETAJE|PARTER|MANSARDA|DEMISOL|SUBSOL)", plain(x))
        if not m:
            return ""
        n += int(m[1] or 1)
    return str(n) if n else ""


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
    """Mențiunea construcției, scrisă ca în PAD."""
    s = f"{b['destinatie'][:1].upper()}{b['destinatie'][1:]} ({b['regim']}), supraf. constr. desf. = {b['desf']:.1f} mp".replace(".0 mp", " mp")
    s += f", {b['mentiuni']}" if b["mentiuni"] else ""
    return plain(s + "." + ("" if b["acte"] else " Fara acte."))


def licence(s: str) -> str:
    """„Aut. Seria RO-B-F Nr. 0001” sau „RO-B-F 0001” → „RO-B-F 0001”"""
    m = re.search(r"(RO-[A-Z]+(?:-[A-Z]+)*)[\s,]*(?:nr\.?)?\s*(\d+)", s, re.I)
    return f"{m[1].upper()} {m[2]}" if m else ""


def filename(d: dict) -> str:
    year = (re.search(r"\d{4}", d["data"]) or [""])[0]
    return f"{licence(d['autorizatie'])}_{year}_{d['nr_cp']}.cpxml"


def cpxml(d: dict) -> bytes:
    rows: list = []

    def row(table, *fields):
        rows.append(f"  <{table}>")
        for k, v in fields:
            if v is not None:                                    # None: câmpul nu se scrie deloc; „”: se scrie gol
                rows.append(f"    <{k}>{escape(str(v))}</{k}>" if v != "" else f"    <{k} />")
        rows.append(f"  </{table}>")

    def address(i, sup, sir, inside, kind, name, nr, block="", entry="", floor="", ap=""):
        row("Address", ("ADDRESSID", i), ("SIRSUP", sup), ("SIRUTA", sir), ("INTRAVILAN", inside), ("STREETTYPE", kind), ("STREETNAME", name), ("POSTALNUMBER", nr), ("BLOCK", block), ("ENTRY", entry),
            ("FLOOR", floor), ("APNO", ap), ("ZIPCODE", ""), ("DESCRIPTION", ""), ("SECTION", ""))
    yes = "true" if d["intravilan"] else "false"
    people, blds, s = d["persoane"], d["constructii"], street(d["adresa"])
    n = len(people)
    for i, p in enumerate(people, 1):
        address(i, p["sirsup"], p["siruta"], "true", p["tip_strada"] or ("STR" if p["strada"] else ""), p["strada"], p["numar"], p["bloc"], p["scara"], p["etaj"], p["ap"])
    for i in range(n + 1, n + 2 + len(blds)):                      # terenul, apoi fiecare construcție, cu aceeași adresă
        address(i, d["sirsup"], d["siruta"], yes, s["tip"] if s["nume"] else "", s["nume"], s["nr"])
    for i, b in enumerate(blds, 1):
        row("Building", ("BUILDINGID", i), ("LANDID", 1), ("ADDRESSID", n + 1 + i), ("BUILDNO", b["nr"]), ("MEASUREDAREA", whole(b["mp"])), ("TOTALAREA", whole(b["mp"] if abs(b["desf"] - b["mp"]) < 0.051 else b["desf"])), ("BUILDINGDESTINATION", b["cod"]),
            ("LEVELSNO", levels(b["regim"])), ("TAXVALUE", b["impozit"] or None), ("NOTES", note(b)), ("ISLEGAL", "true" if b["acte"] else "false"), ("LEGALAREA", whole(b["mp"]) if b["acte"] else None),
            ("TOPONO", ""), ("IUWITHLANDBOOK", 0))
    for i, a in enumerate(map(deed, d["acte"]), 1):
        row("Deed", ("DEEDID", i), ("DEEDNUMBER", a["nr"]), ("DEEDDATE", a["data"] + "T00:00:00Z"), ("DEEDTYPE", a["tip"]), ("AUTHORITY", a["emitent"]), ("FILEID", 1))
    who = re.sub(r"^(pfa|ing|dr|teh|sing)\.?\s+", "", d["executant"], flags=re.I)
    row("FileDescription", ("FILENAME", filename(d)), ("FILEVERSION", VERSIUNE), ("OPERATIONTYPE", "UPDATE_DATA_LAND"), ("LICENSEDNAME", who), ("LICENSENUMBER", licence(d["autorizatie"])), ("FILEID", 1))
    legal = sum(int(whole(b["mp"])) for b in blds if b["acte"])
    row("Land", ("LANDID", 1), ("PAPERCADNO", d["ie"]), ("PAPERLANDBOOKNO", d["ie"]), ("TOPONO", ""), ("ADDRESSID", n + 1), ("MEASUREDAREA", whole(d["mp"])), ("PARCELLEGALAREA", whole(d["mp_acte"])), ("ISNEW", "false"),
        ("FILEID", 1), ("BUILDINGLEGALAREA", legal or None))
    row("Parcel", ("PARCELID", 1), ("LANDID", 1), ("NUMBER", 1), ("MEASUREDAREA", whole(d["mp"])), ("USECATEGORY", d["cat"]), ("INTRAVILAN", yes), ("TITLENO", ""), ("LANDPLOTNO", ""), ("PARCELNO", ""),
        ("NOTES", plain(d["mentiuni_teren"])), ("TOPONO", ""))
    for i, p in enumerate(people, 1):
        row("Person", ("PERSONID", i), ("ADDRESSID", i), ("FIRSTNAME", p["familie"]), ("ISPHYSICAL", "true" if p["fizica"] else "false"), ("LASTNAME", p["prenume"]), ("IDCODE", p["cnp"]), ("PREVIOUSLASTNAME", ""),
            ("FATHERINITIAL", ""), ("CITIZENSHIPCOUNTRY", "RO"), ("IDCARDTYPE", "CI" if p["fizica"] else ""), ("IDCARDSERIALNO", p["serie"]), ("IDCARDNUMBER", p["nrci"]), ("PHONE", p["tel"]), ("EMAIL", p["email"]), ("FILEID", 1))
    k = 0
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


def _new():
    import ezdxf
    doc = ezdxf.new("R2004", units=6)
    for n, c in (("Imobil", 1), ("Cladiri", 5)):
        doc.layers.add(n, color=c)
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


def extract(src) -> str:
    """Din PAD: punctele măsurate și textele planului, fără cartuș, tabele, cote, hașuri și caroiaj. DXF comprimat, ca text."""
    from ezdxf.addons.importer import Importer
    ms, doc = src.modelspace(), _new()
    lines = [e for e in ms.query("LINE") if e.dxf.layer == "Text"]              # chenarul tabelului de coordonate
    xs, ys = [v for e in lines for v in (e.dxf.start.x, e.dxf.end.x)], [v for e in lines for v in (e.dxf.start.y, e.dxf.end.y)]

    def in_table(p):
        return bool(xs) and min(xs) - 1 <= p.x <= max(xs) + 1 and min(ys) - 1 <= p.y <= max(ys) + 1
    keep = [e for e in ms if e.dxf.layer == "Masuratori" and e.dxftype() in ("INSERT", "TEXT", "MTEXT", "LWPOLYLINE", "LINE", "POINT")]
    keep += [e for e in ms if e.dxf.layer == "Text" and (e.dxftype() in ("TEXT", "MTEXT") and not in_table(e.dxf.insert) or e.dxftype() in ("ELLIPSE", "CIRCLE") and not in_table(e.dxf.center))]
    if not keep:
        return ""
    imp = Importer(src, doc)
    imp.import_entities(keep[:20000])
    imp.finalize()
    known = "Masuratori" in doc.layers
    doc.layers.add(STRAT_PUNCTE, color=doc.layers.get("Masuratori").color if known else 7)
    for e in doc.modelspace():
        if e.dxf.layer == "Masuratori":
            e.dxf.layer = STRAT_PUNCTE
            for a in getattr(e, "attribs", []):
                a.dxf.layer = STRAT_PUNCTE
    if known:
        if not any(e.dxf.layer == "Masuratori" for b in doc.blocks for e in b):
            doc.layers.remove("Masuratori")
    return base64.b64encode(gzip.compress(_bytes(doc), 6)).decode()


def dxf_ocpi(d: dict) -> bytes:
    import ezdxf
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(d["planuri"]["pad"]["ocpi"], validate=True))) as z:
        raw = z.read(60 * 1024 ** 2 + 1)
    if len(raw) > 60 * 1024 ** 2:
        raise ValueError("DXF prea mare")
    doc = ezdxf.read(io.StringIO(raw.decode("utf-8", "replace") if b"AC1018" not in raw[:400] else raw.decode("cp1252", "replace")))
    _outlines(doc, d)
    return _bytes(doc)


def plan_name(adresa: str) -> str:
    """„UAT X, Loc. Z, Str. Y Nr. 4” → „Z, Str. Y Nr. 4”"""
    s = ", ".join(x.strip().removeprefix("Loc. ") for x in adresa.split(",") if not re.match(r"\s*(UAT|Jud\.)", x))
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", plain(s)).strip()[:120] or "imobil"
