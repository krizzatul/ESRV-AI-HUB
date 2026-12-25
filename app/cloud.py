"""Nori de puncte din scanare laser (E57, LAS, LAZ, PLY, PTS, XYZ) pentru chat: dimensiuni, niveluri și trei imagini.

Fișierul se citește pe bucăți, iar pentru calcule se păstrează cel mult KEEP puncte, alese uniform. Nivelurile vin din
suprafața orizontală acoperită la fiecare înălțime, nu din numărul de puncte: scanerul mobil lasă densități foarte inegale.
Rulează în procesul separat attwork.
"""
from pathlib import Path

KEEP = 12_000_000
BLOCK = 4_000_000
PX = 1300


class CloudError(ValueError):
    pass


# ============================================================ citire pe bucăți: (total estimat, generator de N×3)
def _partial(got: int, want: int) -> CloudError:
    a, b = (f"{n:,}".replace(",", ".") for n in (got, want))
    return CloudError(f"Norul s-a citit doar parțial: {a} din {b} puncte. Cotele și releveul nu ar fi sigure, așa că nu le calculez. Fișierul e probabil incomplet: copiază-l sau exportă-l din nou.")


def _las(path: Path):
    import laspy
    import numpy as np
    r = laspy.open(path)

    def gen():
        got = 0
        with r:
            for p in r.chunk_iterator(BLOCK):
                got += len(p)
                yield np.column_stack([np.asarray(p.x), np.asarray(p.y), np.asarray(p.z)])
        if got < r.header.point_count:                            # un fișier tăiat se poate termina fără eroare
            raise _partial(got, r.header.point_count)
    return r.header.point_count, gen()


def _e57(path: Path):
    import numpy as np
    import pye57
    f = pye57.E57(str(path))
    heads = [f.get_header(i) for i in range(f.scan_count)]

    def gen():
        for h in heads:
            if not h.point_count:
                continue
            have = set(h.point_fields)
            cart = [c for c in ("cartesianX", "cartesianY", "cartesianZ") if c in have]
            pol = [c for c in ("sphericalRange", "sphericalAzimuth", "sphericalElevation") if c in have]
            names = cart if len(cart) == 3 else pol
            if len(names) != 3:
                raise CloudError("Fișierul E57 nu conține coordonate pe care să le pot citi.")
            bad = "cartesianInvalidState" if names is cart else "sphericalInvalidState"
            data, bufs = f.make_buffers(names + ([bad] if bad in have else []), min(BLOCK, h.point_count))
            rd = h.points.reader(bufs)
            rot, tr = (h.rotation_matrix, h.translation) if h.has_pose() else (None, None)
            got = 0
            while n := rd.read():
                got += n
                a = np.column_stack([data[c][:n] for c in names]).astype(np.float64)
                if bad in data:
                    a = a[data[bad][:n] == 0]
                if names is pol:
                    r, az, el = a.T
                    a = np.column_stack([r * np.cos(el) * np.cos(az), r * np.cos(el) * np.sin(az), r * np.sin(el)])
                yield a @ np.asarray(rot).T + np.asarray(tr) if rot is not None else a
            rd.close()
            if got < h.point_count:
                raise _partial(got, h.point_count)
    return sum(h.point_count for h in heads), gen()


