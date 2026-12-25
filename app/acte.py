"""Felul și emitentul actelor din Dosar, citite din textul lor.

Se completează doar ce scrie limpede în act. Când sunt mai multe variante sau niciuna, câmpul rămâne gol și îl trece omul.
"""
import base64
import io
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from . import localitati

NAME = re.compile(r"(\d+)-(\d\d)(\d\d)(\d{4})\.pdf", re.I)       # „număr-ZZLLAAAA.pdf”
PAGES, TEXT_PAGES, PAGE_BYTES = 20, 60, 4 * 1024 ** 2          # pagini scanate, respectiv cu text, la un act
FISCAL = "Certificat de atestare fiscală"
_S = r"[\s\W_]+"
# titlul actului, căutat la început de rând, fără diacritice; câștigă primul din pagină
FEL = (
    ("Extras de carte funciară pentru informare", rf"extras{_S}de{_S}carte{_S}funciara"),
    ("Certificat de atestare a edificării construcției", rf"certificat{_S}(?:de{_S}atestare{_S}a{_S}edificarii|de{_S}atestare{_S}a{_S}extinderii|privind{_S}edificarea)"),
    ("Certificat de atestare fiscală", rf"certificat{_S}de{_S}atestare{_S}fiscala"),
    ("Certificat de performanță energetică", rf"certificat(?:ul)?{_S}de{_S}performanta{_S}energetica"),
    ("Certificat de nomenclatură stradală", rf"certificat{_S}(?:de{_S}nomenclat(?:ura|or){_S}stradal|privind{_S}nomenclat)"),
    ("Adeverință cu nomenclator stradal", rf"adeverinta{_S}(?:\w+{_S}){{0,3}}nomenclat"),
    ("Certificat de urbanism", rf"certificat{_S}de{_S}urbanism"),
    ("Certificat de moștenitor", rf"certificat{_S}de{_S}mostenitor"),
    ("Certificat de grefă", rf"certificat{_S}de{_S}grefa"),
    ("Proces verbal de recepție la terminarea lucrărilor", rf"proces{_S}verbal{_S}de{_S}receptie(?:{_S}la{_S}terminarea?)?"),
    ("Autorizație de construire", rf"autorizatie{_S}de{_S}construire"),
    ("Autorizație de desființare", rf"autorizatie{_S}de{_S}desfiintare"),
    ("Act de constatare", rf"act{_S}de{_S}constatare"),
    ("Poliță de asigurare obligatorie", rf"(?:polita{_S}de{_S}asigurare{_S}obligatorie|asigurarea{_S}obligatorie{_S}a{_S}locuinte(?:i|lor))"),
    ("Contract de vânzare", rf"contract{_S}de{_S}vanzare"),
    ("Contract de donație", rf"contract{_S}de{_S}donatie"),
    ("Act de partaj", rf"(?:act|contract){_S}de{_S}partaj"),
    ("Titlu de proprietate", rf"titlu{_S}de{_S}proprietate"),
    ("Hotărâre judecătorească", rf"(?:sentinta{_S}civila|decizi[ea]{_S}civila|hotarare{_S}judecatoreasca)"),
    ("Declarație notarială", r"declaratie\b"),
)
PRIMARIE = {"Certificat de atestare a edificării construcției", "Certificat de atestare fiscală", "Certificat de nomenclatură stradală", "Adeverință cu nomenclator stradal", "Certificat de urbanism",
            "Proces verbal de recepție la terminarea lucrărilor", "Autorizație de construire", "Autorizație de desființare"}
NOTAR = {"Certificat de moștenitor", "Contract de vânzare", "Contract de donație", "Act de partaj", "Declarație notarială"}
INSTANTA = {"Hotărâre judecătorească", "Certificat de grefă"}
_W = r"[A-ZĂÂÎȘȚ][A-Za-zĂÂÎȘȚăâîșț]+"                            # cuvânt cu literă mare


def _ro(s: str) -> str:
    return unicodedata.normalize("NFC", str(s)).translate(str.maketrans("şţŞŢ", "șțȘȚ"))


