"""Felul și emitentul actelor din Dosar, citite din textul lor.

Se completează doar ce scrie limpede în act. Când sunt mai multe variante sau niciuna, câmpul rămâne gol și îl trece omul.
"""
import base64
import io
import re
import unicodedata
from datetime import date
from functools import lru_cache
from pathlib import Path

from . import fiscal, localitati

NAME = re.compile(r"(\d+)-(\d\d)(\d\d)(\d{4})\.pdf", re.I)       # „număr-ZZLLAAAA.pdf”
PLAN, PLAN_NR, NOTA = "Plan de situație vizat spre neschimbare", "Plan vizat", "Notă de respingere"      # planul vizat nu are număr: în CP se trece „Plan vizat”
PLAN_NAME = re.compile(r"plan\b[^/\d]*\bvizat\b\D*(\d\d)\D?(\d\d)\D?(\d{4})\.pdf", re.I)      # „Plan Vizat - ZZLLAAAA.pdf”
PAGES, TEXT_PAGES, PAGE_BYTES = 20, 60, 4 * 1024 ** 2          # pagini scanate, respectiv cu text, la un act
FISCAL = "Certificat de atestare fiscală"
EDIFICARE, EXPERTIZA, DECLARATIE = "Certificat de atestare a edificării construcției", "Raport de expertiză tehnică", "Declarație notarială"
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
    ("Raport de expertiză tehnică", rf"(?:(?:raport(?:ul)?|referat(?:ul)?){_S}(?:de{_S})?)?expertiza{_S}tehnica"),
    (NOTA, rf"(?:b{_S})?nota{_S}de{_S}respingere"),
    (PLAN, rf"plan{_S}de{_S}situatie"),
    ("Poliță de asigurare obligatorie", rf"(?:polita{_S}de{_S}asigurare{_S}obligatorie|asigurarea{_S}obligatorie{_S}a{_S}locuinte(?:i|lor))"),
    ("Contract de vânzare", rf"contract{_S}de{_S}vanzare"),
    ("Contract de donație", rf"contract{_S}de{_S}donatie"),
    ("Act de partaj", rf"(?:act|contract){_S}de{_S}partaj"),
    ("Titlu de proprietate", rf"titlu{_S}de{_S}proprietate"),
    ("Hotărâre judecătorească", rf"(?:sentinta{_S}civila|decizi[ea]{_S}civila|hotarare{_S}judecatoreasca)"),
    (DECLARATIE, r"declaratie\b"),
    ("H.C.L.", rf"hotarare(?:a)?\b(?!{_S}judecatoreasca)"),
    ("Adeverință", r"adeverinta\b"),
)
TITLU = {"H.C.L.", "Adeverință"}                                   # cuvinte obișnuite și în frazele altor acte: contează doar ca titlu
PRIMARIE = {"Certificat de atestare a edificării construcției", "Certificat de atestare fiscală", "Certificat de nomenclatură stradală", "Adeverință cu nomenclator stradal", "Certificat de urbanism",
            "Proces verbal de recepție la terminarea lucrărilor", "Autorizație de construire", "Autorizație de desființare", "H.C.L.", "Adeverință", PLAN}
NOTAR = {"Certificat de moștenitor", "Contract de vânzare", "Contract de donație", "Act de partaj", DECLARATIE}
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


def _heading(name: str, rx: str, t: str):
    """„HOTĂRÂREA CONSILIULUI LOCAL”, „ADEVERINȚĂ Nr. 5”: rândul e un titlu scurt din partea de sus, nu o frază care pomenește alt act."""
    head = t[:1500]
    if name == "H.C.L." and (re.search(r"\b(?:judecatori[ae]|tribunalul|curtea de apel|consiliul(?:ui)? judetean)\b", head[:800]) or not re.search(rf"consiliul(?:ui)?{_S}local", head)):
        return None
    for m in re.finditer(rf"(?m)^[^\w\n]*{rx}([^\n]*)$", head):
        if len(m[0].strip()) <= 70 and re.match(rf"(?:{_S})?(?:$|nr\b|din\b|privind\b|consiliului\b|\d)", m[1].strip()) and not m[0].rstrip().endswith(("," ,";")):
            return m
    return None


