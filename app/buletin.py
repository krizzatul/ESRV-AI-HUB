"""Datele proprietarilor, citite din copiile actelor de identitate („Documente/CI Nume Proprietar.pdf”).

Buletinul clasic are jos două rânduri pentru citire optică, cu cifre de control: numele, CNP-ul, seria și numărul se verifică
cu ele. Se completează doar ce iese limpede; restul rămâne gol. Nimic nu se păstrează pe server și nu ajunge în jurnal.
"""
import base64
import re
from datetime import date
from pathlib import Path

from . import acte, cpgen, localitati

NAME = re.compile(r"ci[\s_.-]+(\S.*)\.pdf", re.I)                 # „CI Nume Proprietar.pdf”
FIELDS = ("familie", "prenume", "cnp", "serie", "nrci", "loc", "tip_strada", "strada", "numar", "bloc", "scara", "etaj", "ap")
PAGES = 2
PROMPT = ("Imaginea este copia unui act de identitate românesc. Transcrie tot textul vizibil, rând cu rând, exact cum apare: seria și numărul, CNP, numele, prenumele, locul nașterii, domiciliul complet, "
          "emitentul și valabilitatea. La adresă, blocul și scara pot avea litere: deosebește litera I (liniuță sus și jos) de cifra 1 (cârlig sus, în stânga) și litera O de cifra 0. Transcrie la final, caracter cu caracter, și cele două rânduri de jos care conțin semnul <. Păstrează diacriticele și prescurtările (Jud., Mun., Sat., Str., nr., bl., sc., et., ap.). "
          "Nu ghici ce nu se vede și nu adăuga explicații. Dacă imaginea nu conține text, răspunde doar: [fără text]")
JUDETE = dict(x.split(":") for x in (
    "AB:Alba AR:Arad AG:Arges BC:Bacau BH:Bihor BN:Bistrita-Nasaud BT:Botosani BV:Brasov BR:Braila BZ:Buzau CS:Caras-Severin CL:Calarasi CJ:Cluj CT:Constanta CV:Covasna DB:Dambovita DJ:Dolj GL:Galati GR:Giurgiu "
    "GJ:Gorj HR:Harghita HD:Hunedoara IL:Ialomita IS:Iasi IF:Ilfov MM:Maramures MH:Mehedinti MS:Mures NT:Neamt OT:Olt PH:Prahova SM:Satu-Mare SJ:Salaj SB:Sibiu SV:Suceava TR:Teleorman TM:Timis TL:Tulcea VS:Vaslui "
    "VL:Valcea VN:Vrancea B:Bucuresti").split())
ARTERE = {"str": "STR", "strada": "STR", "bd": "BDUL", "bdul": "BDUL", "bld": "BDUL", "ale": "AL", "al": "AL", "aleea": "AL", "cal": "CAL", "calea": "CAL", "sos": "SOS", "spl": "SPLAIUL", "int": "INTR", "intr": "INTR",
          "fdt": "FND", "fnd": "FNDC", "prl": "PREL", "prel": "PREL", "psj": "PSJ", "pta": "PTA", "drm": "DRUMUL", "dr": "DRUMUL", "stdl": "STRADELA", "zona": "ZONA"}
_L = r"[A-Za-zĂÂÎȘȚăâîșț]"
_flat = acte._flat


def _sum(s: str) -> str:
    """Cifra de control din rândurile optice (ponderile 7, 3, 1)."""
    return str(sum((0 if c == "<" else int(c, 36)) * (7, 3, 1)[i % 3] for i, c in enumerate(s)) % 10)


def _digits(s: str) -> str:
    return s.translate(str.maketrans("OQDILZSBG", "000112586"))