def _flat(s: str) -> str:
    """Fără diacritice și cu litere mici, dar cu aceeași lungime, ca pozițiile să rămână valabile."""
    return "".join((unicodedata.normalize("NFD", c)[0].lower() or c)[:1] for c in s)


# cuvintele din titluri și din rubricile după care se recunosc actele; „dotație” și „contact” sunt cuvinte bune, deși seamănă
WORDS = frozenset("""funciara certificat atestare edificarii edificarea extinderii privind fiscala performanta energetica nomenclatura nomenclator stradala urbanism mostenitor
    receptie terminarea autorizatie construire desfiintare constatare asigurare asigurarea obligatorie locuintei locuintelor locuinta contract vanzare donatie proprietate sentinta decizia
    hotarare judecatoreasca declaratie notariala adeverinta impotriva dezastrelor asigurat asigurata contractant perioada perioade valabilitate acoperite riscuri valoare impunere impozitare impozabila cladire cladirii""".split())
_FINE = WORDS | {"dotatie", "contact"}


@lru_cache(maxsize=4096)
def _word(w: str) -> str:
    """Cuvântul din titluri pe care modelul l-a scris cu o literă greșită („locuitei”); altfel rămâne cum e.

    Începutul și ultimele două litere trebuie să fie aceleași: „autorizația de construire” dintr-o frază nu devine titlul „autorizație de construire”.
    """
    if len(w) < 6 or w in _FINE:
        return w
    near = []
    for x in WORDS:
        if len(x) < 7 or x[0] != w[0] or x[-2:] != w[-2:] or abs(len(x) - len(w)) > 2:
            continue
        row = list(range(len(x) + 1))                             # distanța de editare
        for i, a in enumerate(w, 1):
            old, row = row, [i] + [0] * len(x)
            for j, b in enumerate(x, 1):
                row[j] = min(old[j] + 1, row[j - 1] + 1, old[j - 1] + (a != b))
        if row[-1] <= (2 if len(x) > 10 else 1):
            near.append(x)
    return near[0] if len(near) == 1 else w


def _mend(flat: str) -> str:
    """Textul din _flat, cu greșelile de o literă ale modelului îndreptate în cuvintele din titluri. Doar pentru recunoaștere, nu se afișează."""
    return re.sub(r"[a-z]{6,}", lambda m: _word(m[0]), flat)


def _title(s: str) -> str:
    return " ".join(w.lower() if w.lower() in ("de", "din", "și", "a", "al", "la") and i else w[:1].upper() + w[1:].lower() for i, w in enumerate(s.split()))


POLITA = "Poliță de asigurare obligatorie"
_FIRM = r"([^\n|:;]{4,80}?)\s*[,.]?\s*\b(S\.?\s?A|S\.?\s?R\.?\s?L)\b"
_BY = rf"(?im)(?:^\W*prin\s*:?|\bprin\s*:)[\s|]*{_FIRM}"            # „prin: Broker S.A.”: în CP emitentul poliței e întotdeauna brokerul, nu PAID
_LABELS = (r"\basigurat\s*:", r"\bcontractant\s*:", r"perioad[ae] de valabilitate", r"suma asigurata", r"prim[ae] de asigurare", r"locuinta asigurata", r"tip locuinta", r"riscuri acoperite")


def _letter(t: str) -> bool:
    """O cerere sau o adresă despre poliță, chiar dacă îi repetă titlul și rubricile."""
    return bool(re.search(r"(?m)^\W*(?:cerere|solicitare|notificare|informare|raspuns|catre|subsemnat|adresa\s+(?:catre|de\s+(?:raspuns|inaintare)))", t[:800]))


def _policy(t: str) -> bool:
    """Polița al cărei titlu nu e la început de rând. Antetul și legea apar și într-o adresă despre poliță, deci se cer și rubricile ei."""
    head, title = t[:800], next(rx for name, rx in FEL if name == POLITA)
    ours = re.search(rf"pool{_S}ul{_S}de{_S}asigurare{_S}impotriva{_S}dezastrelor", head) and re.search(r"260\s*/\s*2008", t)
    if sum(bool(re.search(x, t)) for x in _LABELS) >= 3:
        return bool(ours or re.search(title, head))
    return bool(re.search(_BY, t) and (re.search(rf"[—–:-]\s*{title}", head) or ours and re.search(title, head)))