# ștampila de înregistrare, citită pe același rând cu titlul: „INTRARE Nr. 100 PROCES - VERBAL DE RECEPȚIE”
_STAMP = re.compile(r"(?m)^[^\n]{0,80}?\b(?:intrare|iesire)\b(?:[^\w\n]|_|\d|\b(?:intrare|iesire|nr|zi|ziua|luna|an|anul)\b)*")


def kind(first: str) -> str:
    t, best = re.sub(r"[ \t]*\|[ \t]*", "\n", _mend(_flat(first))), None        # într-un tabel, titlul poate începe o celulă, nu un rând
    t = _STAMP.sub("\n", t[:1500]) + t[1500:]
    if re.search(FEL[0][1], t[:800]):
        return FEL[0][0]
    for name, rx in FEL:
        m = _heading(name, rx, t) if name in TITLU else re.search(rf"(?m)^[^\w\n]*{rx}", t)
        if m and name == PLAN and "neschimbare" not in t:
            continue
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), name)
    if (best is None and _policy(t)) or best and best[1] == POLITA:
        return "" if _letter(t) else POLITA
    if best and best[1] == DECLARATIE and not re.search(r"notar", t):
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


def _council(t: str) -> str:
    """Localitatea din antetul „Consiliul Local (al Comunei) Tuzla”."""
    out = []
    for m in re.finditer(r"(?im)^\W*consiliul[ \t]+local(?:[ \t]+al)?[ \t\n]+(?:(?:comunei|orașului|orasului|municipiului)[ \t]+)?([^\n,;:()]{3,60})", "\n".join(t.splitlines()[:15])):
        words = re.findall(r"[^\W\d_]+", m[1])[:4]
        if n := next((n for n in range(len(words), 0, -1) if _flat(" ".join(words[:n])) in _units()), 0):
            out.append(_title(" ".join(words[:n])))
    return _one(out)


def _town(t: str, only_head: bool = False) -> str:
    def found(s):
        out = []
        for m in re.finditer(r"(?i)\bprim[ăa]ri(?:a|ei|e)\b[ \t]+(?:(?:comunei|comuna|com\.|orașului|orasului|municipiului|loc\.?|localității|localitatii)[ \t]+)?([^\n,;:()]{3,60})", s):
            words = re.findall(r"[^\W\d_]+", m[1])[:4]
            if n := next((n for n in range(len(words), 0, -1) if _flat(" ".join(words[:n])) in _units()), 0):
                out.append(_title(" ".join(words[:n])))
        return out
    head = t.splitlines()[:15]
    if only_head:                                                 # antetul: rândul începe cu „Primăria”, nu o pomenește într-o frază
        return _one(found("\n".join(x for x in head if re.match(r"\W*(?:rom[âa]nia\W+)?prim[ăa]ria\b", x, re.I))))
    return _one(found("\n".join(head))) or _one(found(t))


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
        x = _council(t) or _town(t, True) if fel == "H.C.L." else _town(t, fel == "Adeverință")      # o adeverință poate fi dată de oricine: contează antetul
        if not x and fel not in ("H.C.L.", "Adeverință"):         # antetul „ROMÂNIA / JUDEȚUL … / COMUNA …”, fără cuvântul „Primăria”
            x = _one([_title(m[1].strip()) for y in t.splitlines()[:8] if (m := re.fullmatch(r"(?i)\W*(?:comuna|ora[șs]ul|municipiul)[ \t]+([^\W\d_][^\n,;:()]{1,40}?)\W*", y)) and _flat(m[1].strip()).replace("-", " ") in _units()])
        return f"Primăria Loc. {x}" if x else ""
    if fel in NOTAR:
        return _notary(t)
    if fel in INSTANTA:
        return _one([_title(m[0]) for m in re.finditer(rf"\b(?i:judec[ăa]toria|tribunalul|curtea\s+de\s+apel)[ \t]+{_W}", "\n".join(t.splitlines()[:20]))])
    if fel in ("Act de constatare", "Certificat de performanță energetică", EXPERTIZA):
        if who := _engineer(t):
            return who
        m = re.search(r"_\d\d\.\d\d\.\d{4}_([A-Z]+(?:_[A-Z]+\.?){1,3})_[A-Z]{2}_\d+_\d+_CPE\b", re.sub(r"_+", "_", t)) if fel == "Certificat de performanță energetică" else None      # codul din josul certificatului: nr_data_NUME_seria_nr_CPE
        return "Auditor energetic " + _title(m[1].replace("_", " ")) if m else ""
    if fel == POLITA:                                             # brokerul, niciodată PAID; doi intermediari diferiți: alege omul
        found = [*re.finditer(_BY, t), *re.finditer(rf"(?i)\bdistribuit[ăa]?\s+de\s+{_FIRM}\s*\.?\s*prin\b", t)]
        return _one([_title(m[1].strip(" .,–-")) + (" S.A." if "A" in m[2].upper() else " S.R.L.") for m in found if not re.search(r"pool\W*ul|dezastre|\bpaid\b", _flat(m[1]))])
    if fel.startswith("Extras") or fel == NOTA:
        m = re.search(r"(?i)biroul\s+de\s+cadastru\s+[șs]i\s+publicitate\s+imobiliar[ăa]\s+([^\n]{3,40})", t)
        return "B.C.P.I. " + _title(m[1].strip()) if m else ""
    return ""