def mrz(t: str) -> dict:
    """Rândurile optice: ce trece de cifrele de control."""
    out, lines = {}, [re.sub(r"[^A-Z0-9<]", "", acte._ro(x).upper().translate(str.maketrans("ĂÂÎȘȚ«‹", "AAIST<<"))) for x in t.splitlines()]
    for i, x in enumerate(lines):
        # cardul nou: trei rânduri; cel electronic are în primul și CNP-ul. La buletinul vechi, în locul numărului e numele
        if (m := re.match(r"[I1L]DR[O0]U([A-Z0-9]{2})([A-Z0-9]{7})([A-Z0-9])(?:([A-Z0-9]{13})<|<)", x)) and sum(c.isdigit() for c in m[2]) >= 4:
            serie, no, cnp = m[1].translate(str.maketrans("0158", "OISB")), _digits(m[2]), _digits(m[4] or "")
            if no.isdigit() and _sum(serie + no) == _digits(m[3]):
                out["serie"], out["nrci"] = serie, no
            if cpgen.cnp_ok(cnp):
                out["cnp"] = cnp
            rest = [y for y in lines[i + 1:] if y][:2]
            if rest and (m := re.match(r"[A-Z0-9]{7}[MF]([A-Z0-9]{6})([A-Z0-9])R[O0]U", rest[0])) and _digits(m[1]).isdigit() and _sum(_digits(m[1])) == _digits(m[2]):
                try:
                    out["expira"] = date(2000 + int(_digits(m[1])[:2]), int(_digits(m[1])[2:4]), int(_digits(m[1])[4:])).isoformat()
                except ValueError:
                    pass
            if len(rest) > 1 and (m := re.fullmatch(r"([A-Z]+(?:<[A-Z]+)*)<<([A-Z]+(?:<[A-Z]+)*)<*", rest[1])):
                out["familie"], out["prenume"] = m[1].replace("<", " "), m[2].replace("<", " ")
            continue
        if m := re.match(r"[I1L]DR[O0]U([A-Z<]+?)<<([A-Z<]*)", x):
            a, b = m[1].strip("<").replace("<", " "), re.split(r"<<", m[2].strip("<"))[0].replace("<", " ")
            if a:
                out["familie"], out["prenume"] = a, b
        m = re.match(r"([A-Z0-9]{2})([A-Z0-9]{6})<+([A-Z0-9])([A-Z0-9]{3})([A-Z0-9]{6})([A-Z0-9])([MF])([A-Z0-9]{6})([A-Z0-9])([A-Z0-9]{7})", x)
        if m and m[4][0] == "R" and m[4][2] == "U":
            no, birth, end, rest = _digits(m[2]), _digits(m[5]), _digits(m[8]), _digits(m[10])
            serie = m[1].translate(str.maketrans("0158", "OISB"))
            if (serie + no).isalnum() and no.isdigit() and _sum(serie + no + "<") == _digits(m[3]):
                out["serie"], out["nrci"] = serie, no
            cnp = rest[0] + birth + rest[1:]
            if _sum(birth) == _digits(m[6]) and cpgen.cnp_ok(cnp):
                out["cnp"] = cnp
            if end.isdigit() and _sum(end) == _digits(m[9]):
                try:
                    out["expira"] = date(2000 + int(end[:2]), int(end[2:4]), int(end[4:])).isoformat()
                except ValueError:
                    pass
    return out


def _after(t: str, label: str, stop: str = r"\n") -> str:
    """Valoarea de după o etichetă: pe același rând, după două puncte, sau pe rândul următor."""
    m = re.search(rf"(?im)^\W*{label}[^\S\n]*[:|]?[^\S\n]*(\S[^\n]*)?$", t)
    if not m:
        return ""
    if m[1]:
        return m[1].strip(" |:")
    rest = [x.strip(" |:") for x in t[m.end():].split("\n") if x.strip(" |:")]
    return rest[0] if rest else ""