def kind(first: str) -> str:
    t, best = re.sub(r"[ \t]*\|[ \t]*", "\n", _mend(_flat(first))), None        # într-un tabel, titlul poate începe o celulă, nu un rând
    if re.search(FEL[0][1], t[:800]):
        return FEL[0][0]
    for name, rx in FEL:
        m = re.search(rf"(?m)^[^\w\n]*{rx}", t)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), name)
    if (best is None and _policy(t)) or best and best[1] == POLITA:
        return "" if _letter(t) else POLITA
    if best and best[1] == "Declarație notarială" and not re.search(r"notar", t):
        return ""
    return best[1] if best else ""


@lru_cache(maxsize=1)
def _units() -> set:
    return {_flat(x[1]).replace("-", " ") for x in localitati._all()}


def _one(found: list) -> str:
    """Varianta găsită, dacă e una singură; dintre scrierile aceluiași nume, cea cu diacritice."""
    by: dict = {}
    for f in found:
        by.setdefault(re.sub(r"[^a-z0-9]+", " ", _flat(f)).strip(), []).append(f)
    return max(next(iter(by.values())), key=lambda f: sum(ord(c) > 127 for c in f)) if len(by) == 1 else ""


def _town(t: str) -> str:
    def found(s):
        out = []
        for m in re.finditer(r"(?i)\bprim[ăa]ri(?:a|ei|e)\b[ \t]+(?:(?:comunei|comuna|orașului|orasului|municipiului|loc\.?|localității|localitatii)[ \t]+)?([^\n,;:()]{3,60})", s):
            words = re.findall(r"[^\W\d_]+", m[1])[:4]
            if n := next((n for n in range(len(words), 0, -1) if _flat(" ".join(words[:n])) in _units()), 0):
                out.append(_title(" ".join(words[:n])))
        return out
    head = "\n".join(t.splitlines()[:15])
    return _one(found(head)) or _one(found(t))


def _notary(t: str) -> str:
    rx = rf"(?i:birou(?:l|lui)?\s+individual\s+notarial|b\.\s?i\.\s?n\.)[ \t:„\"]*({_W}(?:[ \t]*-?[ \t]*{_W}){{1,4}})"
    every = [_title(re.sub(r"\s*-\s*", " ", m[1])) for m in re.finditer(rx, t)]
    own = [_title(re.sub(r"\s*-\s*", " ", m[1])) for m in re.finditer(r"(?m)^[^\w\n]*" + rx, t)]
    who = _one(own) or _one(every)
    if who:
        return "B.I.N. " + who
    rx = rf"(?i:societate(?:a|ii|ății)?\s+profesional[ăa]\s+notarial[ăa]|s\.\s?p\.\s?n\.)[ \t:„\"]*({_W}(?:[ \t]*-?[ \t]*{_W}){{0,4}})"
    who = _one([_title(m[1]) for m in re.finditer(rx, t)])
    return "S.P.N. " + who if who else ""


def _engineer(t: str) -> str:
    """„Ing. Nume Prenume”, din semnătură."""
    return _one([m[1] + " " + _title(" ".join(re.findall(_W, m[2]))) for m in re.finditer(rf"\b((?:Dr\.\s?)?(?:Ing|Arh)\.)[ \t]*({_W}(?:[ \t|_\-.]+{_W}){{1,3}})", t)])


