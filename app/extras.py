"""Extrasul de carte funciară (PDF generat de ANCPI: ePay, eTerra, ghișeu) citit exact, fără model AI.

Formularul are tabelele desenate cu linii: fiecare celulă are marginile ei. Reconstruim celulele din linii și punem cuvintele
în ele după poziție, așa că un text pe mai multe rânduri rămâne întreg. Extrasele scanate nu au text și nu se pot citi aici.
Conține date personale: rezultatul nu se păstrează pe server.
"""
import re
from collections import defaultdict
from fractions import Fraction


class ExtrasError(ValueError):
    pass


def plain(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).lower()


def number(s: str):
    """22.470 → 22470; 71,2 → 71.2; 23.9 → 23.9 (în extrase punctul e și separator de mii, și zecimal)."""
    m = re.search(r"\d[\d.]*(?:,\d+)?", s or "")
    if not m:
        return None
    t = m[0].rstrip(".")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


# ============================================================ pagina: cuvinte și celule
class Cut(str):
    """Text barat în extras: înscrierea sau construcția a fost radiată."""


def _page(pg):
    """(texte [(sus, stânga, dreapta, jos, text, barat)], celule [(sus, stânga, jos, dreapta)]) cu originea în colțul de sus."""
    import pypdfium2.raw as raw
    h = pg.get_height()
    tp = pg.get_textpage()
    words = []
    for i in range(tp.count_rects()):
        x0, y0, x1, y1 = tp.get_rect(i)
        t = tp.get_text_bounded(x0, y0, x1, y1).replace("\r", " ").replace("\n", " ").replace("\u00a0", " ")
        if t.strip():
            words.append((h - y1, x0, x1, h - y0, t.strip()))
    vert, flat = [], []
    for o in pg.get_objects(max_depth=3):
        if o.type == raw.FPDF_PAGEOBJ_PATH:
            x0, y0, x1, y1 = o.get_bounds()
            if x1 - x0 <= 3 < y1 - y0:
                vert.append((h - y1, h - y0, (x0 + x1) / 2))
            elif y1 - y0 <= 3 < x1 - x0:
                flat.append((h - (y0 + y1) / 2, x0, x1))
    # o linie orizontală prin mijlocul textului, pe toată lungimea lui; sublinierile și chenarele trec pe la margini
    words = [(*w, any(a <= w[1] + 2 and b >= w[2] - 2 and 0.28 < (y - w[0]) / max(w[3] - w[0], 1) < 0.78 for y, a, b in flat)) for w in words]
    bands: list = []                                             # liniile verticale cu aceeași întindere formează un rând de tabel
    for t, b, x in sorted(vert):
        for g in bands:
            if abs(g[0] - t) < 2.6 and abs(g[1] - b) < 2.6:
                g[2].append(x)
                break
        else:
            bands.append([t, b, [x]])
    cells = []
    for t, b, xs in bands:
        xs = sorted(xs)
        keep = [xs[0]]
        for x in xs[1:]:
            if x - keep[-1] > 3:
                keep.append(x)
        cells += [(t, a, b, c) for a, c in zip(keep, keep[1:])]
    return words, cells


def _join(ws: list) -> str:
    """Rândurile unei celule, în ordinea citirii."""
    lines: list = []
    for w in sorted(ws, key=lambda w: (w[0] + w[3]) / 2):
        mid = (w[0] + w[3]) / 2
        if lines and mid - lines[-1][0] < 4.5:
            lines[-1][1].append(w)
        else:
            lines.append([mid, [w]])
    out = ""
    for _, ln in lines:
        t = " ".join(re.sub(r"\s+", " ", w[4]) for w in sorted(ln, key=lambda w: w[1]))
        out += t if not out or re.search(r"[0-9A-Z]-$|\d/$", out) else " " + t       # „900001-” + „C1-U2”
    out = re.sub(r"\s+([;,.])", r"\1", out).strip()
    return Cut(out) if ws and all(w[5] for w in ws) else out