def tax_values(fel: str, t: str) -> list:
    """Valorile de impunere ale clădirilor din certificatul fiscal."""
    return fiscal.read(_mend(_flat(t)))[0] if fel == FISCAL else []


def doubt(fel: str, t: str) -> str:
    """De ce s-ar putea să lipsească sau să fie greșită o valoare din certificatul fiscal; gol dacă nu e niciun semn."""
    return fiscal.read(_mend(_flat(t)))[1] if fel == FISCAL else ""


def _with_picture(base: str, said: str) -> tuple:
    """(textul paginii cu valorile din imaginea ei, de ce nu e sigur). Textul digital rămâne cum e: citirea unei imagini îl poate doar strica."""
    return fiscal.add_picture(base, _mend(_flat(base)), _mend(_flat(said)))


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
        if m := re.fullmatch(rf"{PLAN} din ([\d.]+)(?: – (.+))?", x):      # rândul fără număr
            who = good.get(_flat((by.get((PLAN_NR, m[1])) or {}).get("emitent") or ""), "")
            out.append(f"{PLAN} din {m[1]}" + (f" – {m[2] or who}" if m[2] or who else ""))
            continue
        m = re.fullmatch(r"(.*?) nr\. (\S+) din ([\d.]+)(?: – (.+))?", x)
        a = by.get((m[2].lstrip("0"), m[3])) if m else None
        if a:
            fel = a["fel"] if a.get("fel") and m[1] in ("Act", "Act notarial") else m[1]
            own = _flat(a.get("emitent") or "")
            who = m[4] if m[4] and not (unify and _flat(m[4]) == own) else good.get(own, "")
            x = f"{fel} nr. {m[2]} din {m[3]}" + (f" – {who}" if who else "")
        out.append(x)
    return out


_INSIDE = re.compile(r"\b(?:situat\w*|intra\w*|introduce\w*|inclu\w*|trec\w*) (?:in|ca trup izolat in) intravilan")


def cadastral(t: str) -> list:
    """Numerele cadastrale scrise în act: „IE 200001, IE 200002”, „nr. cadastrale 200001, 200002 și 200003”."""
    out: dict = {}
    for m in re.finditer(r"(?:\b[il1]e\b|\bcadastral\w*|\bcad\b)[\s.:]*((?:(?:nr\b|[il1t]e\b|si\b|[\s.,;:])*(?<![\d./])\d{5,6}(?![\d/]|[.,]\d))+)", _flat(t)):
        out.update(dict.fromkeys(re.findall(r"\d{5,6}", m[1])))
    return list(out)[:200]


_MONTHS = ("ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie")
_DATE = rf"(\d{{1,2}})(?:\s?[./-]\s?(\d{{1,2}})\s?[./-]\s?|\s+({'|'.join(_MONTHS)})\s+)((?:19|20)\d\d)(?!\d)"
CITED = {"Autorizație de construire": r"autorizati\w*\W+de\W+construire", "Proces verbal de recepție la terminarea lucrărilor": r"proces\w*\W+verbal\w*\W+de\W+receptie(?:\W+la\W+terminare\w*(?:\W+lucrarilor)?)?",
         EDIFICARE: r"certificat\w*\W+de\W+(?:atestare\W+a\W+)?edificar\w+(?:\W+constructi\w+)?"}


