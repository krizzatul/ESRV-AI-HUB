"""Releveul unei case mobilate: încăperile se citesc de sub tavan, golurile din grosimea pereților."""
import numpy as np
import pytest

from app import releveu

rng = np.random.default_rng(5)


def sheet(k, c, a, z, holes=()):
    """Perete perpendicular pe axa k, la poziția c, pe lungimea a și înălțimea z, fără dreptunghiurile din holes."""
    n = int((a[1] - a[0]) * (z[1] - z[0]) * 5000)
    u, h = rng.uniform(*a, n), rng.uniform(*z, n)
    for s, e, lo, hi in holes:
        m = (u > s) & (u < e) & (h > lo) & (h < hi)
        u, h = u[~m], h[~m]
    x = np.empty((len(u), 3))
    x[:, k], x[:, 1 - k], x[:, 2] = c, u, h
    return x


def flat(u, v, z):
    n = int((u[1] - u[0]) * (v[1] - v[0]) * 5000)
    return np.column_stack([rng.uniform(*u, n), rng.uniform(*v, n), np.full(n, z)])


def reveal(k, lo, hi, s, e, sill, top):
    """Glafurile și buiandrugul unui gol, plus pervazul la ferestre."""
    out = []
    for at in (s, e):
        out.append(sheet(1 - k, at, (lo, hi), (sill, top)))
    for z in (sill, top) if sill else (top,):
        out.append(flat((lo, hi), (s, e), z) if k == 0 else flat((s, e), (lo, hi), z))
    return out


def house(wardrobe=True):
    """Cameră 5 × 4 m și baie 1,5 × 4 m, despărțite de un perete de 12 cm; exterior de 30 cm văzut doar pe latura de jos."""
    door, win, bath = (5.0, 5.12, 0.4, 1.2, 0, 2.05), (-0.3, 0, 1.5, 3.3, 0.85, 2.0), (6.62, 6.92, 2, 2.6, 1.3, 2.0)
    front = (-0.3, 0, 3.6, 4.5, 0, 2.05)
    p = [sheet(0, 0, (0, 4), (1.0, 2.6)), sheet(0, 5.0, (0, 4), (1.6, 2.6), [(0.4, 1.2, 0, 2.05)]), sheet(0, 5.0, (0, 1.5), (0.3, 2.6), [(0.4, 1.2, 0, 2.05)]),
         sheet(1, 0, (0, 5), (0.2, 2.6), [(1.5, 3.3, 0.85, 2.0), (3.6, 4.5, 0, 2.05)]), sheet(1, 4, (0, 5), (1.9 if wardrobe else 0.3, 2.6)),
         sheet(0, 5.12, (0, 4), (0.9, 2.6), [(0.4, 1.2, 0, 2.05)]), sheet(0, 6.62, (0, 4), (0.9, 2.6), [(2, 2.6, 1.3, 2.0)]),
         sheet(1, 0, (5.12, 6.62), (0.9, 2.6)), sheet(1, 4, (5.12, 6.62), (0.9, 2.6)),
         sheet(1, -0.3, (-0.3, 6.92), (-0.2, 2.2), [(1.5, 3.3, 0.85, 2.0), (3.6, 4.5, 0, 2.05)]),
         flat((0, 5), (0, 4), 2.6), flat((5.12, 6.62), (0, 4), 2.6), flat((-0.3, 6.9), (-0.9, -0.3), 2.2),           # tavane și streașină
         *reveal(0, *door), *reveal(1, *win), *reveal(0, *bath), *reveal(1, *front),
         sheet(1, 3.4, (0.3, 3.2), (0.1, 1.9)), sheet(0, 3.2, (3.4, 4), (0.1, 1.9)), flat((0.3, 3.2), (3.4, 4), 1.9),      # dulap lipit de perete
         sheet(1, 0.12, (2.2, 2.7), (0.7, 2.1)),                                                                          # draperie
         sheet(0, 6.77, (2, 2.6), (1.3, 2.0)), flat((0.5, 1.5), (0.5, 1), 0.0)]
    x = np.vstack(p)
    return x + rng.normal(0, 0.004, x.shape)


@pytest.mark.parametrize("wardrobe", [True, False])
def test_casa_mobilata(wardrobe):
    r = releveu.plan(house(wardrobe), 0.0)
    assert [pytest.approx(a, abs=0.25) for a in (20, 6)] == [x.area for x in r["rooms"]]
    walls = {(w.k, round(w.lo, 1)): w for w in r["walls"]}
    assert abs(walls[(0, 5.0)].hi - walls[(0, 5.0)].lo - 0.12) < 0.015                       # peretele subțire dintre încăperi
    front = next(w for w in r["walls"] if w.k == 1 and abs(w.hi) < 0.02 and w.known)
    assert front.lo == pytest.approx(-0.3, abs=0.01)
    ops = sorted((o["kind"], w.k, o["s"], o["e"]) for w in r["walls"] for o in w.openings)
    want = [("fereastra", 0, 2.0, 2.6), ("fereastra", 1, 1.5, 3.3), ("usa", 0, 0.4, 1.2), ("usa", 1, 3.6, 4.5)]
    assert len(ops) == 4
    for got, w in zip(ops, want):
        assert got[:2] == w[:2] and got[2:] == pytest.approx(w[2:], abs=0.04)


def test_pardoseala_estimata():
    """Aproape toată pardoseala e acoperită: cota se caută în încăperi, nu de unde încep pereții din afară."""
    r = releveu.plan(house(), 0.5, sure=False)
    assert r["floor"] == pytest.approx(0.0, abs=0.12) and len(r["rooms"]) == 2


def test_grinda_nu_e_perete():
    p = [sheet(k, c, a, (0.1, 2.6)) for k, c, a in ((0, 0, (0, 5)), (0, 4, (0, 5)), (1, 0, (0, 4)), (1, 5, (0, 4)))]
    p += [flat((0, 4), (0, 2.4), 2.6), flat((0, 4), (2.6, 5), 2.6), flat((0, 4), (0, 5), 0), sheet(1, 2.4, (0, 4), (2.3, 2.6)), sheet(1, 2.6, (0, 4), (2.3, 2.6)), flat((0, 4), (2.4, 2.6), 2.3)]
    x = np.vstack(p)
    r = releveu.plan(x + rng.normal(0, 0.004, x.shape), 0.0)
    assert len(r["rooms"]) == 1 and r["rooms"][0].area == pytest.approx(20, abs=0.3)


def test_usa_lata_are_doua_foi():
    lines, arcs = [], []
    w = releveu.Wall(1, 0, 0.3, 0, 5)
    releveu._symbol(lambda a, b: lines.append((a, b)), lambda *a: arcs.append(a), w, {"s": 1, "e": 2.5, "kind": "usa", "hinge": 1, "dir": 1, "side": 1})
    assert len(arcs) == 2 and arcs[0][1] == 0.75


def test_dulap_pana_aproape_de_tavan():
    """Un dulap înalt în colțul băii nu taie colțul din plan."""
    x = [sheet(0, 5.5, (3.2, 4), (0.1, 2.56)), sheet(1, 3.2, (5.12, 5.5), (0.1, 2.56))]
    r = releveu.plan(np.vstack([house(), *x]), 0.0)
    assert sorted(round(a.area) for a in r["rooms"]) == [6, 20]