def issuer(fel: str, t: str) -> str:
    flat = _flat(t)
    if fel in PRIMARIE:
        if fel == "Certificat de atestare fiscală" and re.search(r"(serviciul|directia)[^\n]{0,40}(impozite|taxe|fiscal)", flat):
            return ""                                             # emis de serviciul de taxe al orașului, cu numele lui
        if m := re.search(rf"(?m)^\W*(?i:consiliul\s+jude[țt]ean)\s+({_W}(?:[ -]{_W})?)", "\n".join(t.splitlines()[:15])):
            return "Consiliul Județean " + _title(m[1])
        return f"Primăria Loc. {x}" if (x := _town(t)) else ""
    if fel in NOTAR:
        return _notary(t)
    if fel in INSTANTA:
        return _one([_title(m[0]) for m in re.finditer(rf"\b(?i:judec[ăa]toria|tribunalul|curtea\s+de\s+apel)[ \t]+{_W}", "\n".join(t.splitlines()[:20]))])
    if fel in ("Act de constatare", "Certificat de performanță energetică"):
        return _engineer(t)
    if fel == POLITA:                                             # brokerul, niciodată PAID; doi intermediari diferiți: alege omul
        found = [*re.finditer(_BY, t), *re.finditer(rf"(?i)\bdistribuit[ăa]?\s+de\s+{_FIRM}\s*\.?\s*prin\b", t)]
        return _one([_title(m[1].strip(" .,–-")) + (" S.A." if "A" in m[2].upper() else " S.R.L.") for m in found if not re.search(r"pool\W*ul|dezastre|\bpaid\b", _flat(m[1]))])
    if fel.startswith("Extras"):
        m = re.search(r"(?i)biroul\s+de\s+cadastru\s+[șs]i\s+publicitate\s+imobiliar[ăa]\s+([^\n]{3,40})", t)
        return "B.C.P.I. " + _title(m[1].strip()) if m else ""
    return ""


# rubrica și variantele ei; suma e după două puncte sau pe același rând, nu în tabelul de dedesubt
_WORTH = r"valoare\s+(?:de\s+)?(?:impunere|impozitare|impozabila)"
_TAX = _WORTH + r"\s+(?:a\s+)?cladir(?:e|ii)(?:\s*\(?(?:lei|ron)\)?)?(?:\s*[:=]\s*|[ \t]*\|?[ \t]*)(\d[\d.,]*\d)(?![\d.,]*(?:[ \t]*\|[ \t]*\d|[a-z]))"
_TOTAL = r"total\s+valoare\s+imp\w*\.?\s+cladir\w*\s*:?\s*(\d[\d.,]*\d)"


def _money(s: str) -> str:
    """„2.000,50”, „2000.50” și „2000,5” sunt aceeași sumă."""
    m = re.fullmatch(r"(.*?)(?:[.,](\d{1,2}))?", s)
    return (re.sub(r"\D", "", m[1]).lstrip("0") or "0") + "." + (m[2] or "").ljust(2, "0")


def tax_values(fel: str, t: str) -> list:
    """Valorile de impunere ale clădirilor din certificatul fiscal."""
    if fel != FISCAL:
        return []
    by: dict = {}
    for v in re.findall(_TAX, _mend(_flat(t))):
        by.setdefault(_money(v), v)
    return list(by.values())[:20]


def _sums(t: str) -> tuple:
    """(suma valorilor găsite, suma totalurilor scrise în certificat sau None). O valoare repetată poate fi a două clădiri sau aceeași scrisă de două ori: contează varianta care dă totalul."""
    low = _mend(_flat(t))
    totals = [float(_money(v)) for v in re.findall(_TOTAL, low)]
    vals, total = [_money(v) for v in re.findall(_TAX, low)], sum(totals) if totals else None
    return min((sum(map(float, vals)), sum(map(float, set(vals)))), key=lambda x: abs(x - (total or 0)) if totals else 0), total


def doubt(fel: str, t: str) -> str:
    """De ce s-ar putea să lipsească o valoare din certificatul fiscal; gol dacă nu e niciun semn."""
    if fel != FISCAL:
        return ""
    got, total = _sums(t)
    if total is not None and abs(got - total) > 0.05:
        return f"Valorile clădirilor găsite dau {got:.2f}, iar totalul din certificat e {total:.2f}. Verifică tu certificatul."
    low = re.sub(_TAX, " ", _mend(_flat(t)))
    if re.search(_WORTH + r"(?!\s+(?:a\s+)?(?:pentru\s+)?(?:teren|mijloc|auto|vehicul))", low):
        return "Certificatul are o rubrică de valoare din care nu am putut lua sigur suma. Verifică tu certificatul."
    return ""


