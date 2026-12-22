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
def _las(path: Path):
    import laspy
    import numpy as np
    r = laspy.open(path)

    def gen():
        with r:
            for p in r.chunk_iterator(BLOCK):
                yield np.column_stack([np.asarray(p.x), np.asarray(p.y), np.asarray(p.z)])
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
            while n := rd.read():
                a = np.column_stack([data[c][:n] for c in names]).astype(np.float64)
                if bad in data:
                    a = a[data[bad][:n] == 0]
                if names is pol:
                    r, az, el = a.T
                    a = np.column_stack([r * np.cos(el) * np.cos(az), r * np.cos(el) * np.sin(az), r * np.sin(el)])
                yield a @ np.asarray(rot).T + np.asarray(tr) if rot is not None else a
            rd.close()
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
    total = limit or int((size - skip) / (sum(len(x) + 1 for x in good) / len(good)))

    def gen():
        rest, seen = b"", 0
        with open(path, "rb") as f:
            f.seek(skip)
            while True:
                b = f.read(48 * 1024 * 1024)
                if not b and not rest:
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
    txt = [f"Nor de puncte: {seen:,} puncte".replace(",", ".") + (f" (calculele folosesc 1 din {every})" if every > 1 else "") + ". Unitățile sunt considerate metri.",
           f"Întindere fără puncte rătăcite: {dim[0]:.2f} × {dim[1]:.2f} m, înălțime {dim[2]:.2f} m.",
           f"X {a[0]:.2f} … {b[0]:.2f}, Y {a[1]:.2f} … {b[1]:.2f}, Z {a[2]:.2f} … {b[2]:.2f}."]
    if org.any():
        txt.append(f"În imagini coordonatele sunt micșorate cu X {org[0]:.0f}, Y {org[1]:.0f}.")
    if 100_000 < a[0] < 900_000 and 200_000 < a[1] < 800_000:
        txt.append("Coordonatele sunt în intervalul Stereo 70.")
    elif np.abs(a[:2]).max() < 10_000:
        txt.append("Coordonatele sunt locale (norul nu e georeferențiat).")
    if lv:
        txt.append("Suprafețe orizontale mari găsite (cota Z, suprafața aproximativă): " + "; ".join(f"{z:.2f} m, ~{s:.0f} m²" for z, s in lv) + ".")
        pairs = [(z1, z2) for (z1, _), (z2, _) in zip(lv, lv[1:]) if 2.0 <= z2 - z1 <= 6]
        if pairs:
            txt.append("Posibile înălțimi libere între ele (pardoseală–tavan, de confirmat pe secțiune): " + "; ".join(f"{z2 - z1:.2f} m (de la {z1:.2f} la {z2:.2f})" for z1, z2 in pairs) + ".")
        slabs = [(z1, z2) for (z1, _), (z2, _) in zip(lv, lv[1:]) if z2 - z1 < 0.6]
        if slabs:
            txt.append("Posibile grosimi de planșeu: " + "; ".join(f"{z2 - z1:.2f} m (între {z1:.2f} și {z2:.2f})" for z1, z2 in slabs) + ".")
    images = []
    r, cell, mean = _raster(q[:, 0], q[:, 1], lo2, hi2, q[:, 2])
    _canvas(r, cell, lo2[0], lo2[1], out / "1.jpg", (mean - lo2[2]) / max(dim[2], 1e-6))
    images.append({"file": "1.jpg", "title": f"Vedere de sus, colorată după înălțimea medie (violet = {a[2]:.1f} m, galben = {b[2]:.1f} m)"})
    if dim[2] > 1.6 and max(dim[:2]) < 400:
        floor = lv[0][0] if lv else lo2[2]
        cut = min(floor + 1.2, lo2[2] + dim[2] * 0.75)
        s = q[np.abs(q[:, 2] - cut) < 0.06]
        if len(s) > 200:
            r, cell, _ = _raster(s[:, 0], s[:, 1], lo2, hi2)
            _canvas(r, cell, lo2[0], lo2[1], out / "2.jpg")
            images.append({"file": "2.jpg", "title": f"Secțiune orizontală la cota {cut:.2f} m ({cut - floor:.2f} m peste suprafața de jos): se văd pereții"})
        k = int(dim[1] > dim[0])                               # secțiune verticală pe direcția lungă, prin mijloc
        mid = np.median(q[:, 1 - k])
        s = q[np.abs(q[:, 1 - k] - mid) < 0.25]
        if len(s) > 200:
            r, cell, _ = _raster(s[:, k], s[:, 2], (lo2[k], lo2[2]), (hi2[k], hi2[2]))
            _canvas(r, cell, lo2[k], lo2[2], out / "3.jpg")
            images.append({"file": "3.jpg", "title": f"Secțiune verticală pe direcția {'XY'[k]}, la {'YX'[k]} = {mid:.2f} m (grosime 0,5 m)"})
    images = images[1:] + images[:1]                            # secțiunile spun cel mai mult; vederea de sus, la urmă
    txt.append("Imagini: " + "; ".join(f"{i + 1}) {x['title']}" for i, x in enumerate(images)) + ".")
    return {"text": "\n".join(txt), "images": images, "note": ""}