def _printed(t: str) -> dict:
    """Câmpurile scrise pe act sau în fișa făcută de RO CEI Reader."""
    out = {}
    for k, labels in (("familie", (r"nume(?:le)?\s+de\s+familie", r"nume\s*/\s*(?:nom|surname)[^\n:|]*", "nume")), ("prenume", (r"prenume(?:le)?\s*/[^\n:|]*", r"prenume(?:le)?"))):
        if v := next((v for x in labels if re.fullmatch(rf"{_L}+(?:[ -]{_L}+){{0,4}}", v := _after(t, x))), ""):      # cardul nou și fișa lui au etichete diferite
            out[k] = v
    if m := re.search(r"(?i)\bCNP\W{0,3}((?:\d[ ]?){13})(?!\d)", t):
        n = m[1].replace(" ", "")
        if cpgen.cnp_ok(n):
            out["cnp"] = n
    rows = [x for x in t.splitlines() if "<" not in x and "«" not in x]
    if "cnp" not in out and len(l := {n for x in rows for n in re.findall(r"(?<!\d)\d{13}(?!\d)", x) if cpgen.cnp_ok(n)}) == 1:      # „CNP / PIN”, cu valoarea pe alt rând
        out["cnp"] = l.pop()
    m = re.search(r"(?i)\bseri[ae]\W{0,3}([A-Z]{2})\W{0,3}(?:nr\W{0,3}|num[ăa]r\W{0,3})(\d{6,7})\b", t) or re.search(r"(?i)num[ăa]r(?:ul)?\s+(?:de\s+)?document\w*\W{0,4}([A-Z]{2})\s?(\d{6,7})\b", t)
    if m:
        out["serie"], out["nrci"] = m[1].upper(), m[2]
    elif re.search(r"(?i)\bnr\.?\s*document|document\s+no", t) and len(l := {x for y in rows for x in re.findall(r"\b([A-Z]{2})\s?(\d{7})\b", y)}) == 1:      # cardul nou: „Nr. document / Document no.”
        out["serie"], out["nrci"] = l.pop()
    return out


_KIND = r"(?:Mun|Or[șs]|Oras|Sat|Com|Loc)"
_TOWN = re.compile(rf"(?:Jud\W{{0,2}}([A-Z]{{1,2}})\b\W*)?\b{_KIND}\.\s*({_L}[^()\n,]*?)(?=\s*\(|\s+(?:Str|Bd|B-dul|Bdul|Bld|Ale|Al|Aleea|Cal|Calea|[ȘS]os|Spl|Int|Intr|Drm|Dr|Fdt|Fnd|P[țt]a|Prel|Prl|Psj|Zona|Nr)\b|,|\W*$)(?:\s*\(\s*{_KIND}\.\s*([^)\n]*)\))?", re.I | re.M)
_STREET = re.compile(r"(?:^|(?<=[\s,)„“\"]))(Str|Strada|Bd|B-dul|Bdul|Bld|Aleea|Ale|Al|Calea|Cal|[ȘS]os|Spl|Intr|Int|Drm|Dr|Fdt|Fnd|P[țt]a|Prel|Prl|Psj|Stdl|Zona)\b\.?\s*([^\W_].*?)(?=[\s,]+(?:nr|bl|sc|et|ap)\b\.?|\s*$)", re.I | re.M)
_NOISE = re.compile(r"emis[ăa]|d[ée]livr|issued|valabil|validit|adresse|address|sexe|SPC|S\.?\s?P\.?\s?C|IDROU|<|\d\d\.\d\d\.\d\d", re.I)


def _place(jud: str, name: str, unit: str) -> str:
    if b := re.fullmatch(r"(?i)bucure[șs]ti\W+sec(?:tor(?:ul)?)?\W{0,2}([1-6])\W*", name):
        return localitati.place("Bucuresti", "", f"Bucuresti Sectorul {b[1]}")
    county = JUDETE.get(jud.upper(), "")
    return (localitati.place(county, unit.strip(), name.strip()) or localitati.place(county, "", name.strip())) if county else ""