_NUMBER = r"(?<![\w.,/-])(\d{1,3}(?:[. ]\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)(?![\w/-]|[.,]\d|\s*(?:mp|m2|m²)\b)"
_NOT_MONEY = r"\b(?:nr|numar|art|alin|legea|lege|anul|cod|cui|cif|tel|telefon|fax|lot|parcela|din|data)\W*$"       # ce urmează nu e o sumă


def _with_picture(base: str, said: str) -> tuple:
    """(textul paginii cu valorile din imaginea ei, de ce nu e sigur). Textul digital rămâne cum e: citirea unei imagini îl poate doar strica."""
    if not said.strip():
        return base, "Modelul nu a văzut text într-o imagine din pagină. Dacă nu e doar o semnătură sau o poză, verifică tu certificatul."
    low = _mend(_flat(said))
    found, had = re.findall(_TAX, low), {_money(v) for v in re.findall(_TAX, _mend(_flat(base)))}
    own = {_money(v) for v in [*re.findall(r"\d[\d.,]*\d", base), *found]}
    text = base + "".join(f"\nValoare impunere cladire: {v}" for v in found if _money(v) not in had)
    rest = re.sub(_TAX, " ", low)
    loose = [m[1] for m in re.finditer(_NUMBER, rest) if float(_money(m[1])) >= 100 and _money(m[1]) not in own and not re.search(_NOT_MONEY, rest[max(0, m.start() - 14):m.start()])]
    if loose or re.search(_WORTH, rest):
        return text, "Într-o imagine din pagină apar valori pe care nu le-am putut lega sigur de o clădire" + (f" ({', '.join(loose[:5])})" if loose else "") + ". Verifică tu certificatul."
    return text, ""


def _telling(page) -> tuple | None:
    """Chenarul imaginilor care pot avea text, într-o pagină cu text digital.

    Mărimea singură nu spune nimic: un tabel poate avea 3 cm. Decorative sunt doar stemele și siglele de cel mult 2,3 cm din antet sau subsol, liniile și punctele.
    """
    import pypdfium2
    w, h = page.get_size()
    _, low, _, _ = page.get_bbox()
    turned, boxes = page.get_rotation() != 0, []
    for o in page.get_objects(filter=[pypdfium2.raw.FPDF_PAGEOBJ_IMAGE], max_depth=15):
        l, b, r, t = o.get_bounds()
        spots, form = [(l, b), (l, t), (r, b), (r, t)], o.container
        while form is not None:                                   # în interiorul altui obiect, poziția e față de acela
            m = form.get_matrix()
            spots, form = [m.on_point(*p) for p in spots], form.container
        x, y = [p[0] for p in spots], [p[1] for p in spots]
        boxes.append((min(x), min(y), max(x), max(y)))

    def plain(b):
        size = max(b[2] - b[0], b[3] - b[1])
        return size < 15 or size <= 65 and not turned and (b[1] >= low + 0.85 * h or b[3] <= low + 0.08 * h)
    big = [b for b in boxes if not plain(b)]
    if not big and sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes) >= 0.04 * w * h:       # un tabel tăiat în fâșii mărunte
        big = boxes
    if not big:
        return None
    box = min(b[0] for b in big), min(b[1] for b in big), max(b[2] for b in big), max(b[3] for b in big)
    return box if min(box[2] - box[0], box[3] - box[1]) >= 5 else None      # o linie