def _rows(words, cells) -> list:
    """Rândurile paginii de sus în jos: ("text", str) sau ("cells", [str])."""
    used, items = set(), []
    by = defaultdict(list)
    for c in cells:
        by[(round(c[0] / 3), round(c[2] / 3))].append(c)
    groups = [sorted(g, key=lambda c: c[1]) for g in by.values()]
    # un rând de tabel cuprins în altul (chenarul din jurul unei secțiuni) nu e rând: rămân celulele cele mai mici
    for g in sorted(groups, key=lambda g: g[0][2] - g[0][0]):
        row, n = [], 0
        for t, a, b, c in g:
            ws = [i for i, w in enumerate(words) if i not in used and t - 1 <= (w[0] + w[3]) / 2 <= b + 1 and a - 1 <= (w[1] + w[2]) / 2 <= c + 1]
            row.append(ws)
            n += len(ws)
        if not 2 <= len(g) <= 10 or not n:                       # peste 10 „coloane” e codul de bare din subsol
            continue
        for ws in row:
            used.update(ws)
        items.append((g[0][0], "cells", [_join([words[i] for i in ws]) for ws in row]))
    free: list = []
    for i, w in sorted(enumerate(words), key=lambda x: (x[1][0] + x[1][3]) / 2):
        if i in used:
            continue
        mid = (w[0] + w[3]) / 2
        if free and mid - free[-1][0] < 4:
            free[-1][1].append(w)
        else:
            free.append([mid, [w]])
    items += [(m, "text", " ".join(re.sub(r"\s+", " ", w[4]) for w in sorted(ws, key=lambda w: w[1]))) for m, ws in free]
    return [(k, v) for _, k, v in sorted(items, key=lambda x: x[0])]


# ============================================================ din rânduri în date
NAMES = {"folosinta": "folosință", "ipoteca": "ipotecă", "ipoteca legala": "ipotecă legală", "interdictie": "interdicție", "abitatie": "abitație",
         "superficie": "superficie", "urmarire silita": "urmărire silită", "somatie": "somație"}
_SKIP = ("document care con", "extrase pentru informare", "epay.ancpi.ro formular", "myeterra.ancpi.ro formular", "formular versiunea")
_FRAC = r"(\d+\s*/\s*\d+)"
_SMALL = re.compile(r"asupra\s+teren|terenului?\s+(?:in|aferent)|teren\s+indiviz", re.I)      # cota de teren a unui apartament, nu tot imobilul


def is_extras(first_page_text: str) -> bool:
    t = plain(first_page_text)
    return "extras de carte funciar" in t and "descrierea imobilului" in t


def _kind(text: str) -> str:
    t = plain(text)
    m = re.search(r"drept de (proprietate|ipoteca legala|ipoteca|folosinta|uzufruct|servitute|superficie|abitatie|uz|concesiune|administrare)", t)
    if m:
        return m[1]
    for k, w in (("interdictie", "interdicti"), ("urmarire silita", "urmarir"), ("sechestru", "sechestr"), ("litigiu", "litigi"), ("somatie", "somati"),
                 ("proces", "actiun"), ("contract", "contract"), ("faliment", "insolvent")):
        if w in t:
            return k
    return "notare"


def _person(t: str) -> dict:
    t = re.sub(r"^\d+\)\s*", "", t).strip()
    name, _, rest = t.partition(",")
    m = re.search(r"cota\s+(?:de\s+)?" + _FRAC, rest, re.I)
    rest = re.sub(r",?\s*(?:in\s+)?cota\s+(?:de\s+)?" + _FRAC, "", rest, flags=re.I).strip(" ,;")
    return {"nume": name.strip(), "cota": m[1].replace(" ", "") if m else "", "detalii": rest}


def _surface(t: str) -> dict:
    a, m = re.search(r"din acte:?\s*([\d.,]+)", t, re.I), re.search(r"masurat[aă]:?\s*([\d.,]+)", t, re.I)
    acte, mas = number(a[1]) if a else None, number(m[1]) if m else None
    return {"text": t, "acte": acte, "masurata": mas, "mp": mas if mas is not None else number(t) if not a else acte}


