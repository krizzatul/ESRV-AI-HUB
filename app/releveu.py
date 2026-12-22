"""Plan releveu în DXF din nor de puncte: pereți închiși, hașură, uși și ferestre, plus punctele secțiunii pe un strat oprit.

Merge pe clădiri cu pereți perpendiculari. Fețele de perete se caută la 1 cm pe direcțiile clădirii, se leagă două câte două în pereți,
iar golurile se citesc din fațada fiecărui perete (lungime × înălțime). Ce nu se vede în scanare și e dedus se scrie în `notes`.
"""
from dataclasses import dataclass, field
from pathlib import Path

STEP, ALONG, DZ = 0.01, 0.05, 0.10        # rezoluția pe grosime, în lungul peretelui și pe înălțime
THIN, THICK = 0.07, 0.60                  # grosimi de perete acceptate
JOIN = 0.35                               # cât se prelungește un perete ca să închidă colțul


@dataclass
class Face:
    k: int                                # axa perpendiculară pe față
    c: float
    s: float
    e: float
    top: float                            # cât de sus urcă față de pardoseală
    gap: float                            # cât îi lipsește până la tavanul de deasupra ei


@dataclass
class Wall:
    k: int
    lo: float
    hi: float
    s: float
    e: float
    known: bool = True
    leaf: Face | None = None              # ușă de garaj montată pe fața peretelui
    openings: list = field(default_factory=list)


def _roof(p, floor):
    """Cota cea mai de sus pe celule de 20 cm (acoperișul sau tavanul de deasupra)."""
    import numpy as np
    lo = p[:, :2].min(0)
    ij = np.floor((p[:, :2] - lo) / 0.2).astype(np.int64)
    sh = ij.max(0) + 1
    top = np.full(sh, floor)
    np.maximum.at(top, (ij[:, 0], ij[:, 1]), p[:, 2])

    def at(u, v):
        i, j = int((u - lo[0]) / 0.2), int((v - lo[1]) / 0.2)
        return float(top[min(max(i, 0), sh[0] - 1), min(max(j, 0), sh[1] - 1)])
    return at