def address(t: str) -> dict:
    """„Jud.CT Sat.X (Com.Y) Str.Z nr.4 bl.A sc.B et.2 ap.10” → câmpurile adresei.

    Pe act sunt două localități: întâi cea de naștere, apoi domiciliul. Etichetele pot ieși amestecate cu valorile, așa că
    se merge după ordinea localităților. Când e una singură, se ia doar dacă la locul nașterii scrie altceva (născut în străinătate).
    """
    t = acte._ro(t)
    home = [m.end() for m in re.finditer(r"(?i)domiciliu", t)]
    born = re.search(r"(?i)loc(?:ul)?\s+(?:de\s+)?na[șst]+ere|lieu de naiss", t)
    if not home:
        return {}
    start = min(home[-1], born.end()) if born else home[-1]
    towns = [m for m in _TOWN.finditer(t, start)]
    if not towns or len(towns) > 2:
        return {}
    if len(towns) == 1:                                           # una singură poate fi chiar cea de naștere, cu domiciliul necitit
        between = "\n".join(t[born.end():home[-1]].split("\n")[1:-1]) if born else "străinătate"
        if towns[0].start() < home[-1] or not re.search(rf"{_L}{{4}}", between):
            return {}
    last = towns[-1]
    out = {"loc": _place(last[1] or "", last[2], last[3] or "")}
    rest = "\n".join(x for x in t[last.end():].split("\n")[:12] if x.strip() and not _NOISE.search(x))
    if m := _STREET.search(rest):
        kind = ARTERE.get(_flat(m[1]).replace("-", ""), "")
        if kind and len(m[2]) <= 50:
            out["tip_strada"], out["strada"] = kind, m[2].strip(" ,.")
    for k, rx in (("numar", "nr"), ("bloc", "bl"), ("scara", "sc"), ("etaj", "et"), ("ap", "ap")):
        if v := re.search(rf"(?i)\b{rx}\.\s*([0-9A-Z][0-9A-Z/-]{{0,7}})\b", rest):
            out[k] = v[1].upper()
    return {k: v for k, v in out.items() if v}


def _words(s: str) -> set:
    return set(re.findall(r"[a-z0-9]+", _flat(acte._ro(s))))


def _nice(s: str) -> str:
    return re.sub(rf"{_L}+", lambda m: m[0][:1].upper() + m[0][1:].lower(), s)


def plain(name: str) -> str:
    """Numele fără cratimă, cum se scrie în acte: „Ana-Maria” și „Ana -Maria” sunt „Ana Maria”."""
    return re.sub(r"\s+", " ", re.sub(r"\s*[-\u2010-\u2015]\s*", " ", name)).strip()


def recognise(pages: list, owner: str = "") -> dict:
    """Datele din textul actului. „semne”: ce trebuie privit de om."""
    t = re.sub(r"</?[a-z][^<>\n]{0,60}>", " ", "\n".join(acte._ro(p) for p in pages if p and p.strip()))      # fără marcajele de tabel puse de model
    opt, seen, marks = mrz(t), _printed(t), []
    out = {k: "" for k in FIELDS} | {"expira": opt.get("expira", "")}
    for k, what in (("cnp", "CNP-ul"), ("serie", "seria"), ("nrci", "numărul")):
        a, b = opt.get(k, ""), seen.get(k, "")
        if a and b and a != b:
            marks.append(f"{what} de sus nu e la fel cu cel din rândurile de jos")
        else:
            out[k] = a or b
    if out["nrci"] and not opt.get("nrci"):
        marks.append("seria și numărul nu au putut fi verificate cu rândurile de jos")
    for k in ("familie", "prenume"):                              # rândurile de jos nu au diacritice: se ia scrierea de sus sau cea din numele fișierului, dacă e același nume
        a, b = opt.get(k, ""), seen.get(k, "")
        if a and b and _words(a) == _words(b):
            out[k] = b
        elif a or b:
            out[k] = a or b
            parts = [w for w in re.findall(rf"{_L}+", acte._ro(owner)) if _flat(w) in _words(out[k])]
            if a and {_flat(w) for w in parts} == _words(a):
                out[k] = " ".join(sorted(parts, key=lambda w: a.lower().split().index(_flat(w)) if _flat(w) in a.lower().split() else 9))
        out[k] = plain(_nice(out[k]))
    if owner and out["familie"] and len(_words(owner) & _words(out["familie"] + " " + out["prenume"])) < min(2, len(_words(owner))):
        marks.append("numele de pe act nu e cel din numele fișierului")
    if not out["familie"] and owner:
        marks.append("numele nu se citește")
    out.update(address(t))
    if out["expira"] and out["expira"] < date.today().isoformat():
        marks.append(f"actul a expirat la {'.'.join(reversed(out['expira'].split('-')))}")
    return {**out, "semne": marks}