def _entry(cells: list) -> dict:
    text = cells[1]
    m = re.search(r"cota\s+actuala\s+" + _FRAC, text, re.I)
    how = re.search(r"dobandit prin\s+(.+?)(?:,\s*cota|$)", text, re.I)
    v = re.search(r"Valoare\s*:?\s*([\d.,]+)\s*([A-Za-z]{3})?", text)
    k = _kind(text)
    return {"nr": re.sub(r"\s", "", cells[0]), "tip": k, "text": text, "cota": m[1].replace(" ", "") if m else "", "mod": how[1].strip() if how else "",
            "valoare": f"{v[1].rstrip('.,')} {(v[2] or '').upper()}".strip() if v else "", "ref": cells[-1] if len(cells) > 2 else "",
            "teren_apartament": bool(k in ("proprietate", "folosinta") and _SMALL.search(plain(text))), "persoane": [], "observatii": "", "act": "", "inreg": ""}


def _cut(v: list) -> dict:
    """Rând barat de tot (radiat) sau doar în parte (de verificat de om)."""
    cut = [isinstance(x, Cut) for x in v if x]
    return {"radiat": bool(cut) and all(cut[:2]), "barat_partial": any(cut) and not all(cut)}


def parse(rows: list) -> dict:
    d = {"cf": "", "uat": "", "ocpi": "", "birou": "", "cerere": "", "data": "", "fel": "", "zona": "", "adresa": "", "cf_vechi": "", "cad_vechi": "",
         "imobil": [], "proprietari": [], "sarcini": [], "teren": [], "constructii": [], "segmente": [], "generat": ""}
    sec, sub, head, acts, inreg, fresh, when, want_date = "", "", [], "", "", True, {}, False
    for kind, v in rows:
        low = plain(v if kind == "text" else " ".join(v))
        if kind == "text":
            if low.startswith(_SKIP):
                continue
            if m := re.match(r"carte funciar\S+ nr\.\s*(\S+)\s+(.*)", low):
                if not d["cf"]:
                    o = re.match(r"\S+ \S+ \S+\s*(\S+)\s+(.*)", v)
                    d["cf"], d["uat"] = (o[1], o[2].strip()) if o else (m[1].upper(), m[2])
                continue
            if low.startswith("oficiul de cadastru"):
                d["ocpi"] = v.split()[-1]
            elif low.startswith("biroul de cadastru"):
                d["birou"] = re.sub(r"^.*Imobiliar\S+\s*", "", v)
            elif re.match(r"a\. partea i\.", low):
                sec, sub = "A", ""
            elif re.match(r"b\. partea ii\.", low):
                sec, acts, inreg = "B", "", ""
            elif re.match(r"c\. partea iii\.", low):
                sec, acts, inreg = "C", "", ""
            elif low.startswith("anexa nr"):
                sec, sub = "D", ""
            elif low.startswith(("extrasul de carte funciar", "certific c")):
                sec = "Z"
            elif sec == "D" and low.startswith("date referitoare la teren"):
                sub = "teren"
            elif sec == "D" and low.startswith("date referitoare la constr"):
                sub = "constr"
            elif sec == "D" and low.startswith("lungime segmente"):
                sub = "seg"
            elif sec == "A" and not d["imobil"]:
                for k, w in (("cf_vechi", r"Nr\. CF vechi:\s*(\S+)"), ("cad_vechi", r"Nr\. cadastral vechi:\s*(\S+)")):
                    if m := re.search(w, v):
                        d[k] = m[1]
                        v = v.replace(m[0], "").strip()
                low = plain(v)
                if low.startswith("teren"):
                    d["fel"], d["zona"] = "teren", "extravilan" if "extravilan" in low else "intravilan" if "intravilan" in low else ""
                elif low.startswith("unitate individual"):
                    d["fel"] = "unitate individuală"
                elif low.startswith(("parti comune", "constructi")):
                    sub = "stop"
                    if low.startswith("constructi") and not d["fel"]:
                        d["fel"] = "construcție"
                elif low.startswith("adresa:"):
                    d["adresa"], sub = v[7:].strip(), "adresa"
                elif sub == "adresa" and v:
                    d["adresa"] += " " + v
            elif sec in "BC" and sec and low.strip(" .") != "nu sunt":
                if re.fullmatch(r"\d+\s*/\s*\d{2}/\d{2}/\d{4}", v.strip()):
                    inreg, acts, fresh = v.strip(), "", False
                else:
                    acts = v if fresh else (acts + " " + v).strip()
                    fresh = False
            elif sec == "Z":
                if "data si ora generarii" in low or "data solutionarii" in low:
                    want_date = True
                elif want_date and (m := re.search(r"\d{2}[/-]\d{2}[/-]\d{4}(?:,\s*\d{2}:\d{2})?", v)):
                    d["generat"], want_date = m[0].replace("-", "/"), False
            continue
        c0 = plain(v[0]).strip(" .")
        if c0 in ("nr. cerere", "ziua", "luna", "anul"):
            when[c0] = v[1]
        elif sec == "A":
            if "crt" in c0:
                head = [plain(x) for x in v]
            elif re.match(r"\*?a\d", c0) and head:
                r = dict(zip(head, v))

                def get(*w, r=r):
                    return next((x for h, x in r.items() if all(q in h for q in w)), "")
                item = {"nr": v[0], "cad": get("cadastral") or get("numar"), "obs": get("observati")}
                if "suprafata utila (mp)" in r or get("utila"):
                    item.update(construita=get("construita"), utila=get("utila"), cote_comune=get("comune"), cota_teren=get("cote teren"), suprafata=_surface(get("utila")))
                else:
                    item["suprafata"] = _surface(get("suprafata"))
                (d["imobil"] if re.fullmatch(r"\*?a\d+", c0) else d["constructii"]).append(
                    item if re.fullmatch(r"\*?a\d+", c0) else {"nr": v[0], "numar": item["cad"], "destinatie": "", "mp": None, "supraf": "", "situatie": "", "obs": item["obs"]})
        elif sec in ("B", "C") and sec:
            lst = d["proprietari"] if sec == "B" else d["sarcini"]
            if re.fullmatch(sec.lower() + r"\s*\d+", c0):
                e = _entry(v)
                fresh = True
                if lst and lst[-1]["nr"] == e["nr"]:             # înscriere continuată pe pagina următoare
                    full = _entry([v[0], lst[-1]["text"] + " " + v[1], *v[2:]])
                    lst[-1].update({k: full[k] for k in ("tip", "text", "cota", "mod", "valoare", "teren_apartament")})
                    continue
                e.update(act=acts, inreg=inreg, **_cut(v))
                lst.append(e)
            elif not c0 and lst:
                fresh = True
                t = v[1] if len(v) > 1 else ""
                if re.match(r"\d+\)", t):
                    lst[-1]["persoane"].append(_person(t))
                elif t:
                    lst[-1]["observatii"] = (lst[-1]["observatii"] + " " + re.sub(r"^OBSERVATII:\s*", "", t)).strip()
        elif sec == "D":
            if "crt" in c0 or "nr cadastral" in c0 or c0.startswith("punct"):
                head = [plain(x) for x in v]
            elif sub == "teren" and re.fullmatch(r"\d+", c0) and len(v) >= 7:
                d["teren"].append({"nr": v[0], "categorie": v[1], "intravilan": v[2], "mp": _surface(v[3])["mp"], "supraf": v[3], "tarla": v[4], "parcela": v[5],
                                   "topo": v[6], "obs": v[7] if len(v) > 7 else "", **_cut(v)})
            elif sub == "constr" and re.match(r"\*?a\d", c0) and len(v) >= 5:
                d["constructii"] = [x for x in d["constructii"] if x["nr"].strip("* ") != v[0].strip("* ")]
                d["constructii"].append({"nr": v[0], "numar": v[1], "destinatie": v[2], "mp": _surface(v[3])["mp"], "supraf": v[3], "situatie": v[4], "obs": v[5] if len(v) > 5 else "", **_cut(v)})
            elif sub == "seg" and len(v) >= 3 and re.fullmatch(r"\d+", c0):
                try:
                    d["segmente"].append({"a": v[0], "b": v[1], "m": float(v[2].replace(",", "."))})
                except ValueError:
                    pass
    if when:
        d["cerere"] = when.get("nr. cerere", "")
        d["data"] = "/".join(when.get(k, "") for k in ("ziua", "luna", "anul"))
    if not d["cf"] or not d["imobil"]:
        raise ExtrasError("Nu recunosc formularul de extras de carte funciară.")
    d["perimetru"] = round(sum(x["m"] for x in d["segmente"]), 3) if d["segmente"] else None
    d["atentie"] = warnings(d)
    return d