def _shot(page, box: tuple | None = None) -> str:
    """Pagina ca imagine pentru model; cu chenar, doar partea aceea."""
    from . import doctext
    w, h = page.get_size()
    left, low, _, top = page.get_bbox()
    if box and not page.get_rotation():
        x0, y0, x1, y1 = max(0, box[0] - left - 6), max(0, top - box[3] - 6), min(w, box[2] - left + 6), min(h, top - box[1] + 6)
        if x1 - x0 > 5 and y1 - y0 > 5:
            k = max(0.3, min(4.0, doctext.OCR_PX / max(x1 - x0, y1 - y0)))
            pic = page.render(scale=k).to_pil()
            return base64.b64encode(doctext._jpeg(pic.crop((int(x0 * k), int(y0 * k), int(x1 * k), int(y1 * k))))).decode()
    return base64.b64encode(doctext._jpeg(page.render(scale=max(0.3, min(4.0, doctext.OCR_PX / max(w, h, 1)))).to_pil())).decode()


def fill(lines: list, acts: list, unify: bool = False) -> list:
    """Trece felul și emitentul în rândurile „Act nr. X din Y”. Ce e completat deja nu se schimbă; cu unify (rânduri neatinse de om) emitentul are peste tot aceeași scriere."""
    good: dict = {}
    for a in acts:                                                # „Rasnov” dintr-un act, „Râșnov” din altul: rămâne scrierea cu diacritice
        if e := a.get("emitent"):
            k = _flat(e)
            good[k] = max(good.get(k, e), e, key=lambda x: sum(ord(c) > 127 for c in x))
    by, out = {(a["nr"].lstrip("0"), a["data"]): a for a in acts}, []
    for x in lines:
        m = re.fullmatch(r"(.*?) nr\. (\S+) din ([\d.]+)(?: – (.+))?", x)
        a = by.get((m[2].lstrip("0"), m[3])) if m else None
        if a:
            fel = a["fel"] if a.get("fel") and m[1] in ("Act", "Act notarial") else m[1]
            own = _flat(a.get("emitent") or "")
            who = m[4] if m[4] and not (unify and _flat(m[4]) == own) else good.get(own, "")
            x = f"{fel} nr. {m[2]} din {m[3]}" + (f" – {who}" if who else "")
        out.append(x)
    return out


def recognise(pages: list) -> dict:
    """Din paginile actului, în ordinea lor; None = pagină necitită. Fără prima pagină nu se ghicește felul din celelalte."""
    first = next((p for p in pages if p is None or p.strip()), "")
    pages = [p for p in pages if p is not None]
    pages = [re.sub(r"\*{1,3}|</?[a-z][^<>\n]{0,60}>", lambda m: "" if m[0][0] == "*" else "|", _ro(p)) for p in pages if p.strip()]      # fără semnele de formatare puse de model
    if not pages:
        return {"fel": "", "emitent": "", "impozit": []}
    fel, t = "" if first is None else kind(pages[0]), "\n".join(pages)
    return {"fel": fel, "emitent": issuer(fel, t) if fel else "", "impozit": tax_values(fel, t)}