def complete(r: dict) -> bool:
    return all(r.get(k) for k in ("familie", "prenume", "cnp", "serie", "nrci", "loc"))


def _blobs(dark) -> tuple:
    """(bucățile scrise ale paginii, ca chenare; liniile și marginile foii, ca liste de pătrățele). Cuvintele de pe același rând sunt o singură bucată."""
    import numpy as np
    k = max(8, max(dark.shape) // 200)                            # pătrățelele în care se judecă pagina, cam cât o literă
    h, w = dark.shape[0] // k, dark.shape[1] // k
    ink = dark[:h * k, :w * k].reshape(h, k, w, k).mean(axis=(1, 3)) > 0.05
    near = ink.copy()
    for i in range(1, 4):
        near[:, i:] |= ink[:, :-i]
        near[:, :-i] |= ink[:, i:]
    seen, text, lines = np.zeros_like(near), [], []
    for y, x in zip(*np.nonzero(near)):
        if seen[y, x]:
            continue
        stack, cells = [(int(y), int(x))], []
        seen[y, x] = True
        while stack:
            r, c = stack.pop()
            if ink[r, c]:
                cells.append((r, c))
            for r2, c2 in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if 0 <= r2 < h and 0 <= c2 < w and near[r2, c2] and not seen[r2, c2]:
                    seen[r2, c2] = True
                    stack.append((r2, c2))
        rs, cs = [r for r, _ in cells], [c for _, c in cells]
        p = (min(cs) * k, min(rs) * k, (max(cs) + 1) * k, (max(rs) + 1) * k)
        wide, high = (p[2] - p[0]) // k, (p[3] - p[1]) // k
        spot = dark[p[1]:p[3], p[0]:p[2]]
        thin = min(wide, high) <= 3 and spot.mean(axis=1 if wide > high else 0).max() > 0.85      # o linie e plină pe toată lungimea, un rând de text niciodată
        if max(wide, high) >= 20 and (thin or len(cells) < 0.15 * wide * high):
            lines += [(r * k, c * k, k) for r, c in cells]
        else:
            text.append(p)
    return text, lines


def _card(pic):
    """Doar partea scrisă a paginii: buletinul ocupă un colț al foii A4, iar literele lui sunt mici. Un rând de text nu se taie niciodată."""
    import numpy as np
    a = np.array(pic.convert("L")) < 225
    e = max(pic.size) // 100                                      # umbra de la marginea foii nu e a buletinului
    a[:e], a[-e:], a[:, :e], a[:, -e:] = False, False, False, False
    parts, lines = _blobs(a)
    for r, c, k in lines:
        a[r:r + k, c:c + k] = False
    rows, cols = np.flatnonzero(a.mean(axis=1) > 0.04), np.flatnonzero(a.mean(axis=0) > 0.03)
    if len(rows) < 40 or len(cols) < 40:
        return pic
    box, more = (int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1), True
    while more:                                                   # un singur rând lung, ca domiciliul, nu se vede în media coloanei
        more = False
        for p in parts:
            wide = (min(box[0], p[0]), min(box[1], p[1]), max(box[2], p[2]), max(box[3], p[3]))
            if wide != box and p[0] < box[2] and p[2] > box[0] and p[1] < box[3] and p[3] > box[1]:
                box, more = wide, True
    m = max(pic.size) // 60
    return pic.crop((max(0, box[0] - m), max(0, box[1] - m), min(pic.width, box[2] + m), min(pic.height, box[3] + m)))


def read(path: Path, name: str) -> dict:
    import pypdfium2

    from . import doctext
    m = NAME.fullmatch(name.strip())
    if not m:
        raise ValueError("Numele nu e de forma „CI Nume Proprietar.pdf”.")
    owner = re.sub(r"[\s_]+", " ", acte._ro(m[1])).strip()
    out = {"tip": "ci", "nume": name, "persoana": owner, "stare": "citit"}
    pdf = pypdfium2.PdfDocument(path)
    try:
        texts = [pdf[i].get_textpage().get_text_bounded().replace("\r\n", "\n") for i in range(min(len(pdf), 5))]
        if len("".join(texts).strip()) > 80 and (r := recognise(texts, owner)) and (r["cnp"] or r["nrci"]):
            return {**out, **r}
        pics = []
        for i in range(min(len(pdf), PAGES)):
            w, h = pdf[i].get_size()
            pic = _card(pdf[i].render(scale=max(0.3, min(6.0, 3600 / max(w, h, 1)))).to_pil())
            pic.thumbnail((doctext.OCR_PX, doctext.OCR_PX))
            pics.append(base64.b64encode(doctext._jpeg(pic)).decode())
        return {**out, **recognise([], ""), "stare": "scanat", "pagini": pics}
    finally:
        pdf.close()


def ocr(image: str, before: list, owner: str, at: int | None = None) -> dict:
    pages, r = acte.one_page(image, before, at, PROMPT)
    return {**recognise(pages, owner), **r}


def _fits(person: dict, card: dict) -> bool:
    want = _words(" ".join(str(person.get(k) or "") for k in ("familie", "prenume")) if person.get("familie") else str(person.get("nume") or ""))
    have = _words(f"{card.get('familie') or ''} {card.get('prenume') or ''}") or _words(card.get("persoana") or "")
    return bool(want and have and (want == have or len(want & have) >= 2 and (want <= have or have <= want)))


def match(people: list, cards: list) -> tuple:
    """({persoana: actul ei}, {actul neclar: persoanele posibile}), pe poziții. Legătura făcută de om („ci”) are întâietate;
    altfel actul și persoana trebuie să se potrivească doar unul cu altul: numele inversate sau repetate le alege omul."""
    sure, maybe = {}, {}
    for i, p in enumerate(people):
        if p.get("ci") and (c := next((c for c in cards if c["nume"] == p["ci"]), None)):
            sure[i] = c
    used = {c["nume"] for c in sure.values()}
    fits = {n: [i for i, p in enumerate(people) if i not in sure and p.get("fizica") is not False and _fits(p, c)] for n, c in enumerate(cards) if c["nume"] not in used}
    for n, who in fits.items():
        if len(who) == 1 and sum(who[0] in x for x in fits.values()) == 1:
            sure[who[0]] = cards[n]
        elif who:
            maybe[n] = who
    return sure, maybe


_WHAT = {"cnp": "CNP-ul", "serie": "seria", "nrci": "numărul actului", "loc": "localitatea", "strada": "strada", "numar": "numărul străzii", "bloc": "blocul", "scara": "scara", "etaj": "etajul", "ap": "apartamentul"}


def name_gap(person: dict, card: dict) -> str:
    """„alt nume” dacă omul din formular nu poate fi cel de pe buletin; „scris altfel” dacă e doar împărțit altfel sau are un prenume în plus."""
    if not (card.get("familie") and card.get("prenume") and (person.get("familie") or person.get("prenume"))):
        return ""
    a, b = [(_words(str(x.get("familie") or "")), _words(str(x.get("prenume") or ""))) for x in (person, card)]
    p, c = a[0] | a[1], b[0] | b[1]
    return "" if a == b else "scris altfel" if p <= c or c <= p else "alt nume"


def cut(person: dict, card: dict) -> bool:
    """Generare CP primește doar 6 cifre, iar buletinele noi au 7: în CP rămân primele 6, ceea ce e admis."""
    a, b = re.sub(r"\D", "", str(person.get("nrci") or "")), str(card.get("nrci") or "")
    return len(a) == 6 and bool(re.fullmatch(r"\d{7}", b)) and b.startswith(a)


SHAPE = str.maketrans("ILOSBZ", "110582")                          # litere care seamănă cu cifre: „I7” citit „17”


def differences(person: dict, card: dict) -> tuple:
    """(ce nu se potrivește la identitate, ce nu se potrivește la domiciliu); se spune doar câmpul, nu și valoarea."""
    odd = [k for k in _WHAT if card.get(k) and _words(str(person.get(k) or "")) != _words(card[k]) and not (k == "nrci" and cut(person, card))
           and not (k in ("bloc", "scara") and str(person.get(k) or "").strip().upper().translate(SHAPE) == card[k].translate(SHAPE))]      # omul a corectat litera
    who = ["numele"] if name_gap(person, card) == "alt nume" else []
    return who + [_WHAT[k] for k in odd if k in ("cnp", "serie", "nrci")], [_WHAT[k] for k in odd if k not in ("cnp", "serie", "nrci")]


ADDRESS = ("loc", "strada", "numar", "bloc", "scara", "etaj", "ap")


def _spelt(name: str, other: str) -> str:
    """Numele, cu diacriticele din cealaltă scriere: rândurile optice ale buletinului nu le au."""
    by = {_flat(w): w for w in re.findall(rf"{_L}+", acte._ro(other)) if _flat(w) != w.lower()}
    return _nice(re.sub(rf"{_L}+", lambda m: by.get(m[0].lower(), m[0]), name)) if by else name


def fill(people: list, cards: list) -> dict:
    """Persoanele cu ce lipsea luat din acte. „manual”: câmpurile scrise sau șterse de om, care nu se ating niciodată."""
    sure, maybe = match(people, cards)
    out, odd = [], {}
    for i, p in enumerate(people):
        if c := sure.get(i):
            mine = set(p.get("manual") or [])
            split = p.get("sursa") == "extras" and not mine & {"familie", "prenume"} and c.get("familie") and c.get("prenume")      # extrasul nu spune unde se termină numele de familie
            home = all(not p.get(k) or not c.get(k) or _words(str(p[k])) == _words(c[k]) for k in ADDRESS)                           # nu se amestecă două adrese
            new = {k: c[k] for k in FIELDS if c.get(k) and not p.get(k) and k not in mine and k != "tip_strada" and (home or k not in ADDRESS)}
            if "strada" in new and "tip_strada" not in mine:      # felul arterei vine împreună cu strada, peste „Strada” pusă implicit
                new["tip_strada"] = c.get("tip_strada") or "STR"
            if cut(p, c) and "nrci" not in mine:                  # în cerere și în declarație se scrie numărul întreg
                new["nrci"] = c["nrci"]
            p = {**p, **new}
            if split and _words(f"{p.get('familie')} {p.get('prenume')}") <= _words(f"{c['familie']} {c['prenume']}"):
                was = f"{p.get('nume') or ''} {p.get('familie') or ''} {p.get('prenume') or ''}"
                p["familie"], p["prenume"] = _spelt(c["familie"], was), _spelt(c["prenume"], was)
                p["nume"] = f"{p['familie']} {p['prenume']}".upper()
            if c.get("familie") and c.get("prenume") and (_words(p.get("familie") or "") != _words(c["familie"]) or _words(p.get("prenume") or "") != _words(c["prenume"])):
                odd.setdefault(c["nume"], []).append("numele și prenumele")
            for x in differences(p, c):
                odd.setdefault(c["nume"], []).extend(k for k in x if k != "numele")
        out.append(p)
    used = {c["nume"] for c in sure.values()}
    return {"persoane": out, "libere": [c["nume"] for n, c in enumerate(cards) if c["nume"] not in used and n not in maybe and c.get("stare") != "scanat"],
            "neclare": {cards[n]["nume"]: who for n, who in maybe.items() if cards[n].get("stare") != "scanat"}, "diferente": {k: v for k, v in odd.items() if v}}