def _ascii(path: Path, skip: int = 0, cols=(0, 1, 2), limit: int = 0):
    """Text cu coloane separate prin spațiu, virgulă, punct și virgulă sau tab; primul rând poate fi antet ori numărul de puncte."""
    import numpy as np
    size = path.stat().st_size

    def rows(raw: bytes):
        return raw.replace(b",", b" ").replace(b";", b" ").replace(b"\t", b" ")
    with open(path, "rb") as f:
        f.seek(skip)
        head = f.read(200_000)
    lines = [x for x in rows(head).split(b"\n") if x.strip()][:-1] or [rows(head)]

    def numeric(x):
        try:
            return [float(v) for v in x.split()]
        except ValueError:
            return []
    good = [x for x in lines[1:] or lines if len(numeric(x)) >= 3]
    if not good:
        raise CloudError("Fișierul text nu are coloane X Y Z.")
    ncol = len(good[0].split())
    first = rows(head).split(b"\n", 1)[0].strip()
    want = limit or (int(first) if first.isdigit() else 0)       # numărul scris în fișier (antetul PLY sau primul rând din PTS)
    total = limit or int((size - skip) / (sum(len(x) + 1 for x in good) / len(good)))

    def gen():
        rest, seen = b"", 0
        with open(path, "rb") as f:
            f.seek(skip)
            while True:
                b = f.read(48 * 1024 * 1024)
                if not b and not rest:
                    if seen < want:
                        raise _partial(seen, want)
                    return
                cut = b.rfind(b"\n") + 1 if b else 0
                part, rest = (rest + b[:cut], b[cut:]) if b else (rest, b"")
                part = rows(part)
                try:
                    a = np.array(part.split(), dtype=np.float64).reshape(-1, ncol)
                except ValueError:                  # antet, număr de puncte sau rânduri incomplete
                    a = np.array([v for x in part.split(b"\n") if len(v := numeric(x)) == ncol], dtype=np.float64).reshape(-1, ncol)
                if limit:
                    a = a[:max(0, limit - seen)]
                seen += len(a)
                if len(a):
                    yield a[:, list(cols)]
    return total, gen()


def _ply(path: Path):
    import numpy as np
    with open(path, "rb") as f:
        head = f.read(64 * 1024)
    end = head.find(b"end_header")
    if not head.startswith(b"ply") or end < 0:
        raise CloudError("Fișierul PLY nu are un antet valid.")
    start = head.index(b"\n", end) + 1
    types = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2", "ushort": "u2", "uint16": "u2", "int": "i4",
             "int32": "i4", "uint": "u4", "uint32": "u4", "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}
    fmt, n, props, cur = "", 0, [], ""
    for line in head[:end].decode("ascii", "replace").splitlines():
        w = line.split()
        if w[:1] == ["format"]:
            fmt = w[1]
        elif w[:1] == ["element"]:
            if not cur and w[1] != "vertex":
                raise CloudError("Fișierul PLY nu începe cu puncte (vertex).")
            cur = w[1]
            n = int(w[2]) if cur == "vertex" else n
        elif w[:1] == ["property"] and cur == "vertex":
            if w[1] not in types:
                raise CloudError("Fișierul PLY are proprietăți pe care nu le pot citi.")
            props.append((w[2], w[1]))
    names = [p[0] for p in props]
    if not {"x", "y", "z"} <= set(names) or not n:
        raise CloudError("Fișierul PLY nu conține puncte X Y Z.")
    if fmt == "ascii":
        return _ascii(path, start, tuple(names.index(c) for c in "xyz"), n)
    dt = np.dtype([(a, ("<" if "little" in fmt else ">") + types[t]) for a, t in props])
    if path.stat().st_size < start + n * dt.itemsize:
        raise CloudError("Fișierul PLY e incomplet.")
    mm = np.memmap(path, dt, "r", start, (n,))
    return n, (np.column_stack([mm[i:i + BLOCK][c].astype(np.float64) for c in "xyz"]) for i in range(0, n, BLOCK))


READ = {".las": _las, ".laz": _las, ".e57": _e57, ".ply": _ply, ".pts": _ascii, ".xyz": _ascii}


# ============================================================ imagini
_STOPS = [(68, 1, 84), (59, 82, 139), (33, 145, 140), (94, 201, 98), (230, 200, 30)]


