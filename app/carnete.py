"""Mai multe carnete la aceeași lucrare: ce carnete intră în dosar și cum se numesc punctele.

PAD-ul e originalul: un punct desenat acolo are în inventar și în memoriu numărul din PAD, oricare ar fi cel din carnet.
Carnetele se depun așa cum au ieșit din teren, cu numerele lor.
"""
import re
from datetime import date, datetime

from . import topo

COMUN = 0.05                          # același punct, determinat de două ori
EXACT = 0.002                         # punctul din PAD e cel din carnet, cu coordonatele rotunjite la milimetru
DEPARTE = 1.0                         # un carnet cu toate punctele mai departe de atât nu are legătură cu planul


class Grid:
    """Cel mai apropiat punct dintr-o listă, repede și la mii de puncte."""
    def __init__(self, points: list, size: float):
        self.size, self.cells = size, {}
        for p in points:
            self.cells.setdefault(self._cell(p), []).append(p)

    def _cell(self, p):
        return int(p["x"] // self.size), int(p["y"] // self.size)

    def near(self, p: dict, used=()) -> dict | None:
        """Punctul de acolo, la cel mult `size`: întâi cel cu același nume, apoi unul al cărui nume nu e folosit, apoi cel mai apropiat."""
        a, b = self._cell(p)
        l = [q for i in (-1, 0, 1) for j in (-1, 0, 1) for q in self.cells.get((a + i, b + j), ()) if topo.dist(p, q) <= self.size + 1e-6]
        return min(l, key=lambda q: (q["n"] != p["n"], q["n"] in used, topo.dist(p, q)), default=None)


def named_day(job: str) -> date | None:
    """Data din numele lucrării: TZ251226, TZ251226-1, TZ251226_2 sau TZ25122026."""
    m = re.search(r"(?<!\d)(\d\d)(\d\d)(20\d\d|\d\d)(?:[-_]\d{1,2})?$", job)
    try:
        return date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(m[2]), int(m[1])) if m else None
    except ValueError:
        return None


def named(f: dict) -> date | None:
    """Data din numele fișierului (XY120527.rw5, XY120527_600.TXT) sau, dacă fișierul are alt nume, din cel al lucrării."""
    stem = re.sub(r"[-_](?:300|600)$", "", re.sub(r"\.\w{1,4}$", "", str(f.get("nume") or "").strip()))
    return named_day(stem) or named_day(str(f.get("job") or ""))


def device_days(f: dict) -> list:
    """Zilele după ceasul aparatului, care se resetează când rămâne fără baterie."""
    return f.get("zile") or ([f["data"]] if f.get("data") else [])


def days(f: dict) -> list:
    """Zilele în care s-a măsurat. Hotărăște data din nume; ceasul aparatului contează când numele nu are dată sau când o confirmă."""
    seen, j = device_days(f), named(f)
    return seen if j is None or f"{j:%d.%m.%Y}" in seen else [f"{j:%d.%m.%Y}"]


def first_day(f: dict) -> str:
    """Prima zi, ca text care se poate sorta; un carnet fără dată rămâne la urmă."""
    try:
        return min(datetime.strptime(x, "%d.%m.%Y") for x in days(f)).strftime("%Y-%m-%d")
    except ValueError:
        return "9999"


def in_order(books: list) -> list:
    """Carnetele stației totale în ordinea măsurării; același carnet copiat de două ori se ia o dată."""
    out = []
    for f in sorted(books, key=first_day):
        if not f.get("linii") or all(f["linii"] != g.get("linii") for g in out):
            out.append(f)
    return out


def drawn(pad: list, books: list) -> list:
    """Punctele din PAD, dacă după ele se poate numerota: sunt din carnetele acestea și niciun număr nu e dat la două puncte."""
    grid, seen = Grid(pad, EXACT), {}
    if not any(grid.near(p) for f in books for p in f["puncte"]):
        return []
    for p in pad:
        if p["n"].isdigit() and topo.dist(p, seen.setdefault(p["n"], p)) > COMUN:
            return []
    return pad


def relevant(ts: list, gps: list, pad: list) -> tuple:
    """(carnetele GPS ale lucrării, cele fără nicio legătură cu ea). Se hotărăște doar când PAD-ul arată punctele măsurate cu stația totală."""
    if not ts or not drawn(pad, ts):
        return gps, []
    grid = Grid([*pad, *(p for f in ts for p in f["puncte"])], DEPARTE)
    out = [f for f in gps if not any(grid.near(p) for p in f["puncte"])]
    return [f for f in gps if f not in out], out


