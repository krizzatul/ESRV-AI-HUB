"""Localitățile din nomenclatorul programului „Generare CP” (ANCPI), cu codurile SIRUTA cerute în CP."""
import gzip
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).with_name("localitati.json.gz")


def _key(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFD", str(s)) if not unicodedata.combining(c)).lower()
    return " ".join(re.findall(r"[a-z0-9]+", s))


def _bare(s: str) -> str:
    """Fără felul unității scris în față: „Municipiul X” → „x”; „Abrud-Sat” rămâne întreg."""
    return re.sub(r"^(?:(?:judetul|jud|uat|comuna|com|municipiul|mun|orasul|oras|satul|sat|loc) (?=\w))+", "", _key(s))


@lru_cache(maxsize=1)
def _all() -> tuple:
    """(localitate, UAT, județ, SIRSUP, SIRUTA, eticheta), pentru fiecare localitate din țară."""
    out = []
    for county, units in json.loads(gzip.decompress(FILE.read_bytes())).items():
        for unit, (sup, places) in units.items():
            for name, code in places.items():
                label = name if county == "BUCURESTI" else f"{name} ({'' if name == unit else unit + ', '}jud. {county.title()})"
                out.append((name, unit, county, sup, code, label))
    return tuple(out)


@lru_cache(maxsize=1)
def _labels() -> dict:
    return {_key(x[5]): x for x in _all()}


def find(q: str, n: int = 12) -> list:
    """Etichetele potrivite cu ce s-a scris; întâi localitățile al căror nume e chiar cel scris."""
    k = _bare(q)
    words = k.split()
    if not words or len(k) < 2:
        return []
    hits = []
    for x in _all():
        have = _key(x[5]).split()
        if all(any(h.startswith(w) for h in have) for w in words):
            name = _key(x[0])
            hits.append((name != k, x[0] != x[1] and name == k, not name.startswith(words[0]), name, x[5]))
    return [h[4] for h in sorted(hits)[:n]]


def codes(label: str) -> tuple:
    """Eticheta aleasă → (SIRSUP, SIRUTA); („”, „”) dacă nu e o localitate din listă, fără echivoc."""
    if x := _labels().get(_key(label)):
        return x[3], x[4]
    same = [x for x in _all() if _key(x[0]) == _key(label)] if _key(label) else []
    return (same[0][3], same[0][4]) if len(same) == 1 else ("", "")


def by_code(code: str) -> tuple | None:
    return next((x for x in _all() if x[4] == str(code)), None)


def place(county: str, unit: str, name: str) -> str:
    """Eticheta localității scrise în extras sau în PAD; „” dacă nu se știe sigur care e."""
    c, u, n = _bare(county), _bare(unit), _bare(name)
    hits = [x for x in _all() if n and _key(x[0]) == n and (not u or _key(x[1]) == u) and (not c or _key(x[2]) == c)]
    return hits[0][5] if len(hits) == 1 else ""


# nomenclatorul ANCPI și extrasele scriu localitățile fără diacritice; în piese se scriu corect
DIACRITICE = """Albești, Almălău, Băltăgești, Băneasa, Bărăganu, Biruința, București, Călugăreni, Căscioarele, Cernavodă, Ciobănița, Cloșca, Constanța, Costinești, Cotu Văii, Credința, Crișan, Cumpăna, Cuza Vodă, Dorobanțu,
Dulcești, Dumbrăveni, Dunărea, Dunăreni, Făclia, Făurei, Fântânele, Gălbiori, Galița, General Scărișoreanu, Ghindărești, Grădina, Grăniceru, Gârlița, Hațeg, Hârșova, Independența, Lipnița, Luminița, Măgura, Mihail Kogălniceanu,
Miorița, Mircea Vodă, Miriștea, Moșneni, Movilița, Năvodari, Negrești, Negru Vodă, Nicolae Bălcescu, Nistorești, Nuntași, Pădureni, Peștera, Petroșani, Poarta Albă, Rariștea, Răzoarele, Săcele, Siliștea, Șipotele,
Stațiunea Zoologică Marină Agigea, Ștefan cel Mare, Tătaru, Țepeș Vodă, Tichilești, Târgușor, Văleni, Vânători"""
_SPELL = {_key(x): " ".join(x.split()) for x in DIACRITICE.split(",")}
_LIKE = str.maketrans({"a": "[aăâ]", "i": "[iî]", "s": "[sșş]", "t": "[tțţ]", " ": r"\s+"})
_NAMES = "|".join(k.translate(_LIKE) for k in sorted(_SPELL, key=len, reverse=True))


def dia(name: str) -> str:
    """„COSTINESTI” → „COSTINEȘTI”, „Hârsova” → „Hârșova”. Un nume necunoscut rămâne neschimbat."""
    good = _SPELL.get(_key(name))
    return (good.upper() if name.isupper() else good) if good else name


def spelled(text: str) -> str:
    """Numele de localitate de după „UAT”, „Loc.”, „Primăria” și altele la fel, scrise cu diacritice."""
    return re.sub(rf"(?i)(\b(?:UAT|Loc\.|Com\.|Comuna|C\.\s?L\.|Mun\.|Municipiul|Ora[șs]ul|Prim[ăa]ria|[BO]\.C\.P\.I\.)\s+)({_NAMES})(?![\w-])", lambda m: m[1] + dia(m[2]), text)