def _canvas(a, cell: float, x0: float, y0: float, path: Path, color=None):
    """Raster (rânduri = Y în sus) cu grilă în metri și scară. a: 0 = gol, altfel intensitate 0–1; color: valori 0–1 pentru culoare."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    ny, nx = a.shape
    img = np.full((ny, nx, 3), 255, np.uint8)
    on = a > 0
    if color is None:
        img[on] = (215 * (1 - a[on]))[:, None].astype(np.uint8)
    else:
        st = np.array(_STOPS, float)
        c = np.clip(color[on], 0, 1) * (len(st) - 1)
        i = np.minimum(c.astype(int), len(st) - 2)
        img[on] = (st[i] + (st[i + 1] - st[i]) * (c - i)[:, None]).astype(np.uint8)
    im = Image.fromarray(img[::-1])
    k = max(1, min(4, int(PX / max(nx, ny))))
    if k > 1:
        im = im.resize((nx * k, ny * k), Image.NEAREST)
    px = cell / k
    m = 46
    out = Image.new("RGB", (max(im.width + m + 14, 320), im.height + m + 14), "white")
    out.paste(im, (m, 14))
    d, font = ImageDraw.Draw(out), ImageFont.load_default(14)
    span = max(nx, ny) * cell
    tick = next((t for t in (0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 5000) if span / t <= 12), 10000)
    for axis, n, o in ((0, im.width, x0), (1, im.height, y0)):
        v = np.ceil(o / tick) * tick
        while (p := (v - o) / px) <= n:
            s = f"{v + 0.0:g}" if abs(v) > 1e-9 else "0"
            if axis == 0:
                d.line([(m + p, 14), (m + p, 14 + im.height)], fill=(222, 228, 238))
                d.text((m + p - 4 * len(s), im.height + 18), s, fill=(90, 90, 90), font=font)
            else:
                d.line([(m, 14 + im.height - p), (m + im.width, 14 + im.height - p)], fill=(222, 228, 238))
                d.text((2, 14 + im.height - p - 8), s, fill=(90, 90, 90), font=font)
            v += tick
    out.paste(im, (m, 14), Image.fromarray((on[::-1] * 255).astype(np.uint8)).resize(im.size, Image.NEAREST))     # punctele peste grilă
    d.line([(m, im.height + 42), (m + tick / px, im.height + 42)], fill=(200, 30, 30), width=4)
    d.text((m + tick / px + 6, im.height + 34), f"{tick:g} m", fill=(200, 30, 30), font=font)
    out.save(path, "JPEG", quality=90)


def _raster(u, v, lo, hi, w=None):
    import numpy as np
    cell = max(float(max(hi[0] - lo[0], hi[1] - lo[1])) / PX, 0.01)
    nx, ny = (int((hi[i] - lo[i]) / cell) + 1 for i in (0, 1))
    i = ((u - lo[0]) / cell).astype(np.int64)
    j = ((v - lo[1]) / cell).astype(np.int64)
    ok = (i >= 0) & (i < nx) & (j >= 0) & (j < ny)
    key = j[ok] * nx + i[ok]
    n = np.bincount(key, minlength=nx * ny).astype(float)
    mean = None
    if w is not None:
        mean = np.divide(np.bincount(key, w[ok], nx * ny), n, out=np.zeros_like(n), where=n > 0).reshape(ny, nx)
    top = np.percentile(n[n > 0], 95) if (n > 0).any() else 1
    return np.where(n > 0, 0.25 + 0.75 * np.minimum(n / max(top, 1), 1), 0).reshape(ny, nx), cell, mean


# ============================================================ analiza
def levels(p) -> list:
    """[(cota, suprafață m²)] pentru suprafețele orizontale mari: pardoseli, tavane, planșee, teren plat."""
    import numpy as np
    xy = np.floor((p[:, :2] - p[:, :2].min(0)) / 0.1).astype(np.int64)
    z0 = p[:, 2].min()
    zb = np.floor((p[:, 2] - z0) / 0.03).astype(np.int64)
    nz = int(zb.max()) + 1
    if nz < 3 or nz > 200_000:
        return []
    cells = np.unique((xy[:, 0] * (int(xy[:, 1].max()) + 1) + xy[:, 1]) * nz + zb)
    area = np.bincount(cells % nz, minlength=nz) * 0.01
    foot = len(np.unique(cells // nz)) * 0.01
    band = np.convolve(area, np.ones(3), "same")                # 9 cm: grosimea obișnuită a zgomotului pe o pardoseală
    base = np.median(band[band > 0])
    out = []
    for i in np.argsort(-band):
        s = band[i] - base                                      # pereții dau cam aceeași valoare la orice înălțime
        if s < max(0.12 * foot, 1.0) or len(out) >= 10:
            break
        if all(abs(i - q) > 4 for q, _ in out):                 # un planșeu are de obicei peste 15 cm
            out.append((int(i), float(s)))
    res = []
    for i, s in out:
        c = z0 + (i + 0.5) * 0.03
        near = p[np.abs(p[:, 2] - c) < 0.045, 2]
        res.append((round(float(np.median(near)), 2), min(s, foot)))
    return sorted(res)


def wall_cells(p, cell=0.04):
    """(centre xy, înălțime acoperită m) pentru celulele în care punctele urcă pe verticală: pereți, stâlpi, uși."""
    import numpy as np
    lo = p.min(0)
    ij = np.floor((p[:, :2] - lo[:2]) / cell).astype(np.int64)
    zb = np.floor((p[:, 2] - lo[2]) / 0.1).astype(np.int64)
    ny, nz = int(ij[:, 1].max()) + 1, int(zb.max()) + 1
    u = np.unique((ij[:, 0] * ny + ij[:, 1]) * nz + zb)
    c, n = np.unique(u // nz, return_counts=True)
    ok = n >= 8                                                 # cel puțin 0,8 m pe verticală
    return np.column_stack([c[ok] // ny, c[ok] % ny]) * cell + lo[:2] + cell / 2, n[ok] * 0.1


def heading(w) -> float:
    """Unghiul (grade, −45…45) cu care pereții sunt rotiți față de axa X; 0 dacă nu iese o direcție clară."""
    import numpy as np
    if len(w) < 100:
        return 0.0
    c = w - w.mean(0)

    def score(deg):
        t = np.radians(deg)
        s = 0.0
        for v in (c[:, 0] * np.cos(t) + c[:, 1] * np.sin(t), -c[:, 0] * np.sin(t) + c[:, 1] * np.cos(t)):
            h = np.bincount(np.floor((v - v.min()) / 0.05).astype(np.int64)).astype(float)
            s += float((h * h).sum())
        return s
    coarse = [(score(d), d) for d in np.arange(-45, 45, 1.0)]
    best = max(coarse)
    if best[0] < 1.3 * float(np.median([x[0] for x in coarse])):
        return 0.0
    return round(float(max((score(d), d) for d in np.arange(best[1] - 1, best[1] + 1.01, 0.1))[1]), 1)


def ground(p, lv) -> tuple:
    """(cota pardoselii, sigură?). O pardoseală acoperită de obiecte nu ajunge o „suprafață mare”, dar rămâne un vârf jos, sub pereți."""
    import numpy as np
    z0, z1 = float(p[:, 2].min()), float(p[:, 2].max())
    if lv and lv[0][0] < z0 + 0.35 * (z1 - z0):
        return lv[0][0], True
    xy = np.floor((p[:, :2] - p[:, :2].min(0)) / 0.1).astype(np.int64)
    zb = np.floor((p[:, 2] - z0) / 0.03).astype(np.int64)
    nz = int(zb.max()) + 1
    cells = np.unique((xy[:, 0] * (int(xy[:, 1].max()) + 1) + xy[:, 1]) * nz + zb)
    band = np.convolve(np.bincount(cells % nz, minlength=nz).astype(float), np.ones(3), "same")
    low = band[:max(4, int(nz * 0.35))]
    i = int(np.argmax(low))
    after = band[i + 5:i + 20]
    if len(after) and low[i] > 1.15 * np.median(after):
        c = z0 + (i + 0.5) * 0.03
        return round(float(np.median(p[np.abs(p[:, 2] - c) < 0.045, 2])), 2), True
    return round(z0 + (int(np.argmax(band > 0.5 * np.median(band[band > 0]))) + 0.5) * 0.03, 2), False


def slope(p, floor: float):
    """Suprafața înclinată de deasupra (acoperiș, tavan mansardat): {unghi, sus, jos, plan, rest} sau None."""
    import numpy as np
    q = p[p[:, 2] > floor + 1.5]
    if len(q) < 1000:
        return None
    lo = q.min(0)
    ij = np.floor((q[:, :2] - lo[:2]) / 0.2).astype(np.int64)
    key = ij[:, 0] * (int(ij[:, 1].max()) + 1) + ij[:, 1]
    top = np.full(int(key.max()) + 1, -np.inf)
    np.maximum.at(top, key, q[:, 2])
    k = np.flatnonzero(np.isfinite(top))
    ny = int(ij[:, 1].max()) + 1
    c = np.column_stack([(k // ny + 0.5) * 0.2 + lo[0], (k % ny + 0.5) * 0.2 + lo[1], np.ones(len(k))])
    z = top[k]
    if len(k) < 50:
        return None
    rng, best = np.random.default_rng(1), None
    for _ in range(400):
        t = rng.choice(len(k), 3, replace=False)
        try:
            pl = np.linalg.solve(c[t], z[t])
        except np.linalg.LinAlgError:
            continue
        ok = np.abs(c @ pl - z) < 0.06
        if best is None or ok.sum() > best.sum():
            best = ok
    if best is None or best.mean() < 0.35:
        return None
    pl = np.linalg.lstsq(c[best], z[best], rcond=None)[0]
    deg = float(np.degrees(np.arctan(np.hypot(pl[0], pl[1]))))
    if not 1.5 <= deg <= 70:
        return None
    zz = np.percentile(c[best] @ pl, [1, 99])
    return {"deg": deg, "lo": float(zz[0]), "hi": float(zz[1]), "part": float(best.mean())}


def faces(w, h, k: int) -> list:
    """[(poziția, lungimea acoperită m, celulele acoperite)] pentru fețele de perete perpendiculare pe axa k, în sistemul rotit."""
    import numpy as np
    i = np.floor((w[:, k] - w[:, k].min()) / 0.04).astype(np.int64)
    j = np.floor((w[:, 1 - k] - w[:, 1 - k].min()) / 0.08).astype(np.int64)
    nj = int(j.max()) + 1
    n = np.bincount(np.unique(i * nj + j) // nj, minlength=int(i.max()) + 1) * 0.08
    out = []
    for a in np.argsort(-n):
        if n[a] < max(1.2, 0.25 * n.max()) or len(out) >= 14:
            break
        if all(abs(a - b) > 2 for b, _, _ in out):
            m = np.abs(i - a) <= 1
            out.append((int(a), float(np.average(w[m, k], weights=h[m])), frozenset(j[m].tolist())))
    return sorted(((round(c, 2), round(len(x) * 0.08, 1), x) for _, c, x in out), key=lambda f: f[0])


def facing(f: list) -> list:
    """[(de la, până la)] între fețele care se văd una pe alta pe cel puțin 1 m, fără alt perete între ele."""
    out = []
    for i, a in enumerate(f):
        seen = a[2]
        for b in f[i + 1:]:
            if len(seen & b[2]) * 0.08 >= 1.0:
                out.append((a[0], b[0]))
            seen = seen - b[2]
    return [(c, d) for c, d in out if not any((c, d) != (x, y) and c <= x and y <= d and (d - c) - (y - x) <= 0.6 < y - x for x, y in out)]     # fața dinspre încăpere, nu cea din spate


def analyse(src: Path, out: Path, step) -> dict:
    import numpy as np
    step("Deschid norul de puncte")
    try:
        total, blocks = READ[src.suffix.lower()](src)
    except CloudError:
        raise
    except Exception as e:  # noqa: BLE001 — bibliotecile de format au fiecare erorile ei
        raise CloudError(f"Norul de puncte nu poate fi deschis: {str(e)[:150] or type(e).__name__}") from None
    if not total:
        raise CloudError("Norul nu conține puncte.")
    every, parts, seen = max(1, -(-total // KEEP)), [], 0
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    try:
        for a in blocks:
            a = a[np.isfinite(a).all(1)]
            if not len(a):
                continue
            lo, hi = np.minimum(lo, a.min(0)), np.maximum(hi, a.max(0))
            parts.append(a[(-seen) % every::every])
            seen += len(a)
            step("Citesc punctele", seen, total)
    except CloudError:
        raise
    except Exception as e:  # noqa: BLE001
        if not parts:
            raise CloudError(f"Punctele nu pot fi citite: {str(e)[:150] or type(e).__name__}") from None
        raise _partial(seen, total) from None
    if seen < 100:
        raise CloudError("Norul conține prea puține puncte.")
    p = np.vstack(parts)
    del parts
    step("Calculez nivelurile și secțiunile")
    a, b = np.percentile(p, 0.1, axis=0), np.percentile(p, 99.9, axis=0)
    pad = np.maximum((b - a) * 0.02, 0.05)
    a, b = np.maximum(lo, a - pad), np.minimum(hi, b + pad)      # fără punctele rătăcite (reflexii, oameni, copaci îndepărtați)
    p = p[((p >= a) & (p <= b)).all(1)]
    org = np.floor(a) if np.abs(a[:2]).max() > 10_000 else np.zeros(3)
    org[2] = 0
    q = p - org
    lo2, hi2 = a - org, b - org
    dim = b - a
    lv = levels(q)
    inside = dim[2] > 1.6 and max(dim[:2]) < 400                # clădire sau încăpere, nu teren
    txt = [f"Nor de puncte: {seen:,} puncte".replace(",", ".") + (f" (calculele folosesc 1 din {every})" if every > 1 else "") + ". Unitățile sunt considerate metri.",
           f"Întinderea norului pe axele fișierului: {dim[0]:.2f} × {dim[1]:.2f} m, pe înălțime {dim[2]:.2f} m. Cuprinde tot ce a văzut scanerul (streșini, obiecte, exterior): NU sunt dimensiunile clădirii.",
           f"X {a[0]:.2f} … {b[0]:.2f}, Y {a[1]:.2f} … {b[1]:.2f}, Z {a[2]:.2f} … {b[2]:.2f}."]
    if 100_000 < a[0] < 900_000 and 200_000 < a[1] < 800_000:
        txt.append("Coordonatele sunt în intervalul Stereo 70.")
    elif np.abs(a[:2]).max() < 10_000:
        txt.append("Coordonatele sunt locale (norul nu e georeferențiat).")
    w, wh = wall_cells(q) if inside else (np.empty((0, 2)), np.empty(0))
    ang = heading(w)
    t = np.radians(ang)
    turn = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]])
    if ang:                                                     # imaginile și cotele se fac pe direcția pereților
        q[:, :2] = q[:, :2] @ turn
        w = w @ turn
        lo2[:2], hi2[:2] = q[:, :2].min(0), q[:, :2].max(0)
        txt.append(f"Pereții sunt rotiți cu {ang:.1f}° față de axa X a fișierului. Imaginile și cotele de mai jos sunt rotite pe direcția pereților (axele u și v).")
    if org.any():
        txt.append(f"În imagini și în cotele u, v coordonatele sunt micșorate cu X {org[0]:.0f}, Y {org[1]:.0f}" + (" înainte de rotire." if ang else "."))
    floor, sure = ground(q, lv) if inside else (lv[0][0] if lv else float(lo2[2]), bool(lv))
    roof = slope(q, floor) if inside else None
    if roof:                                                    # fâșiile unui acoperiș înclinat nu sunt planșee
        lv = [x for x in lv if not roof["lo"] - 0.1 <= x[0] <= roof["hi"] + 0.1]
    if inside:
        txt.append(f"Pardoseala: cota Z {floor:.2f} m" + ("." if sure else ", ESTIMATĂ de unde încep pereții (se vede prea puțin din ea)."))
    if roof:
        txt.append(f"Deasupra e o suprafață ÎNCLINATĂ (acoperiș sau tavan în pantă) de {roof['deg']:.1f}°, între cotele {roof['lo']:.2f} și {roof['hi']:.2f} m, adică "
                   f"{roof['lo'] - floor:.2f} … {roof['hi'] - floor:.2f} m peste pardoseală, cu tot cu streașină. Nu există o singură înălțime liberă.")
    if lv:
        txt.append("Suprafețe orizontale mari găsite (cota Z, suprafața aproximativă): " + "; ".join(f"{z:.2f} m, ~{s:.0f} m²" for z, s in lv) + ".")
        pairs = [(z1, z2) for (z1, _), (z2, _) in zip(lv, lv[1:]) if 2.0 <= z2 - z1 <= 6]
        if pairs:
            txt.append("Posibile înălțimi libere între ele (pardoseală–tavan, de confirmat pe secțiune): " + "; ".join(f"{z2 - z1:.2f} m (de la {z1:.2f} la {z2:.2f})" for z1, z2 in pairs) + ".")
        slabs = [(z1, z2) for (z1, _), (z2, _) in zip(lv, lv[1:]) if z2 - z1 < 0.6]
        if slabs:
            txt.append("Posibile grosimi de planșeu: " + "; ".join(f"{z2 - z1:.2f} m (între {z1:.2f} și {z2:.2f})" for z1, z2 in slabs) + ".")
    if inside:                                                  # doar între 0,3 și 2 m: fără grinzi, streșini și praguri
        w, wh = wall_cells(q[(q[:, 2] > floor + 0.3) & (q[:, 2] < floor + 2.0)])
    if len(w) >= 100:
        for k, nm in ((0, "u"), (1, "v")):
            if len(f := faces(w, wh, k)) > 1:
                txt.append(f"Fețe de perete perpendiculare pe {nm}, la {nm} = " + "; ".join(f"{c:.2f} (văzută pe {x:.1f} m)" for c, x, _ in f)
                           + ".")
                gaps = facing(f)
                for what, some in (("Grosimi probabile de perete", [g for g in gaps if g[1] - g[0] <= 0.6]), ("Distanțe libere între pereți", [g for g in gaps if g[1] - g[0] > 0.6])):
                    if some:
                        txt.append(f"{what} pe direcția {nm}: " + "; ".join(f"{d - c:.2f} m (de la {c:.2f} la {d:.2f})" for c, d in some) + ".")
        txt.append("Cotele au precizie de ±2–3 cm și se confirmă pe secțiunea orizontală: o față poate fi și un dulap, iar pereții paraleli pot fi din încăperi diferite.")
    images, plans = [], []
    if inside and len(w) >= 100:
        from . import releveu
        floors = [floor] + [z2 for (z1, _), (z2, _) in zip(lv, lv[1:]) if z2 - z1 < 0.6 and z1 > floor + 1.8]
        far = bool(org.any())                                   # georeferențiat: planul rămâne în coordonatele lui; altfel e drept, pe direcția pereților

        def back(u, v):
            return tuple(np.array([u, v]) @ turn.T + org[:2])
        try:
            plans, images, more = releveu.make(q, floors, back if far else None, out, step, sure)
            txt.append(more)
            if plans:
                txt.append("Dacă ți se cere releveul, spune că DXF-ul e gata și de unde se descarcă, apoi dă datele de mai sus. Nu inventa coordonate de pereți, uși sau ferestre.")
        except Exception:  # noqa: BLE001 — măsurătorile rămân bune și fără plan
            import sys
            import traceback
            traceback.print_exc(file=sys.stderr)
            txt.append("Planul releveu nu a putut fi desenat din acest nor.")
    if inside:
        cut = floor + 1.2
        s = q[np.abs(q[:, 2] - cut) < 0.06]
        if len(s) > 200:
            r, cell, _ = _raster(s[:, 0], s[:, 1], lo2, hi2)
            _canvas(r, cell, lo2[0], lo2[1], out / "1.jpg")
            images.append({"file": "1.jpg", "title": f"Secțiune orizontală la cota {cut:.2f} m (1.20 m peste pardoseală): se văd pereții"})
        ax = "uv" if ang else "XY"
        for k in sorted((0, 1), key=lambda i: lo2[i] - hi2[i]):  # întâi pe direcția lungă
            mid = np.median(w[:, 1 - k]) if len(w) else np.median(q[:, 1 - k])
            s = q[np.abs(q[:, 1 - k] - mid) < 0.25]
            if len(s) > 200:
                r, cell, _ = _raster(s[:, k], s[:, 2], (lo2[k], lo2[2]), (hi2[k], hi2[2]))
                _canvas(r, cell, lo2[k], lo2[2], out / f"{k + 2}.jpg")
                images.append({"file": f"{k + 2}.jpg", "title": f"Secțiune verticală pe direcția {ax[k]}, la {ax[1 - k]} = {mid:.2f} m (grosime 0,5 m)"})
    r, cell, mean = _raster(q[:, 0], q[:, 1], lo2, hi2, q[:, 2])
    _canvas(r, cell, lo2[0], lo2[1], out / "4.jpg", (mean - lo2[2]) / max(dim[2], 1e-6))
    images.append({"file": "4.jpg", "title": f"Vedere de sus, colorată după înălțimea medie (violet = {a[2]:.1f} m, galben = {b[2]:.1f} m)"})
    txt.append("Imagini: " + "; ".join(f"{i + 1}) {x['title']}" for i, x in enumerate(images)) + ".")
    return {"text": "\n".join(txt), "images": images, "plans": plans, "note": ""}
