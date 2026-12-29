"""Valorile clădirilor din certificatul fiscal: ce e valoare, ce e total și ce nu e sigur.

Regula: mai bine lipsește o valoare și se spune de ce, decât să intre în CP una greșită. Un număr se ia întreg sau deloc.
Toate funcțiile primesc textul fără diacritice și cu litere mici (acte._mend(acte._flat(...))).
"""
import re

_GAP = "[ \u00a0\u2007\u2009\u202f]"                              # spațiile cu care se despart miile
# „12 345,67”, „12.345,67”, „12345.67”, „12.345”; „12,345”, „12,345.67” și „1000.500” se pot citi în două feluri, deci nu se iau
AMOUNT = rf"(?:\d{{1,3}}(?:{_GAP}\d{{3}})+(?:[.,]\d{{1,2}})?|\d{{1,3}}(?:\.\d{{3}})+(?:,\d{{1,2}})?|\d+(?:[.,]\d{{1,2}})?)(?!\d|[.,]\d|{_GAP}\d)"
_LEI = r"(?:lei|ron)\b"
_LABEL = re.compile(rf"""(?P<before>[^\n|:;]{{0,40}})\b(?P<word>valoare|valoarea|valori|valorile)\s+(?P<sum>totala\s+|totale\s+)?(?:de\s+)?
    imp(?:unere|ozitare|ozabil[ae]|\.|\b)\.?(?:\s+totala)?\s*(?:a\s+|ale\s+|al\s+|pentru\s+)?(?P<what>[a-z]+)?(?:\s*\(?\s*{_LEI}\s*\)?)?""", re.X)
_VALUE = re.compile(rf"(?:\s*[:=]\s*|[ \t]*\|?[ \t]*)(?P<n>{AMOUNT})(?!(?!{_LEI})[a-z])(?![ \t]*\|[ \t]*\d)(?!\s*(?:mp|m2)\b)(?!\s*(?:{_LEI})?\s*[;,+/][ \t]*\d)(?![ \t]*{_LEI}[ \t]+\d)")
_OTHER = re.compile(r"teren|mijlo|auto|vehicul|utilaj|remorc|nav")

# modelul ITL 011: fiecare clădire e un rând „Impozit cladiri DETALII: … An cladire: 2020, … TOTAL valoarea impozabila: 1.000,00 lei”
_ENTRY = re.compile(r"\bimpozit\s+(?:pe\s+)?cladiri\s+detalii\b|\b(?:cladiri|terenuri|teren|mijloace\w*|alte\s+taxe|impozit)\b[^\n:]{0,40}(?:din\s+care|detalii)|\balte\s+taxe\b")
_NUMBER = re.compile(rf"(?<![\w.,/-])({AMOUNT})(?![\w/-]|\s*(?:mp|m2)\b)")
_NOT_MONEY = re.compile(r"\b(?:nr|numar|numarul|art|alin|legea|lege|an|anul|cod|cui|cif|tel|telefon|fax|lot|parcela|din|data)\W*$")       # ce urmează nu e o sumă
_BUILDING = re.compile(r"\b(?:c\s?\d{1,2}\b|(?:cladir\w*|constructi\w*|corp\w*)\s*(?:nr\.?\s*)?c?\s?\d{1,2}\b)")

CHECK = " Verifică tu certificatul."
UNCLEAR = "Certificatul are o rubrică de valoare din care nu am putut lua sigur suma." + CHECK


def money(s: str) -> str:
    """„2.000,50”, „2 000,50”, „2000.50” și „2000,5” sunt aceeași sumă."""
    m = re.fullmatch(r"(.*?)(?:[.,](\d{1,2}))?", s.strip())
    return (re.sub(r"\D", "", m[1]).lstrip("0") or "0") + "." + (m[2] or "").ljust(2, "0")


def _cents(s: str) -> int:
    return int(money(s).replace(".", ""))


def parse(low: str) -> tuple:
    """(valorile clădirilor, totalurile, dacă a rămas o rubrică fără sumă sigură, textul rămas)."""
    ones, totals, odd, rest, at, heads = [], [], False, [], 0, [*_ENTRY.finditer(low)]
    for m in _LABEL.finditer(low):
        what = m["what"] or ""
        if _OTHER.match(what):
            continue
        end, ours = m.end(), what.startswith("cladir")
        head = next((h[0] for h in reversed(heads) if h.end() <= m.start("word")), "")
        one = not what and "total" in m[0] and bool(re.match(r"impozit\s+(?:pe\s+)?cladiri", head))
        v = _VALUE.match(low, end)
        if v and (ours or one):
            total = "total" in m[0] and not one                               # „total valoare…”, „valoare totală…”, „subtotal…”
            (totals if total else ones).append(re.sub(_GAP, " ", v["n"]))
            rest.append(low[at:m.start("word")])
            at = v.end()
        elif m["word"] in ("valoare", "valori") or re.match(r"\s*[:=|]?\s*\d", low[end:end + 6]):
            odd = True
    return ones, totals, odd, "\n".join([*rest, low[at:]])


def _pick(ones: list, totals: list) -> list:
    """Variantele de valori care dau totalul: fiecare o dată (o valoare repetată e aceeași, scrisă de două ori) sau toate."""
    by: dict = {}
    for v in ones:
        by.setdefault(money(v), v)
    want = {sum(map(_cents, totals)), sum({_cents(v) for v in totals})}
    biggest = max(map(_cents, totals))
    if sum(map(_cents, totals)) == 2 * biggest and len(totals) > 2:      # subtotaluri și totalul lor
        want.add(biggest)
    fits = []
    for l in (list(by.values()), ones):
        if any(abs(sum(map(_cents, l)) - t) <= 5 for t in want) and l not in fits:
            fits.append(l)
    return fits