def _ro(v) -> str:
    return f"{v:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",").replace(" ", ".")


def owners(d: dict) -> list:
    """Înscrierile de proprietate asupra întregului imobil (fără cotele de teren ale apartamentelor)."""
    return [e for e in d["proprietari"] if e["tip"] == "proprietate" and not e["teren_apartament"] and not e.get("radiat")]


def warnings(d: dict) -> list:
    out, own = [], owners(d)
    try:
        shares, once = defaultdict(Fraction), defaultdict(set)    # terenul (A1) și construcțiile (A1.1) au fiecare cotele lor
        for e in own:
            who = frozenset(" ".join(re.findall(r"\w+", p["nume"].upper())) for p in e["persoane"])
            for ref in re.findall(r"A\d+(?:\.\d+)*", e.get("ref") or "") or [""]:
                shares[ref] += Fraction(e["cota"]) if e["cota"] else 0
                once[ref].add((who or e["nr"], e["cota"]))
        if not own:
            out.append("Nu apare niciun proprietar pentru tot imobilul.")
        elif any(not e["cota"] for e in own):
            out.append("La o înscriere de proprietate nu apare cota.")
        else:
            out += [f"Cotele de proprietate{f' pentru {k}' if len(shares) > 1 else ''} însumează {v}, nu 1/1." for k, v in shares.items()
                    if v != 1 and sum(Fraction(c) for _, c in once[k]) != 1]      # după o alipire, aceiași proprietari apar cu aceeași cotă la fiecare parcelă dinainte
    except (ValueError, ZeroDivisionError):
        out.append("O cotă de proprietate nu a putut fi citită.")
    s = d["imobil"][0]["suprafata"]
    if s["acte"] is not None and s["masurata"] is not None and s["acte"] != s["masurata"]:
        out.append(f"Suprafața din acte ({_ro(s['acte'])} mp) diferă de cea măsurată ({_ro(s['masurata'])} mp) cu {_ro(abs(s['acte'] - s['masurata']))} mp.")
    if s["mp"] is None:
        out.append("Suprafața imobilului nu este înscrisă.")
    cat = [t["mp"] for t in d["teren"] if not t.get("radiat")]
    if cat and None not in cat and s["mp"] is not None and abs(sum(cat) - s["mp"]) > 0.5:
        out.append(f"Categoriile de folosință însumează {_ro(sum(cat))} mp, iar imobilul are {_ro(s['mp'])} mp.")
    use, bans, urban = [], defaultdict(list), []
    gone = [c["numar"] or c["nr"] for c in d["constructii"] if c.get("radiat")]
    if gone:
        out.append(f"{'Construcția radiată' if len(gone) == 1 else 'Construcții radiate'} (text barat): {', '.join(gone)}.")
    if off := [e["nr"] for k in ("proprietari", "sarcini") for e in d[k] if e.get("radiat")]:
        out.append(f"Înscrieri radiate (text barat): {', '.join(off)}.")
    if part := [x.get("numar") or x["nr"] for k in ("proprietari", "sarcini", "teren", "constructii") for x in d[k] if x.get("barat_partial")]:
        out.append(f"Text barat doar în parte la {', '.join(part)}; verifică în extras.")
    for e in d["sarcini"]:
        if e.get("radiat"):
            continue
        if e["tip"] == "folosinta":
            use.append(e["nr"])
            continue
        who = ", ".join(p["nume"] for p in e["persoane"])
        out.append(f"Sarcină {e['nr']}: {NAMES.get(e['tip'], e['tip'])}" + (f", {e['valoare']}" if e["valoare"] else "") + (f", în favoarea {who}" if who else "") + ".")
    for e in (x for x in d["proprietari"] if not x.get("radiat")):
        if e["tip"] in ("interdictie", "litigiu", "sechestru", "urmarire silita", "somatie", "proces"):
            bans[NAMES.get(e["tip"], e["tip"])].append(e["nr"])
        elif "urbanistic" in plain(e["text"]):
            urban.append(e["nr"])
    if use:
        out.append(f"Drept de folosință în partea III: {', '.join(use)}.")
    out += [f"În partea II e notată o {k}: {', '.join(v)}." if k in ("interdicție", "somație", "urmărire silită") else f"În partea II e notat: {k} ({', '.join(v)})." for k, v in bans.items()]
    if urban:
        out.append(f"Imobilul e sub reglementări urbanistice, PUZ sau HCL ({', '.join(urban)}).")
    for c in (x for x in d["constructii"] if not x.get("radiat")):
        if "fara acte" in plain(c["situatie"] + " " + c["obs"]):
            out.append(f"Construcția {c['numar'] or c['nr']} e fără acte.")
        elif "carte funciara proprie" in plain(c["obs"]) or "in cf propriu" in plain(c["situatie"]):
            out.append(f"Construcția {c['numar'] or c['nr']} are carte funciară proprie.")
    if d["fel"] == "teren" and not d["segmente"]:
        out.append("Extrasul nu conține lungimile laturilor; verifică în eTerra dacă imobilul are geometrie.")
    seg = d["segmente"]
    if seg and (any(a["b"] != b["a"] for a, b in zip(seg, seg[1:])) or seg[-1]["b"] != seg[0]["a"]):
        out.append("Laturile nu formează un singur contur închis.")
    return list(dict.fromkeys(out))