def _faces(p, k: int, floor: float, roof) -> list:
    import numpy as np
    lo = p[:, :2].min(0)
    pos = np.floor((p[:, k] - lo[k]) / STEP).astype(np.int64)
    al = np.floor((p[:, 1 - k] - lo[1 - k]) / ALONG).astype(np.int64)
    zb = np.floor((p[:, 2] - floor) / DZ).astype(np.int64)
    np_, na, nz = int(pos.max()) + 5, int(al.max()) + 1, int(zb.max()) + 1
    if np_ * na > 30_000_000:
        return []
    keys = [np.unique(((pos + d) * na + al) * nz + zb) for d in (0, 1, 2, 3)]      # fereastră de 4 cm: zgomotul scanerului mobil
    n = np.bincount(np.unique(np.concatenate(keys)) // nz, minlength=np_ * na).reshape(np_, na).astype(np.int16)
    side = np.zeros_like(n)
    side[8:] = n[:-8]
    side[:-8] = np.maximum(side[:-8], n[8:])
    ok = (n >= 4) & (n - side >= 4)                                                # foaie subțire, de cel puțin 40 cm pe verticală: la 8 cm în față și în spate e gol
    del side
    out = []
    score = ok.sum(1)
    while len(out) < 120 and score.max() * ALONG >= 0.5:
        i = int(np.argmax(score))
        x = np.flatnonzero(ok[i])
        for r in np.split(x, np.flatnonzero(np.diff(x) * ALONG > 1.3) + 1):
            bits = np.split(r, np.flatnonzero(np.diff(r) * ALONG > 0.3) + 1)
            while len(bits) > 1 and len(bits[0]) * ALONG < 0.25:                    # canatul unei uși sau un colț de obiect, nu perete
                bits.pop(0)
            while len(bits) > 1 and len(bits[-1]) * ALONG < 0.25:
                bits.pop()
            r = np.concatenate(bits)
            if len(r) * ALONG < 0.5 or len(r) < 0.35 * (r[-1] - r[0] + 1):
                continue
            c0 = lo[k] + (i - 1) * STEP
            m = (np.abs(p[:, k] - c0) < 0.03) & (al >= r[0]) & (al <= r[-1])
            a, z = p[m, 1 - k], p[m, 2]
            ends = np.percentile(a, [0.05, 99.95])
            c = float(np.median(p[m, k]))
            tops = []
            for b in r:
                zz = z[(al[m] == b)]
                w = lo[1 - k] + (b + 0.5) * ALONG
                tops.append((zz.max() - floor, max(roof(*((c + d, w) if k == 0 else (w, c + d))) for d in (-0.2, 0, 0.2)) - zz.max()))
            t, g = np.median(np.array(tops), 0)
            f = Face(k, c, float(ends[0]), float(ends[1]), float(t), float(g))
            if not any(abs(o.c - c) < 0.035 and min(o.e, f.e) - max(o.s, f.s) > 0.5 * (f.e - f.s) for o in out):      # aceeași față, prinsă a doua oară
                out.append(f)
            ok[max(0, i - 5):i + 6, r[0]:r[-1] + 1] = False
        ok[max(0, i - 1):i + 2, x] = False
        score[max(0, i - 5):i + 6] = ok[max(0, i - 5):i + 6].sum(1)
    return out


def _side(p, f: Face) -> int:
    """Partea plină a unei fețe văzute dintr-o singură parte: cea în care scanerul n-a văzut nimic."""
    m = (p[:, 1 - f.k] > f.s) & (p[:, 1 - f.k] < f.e)
    d = p[m, f.k] - f.c
    return 1 if ((d > 0.05) & (d < 1)).sum() < ((d < -0.05) & (d > -1)).sum() else -1


def _walls(p, faces: list, floor: float, notes: list) -> list:
    """Leagă fețele două câte două; o față văzută mai departe decât perechea ei prelungește peretele cu aceeași grosime."""
    import numpy as np
    walls, used = [], set()
    # ușa de garaj: un panou lung sub 2,6 m, cu peretele la 4–16 cm în spatele lui, văzut deasupra
    for i, f in enumerate(faces):
        if f.e - f.s < 1.8:
            continue
        side = _side(p, f)
        if any(g.k == f.k and 0.09 < side * (g.c - f.c) <= THICK and min(g.e, f.e) - max(g.s, f.s) > 0.4 * (f.e - f.s) for g in faces):
            continue                                                # are perete întreg în spate, deci e chiar un perete
        d, a, z = (p[:, f.k] - f.c) * side, p[:, 1 - f.k], p[:, 2] - floor
        m = (np.abs(d) < 0.02) & (a > f.s) & (a < f.e) & (z < 4)
        n = max(int((f.e - f.s) / 0.05), 1)
        g = np.zeros((80, n), bool)
        g[(z[m] / 0.05).astype(int), np.minimum(((a[m] - f.s) / 0.05).astype(int), n - 1)] = True
        x = np.flatnonzero(g[24:34].mean(0) > 0.6)                 # coloanele panoului, între 1,2 și 1,7 m
        if len(x) * 0.05 < 1.8:
            continue
        rows = np.append(g[:, x].mean(1) > 0.6, [False, False])
        r = 30
        while rows[r] or rows[r + 1]:                              # cât e continuu; mai sus pot fi buiandrugul și tavanul
            r += 1
        top = float(r) * 0.05
        m = (d > 0.035) & (d < 0.16) & (a > f.s) & (a < f.e) & (z > top + 0.15) & (z < top + 0.6)
        if top > 2.9 or len(np.unique((a[m] / 0.1).astype(int))) * 0.1 < 0.5 * (f.e - f.s) or g[int(top / 0.05) + 3:int(top / 0.05) + 9, x].mean() > 0.3:
            continue
        if np.mean(np.abs(d[m] - np.median(d[m])) < 0.02) < 0.6:    # în spate trebuie să fie un plan, nu acoperișul
            continue
        back = f.c + side * float(np.median(d[m]))
        m = (d > -0.12) & (d < 0.2) & (z > 0.9) & (z < 1.8)
        cols = np.floor((a[m] - f.s) / 0.05).astype(int)
        med, wide = np.full(n, np.nan), np.full(n, np.nan)
        for c in range(n):
            v = d[m][cols == c]
            if len(v) > 50:
                med[c], wide[c] = np.median(v), np.ptp(np.percentile(v, [10, 90]))
        mid = np.arange(n)
        core = (np.abs(med) < 0.03) & (wide < 0.035)
        if core.sum() < 20:
            continue
        line = np.polyval(np.polyfit(mid[core], med[core], 1), mid)   # panoul poate fi puțin strâmb față de pereți
        flat = (np.abs(med - line) < 0.01) & (wide < 0.065)
        clean = []
        for way in (-1, 1):                                        # din mijloc spre margini, până unde încep șina și montantul
            c = int(np.median(np.flatnonzero(core)))
            while 0 <= c + way < n and (flat[c + way] or (0 <= c + 2 * way < n and flat[c + 2 * way])):
                c += way
            clean.append(c if flat[c] else c - way)
        s0, e0 = f.s + float(clean[0]) * 0.05, f.s + float(clean[-1] + 1) * 0.05
        near = [med[c] for c in range(n) if (c < clean[0] or c > clean[-1]) and 0.012 < med[c] - line[c] < 0.16 and wide[c] < 0.06]
        if len(near) >= 2:                                         # lângă ușă se vede chiar fața peretelui
            back = f.c + side * float(np.median(near))
        leaf = Face(f.k, f.c, s0, e0, top, f.gap)
        same = [f, *(q for q in faces if q.k == f.k and abs(q.c - back) < 0.06 and q.s < f.e and q.e > f.s)]        # montanții lați: peretele ține până la colțuri
        walls.append(Wall(f.k, min(back, back + side), max(back, back + side), min(q.s for q in same), max(q.e for q in same), False, leaf))
        used |= {j for j, g in enumerate(faces) if g.k == f.k and abs(g.c - f.c) < 0.17 and g.s < f.e and g.e > f.s}
    good = [f for i, f in enumerate(faces) if i not in used and (f.gap < 0.45 or f.top > 2.4)]
    pairs = []
    for i, a in enumerate(good):
        for b in good[i + 1:]:
            lo, hi = sorted((a, b), key=lambda f: f.c)
            both = min(a.e, b.e) - max(a.s, b.s)
            if a.k == b.k and THIN <= hi.c - lo.c <= THICK and both >= 0.5:
                pairs.append((hi.c - lo.c, lo, hi))
    done = {id(f): [] for f in good}

    def free(f, s, e):
        return all(min(e, y) - max(s, x) < 0.3 for x, y in done[id(f)])
    for _, a, b in sorted(pairs, key=lambda x: x[0]):
        s, e = max(a.s, b.s), min(a.e, b.e)
        if free(a, s, e) and free(b, s, e):
            done[id(a)].append((s, e))
            done[id(b)].append((s, e))
            walls.append(Wall(a.k, a.c, b.c, s, e))
    for w in [w for w in walls if w.known]:
        for f in good:
            if f.k != w.k or min(abs(f.c - w.lo), abs(f.c - w.hi)) > 0.02 or f.e < w.s or f.s > w.e:
                continue
            for s, e in ((f.s, w.s), (w.e, f.e)):
                if e - s >= 0.6 and free(f, s, e):
                    done[id(f)].append((s, e))
                    w.s, w.e = min(w.s, s), max(w.e, e)
                    notes.append(f"Un perete de {w.hi - w.lo:.2f} m are {e - s:.1f} m văzuți doar pe o parte; grosimea e continuată din restul lui.")
    real = [w.hi - w.lo for w in walls if w.known and w.hi - w.lo > 0.08]
    guess = float(np.median(real)) if real else 0.25
    ext = [w.hi - w.lo for w in walls if w.known and w.e - w.s > 2 and w.hi - w.lo > 0.18]
    guess_out = float(np.median(ext)) if ext else guess
    for w in walls:
        if w.leaf:
            side = 1 if w.lo >= w.leaf.c else -1
            w.lo, w.hi = (w.lo, w.lo + guess_out) if side > 0 else (w.hi - guess_out, w.hi)
            notes.append(f"Peretele cu ușa de garaj nu e văzut din exterior: grosimea de {guess_out:.2f} m e presupusă.")
    for f in good:
        if not done[id(f)] and f.e - f.s >= 1.2:
            side = _side(p, f)
            walls.append(Wall(f.k, *sorted((f.c, f.c + side * guess_out)), f.s, f.e, False))
    return walls


def _join(walls: list) -> list:
    """Închide colțurile și scoate ce nu se leagă de niciun alt perete (dulapuri, panouri)."""
    for _ in range(2):
        for w in walls:
            for q in walls:
                if q.k == w.k or w.hi < q.s - JOIN or w.lo > q.e + JOIN:
                    continue
                if q.lo - JOIN <= w.s <= q.hi + JOIN:
                    w.s = min(w.s, q.lo) if w.s > q.lo else q.lo
                if q.lo - JOIN <= w.e <= q.hi + JOIN:
                    w.e = max(w.e, q.hi) if w.e < q.hi else q.hi

    def touches(w, q):
        return q.k != w.k and q.s - 0.02 <= w.hi and w.lo <= q.e + 0.02 and w.s <= q.hi + 0.02 and w.e >= q.lo - 0.02
    while True:
        keep = [w for w in walls if sum(touches(w, q) for q in walls) >= (1 if w.known else 2)]
        if len(keep) == len(walls):
            return walls
        walls = keep


def _openings(p, w: Wall, floor: float, notes: list) -> None:
    import numpy as np
    if w.leaf:
        w.openings.append({"s": w.leaf.s, "e": w.leaf.e, "kind": "garaj", "sill": 0.0, "top": round(w.leaf.top, 2)})
        return
    d = 0.02
    na, nz = int((w.e - w.s) / d) + 1, int(2.6 / d)

    def front(c, tol=0.035):
        m = (np.abs(p[:, w.k] - c) < tol) & (p[:, 1 - w.k] > w.s) & (p[:, 1 - w.k] < w.e) & (p[:, 2] >= floor) & (p[:, 2] < floor + 2.59)
        x = np.zeros((nz, na), bool)
        x[((p[m, 2] - floor) / d).astype(int), np.minimum(((p[m, 1 - w.k] - w.s) / d).astype(int), na - 1)] = True
        return x
    g1, g2 = front(w.lo), front(w.hi)
    g = g1 | g2

    def rows(x, y):
        return slice(int(x / d), int(y / d))
    found = []
    for z0, z1 in ((1.0, 1.5), (1.4, 1.7)):
        m1, m2 = g1[rows(z0, z1)].mean(0), g2[rows(z0, z1)].mean(0)
        empty = (np.minimum(m1, m2) < 0.12) & (np.maximum(m1, m2) < 0.5)            # o față poate prinde mânerul sau tocul; plin pe o parte = perete
        x = np.flatnonzero(~empty)
        if not len(x):
            continue
        for i, j in zip(x, x[1:]):
            if (j - i) * d >= 0.4 and all(o[1] <= i or o[0] >= j for o in found):
                found.append((int(i), int(j), z0, z1))
    thin = [front(c, 0.015) for c in (w.lo, w.hi)]

    def edge(i, way, z0, z1):
        """Golul de zidărie: cel mai larg dintre fețe. Tocul, spaletul și foaia deschisă acoperă marginea doar pe una dintre ele."""
        best = i
        for x in thin:
            m = x[rows(z0, z1)].mean(0)
            t = i
            while 0 <= t < na and m[t] < 0.5 and abs(t - i) * d <= 0.2:
                t += way
            if 0 <= t < na and m[t] >= 0.5 and (t - best) * way > 0:
                best = t
        return best
    for i, j, z0, z1 in sorted(found):
        s, e = edge(i, -1, z0, z1) + 1, edge(j, 1, z0, z1)
        inner = g[:, i + 1:j].mean(1)
        full = np.maximum(g1[:, i + 1:j].mean(1), g2[:, i + 1:j].mean(1))
        up = np.flatnonzero(inner[int(z1 / d):] > 0.5)
        jambs = min(g[rows(0.4, 2.0), max(0, s - 8):s].any(1).mean(), g[rows(0.4, 2.0), e:e + 8].any(1).mean())
        if not len(up) and jambs > 0.7:                          # margini drepte de jos până sus: trecere fără buiandrug
            w.openings.append({"s": w.s + s * d, "e": w.s + e * d, "kind": "gol", "sill": 0.0, "top": 2.6})
            continue
        if not len(up):                                          # parte nescanată
            notes.append(f"Un gol de {(e - s) * d:.2f} m nu are partea de sus vizibilă; l-am lăsat perete plin. De verificat.")
            continue
        down = [r for r in range(7, int(z0 / d)) if full[r] > 0.4 and full[r - 7:r].mean() > 0.6]      # parapet, nu un obiect din ușă
        top, sill = z1 + float(up[0]) * d, float(down[-1] + 1) * d if len(down) else 0.0
        near = g[rows(0.1, 0.6), max(0, s - 8):s].any(1).mean(), g[rows(0.1, 0.6), e:e + 8].any(1).mean()
        kind = "fereastra" if sill > 0.3 else "usa"
        if kind == "usa" and (e - s) * d > 2.6:
            kind = "gol"
        if kind == "usa" and max(near) < 0.3:
            notes.append(f"Golul de {(e - s) * d:.2f} m nu e scanat jos: l-am desenat ca ușă, dar poate fi fereastră.")
        w.openings.append({"s": w.s + s * d, "e": w.s + e * d, "kind": kind, "sill": round(sill, 2), "top": round(top, 2)})


def _frames(p, w: Wall, walls: list, floor: float, notes: list) -> None:
    """Geamuri și uși închise, pline pe ambele fețe: tocul lor lasă puncte în mijlocul grosimii, unde un perete nu are."""
    import numpy as np
    if not w.known:
        return
    m = (np.abs(p[:, w.k] - (w.lo + w.hi) / 2) < 0.012) & (p[:, 1 - w.k] > w.s + 0.1) & (p[:, 1 - w.k] < w.e - 0.1) & (p[:, 2] < floor + 2.4)
    if m.sum() < 50:
        return
    for q in walls:                                              # fețele pereților care se îmbină aici nu sunt tocuri
        if q.k != w.k and q.s - 0.05 < w.hi and q.e + 0.05 > w.lo:
            m &= (p[:, 1 - w.k] < q.lo - 0.05) | (p[:, 1 - w.k] > q.hi + 0.05)
    if m.sum() < 50:
        return
    a, z = ((p[m, 1 - w.k] - w.s) / 0.02).astype(int), p[m, 2] - floor
    key = np.unique(a * 100 + np.clip((z / 0.05).astype(int), 0, 99))
    n = np.bincount(key // 100, minlength=int(a.max()) + 1)
    x = np.flatnonzero(n >= 8)
    if not len(x):
        return
    for r in np.split(x, np.flatnonzero(np.diff(x) > 3) + 1):
        s, e = w.s + r[0] * 0.02, w.s + (r[-1] + 1) * 0.02
        if e - s < 0.4 or e - s > 3 or len(r) < 0.6 * (r[-1] - r[0] + 1) or any(o["s"] < e + 0.1 and o["e"] > s - 0.1 for o in w.openings):
            continue
        zz = z[(a >= r[0]) & (a <= r[-1])]
        sill, top = (float(v) for v in np.percentile(zz, [2, 98]))
        if top - sill < 0.25:
            continue
        kind = "fereastra" if sill > 0.45 else "usa"
        w.openings.append({"s": s, "e": e, "kind": kind, "sill": round(sill, 2) if kind == "fereastra" else 0.0, "top": round(top, 2)})
        notes.append(f"{'Fereastra' if kind == 'fereastra' else 'Ușa'} de {e - s:.2f} m e găsită după tocul din grosimea peretelui; verific-o.")


def _swing(p, w: Wall, walls: list, o: dict, floor: float, inside) -> None:
    """Balamaua și partea în care se deschide: din foaia de ușă, dacă a fost scanată deschisă; altfel spre încăpere."""
    import numpy as np
    r = o["e"] - o["s"]
    z = p[(p[:, 2] > floor + 0.9) & (p[:, 2] < floor + 1.6)]
    for q in walls:                                              # un perete de lângă gol seamănă cu o foaie deschisă
        z = z[~((z[:, q.k] > q.lo - 0.05) & (z[:, q.k] < q.hi + 0.05) & (z[:, 1 - q.k] > q.s) & (z[:, 1 - q.k] < q.e))]
    best, home = (0.0, None), inside(w, o)
    for h, sg in ((o["s"], 1), (o["e"], -1)):
        for face, side in ((w.lo, -1), (w.hi, 1)):
            x, y = (z[:, 1 - w.k] - h) * sg, (z[:, w.k] - face) * side
            m = (y > 0.08) & (y < r + 0.05) & (np.abs(x) < r + 0.05)
            if m.sum() < 100:
                continue
            x, y = x[m], y[m]
            for off in (0, 0.05, 0.1):                              # foaia stă lângă marginea golului, după toc
                for t in range(20, 176, 5):
                    co, si = np.cos(np.radians(t)), np.sin(np.radians(t))
                    along = (x - off) * co + y * si
                    k = (np.abs((x - off) * si - y * co) < 0.035) & (along > 0.1) & (along < r - off)
                    cover = len(np.unique((along[k] / 0.05).astype(int))) / max((r - off - 0.1) / 0.05, 1)
                    cover = min(cover, 1) + (0.25 if side == home else 0) if cover >= 0.6 else 0     # în fața casei se poate afla orice obiect
                    if cover > best[0]:
                        best = (cover, (h, sg, side))
    if best[0] >= 0.7:
        o["hinge"], o["dir"], o["side"], o["seen"] = *best[1], True
    else:
        o["hinge"], o["dir"], o["side"], o["seen"] = o["s"], 1, home, False


def _box(w: Wall, s: float, e: float, lo=None, hi=None):
    from shapely.geometry import box
    lo, hi = w.lo if lo is None else lo, w.hi if hi is None else hi
    return box(lo, s, hi, e) if w.k == 0 else box(s, lo, e, hi)


def plan(p, floor: float):
    """p: puncte pe direcția pereților (u, v, z). Întoarce {solid, rooms, walls, notes} sau None când nu iese un plan închis."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union
    notes: list = []
    q = p[(p[:, 2] > floor + 0.3) & (p[:, 2] < floor + 2.6)]
    if len(q) < 2000:
        return None
    roof = _roof(p[p[:, 2] > floor], floor)
    faces = _faces(q, 0, floor, roof) + _faces(q, 1, floor, roof)
    walls = _join(_walls(p[p[:, 2] > floor + 0.3], faces, floor, notes))
    if len(walls) < 4:
        return None
    full = unary_union([_box(w, w.s, w.e) for w in walls]).buffer(0.004, join_style=2).buffer(-0.004, join_style=2)
    polys = list(full.geoms) if full.geom_type == "MultiPolygon" else [full]
    rooms = sorted((Polygon(r) for g in polys for r in g.interiors if Polygon(r).area > 0.6), key=lambda r: -r.area)
    if not rooms:
        return None
    low = p[(p[:, 2] < floor + 2.6)]
    cuts = []
    for w in walls:
        _openings(low, w, floor, notes)
        _frames(low, w, walls, floor, notes)
        for o in w.openings:
            cuts.append(_box(w, o["s"], o["e"], w.lo - 0.01, w.hi + 0.01))

    def inside(w, o):
        mid = (o["s"] + o["e"]) / 2
        for side, c in ((1, w.hi + 0.3), (-1, w.lo - 0.3)):
            if any(r.contains(Point(*((c, mid) if w.k == 0 else (mid, c)))) for r in rooms):
                return side
        return 1
    for w in walls:
        for o in w.openings:
            if o["kind"] == "usa":
                _swing(low, w, walls, o, floor, inside)
                if not o["seen"]:
                    notes.append(f"Ușa de {o['e'] - o['s']:.2f} m: sensul de deschidere e presupus.")
    solid = full.difference(unary_union(cuts)) if cuts else full
    return {"solid": solid, "rooms": rooms, "walls": walls, "notes": list(dict.fromkeys(notes))}


# ============================================================ desenul
def _symbol(line, arc, w: Wall, o: dict) -> None:
    """Simbolurile din releveul-model al lui IGM. Coordonate: (în lungul peretelui, pe grosime)."""
    s, e, lo, hi, mid = o["s"], o["e"], w.lo, w.hi, (w.lo + w.hi) / 2
    if o["kind"] == "fereastra":                                  # conturul golului și axul
        for a, b in (((s, lo), (e, lo)), ((e, lo), (e, hi)), ((e, hi), (s, hi)), ((s, hi), (s, lo)), ((s, mid), (e, mid))):
            line(a, b)
    elif o["kind"] == "usa":                                      # foaia, din axul peretelui, și arcul
        h, r = o["hinge"], e - s
        tip = (h, mid + o["side"] * r)
        line((h, mid), tip)
        arc((h, mid), r, (h + o["dir"] * r, mid), tip)
    elif o["kind"] == "garaj":                                    # panourile ridicate sub tavan și săgeata de deschidere
        way, c = (-1 if w.leaf.c < mid else 1), (s + e) / 2
        for i in range(7):
            line((s, mid + way * i * 0.1), (e, mid + way * i * 0.1))
        for x in (s, e):
            line((x, mid), (x, mid + way))
        tip = (c, mid + way * 0.6)
        line((c, mid), tip)
        for x in (-0.0761, 0.0761):
            line(tip, (c + x, mid + way * 0.4348))
    else:
        for c in (lo, hi):
            line((s, c), (e, c))


# stilul de cotare „Plan Releveu” și foaia A4 din desenul-model al lui IGM: planul iese fără cote, dar gata de cotat și de tipărit
_DIM = {"dimasz": 0.08, "dimexo": 0.625, "dimdli": 0.2, "dimexe": 1.25, "dimtxt": 2.5, "dimcen": 0.0, "dimlfac": 100.0, "dimgap": 0.05, "dimse1": 1, "dimse2": 1,
        "dimtad": 1, "dimzin": 8, "dimazin": 3, "dimtofl": 1, "dimsoxd": 1, "dimdec": 0, "dimtdec": 0, "dimlunit": 2, "dimdsep": 44, "dimatfit": 2, "dimtih": 0,
        "dimtoh": 0, "dimtxsty": "Standard"}
_SHEET = {"plot_configuration_file": "KONICA MINOLTA C224", "paper_size": "ISO_A4_(210.00_x_297.00_MM)", "left_margin": 7.5, "bottom_margin": 20.0, "right_margin": 7.5,
          "top_margin": 20.0, "paper_width": 210.0, "paper_height": 297.0, "plot_layout_flags": 688, "plot_rotation": 1, "plot_paper_units": 1, "plot_type": 5, "standard_scale_type": 16,
          "scale_numerator": 1.0, "scale_denominator": 1.0, "current_style_sheet": "CAD.ctb", "limmin": (-20, -7.5), "limmax": (277, 202.5)}


def dxf(res: dict, points, back, path: Path) -> None:
    """Straturile lui IGM: Cladiri, Hasura, Usi-Ferestre, PointCloud (oprit). back: (u, v) → coordonatele desenului."""
    import math

    import ezdxf
    doc = ezdxf.new("R2004", setup=False)
    doc.header["$INSUNITS"], doc.header["$MEASUREMENT"] = 6, 1
    for name, color, weight in (("Cladiri", 6, 25), ("Hasura", 8, 9), ("Usi-Ferestre", 1, 25), ("PointCloud", 252, 9)):
        doc.layers.add(name, color=color, lineweight=weight)
    doc.layers.get("PointCloud").off()
    doc.dimstyles.add("Plan Releveu", dxfattribs=_DIM)
    doc.header["$DIMSTYLE"] = "Plan Releveu"
    doc.layout("Layout1").dxf_layout.update_dxf_attribs(_SHEET)
    ms = doc.modelspace()
    for q in points:
        ms.add_point(back(*q), dxfattribs={"layer": "PointCloud"})
    solid = res["solid"]
    for g in (solid.geoms if solid.geom_type == "MultiPolygon" else [solid]):
        if g.area < 0.005:
            continue
        rings = [[back(*c) for c in r.coords[:-1]] for r in (g.exterior, *g.interiors)]
        h = ms.add_hatch(color=9, dxfattribs={"layer": "Hasura"})
        h.set_solid_fill(color=9)
        for i, r in enumerate(rings):
            h.paths.add_polyline_path(r, is_closed=True, flags=1 if i == 0 else 16)
        for r in rings:
            ms.add_lwpolyline(r, close=True, dxfattribs={"layer": "Cladiri"})
    for w in res["walls"]:
        def pt(a, c, w=w):
            return back(c, a) if w.k == 0 else back(a, c)

        def line(a, b, pt=pt):
            ms.add_line(pt(*a), pt(*b), dxfattribs={"layer": "Usi-Ferestre"})

        def arc(c, r, a, b, pt=pt):
            c, a, b = pt(*c), pt(*a), pt(*b)
            t0, t1 = (math.degrees(math.atan2(q[1] - c[1], q[0] - c[0])) % 360 for q in (a, b))
            if (t1 - t0) % 360 > 180:
                t0, t1 = t1, t0
            ms.add_arc(c, r, t0, t1, dxfattribs={"layer": "Usi-Ferestre"})
        for o in w.openings:
            _symbol(line, arc, w, o)
    doc.saveas(path)


def make(p, floors: list, back, out: Path, step) -> tuple:
    """Câte un DXF pentru fiecare nivel. Întoarce (fișiere, imagini, text pentru model)."""
    import numpy as np

    from .cloud import wall_cells
    files, images, txt = [], [], []
    for i, f in enumerate(floors[:6]):
        end = floors[i + 1] - 0.05 if i + 1 < len(floors) else np.inf
        q = p[(p[:, 2] > f - 0.1) & (p[:, 2] < end)]
        step("Desenez releveul" + (f", nivelul {i + 1} din {len(floors)}" if len(floors) > 1 else ""), i, len(floors))
        res = plan(q, f) if len(q) > 2000 else None
        name = f"nivelul {i + 1}" if len(floors) > 1 else ""
        if not res:
            txt.append(f"Releveu{' ' + name if name else ''}: din puncte nu a ieșit un contur închis de pereți, deci nu există DXF.")
            continue
        cut = q[np.abs(q[:, 2] - f - 1.2) < 0.06, :2]
        cut = np.unique(np.round(cut, 2), axis=0)
        cut = cut[::max(1, -(-len(cut) // 60_000))]
        n = len(files) + 1
        if back:
            put = back
        else:                                                    # nor negeoreferențiat: planul stă drept, cu ușa de garaj jos, ca în model
            g = next((w for w in res["walls"] if w.leaf), None)
            way = (g.k, g.leaf.c < g.lo + 0.02) if g else (1, False)

            def put(u, v, way=way):
                return {(0, True): (v, -u), (0, False): (-v, u), (1, True): (-u, -v), (1, False): (u, v)}[way]
        dxf(res, cut.tolist(), put, out / f"releveu{n}.dxf")
        picture(out / f"releveu{n}.dxf", out / f"plan{n}.jpg")
        files.append({"file": f"releveu{n}.dxf", "title": name})
        images.append({"file": f"plan{n}.jpg", "title": "Planul releveu desenat de program" + (f", {name}" if name else "")})
        w, _ = wall_cells(q[(q[:, 2] > f + 0.3) & (q[:, 2] < f + 2.0)])
        near = np.zeros(len(w), bool)
        for x in res["walls"]:
            a, c = w[:, 1 - x.k], w[:, x.k]
            near |= (a > x.s - 0.05) & (a < x.e + 0.05) & (c > min(x.lo, x.leaf.c if x.leaf else x.lo) - 0.05) & (c < x.hi + 0.05)
        part = float(near.mean()) if len(w) else 1.0
        if part < 0.6:
            res["notes"].append(f"Doar {part * 100:.0f}% din suprafețele verticale scanate se regăsesc în plan: pot lipsi pereți oblici, curbi sau despărțituri. Compară cu stratul PointCloud.")
        kinds = {"usa": "ușă", "fereastra": "fereastră", "garaj": "ușă de garaj", "gol": "gol"}
        op = [f"{kinds[o['kind']]} {o['e'] - o['s']:.2f} m lățime, " + (f"parapet {o['sill']:.2f} m, " if o["kind"] == "fereastra" else "") + f"partea de sus la {o['top']:.2f} m"
              for x in res["walls"] for o in x.openings]
        b = res["solid"].bounds
        txt += [f"PLAN RELEVEU{' ' + name if name else ''} (desenat de program; fișierul DXF se descarcă din butonul „Releveu DXF” de lângă fișierul atașat):",
                f"- dimensiuni exterioare maxime {b[2] - b[0]:.2f} × {b[3] - b[1]:.2f} m;",
                "- încăperi, arie între pereți: " + "; ".join(f"{r.area:.2f} m² ({r.bounds[2] - r.bounds[0]:.2f} × {r.bounds[3] - r.bounds[1]:.2f} m)" for r in res["rooms"]) + ";",
                "- goluri (înălțimi față de pardoseală): " + ("; ".join(op) or "niciunul găsit") + ".",
                *(["- de verificat pe teren: " + " ".join(res["notes"])] if res["notes"] else [])]
    return files, images, "\n".join(txt)


def picture(path: Path, out: Path) -> None:
    """Imaginea planului, desenată din DXF-ul scris: ce se vede aici e chiar ce se deschide în AutoCAD."""
    import ezdxf
    from PIL import Image, ImageDraw
    ms = ezdxf.readfile(path).modelspace()
    xy = [c[:2] for e in ms.query('LWPOLYLINE') for c in e.get_points("xy")] + [tuple(c)[:2] for e in ms.query("LINE") for c in (e.dxf.start, e.dxf.end)]
    x0, y0, x1, y1 = min(c[0] for c in xy), min(c[1] for c in xy), max(c[0] for c in xy), max(c[1] for c in xy)
    k = 2400 / max(x1 - x0, y1 - y0, 0.1)
    im = Image.new("RGB", (int((x1 - x0) * k) + 160, int((y1 - y0) * k) + 160), "white")
    d = ImageDraw.Draw(im)

    def px(c):
        return 80 + (c[0] - x0) * k, im.height - 80 - (c[1] - y0) * k
    for h in ms.query("HATCH"):
        for i, r in enumerate(h.paths):
            d.polygon([px(c) for c in r.vertices], fill=(178, 178, 178) if i == 0 else "white")
    for e in ms.query("LWPOLYLINE"):
        c = [px(q) for q in e.get_points("xy")]
        d.line(c + c[:1], fill=(20, 20, 20), width=5)
    for e in ms.query("LINE"):
        d.line([px(e.dxf.start), px(e.dxf.end)], fill=(200, 30, 30), width=4)
    for e in ms.query("ARC"):
        d.line([px(q) for q in e.flattening(0.002)], fill=(200, 30, 30), width=3)
    im.resize((im.width // 2, im.height // 2), Image.LANCZOS).save(out, "JPEG", quality=90)