def citations(fel: str, t: str) -> list:
    """Actele pomenite în alt act, cu număr și dată: [{fel, nr, data}]. Între număr și dată nu poate fi alt act, alt număr sau un termen de valabilitate."""
    flat, out = _flat(t), []
    for name, rx in CITED.items():
        if name == fel:                                           # propriul titlu sau, la o modificare, autorizația dinainte
            continue
        for m in re.finditer(rf"{rx}\W*(?:nr|numar\w*)\W*(\d{{1,6}})(?!\d)((?:(?!valabil|proces|certificat|contract|autorizat|\bnr\b)\D){{0,120}}?){_DATE}", flat):
            try:
                day = date(int(m[6]), int(m[4]) if m[4] else _MONTHS.index(m[5]) + 1, int(m[3]))
            except ValueError:
                continue
            if (x := {"fel": name, "nr": m[1].lstrip("0") or "0", "data": f"{day:%d.%m.%Y}"}) not in out:
                out.append(x)
    return out[:20]


def bodies(fel: str, t: str) -> list:
    """Construcțiile descrise în certificatul de edificare sau în adeverință: [{nr, sol, desf}], în mp. „nr” lipsește dacă actul nu spune care e."""
    flat, out = _flat(t), []
    num = r"(\d{1,5}(?:[.,]\d{1,2})?)(?!\d|[.,]\d)"

    def v(s):
        return float(s.replace(",", "."))
    if fel == EDIFICARE:
        found, at, every = [*re.finditer(rf"construita\s+la\s+sol\W{{0,5}}(?:de\W+)?{num}\s*(?:mp|m2|m²)", flat)], 0, set(re.findall(r"\bc\s?(\d{1,2})\b", flat))
        for m, nxt in zip(found, [*found[1:], None]):
            head = re.findall(r"(?m)^\W*c\s?(\d{1,2})\b", flat[at:m.start()])
            n = head[-1] if head else next(iter(every)) if len(every) == 1 else None
            whole = re.search(rf"desfasurata\W{{0,5}}(?:de\W+)?{num}\s*(?:mp|m2|m²)", flat[m.end():nxt.start() if nxt else None])
            out.append({"nr": int(n) if n else None, "sol": v(m[1]), "desf": v(whole[1]) if whole else None})
            at = m.end()
    elif fel == "Adeverință":
        out = [{"nr": int(m[1]), "sol": v(m[2]), "desf": None} for m in re.finditer(rf"\bc\s?(\d{{1,2}})\W{{1,4}}(?:[a-z]+\W+){{1,4}}?in\W+suprafata\W+(?:construita\W+)?(?:la\W+sol\W+)?de\W+{num}\s*(?:mp|m2|m²)", flat)]
    return [x for x in out if all(y["nr"] != x["nr"] or y == x for y in out)][:50]        # același număr cu două suprafețe: nu se ghicește


def homes(t: str) -> list:
    """Adresele la bloc din act: [{numar, bloc, ap}]. Domiciliul solicitantului apare în autorizație și în certificatul fiscal, deci se poate compara cu buletinul."""
    v, out = r"\.?\s*([0-9A-Z][0-9A-Z/-]{0,7})\b", []
    for m in re.finditer(rf"(?i)\bnr{v}\W{{1,3}}bl(?:oc)?{v}(?:\W{{1,3}}sc(?:ara)?{v})?(?:\W{{1,3}}et(?:aj)?{v})?(?:\W{{1,3}}ap{v})?", t):
        if (x := {"numar": m[1].upper(), "bloc": m[2].upper(), "ap": (m[5] or "").upper()}) not in out:
            out.append(x)
    return out[:20]


def legal_areas(blds: list, acts: list) -> dict:
    """{numărul construcției: suprafața la sol din certificatul de edificare}. Fără număr în act, doar când e o singură construcție și un singur certificat."""
    said: dict = {}
    for a in acts:
        for c in (a.get("corpuri") or []) if a.get("fel") == EDIFICARE else []:
            said.setdefault(c["nr"], set()).add(c["sol"])
    if len(blds) == 1 and set(said) == {None}:
        said = {int(blds[0]["nr"]): said[None]}
    return {int(b["nr"]): f"{next(iter(said[int(b['nr'])])):g}" for b in blds if len(said.get(int(b["nr"]), ())) == 1}


