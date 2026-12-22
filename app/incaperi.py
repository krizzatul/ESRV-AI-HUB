"""Încăperile citite de sub tavan.

Mobila, draperiile și ușile deschise ascund pereții jos, dar aproape niciodată imediat sub tavan. Fețele de perete se caută în
fâșia de sub tavan, iar o încăpere e zona cu tavan mărginită de ele: între două încăperi tavanul se întrerupe pe grosimea peretelui.
"""
import numpy as np

CELL = 0.03
BAND = 0.45                    # cât coboară fâșia de sub tavan


def _grow(a, r: int, f):
    out = a.copy()
    for ax in (0, 1):
        b = np.moveaxis(out.copy(), ax, 0)
        o = np.moveaxis(out, ax, 0)
        for d in range(1, r + 1):
            o[:-d] = f(o[:-d], b[d:])
            o[d:] = f(o[d:], b[:-d])
    return out


class Ceiling:
    """Cota cea mai de sus pe celule de 3 cm, plus înălțimea tavanului netezită (h)."""
    def __init__(self, p):
        self.lo = p[:, :2].min(0)
        ij = self.cells(p)
        self.top = np.full(ij.max(0) + 1, -np.inf)
        np.maximum.at(self.top, (ij[:, 0], ij[:, 1]), p[:, 2])
        h = _grow(np.where(np.isfinite(self.top), self.top, np.inf), 1, np.minimum)      # un punct rătăcit deasupra tavanului dispare
        self.h = _grow(np.where(np.isfinite(h), h, -np.inf), 3, np.maximum)

    def cells(self, p):
        return np.floor((p[:, :2] - self.lo) / CELL).astype(np.int64)

    def band(self, p):
        d = self.under(p)
        return p[(d > 0.04) & (d < BAND)]

    def under(self, p):
        """Cât de jos e fiecare punct față de tavanul de deasupra lui."""
        ij = self.cells(p)
        return self.h[ij[:, 0], ij[:, 1]] - p[:, 2]


def _crisp(q, k: int):
    """Scoate marginea neclară a fețelor: la 10 cm una de alta, două fețe ar părea altfel legate."""
    i = np.floor((q[:, k] - q[:, k].min()) / 0.01).astype(np.int64)
    j = np.floor((q[:, 1 - k] - q[:, 1 - k].min()) / 0.05).astype(np.int64)
    n = np.zeros((int(i.max()) + 1, int(j.max()) + 1), np.int32)
    np.add.at(n, (i, j), 1)
    m = n.copy()
    for d in range(1, 6):
        m[d:] = np.maximum(m[d:], n[:-d])
        m[:-d] = np.maximum(m[:-d], n[d:])
    return q[(n >= 0.35 * m)[i, j]]


def high_faces(p, ceil: Ceiling, finder) -> list:
    """Fețele de perete văzute în fâșia de sub tavan. finder: releveu._faces; înălțimile sunt dublate, deci pasul devine 5 cm."""
    d = ceil.under(p)
    q = p[(d > 0.04) & (d < BAND)].copy()
    if len(q) < 1000:
        return []
    q[:, 2] *= 2
    z = float(q[:, 2].min())
    return [f for k in (0, 1) for f in finder(_crisp(q, k), k, z, lambda u, v: z, 7, 3)]


def _evidence(p, c: Ceiling, k: int, at: float, a0: float, a1: float) -> float:
    """Ce parte din lungimea a0–a1 are perete chiar sub tavan, pe linia „at”."""
    n = max(1, int(round((a1 - a0) / 0.05)))
    q = p[(np.abs(p[:, k] - at) < 0.03) & (p[:, 1 - k] > a0) & (p[:, 1 - k] < a1)]
    b = np.minimum(((q[:, 1 - k] - a0) / (a1 - a0) * n).astype(int), n - 1)
    best = np.zeros(n, bool)
    for d in (-0.15, 0.15):
        i = int((at + d - c.lo[k]) / CELL)
        if not 0 <= i < c.top.shape[k]:
            continue
        line, h = np.take(c.top, i, axis=k), np.full(n, -np.inf)
        for j in range(n):
            x = [int((a0 + (j + e) * (a1 - a0) / n - c.lo[1 - k]) / CELL) for e in (-1, 2)]
            s = line[max(0, x[0]):x[1] + 1]
            s = s[np.isfinite(s)]
            if len(s):
                h[j] = np.median(s)
        dz = h[b] - q[:, 2]
        g = (dz > 0.04) & (dz < 0.24)
        o = np.zeros((n, 4), bool)
        o[b[g], np.minimum(((dz[g] - 0.04) / 0.05).astype(int), 3)] = True
        best |= o.sum(1) >= 3
    return float(best.mean())