def read(path: Path, name: str) -> dict | None:
    """Un act din Dosar. Cele scanate se întorc ca imagini, de citit pe rând cu modelul de pe server."""
    import pypdfium2

    m = NAME.fullmatch(name)
    if not m:
        return None
    out = {"tip": "act", "nume": name, "nr": m[1], "data": f"{m[2]}.{m[3]}.{m[4]}", "fel": "", "emitent": "", "impozit": [], "stare": "citit", "omise": 0}
    pdf = pypdfium2.PdfDocument(path)
    try:
        n = len(pdf)

        def some(most):                                           # primele pagini și ultima, când sunt prea multe
            return list(range(n)) if n <= most else [*range(most - 1), n - 1]

        def text(i):
            """Textul paginii; None dacă e scanată și trebuie citită de model."""
            page = pdf[i]
            t = page.get_textpage().get_text_bounded()
            return t if len(t.strip()) > 80 or t.strip() and not any(o.type == pypdfium2.raw.FPDF_PAGEOBJ_IMAGE for o in page.get_objects(max_depth=3)) else None
        pages = some(TEXT_PAGES)
        texts = [text(i) for i in pages]
        r = recognise(texts)
        # În certificatul fiscal, valoarea unei clădiri poate fi într-un tabel lipit ca imagine peste o pagină cu text.
        boxes = {i: b for i, t in zip(pages, texts) if t is not None and (b := _telling(pdf[i]))} if r["fel"] == FISCAL or texts and texts[0] is None else {}
        if None not in texts and not boxes or r["fel"] and r["emitent"] and r["fel"] != FISCAL:
            out.update(r, omise=n - len(pages))
            if r["fel"] == FISCAL and out["omise"]:               # valoarea unei clădiri poate fi tocmai pe o pagină sărită
                out.update(stare="partial", impozit=[], motiv=f"Actul are {n} pagini și am citit doar {len(pages)}. Verifică tu valorile.")
            elif why := doubt(r["fel"], "\n".join(texts)) if None not in texts else "":
                out.update(stare="partial", impozit=[], motiv=why)
            return out
        by, pages = dict(zip(pages, texts)), some(PAGES)
        texts = [None if by[i] is None else by[i][:20000] for i in pages]
        pics = [_shot(pdf[i], boxes.get(i)) if t is None or i in boxes else None for i, t in zip(pages, texts)]
        return {**out, **recognise(texts), "impozit": [], "stare": "scanat", "pagini": pics, "texte": texts, "omise": n - len(pages),
                "mixte": [k for k, i in enumerate(pages) if i in boxes], "baze": [t if i in boxes else None for i, t in zip(pages, texts)]}
    finally:
        pdf.close()


def _picture(image: str, prompt: str) -> tuple:
    from PIL import Image

    from . import doctext, ollama
    model = doctext.ocr_model()
    if not model:
        raise ollama.OllamaError("Pe server nu e descărcat modelul care citește scanările. Completează de mână.")
    try:
        raw = base64.b64decode(image, validate=True)
        if len(raw) > PAGE_BYTES:
            raise ValueError
        with Image.open(io.BytesIO(raw)) as pic:
            if pic.format != "JPEG" or max(pic.size) > 5000:
                raise ValueError
            pic.load()
            return doctext.ocr_page(pic, model, prompt)
    except doctext.NoText:
        raise
    except (ValueError, OSError):
        raise ValueError("Pagina scanată nu poate fi citită.") from None


def one_page(image: str, before: list, at: int | None = None, prompt: str = "") -> tuple:
    """(paginile actului, cu cea citită acum la locul ei; ce se întoarce în pagină). O pagină din care modelul nu scoate nimic nu oprește citirea celorlalte."""
    from . import doctext
    text, why, full = None, "", True
    try:
        text, full = _picture(image, prompt)
    except doctext.NoText as e:
        why = str(e)
    at = len(before) if at is None else at
    pages = [*before, *[None] * (at - len(before))]
    pages[at:at + 1] = [text]
    return pages, {"text": (text or "")[:20000], "necitit": why, "partial": not full}


def ocr(image: str, before: list, at: int | None = None, base: str = "") -> dict:
    """Încă o pagină scanată; la fiecare pagină se încearcă din nou felul și emitentul.

    „base” e textul digital al paginii, când se citește doar imaginea din ea. „indoiala” privește tot certificatul, deci contează abia după ultima pagină.
    """
    pages, r = one_page(image, before, at)
    odd, at = "", len(before) if at is None else at
    if base:
        pages[at], odd = _with_picture(base, r["text"])
    got, text = recognise(pages), "\n".join(p for p in pages if p)
    if base:
        if not got["emitent"] and r["text"]:                      # emitentul poate fi tocmai în imagine
            got["emitent"] = recognise([*pages[:at], pages[at] + "\n" + r["text"], *pages[at + 1:]])["emitent"]
        found, total = _sums(text)
        if not r["text"].strip() and not r["necitit"] and total is not None and abs(found - total) <= 0.05:
            odd = ""                                              # imaginea fără text nu ascunde nimic: valorile dau totalul
        r = {**r, "text": pages[at][:20000], "partial": r["partial"] or bool(odd) and not r["necitit"]}
    return {**got, **r, "motiv": odd, "indoiala": doubt(got["fel"], text)}
