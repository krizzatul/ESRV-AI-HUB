"""Șabloane de întrebări: comune (le schimbă administratorii) și personale. Locurile de completat se scriu în [paranteze drepte]."""
import secrets

from .auth import role_of
from .config import DATA_DIR, read_json, update_json

FILE = DATA_DIR / "sabloane.json"
MAX = 200
DEFAULTS = [
    ("Rezumă un extras CF", "Rezumă extrasul de carte funciară atașat: număr cadastral și număr CF, adresă, suprafață din acte și măsurată, categorie de folosință, construcții, proprietari și cote, act de proprietate, sarcini și notări din partea III. Semnalează orice nepotrivire și spune ce lipsește sau nu se citește."),
    ("Verifică actele pentru o dezmembrare", "Am de făcut dezmembrarea imobilului cu nr. cadastral [număr cadastral], din [localitate], în [intravilan sau extravilan], în [număr] loturi. Fă lista actelor necesare, cu articolul de lege pentru fiecare, și spune ce verific înainte de depunerea la OCPI."),
    ("Scrie o adresă către OCPI", "Scrie o adresă oficială către OCPI [județ], din partea eSurvey GeoControl SRL, referitoare la cererea nr. [număr] din [data], privind [subiectul]. Ton politicos și concis, cu loc pentru semnătură și anexe."),
    ("Răspunde la o notă de completare", "În nota de completare de mai jos, OCPI cere remedieri. Pentru fiecare cerință spune ce înseamnă, ce document sau corecție o rezolvă și pe ce articol se bazează. Apoi scrie un proiect de răspuns.\n\n[lipește textul notei]"),
    ("Explică un articol de lege", "Explică pe înțelesul unui client articolul [număr] din [actul normativ]: ce prevede, cui i se aplică, termene și un exemplu practic."),
    ("Calculează suprafața din coordonate", "Calculează suprafața și laturile conturului de mai jos (Stereo 70, X Y):\n\n[lipește coordonatele, câte un punct pe rând]"),
    ("Verifică un certificat de urbanism", "Din certificatul de urbanism atașat scoate: scopul, regimul juridic, economic și tehnic, POT, CUT, înălțimea maximă, retragerile, avizele cerute și valabilitatea. Spune ce ar putea bloca lucrarea."),
    ("Mesaj pentru client", "Scrie un mesaj scurt și clar pentru client despre [stadiul lucrării], fără termeni tehnici neexplicați. Spune ce urmează, ce acte mai trebuie de la el și până când."),
]


def _load(d) -> list:
    return d["items"] if isinstance(d, dict) and isinstance(d.get("items"), list) else \
        [{"id": f"{i:012x}", "title": t, "text": x, "owner": "", "shared": True} for i, (t, x) in enumerate(DEFAULTS, 1)]


def listing(user: str) -> list:
    admin = role_of(user) == "admin"
    rows = [x for x in _load(read_json(FILE, None)) if x["shared"] or x["owner"] == user]
    return [{"id": x["id"], "title": x["title"], "text": x["text"], "shared": x["shared"], "can_edit": admin if x["shared"] else True}
            for x in sorted(rows, key=lambda x: not x["shared"])]


def _edit(fn):
    """fn rulează sub lacătul fișierelor: nu are voie să citească alte fișiere (rolul se află înainte)."""
    def run(d):
        items = _load(d)
        fn(items)
        return {"items": items}
    update_json(FILE, None, run)


def _mine(items: list, sid: str, user: str, admin: bool) -> dict:
    x = next((x for x in items if x["id"] == sid), None)
    if not x or not (x["shared"] or x["owner"] == user):
        raise ValueError("Șablonul nu există.")
    if x["shared"] and not admin:
        raise ValueError("Șabloanele comune le schimbă doar un administrator.")
    return x


def save(user: str, d: dict) -> str:
    title, text = " ".join(str(d.get("title") or "").split())[:80], str(d.get("text") or "").strip()[:8000]
    if not title or not text:
        raise ValueError("Scrie titlul și textul șablonului.")
    shared, admin = d.get("shared") is True, role_of(user) == "admin"
    if shared and not admin:
        raise ValueError("Șabloanele comune le adaugă doar un administrator.")
    sid = str(d.get("id") or "")
    new = secrets.token_hex(6)

    def fn(items):
        if sid:
            _mine(items, sid, user, admin).update(title=title, text=text, shared=shared, owner="" if shared else user)
        else:
            if len(items) >= MAX:
                raise ValueError(f"Sunt deja {MAX} de șabloane.")
            items.append({"id": new, "title": title, "text": text, "owner": "" if shared else user, "shared": shared})
    _edit(fn)
    return sid or new


def delete(user: str, sid: str) -> str:
    gone, admin = [], role_of(user) == "admin"

    def fn(items):
        x = _mine(items, sid, user, admin)
        gone.append(x["title"])
        items.remove(x)
    _edit(fn)
    return gone[0]


def user_deleted(user: str):
    if FILE.exists():
        _edit(lambda items: items.__setitem__(slice(None), [x for x in items if x["shared"] or x["owner"] != user]))