def read(low: str) -> tuple:
    """(valorile clădirilor, de ce nu sunt sigure). Două clădiri cu aceeași valoare apar de două ori doar dacă totalul o arată."""
    ones, totals, odd, _ = parse(low)
    by: dict = {}
    for v in ones:
        by.setdefault(money(v), v)
    alone = list(by.values())
    if totals:
        if not ones:
            return [], "Certificatul are totalul, dar nu și valoarea fiecărei clădiri." + CHECK
        fits = _pick(ones, totals)
        if not fits:
            got, want = (sum(map(_cents, x)) / 100 for x in (alone, totals))
            return alone, f"Valorile clădirilor găsite dau {got:.2f}, iar totalul din certificat e {want:.2f}." + CHECK
        if len(fits) > 1:
            return alone, "Din totalurile certificatului nu reiese dacă aceeași valoare e a unei clădiri sau a mai multora." + CHECK
        alone = fits[0]
    return alone, UNCLEAR if odd else ""


def confirmed(low: str) -> bool:
    """Totalul e scris în certificat și îl dau exact valorile găsite."""
    return bool(parse(low)[1]) and not read(low)[1]


def add_picture(base: str, low_base: str, low: str) -> tuple:
    """(textul digital al paginii plus ce s-a citit din imaginea ei, de ce nu e sigur)."""
    if not low.strip():
        return base, "Modelul nu a văzut text într-o imagine din pagină. Dacă nu e doar o semnătură sau o poză, verifică tu certificatul."
    ones, totals, odd, rest = parse(low)
    had = {money(v) for v in parse(low_base)[1]}
    text = base + "".join(f"\nValoare impunere cladire: {v}" for v in ones) + "".join(f"\nTotal valoare imp. cladire: {v}" for v in totals if money(v) not in had)

    def sums(t):
        for m in _NUMBER.finditer(t):
            if not _NOT_MONEY.search(t[max(0, m.start() - 14):m.start()]):
                yield m[1]
    table = bool(_BUILDING.search(rest))                          # un tabel cu clădiri: orice sumă din el contează, oricât de mică
    known = set() if table else {money(v) for v in [*sums(low_base), *ones, *totals]}
    low_limit = 0 if table or re.search(rf"\b(?:total|valoare|impozit\w*|{_LEI})", rest) else 10000      # altfel, de la 100 lei în sus: nu ore
    loose = [v for v in sums(_BUILDING.sub(" ", rest)) if _cents(v) >= low_limit and money(v) not in known]
    if loose or odd:
        return text, "Într-o imagine din pagină apar valori pe care nu le-am putut lega sigur de o clădire" + (f" ({', '.join(loose[:5])})" if loose else "") + "." + CHECK
    return text, ""


def buildings(low: str) -> list:
    """Clădirile din rândurile „Impozit cladiri DETALII”: [{an, mp, val}], doar cele cu o singură valoare."""
    heads, out = [*_ENTRY.finditer(low)], []
    for h, nxt in zip(heads, [*heads[1:], None]):
        if not re.match(r"impozit\s+(?:pe\s+)?cladiri", h[0]):
            continue
        part = low[h.start():nxt.start() if nxt else None]
        vals = parse(part)[0]
        an, mp = re.search(r"\ban\s+(?:cladire|anexa)\W{0,3}((?:19|20)\d\d)\b", part), re.search(r"desfasurata\s*(?:\(\s*total\s*\))?\W{0,3}(\d+(?:[.,]\d{1,2})?)\b", part)
        if len(vals) == 1:
            out.append({"an": an[1] if an else "", "mp": float(mp[1].replace(",", ".")) if mp else None, "val": vals[0]})
    return out


def linked(blds: list, acts: list) -> dict:
    """{numărul construcției: clădirea din certificat}, când o leagă de una singură din plan, și invers, anul și suprafața împreună sau, dacă nu ajung, doar una din ele."""
    said = {(c["an"], c["mp"], money(c["val"])): c for a in acts for c in a.get("cladiri") or []}

    def fits(b, c, both):
        years = set(re.findall(r"\b(?:19|20)\d\d\b", str(b.get("mentiuni") or "")))
        same = c["mp"] is not None and abs(c["mp"] - float(b.get("mp") or 0)) <= 0.5
        return (c["an"] in years and (same or not both)) if c["an"] and years else same
    out: dict = {}
    for both in (True, False):                                    # două anexe din același an se deosebesc după suprafață
        links = [(b["nr"], k) for b in blds for k, c in said.items() if b["nr"] not in out and k not in out.values() and fits(b, c, both)]
        out |= {n: k for n, k in links if sum(x == n for x, _ in links) == 1 and sum(y == k for _, y in links) == 1}
    return {n: said[k] for n, k in out.items()}


def assign(blds: list, acts: list) -> dict:
    """{numărul construcției: valoarea de impozitare}."""
    return {n: c["val"] for n, c in linked(blds, acts).items()}


def single(acts: list) -> str:
    """Valoarea, când certificatele au exact una; două valori, chiar egale, înseamnă două clădiri."""
    lists = [l for a in acts if (l := a.get("impozit") or [])]
    return lists[0][0] if lists and all(len(l) == 1 and money(l[0]) == money(lists[0][0]) for l in lists) else ""