def recognise(pages: list) -> dict:
    """Din paginile actului, în ordinea lor; None = pagină necitită. Fără prima pagină nu se ghicește felul din celelalte."""
    first = next((p for p in pages if p is None or p.strip()), "")
    pages = [p for p in pages if p is not None]
    pages = [re.sub(r"\*{1,3}|</?[a-z][^<>\n]{0,60}>", lambda m: "" if m[0][0] == "*" else "|", _ro(p)) for p in pages if p.strip()]      # fără semnele de formatare puse de model
    if not pages:
        return {"fel": "", "emitent": "", "impozit": []}
    fel, t = "" if first is None else kind(pages[0]), "\n".join(pages)
    out = {"fel": fel, "emitent": localitati.spelled(issuer(fel, t)) if fel else "", "impozit": tax_values(fel, t)}
    if fel == FISCAL:
        low = _mend(_flat(t))
        out["cladiri"] = fiscal.buildings(low)
        if m := re.search(r"valabilitate\w*\W{0,3}(?:este\s+)?(?:de\s+)?(\d{1,3})\s+(?:de\s+)?zile", low):
            out["valabil"] = int(m[1])
    if odd := list(dict.fromkeys(re.findall(r"(?<![\d.])\d{1,2}\.\d{1,2}\.\d{1,2}\.(?:19|20)\d\d(?!\d)", t))):      # „05.12.04.2024”
        out["date_rele"] = odd[:5]
    if cites := citations(fel, t):
        out["citate"] = cites
    if addr := homes(t):
        out["adrese"] = addr
    if blds := bodies(fel, t):
        out["corpuri"] = blds
    if fel == EDIFICARE and re.search(r"\bexpertiz", _flat(t)):
        out["expertiza"] = True
    if fel == DECLARATIE and re.search(r"masurator", low := _mend(_flat(t))) and re.search(r"suprafat", low):      # proprietarul își declară acordul pentru suprafața măsurată
        said = [m[1].replace(".", "") + "." + (m[2] or "0") for m in re.finditer(r"(?<![\d.,/])(\d{1,3}(?:\.\d{3})+|\d{2,7})(?:,(\d{1,2}))?\s*m\.?\s*p\b", low)]
        out["suprafete"] = list(dict.fromkeys(float(x) for x in said))[:20]
    if fel == NOTA and (m := re.search(r"(?s)motive\s*:(.{5,600}?)(?:\*\*|\)?\s*se va completa|\binspector\b|$)", _flat(t))):
        out["cauza"] = re.sub(r"\s+", " ", t[m.start(1):m.end(1)]).strip(" -;)*")
    if fel == PLAN:
        # titlul pomenește și el „vizat spre neschimbare”; ștampila e pe rândul ei
        out["viza"] = any("vizat spre neschimbare" in x and "certificat" not in x and "intocmit" not in x for x in _flat(t).splitlines())
        out["coord"] = [[m[1], float(m[2].replace(",", ".")), float(m[3].replace(",", "."))] for m in re.finditer(r"(?<![\d.,])(\d{1,3})[^\w\n.,]+(\d{6}[.,]\d{3})[^\w\n.,]+(\d{6}[.,]\d{3})(?!\d)", t)][:200]
    if cad := cadastral(t):                                       # doar când actul le are
        out |= {"cad": cad, "intravilan": bool(_INSIDE.search(re.sub(r"\s+", " ", _flat(t))))}
    return out


def read(path: Path, name: str) -> dict | None:
    """Un act din Dosar. Cele scanate se întorc ca imagini, de citit pe rând cu modelul de pe server."""
    import pypdfium2

    m, plan = NAME.fullmatch(name), PLAN_NAME.fullmatch(name)
    if not m and not plan:
        return None
    out = {"tip": "act", "nume": name, "nr": m[1] if m else PLAN_NR, "data": f"{m[2]}.{m[3]}.{m[4]}" if m else ".".join(plan.groups()), "fel": "", "emitent": "", "impozit": [], "stare": "citit", "omise": 0}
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
        if len(image) > PAGE_BYTES * 4 // 3 + 4:
            raise ValueError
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
        if not r["text"].strip() and not r["necitit"] and fiscal.confirmed(_mend(_flat(text))):
            odd = ""                                              # imaginea fără text nu ascunde nimic: valorile dau totalul
        r = {**r, "text": pages[at][:20000], "partial": r["partial"] or bool(odd) and not r["necitit"]}
    return {**got, **r, "motiv": odd, "indoiala": doubt(got["fel"], text)}