# ============================================================ fișierul
def read(path) -> dict:
    import pypdfium2
    try:
        pdf = pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError:
        raise ExtrasError("Fișierul nu e un PDF valid sau are parolă.") from None
    try:
        if len(pdf) > 300:
            raise ExtrasError("Documentul are prea multe pagini pentru un extras.")
        first = pdf[0].get_textpage().get_text_bounded()
        if len(first.strip()) < 100:
            raise ExtrasError("Extrasul e scanat (nu are text). Descarcă-l din ePay sau eTerra, ori atașează-l în chat.")
        if not is_extras(first):
            raise ExtrasError("Documentul nu e un extras de carte funciară.")
        return parse([r for pg in pdf for r in _rows(*_page(pg))])
    finally:
        pdf.close()


def summary(d: dict) -> str:
    """Datele, pe scurt, pentru chat."""
    im = d["imobil"][0]
    L = [f"DATE CITITE DE PROGRAM din extrasul CF {d['cf']} {d['uat']} (exacte, din tabelele extrasului):",
         f"- fel: {d['fel']} {d['zona']}; adresa: {d['adresa']}; cerere {d['cerere']} din {d['data']}",
         f"- nr. cadastral {im['cad']}; suprafața: {im['suprafata']['text']} mp; observații: {im['obs'] or '-'}"]
    L += [f"- unitate: suprafață utilă {im.get('utila')} mp, construită {im.get('construita')}, cote părți comune {im.get('cote_comune')}, cotă teren {im.get('cota_teren')}"] if "utila" in im else []
    for t, k in (("Partea II", "proprietari"), ("Partea III (sarcini)", "sarcini")):
        L.append(f"{t}:" + ("" if d[k] else " nu sunt înscrieri"))
        for e in d[k]:
            who = "; ".join(p["nume"] + (f" ({p['cota']})" if p["cota"] else "") + (f", {p['detalii']}" if p["detalii"] else "") for p in e["persoane"])
            L.append(f"- {e['nr']}: " + ("RADIATĂ (text barat): " if e.get("radiat") else "") + e["text"] + (f" | persoane: {who}" if who else "") + (f" | act: {e['act']}" if e["act"] else "") + (f" | {e['observatii']}" if e["observatii"] else ""))
    L += [f"- teren {t['nr']}: {t['categorie']}, intravilan {t['intravilan']}, {t['supraf']} mp, tarla {t['tarla']}, parcela {t['parcela']}" for t in d["teren"]]
    L += [f"- construcție {c['numar']}: {'RADIATĂ (text barat), nu mai există în cartea funciară; era ' if c.get('radiat') else ''}{c['destinatie']}, {c['supraf']} mp, {c['situatie']}; {c['obs']}" for c in d["constructii"]]
    if d["segmente"]:
        L.append("- laturi (m): " + ", ".join(f"{x['a']}-{x['b']}: {x['m']:.3f}" for x in d["segmente"]) + f"; perimetru {d['perimetru']:.3f}")
    L += ["DE URMĂRIT: " + " ".join(d["atentie"])] if d["atentie"] else []
    return "\n".join(L)