def _lines(faces: list, ends: tuple, tol=0.06) -> list:
    """Pozițiile fețelor, cele mai lungi primele; una la sub 6 cm de alta mai lungă e o draperie sau o țeavă, nu alt perete."""
    out = [float(c) for c in ends]
    for f in sorted(faces, key=lambda f: f.s - f.e):
        if all(abs(f.c - c) > tol for c in out):
            out.append(float(f.c))
    return sorted(out)


def rooms(p, ceil: Ceiling, high: list, floor: float) -> list:
    """Poligoanele încăperilor cu tavan, din dreptunghiurile formate de liniile fețelor. Două dreptunghiuri vecine se unesc dacă
    între ele nu e perete sub tavan. Streșinile din afară cad: nu sunt închise de pereți."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    end = p[:, :2].max(0)
    grid = []
    for k in (0, 1):
        grid.append(_lines([f for f in high if f.k == k], (ceil.lo[k], end[k])))
    nu, nv = len(grid[0]) - 1, len(grid[1]) - 1
    cs = np.pad((ceil.top > floor + 1.6).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    ix = [np.clip(np.round((np.array(grid[k]) - ceil.lo[k]) / CELL).astype(int), 0, ceil.top.shape[k]) for k in (0, 1)]
    par = {}
    for i in range(nu):
        for j in range(nv):
            a, b, c, d = ix[0][i], ix[0][i + 1], ix[1][j], ix[1][j + 1]
            if cs[b, d] - cs[a, d] - cs[b, c] + cs[a, c] > 0.6 * max((b - a) * (d - c), 1):
                par[(i, j)] = (i, j)

    def find(x):
        while par[x] != x:
            x = par[x]
        return x
    seen: dict = {}

    def wall(k, i, j):
        """Peretele dintre dreptunghiul (i, j) și următorul pe direcția k."""
        if (k, i, j) not in seen:
            at = grid[k][(i, j)[k] + 1]
            o = (i, j)[1 - k]
            seen[(k, i, j)] = _evidence(p, ceil, k, at, grid[1 - k][o], grid[1 - k][o + 1])
        return seen[(k, i, j)]

    def joined() -> list:
        """[(dreptunghiurile, forma)] pentru zonele fără perete între ele, fără nișe de ferestre și fâșii dintre fețe."""
        for x in par:
            par[x] = x
        for i, j in list(par):
            for k, n in ((0, (i + 1, j)), (1, (i, j + 1))):
                if n in par and find(n) != find((i, j)) and wall(k, i, j) < 0.6:
                    par[find(n)] = find((i, j))
        groups: dict = {}
        for x in par:
            groups.setdefault(find(x), set()).add(x)
        res = []
        for g in groups.values():
            shape = unary_union([box(grid[0][i], grid[1][j], grid[0][i + 1], grid[1][j + 1]) for i, j in g])
            res.append((g, shape.buffer(-0.3, join_style=2).buffer(0.3, join_style=2)))
        return [x for x in res if x[1].area > 1]

    def both(k, i, j):
        q = (i - 1, j) if k == 0 else (i, j - 1)
        return min(*q, i, j) >= 0 and i < nu and j < nv and wall(k, *q) >= 0.6 and wall(k, i, j) >= 0.6
    # fâșia îngustă din grosimea unui perete ascuns pe alocuri de un dulap înalt: dacă în continuarea ei e perete, tot perete e
    big = set().union(*(g for g, _ in joined()))
    strip = set()
    for i, j in par:
        for k in (0, 1):
            size = grid[k][(i, j)[k] + 1] - grid[k][(i, j)[k]]
            q, n = ((i - 1, j), (i + 1, j)) if k == 0 else ((i, j - 1), (i, j + 1))
            if 0.05 < size < 0.25 and q in big and n in big and not both(k, i, j) and max(wall(k, *q), wall(k, i, j)) >= 0.6:      # încăperi de ambele părți
                if any(both(k, *x) for x in (((i, j - 1), (i, j + 1)) if k == 0 else ((i - 1, j), (i + 1, j)))):
                    strip.add((i, j))
    for x in strip:
        del par[x]
    found = joined()

    def height(i, j):
        return ceil.top[ix[0][i]:ix[0][i + 1], ix[1][j]:ix[1][j + 1]]
    taken = set().union(*(g for g, _ in found))
    again = True
    while again:                                                # un dulap până în tavan desparte un colț, dar tavanul trece neîntrerupt pe deasupra lui
        again = False
        for x in [x for x in par if x not in taken]:
            for k, n in ((0, (x[0] + 1, x[1])), (0, (x[0] - 1, x[1])), (1, (x[0], x[1] + 1)), (1, (x[0], x[1] - 1))):
                if n not in taken or min(grid[a][x[a] + 1] - grid[a][x[a]] for a in (0, 1)) < 0.25:
                    continue
                here, there = height(*x), height(*n)
                here, there = (here[-3:], there[:3]) if n[k] > x[k] and k == 0 else (here[:3], there[-3:]) if k == 0 else \
                    (here[:, -3:], there[:, :3]) if n[k] > x[k] else (here[:, :3], there[:, -3:])
                a, b = here[np.isfinite(here)], there[np.isfinite(there)]
                if len(a) > 5 and len(b) > 5 and abs(np.median(a) - np.median(b)) < 0.12:
                    g = next(g for g, _ in found if n in g)
                    g.add(x)
                    taken.add(x)
                    again = True
                    break
    out = []
    for g, _ in found:
        shape = unary_union([box(grid[0][i], grid[1][j], grid[0][i + 1], grid[1][j + 1]) for i, j in g])
        shape = shape.buffer(-0.12, join_style=2).buffer(0.12, join_style=2)
        length = closed = 0.0
        for i, j in g:
            for k, n, q in ((0, (i + 1, j), (i, j)), (0, (i - 1, j), (i - 1, j)), (1, (i, j + 1), (i, j)), (1, (i, j - 1), (i, j - 1))):
                if n in g:
                    continue
                o = (i, j)[1 - k]
                size = grid[1 - k][o + 1] - grid[1 - k][o]
                length += size
                closed += size * (wall(k, *q) >= 0.5)
        if closed >= 0.6 * length:
            out += [x for x in (shape.geoms if shape.geom_type == "MultiPolygon" else [shape]) if x.area > 1]
    return _beams(p, ceil, out)


def _beams(p, ceil: Ceiling, out: list) -> list:
    """O grindă pare perete sub tavan, dar mai jos nu mai are nimic: încăperile de o parte și de alta sunt una singură."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    d = ceil.under(p)
    q = p[(d > 0.6) & (d < 1.7)]
    d = d[(d > 0.6) & (d < 1.7)]
    again = True
    while again:
        again = False
        for i, a in enumerate(out):
            for b in out[i:]:                                   # și cu ea însăși: grinda care nu ajunge până la capăt
                for k, c, s, e, side in edges(a):
                    for k2, c2, s2, e2, side2 in edges(b):
                        x, y = max(s, s2), min(e, e2)
                        if again or k2 != k or side2 != -side or not (0.005 if a is b else -0.02) <= side * (c2 - c) <= 0.6 or y - x < 1:
                            continue
                        lo, hi = min(c, c2), max(c, c2)
                        m = (q[:, k] > lo - 0.05) & (q[:, k] < hi + 0.05) & (q[:, 1 - k] > x) & (q[:, 1 - k] < y)
                        u = np.unique(((q[m, 1 - k] - x) / 0.05).astype(int) * 20 + ((d[m] - 0.6) / 0.1).astype(int))
                        if (np.unique(u // 20, return_counts=True)[1] >= 4).sum() * 0.05 < 0.15 * (y - x):
                            gap = box(lo - 0.01, x, hi + 0.01, y) if k == 0 else box(x, lo - 0.01, y, hi + 0.01)
                            out = [r for r in out if r is not a and r is not b] + [unary_union([a, b, gap]).buffer(0.001, join_style=2).buffer(-0.001, join_style=2)]
                            again = True
                if again:
                    break
            if again:
                break
    return out


def settle(p, k: int, c: float, s: float, e: float) -> float:
    """Poziția fină a unei laturi: două încăperi vecine pot avea pereții la câțiva centimetri unul de altul."""
    m = (np.abs(p[:, k] - c) < 0.06) & (p[:, 1 - k] > s + 0.1) & (p[:, 1 - k] < e - 0.1)
    if m.sum() < 300:
        return c
    h = np.bincount(((p[m, k] - c + 0.06) / 0.005).astype(int), minlength=25).astype(float)
    h = np.convolve(h, np.ones(3), "same")
    return c - 0.06 + (float(np.argmax(h)) + 0.5) * 0.005


def edges(room) -> list:
    """[(k, poziția, de la, până la, partea plină)] pentru laturile unei încăperi."""
    from shapely.geometry import Point
    out = []
    room = room.simplify(0.001)
    for r in (room.exterior, *room.interiors):
        c = list(r.coords)
        for a, b in zip(c, c[1:]):
            k = 0 if abs(a[0] - b[0]) < abs(a[1] - b[1]) else 1
            s, e = sorted((a[1 - k], b[1 - k]))
            mid = (s + e) / 2
            q = (a[k] + 0.02, mid) if k == 0 else (mid, a[k] + 0.02)
            out.append((k, a[k], s, e, -1 if room.contains(Point(*q)) else 1))
    return out


def behind(p, k: int, a: float, b: float, s: float, e: float) -> bool:
    """Fața „b” e spatele peretelui cu fața „a”? Da, dacă se văd amândouă în aceleași locuri; sticla unei ferestre sau o nișă
    se văd doar unde fața „a” lipsește."""
    m = (p[:, 1 - k] > s) & (p[:, 1 - k] < e)
    q = p[m]
    z0 = float(q[:, 2].min()) if len(q) else 0.0
    na = int((e - s) / 0.05) + 1

    def seen(c):
        x = q[np.abs(q[:, k] - c) < 0.02]
        g = np.zeros((na, int((q[:, 2].max() - z0) / 0.1) + 1), np.int32)
        np.add.at(g, (((x[:, 1 - k] - s) / 0.05).astype(int), ((x[:, 2] - z0) / 0.1).astype(int)), 1)
        return g >= 3
    if len(q) < 100:
        return False
    x, y = seen(a), seen(b)
    n = (x & y).sum()
    return bool(n * 0.005 > 0.15 and n > 0.35 * y.sum() and n / x.sum() + n / y.sum() > 0.8)


def floor_of(p, found: list, guess: float) -> float:
    """Pardoseala unei încăperi pline de mobilă: cel mai jos strat de 5 cm care apare în destule locuri din încăperi."""
    import shapely
    q = p[p[:, 2] < guess + 1]
    q = q[shapely.contains_xy(shapely.unary_union(found).buffer(0.04), q[:, 0], q[:, 1])]
    if len(q) < 500:
        return guess
    z0 = float(q[:, 2].min())
    u = np.unique(np.column_stack([np.floor(q[:, :2] / 0.1), np.floor((q[:, 2] - z0) / 0.05)]).astype(np.int64), axis=0)
    n = np.bincount(u[:, 2])
    low = np.flatnonzero(n >= 12)
    return round(z0 + (int(low[0]) + 0.5) * 0.05, 2) if len(low) else guess