def _apply(f: dict, new: dict) -> dict:
    """Carnetul cu numele noi peste tot, mai puțin în rândurile brute."""
    by: dict = {}
    for p in f["puncte"]:
        by.setdefault(p["n"], []).append((p, new[id(p)]))

    def name(n, at=None):
        l = by.get(n)
        if not l:
            return n
        return min(l, key=lambda x: topo.dist(x[0], at))[1] if at and at.get("x") is not None else l[0][1]
    f = {**f, "puncte": [p if new[id(p)] == p["n"] else {**p, "n": new[id(p)], "carnet": p["n"]} for p in f["puncte"]]}
    if f["tip"] == "ts":
        f |= {"statii": [{**s, "n": name(s["n"]), "bs": name(s["bs"]), "noi": [name(n) for n in s["noi"]]} for s in f["statii"]],
              "vize": [{**v, "st": name(v["st"]), "n": name(v["n"], v)} for v in f["vize"]]}
    return f


def rename(ts: list, gps: list, pad: list) -> tuple:
    """(carnetele stației totale, carnetele GPS, ce nume s-au schimbat: [{job, nume: [(din carnet, nou)]}]).

    Un nume dat la puncte diferite în două carnete rămâne al celui din PAD, altfel al primului carnet: celălalt număr continuă numerotarea, iar stația S1 devine S1-2.
    """
    pad = drawn(pad, [*ts, *gps])
    if not pad and len(ts) < 2:
        return ts, gps, []
    grid, taken, new = Grid(pad, EXACT), {}, {}                    # taken: numele → [(punctul, carnetul lui)]
    for p in pad:
        taken.setdefault(p["n"], []).append((p, "pad"))
    books = [*ts, *(gps if pad else [])]                          # fără PAD, carnetele GPS au numerotarea lor continuă

    def highest(points):
        return max((int(p["n"]) for p in points if re.fullmatch(r"\d{1,7}", p["n"])), default=0)
    top = highest([*pad, *(p for f in books for p in f["puncte"])]) if pad else 0

    def other(p, k):
        """Numele e deja al altui punct, din alt carnet sau din PAD."""
        old = taken.get(p["n"], [])
        return bool(old) and all(who != k for _, who in old) and all(topo.dist(p, r) > COMUN + 1e-6 for r, _ in old)
    for k, f in enumerate(books):
        used: set = set()
        shift = top if not pad and any(p["n"].isdigit() and other(p, k) for p in f["puncte"]) else 0      # fără PAD: 1–14 în primul carnet, apoi de la 15 în al doilea
        for p in f["puncte"]:
            n, q = p["n"], grid.near(p, used)
            if q:
                n = q["n"]
            elif shift and n.isdigit():
                if all(topo.dist(p, r) > COMUN + 1e-6 for r, _ in taken.get(n, [])):
                    n = str(int(n) + shift)
            elif other(p, k) and not (f["tip"] == "gps" and (not n.isdigit() or any(who != "pad" and who < len(ts) for _, who in taken[n]))):
                if n.isdigit():
                    top += 1
                    n = str(top)
                else:
                    i = 2
                    while f"{n}-{i}" in taken:
                        i += 1
                    n = f"{n}-{i}"
            new[id(p)] = n
            used.add(n)
            taken.setdefault(n, []).append((p, k))
        top = max(top, highest([{"n": new[id(p)]} for p in f["puncte"]]))
    out, said = [], []
    for f in books:
        pairs = list(dict.fromkeys((p["n"], new[id(p)]) for p in f["puncte"] if new[id(p)] != p["n"]))
        out.append(_apply(f, new) if pairs else f)
        if pairs:
            said.append({"job": f["job"] or f.get("nume", ""), "nume": pairs})
    return out[:len(ts)], out[len(ts):] if pad else gps, said


def runs(pairs: list) -> str:
    """„1–14 sunt 18–31, S1 e S1-2”."""
    out: list = []
    for a, b in pairs:
        last = out[-1] if out else None
        if last and a.isdigit() and b.isdigit() and last[1].isdigit() and last[3].isdigit() and int(a) == int(last[1]) + 1 and int(b) == int(last[3]) + 1:
            last[1], last[3] = a, b
        else:
            out.append([a, a, b, b])
    return ", ".join(f"{a} e {c}" if a == b else f"{a}–{b} sunt {c}–{e}" for a, b, c, e in out)


def together(books: list) -> dict | None:
    """Carnetele stației totale ca unul singur, pentru ce privește lucrarea întreagă."""
    if len(books) < 2:
        return books[0] if books else None
    lines: list = []
    for f in books:
        lines += ([""] if lines else []) + f["linii"]
    return {**books[0], "job": "; ".join(f["job"] for f in books), "data": "; ".join(f["data"] for f in books), "nume": ", ".join(f.get("nume", "") for f in books), "linii": lines,
            **{k: [x for f in books for x in f[k]] for k in ("statii", "puncte", "vize")}}