def xlsx(items: list) -> bytes:
    """Un registru cu toate extrasele: sinteză, proprietari, sarcini, teren, construcții, laturi."""
    import io

    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    def sheet(name, head, rows):
        ws = wb.create_sheet(name)
        for r in [head, *rows]:
            ws.append([None] * len(head))
            for i, v in enumerate(r, 1):
                c = ws.cell(ws.max_row, i)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    c.value = v
                elif v not in (None, ""):
                    c.value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", str(v))[:32000]
                    c.data_type = "s"                            # un text care începe cu „=” rămâne text
                c.alignment = Alignment(vertical="top", wrap_text=True)
        for i in range(1, len(head) + 1):
            c = ws.cell(1, i)
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="2F5C99")
            longest = max(len(str(ws.cell(r, i).value or "")) for r in range(1, ws.max_row + 1))
            ws.column_dimensions[get_column_letter(i)].width = min(60, max(10, longest + 2))
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    def people(e):
        return "; ".join(p["nume"] + (f" ({p['cota']})" if p["cota"] else "") for p in e["persoane"])
    sheet("Sinteză", ["CF", "UAT", "Nr. cadastral", "Fel", "Zonă", "Adresă", "Suprafață (mp)", "Din acte (mp)", "Proprietari și cote", "Categorii", "Construcții", "Sarcini",
                      "De urmărit", "Cerere", "Data"],
          [[d["cf"], d["uat"], d["imobil"][0]["cad"], d["fel"], d["zona"], d["adresa"], d["imobil"][0]["suprafata"]["mp"], d["imobil"][0]["suprafata"]["acte"],
            "\n".join(f"{people(e)} – {e['cota']}" for e in owners(d)), ", ".join(dict.fromkeys(t["categorie"] for t in d["teren"] if not t.get("radiat"))), sum(not c.get("radiat") for c in d["constructii"]),
            "; ".join(f"{e['nr']} {NAMES.get(e['tip'], e['tip'])} {e['valoare']}".strip() for e in d["sarcini"] if not e.get("radiat")) or "nu sunt", "\n".join(d["atentie"]), d["cerere"], d["data"]] for d in items])

    def entries(k):
        return [[d["cf"], e["nr"], NAMES.get(e["tip"], e["tip"]) + (" (radiată)" if e.get("radiat") else ""), p["nume"], e["cota"], p["cota"], p["detalii"], e["mod"], e["valoare"], e["text"], e["act"], e["inreg"], e["observatii"]]
                for d in items for e in d[k] for p in (e["persoane"] or [{"nume": "", "cota": "", "detalii": ""}])]
    head = ["CF", "Poziție", "Fel", "Persoana", "Cota înscrierii", "Cota persoanei", "Detalii", "Dobândit prin", "Valoare", "Înscriere", "Act", "Încheiere", "Observații"]
    sheet("Proprietari", head, entries("proprietari"))
    sheet("Sarcini", head, entries("sarcini"))
    sheet("Teren", ["CF", "Nr", "Categorie", "Intravilan", "Suprafață (mp)", "Tarla", "Parcelă", "Nr. topo", "Observații"],
          [[d["cf"], t["nr"], t["categorie"], t["intravilan"], t["mp"], t["tarla"], t["parcela"], t["topo"], t["obs"]] for d in items for t in d["teren"]])
    sheet("Construcții", ["CF", "Nr", "Număr cadastral", "Destinație", "Suprafață (mp)", "Situație juridică", "Observații"],
          [[d["cf"], c["nr"], c["numar"], c["destinatie"], c["mp"], ("RADIATĂ; " if c.get("radiat") else "") + c["situatie"], c["obs"]] for d in items for c in d["constructii"]])
    sheet("Laturi", ["CF", "De la", "La", "Lungime (m)"], [[d["cf"], x["a"], x["b"], x["m"]] for d in items for x in d["segmente"]])
    f = io.BytesIO()
    wb.save(f)
    return f.getvalue()


if __name__ == "__main__":                                       # proces separat: un PDF stricat nu poate opri Hub-ul
    import json
    import sys
    try:
        res = read(sys.argv[1])
    except ExtrasError as e:
        res = {"error": str(e)}
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))
