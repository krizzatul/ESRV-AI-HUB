"""Planuri DWG/DXF pentru chat: ce conține desenul (straturi, texte, suprafețe calculate) și o imagine a lui.

DWG se transformă întâi în DXF cu ODA File Converter, instalat separat pe server de administrator. Suprafețele și
lungimile se calculează aici, din geometrie; modelul AI doar le citește. Rulează în procesul separat attwork.
"""
import math
import os
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

PX = 1400
MAX_ENTITIES = 400_000
UNITS = {0: "nespecificate", 1: "inch", 2: "picioare", 4: "mm", 5: "cm", 6: "m", 7: "km"}


class CadError(ValueError):
    pass


# ============================================================ DWG → DXF
def oda_exe() -> str:
    """Cel mai nou ODA File Converter instalat; „” dacă lipsește. Doar din Program Files, unde scriu numai administratorii."""
    if sys.platform != "win32":
        import shutil
        return shutil.which("ODAFileConverter") or ""
    found = []
    for base in {os.environ.get("ProgramW6432"), os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")} - {None}:
        found += Path(base).glob("ODA/ODAFileConverter*/ODAFileConverter.exe")
    return str(max(found, key=lambda p: p.stat().st_mtime)) if found else ""


NO_ODA = ("Fișierele DWG au nevoie de ODA File Converter, care nu e instalat pe server. Administratorul îl instalează o singură dată "
          "(opendesign.com), iar Hub-ul îl găsește singur. Până atunci, salvează planul ca DXF din AutoCAD.")


def dwg_to_dxf(src: Path, work: Path, timeout: int = 240) -> Path:
    exe = oda_exe()
    if not exe:
        raise CadError(NO_ODA)
    a, b = work / "in", work / "out"
    a.mkdir(parents=True)
    b.mkdir()
    (a / "plan.dwg").write_bytes(src.read_bytes())           # nume fix: numele utilizatorului nu ajunge în linia de comandă
    kw = {}
    if sys.platform == "win32":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        kw = {"startupinfo": si, "creationflags": subprocess.CREATE_NO_WINDOW}
    try:
        subprocess.run([exe, str(a), str(b), "ACAD2018", "DXF", "0", "1", "*.DWG"], timeout=timeout, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, cwd=str(work), check=False, **kw)
    except subprocess.TimeoutExpired:
        raise CadError("Conversia DWG a durat prea mult și a fost oprită.") from None
    except OSError as e:
        raise CadError(f"ODA File Converter nu a pornit: {e}") from None
    out = next(iter(b.glob("*.[dD][xX][fF]")), None)
    if not out:
        raise CadError("ODA File Converter nu a putut citi acest DWG. Deschide-l în AutoCAD, rulează AUDIT și salvează-l din nou.")
    return out


# ============================================================ citire
def _open(path: Path):
    import ezdxf
    from ezdxf import recover
    try:
        return ezdxf.readfile(path)
    except (ezdxf.DXFError, UnicodeDecodeError, ValueError, KeyError):
        try:
            return recover.readfile(path)[0]
        except Exception:  # noqa: BLE001 — orice fișier stricat ajunge aici
            raise CadError("Fișierul DXF e stricat sau nu e un DXF.") from None


def _n(v: float, d: int = 2) -> str:
    return f"{v:.{d}f}".rstrip("0").rstrip(".") if d > 2 else f"{v:.{d}f}"


def _area(pts) -> float:
    x0, y0 = pts[0][0], pts[0][1]                             # față de primul punct: la coordonate Stereo 70 altfel se pierde precizie
    s = 0.0
    for (x1, y1, *_), (x2, y2, *_) in zip(pts, [*pts[1:], pts[0]]):
        s += (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    return abs(s) / 2


def _length(pts, closed) -> float:
    q = [*pts, pts[0]] if closed else pts
    return sum(math.dist(a[:2], b[:2]) for a, b in zip(q, q[1:]))


def _flat(e, tol: float):
    from ezdxf import path
    return [(p.x, p.y) for p in path.make_path(e).flattening(tol)]


def _extent(pts) -> tuple:
    """(minim, maxim, câte puncte sunt rătăcite departe de restul desenului)"""
    import numpy as np
    p = np.array(pts, float)
    lo, hi = p.min(0), p.max(0)
    a, b = np.percentile(p, 3, axis=0), np.percentile(p, 97, axis=0)
    size = max(float((b - a).max()), 1e-6)
    if len(p) > 20 and float((hi - lo).max()) > 6 * size:
        ok = ((p >= a - 2 * size) & (p <= b + 2 * size)).all(1)
        return tuple(p[ok].min(0)), tuple(p[ok].max(0)), int((~ok).sum())
    return tuple(lo), tuple(hi), 0


def describe(doc) -> str:
    msp = doc.modelspace()
    unit = UNITS.get(doc.header.get("$INSUNITS", 0), "altele")
    per = defaultdict(Counter)
    length = Counter()
    polys, texts, blocks, dims = [], [], defaultdict(list), []
    seen = []

    def see(pts):
        seen.extend((x, y) for x, y, *_ in pts)
    for e in msp:
        t, layer = e.dxftype(), e.dxf.get("layer", "0")
        per[layer][t] += 1
        try:
            if t == "LINE":
                pts = [tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2]]
                see(pts)
                length[layer] += _length(pts, False)
            elif t in ("LWPOLYLINE", "POLYLINE") and (t == "LWPOLYLINE" or e.is_2d_polyline or e.is_3d_polyline):
                v = [tuple(p)[:2] for p in (e.vertices_in_wcs() if t == "LWPOLYLINE" else [x.dxf.location for x in e.vertices])]
                if len(v) < 2:
                    continue
                arcs = e.has_arc
                f = _flat(e, 0.001 if unit in ("m", "nespecificate") else 1) if arcs else v
                closed = bool(e.closed if t == "LWPOLYLINE" else e.is_closed) or (len(v) > 3 and math.dist(v[0], v[-1]) < 1e-3)
                if closed and math.dist(v[0], v[-1]) < 1e-3:
                    v = v[:-1]
                if len(f) > 1 and math.dist(f[0], f[-1]) < 1e-3:
                    f = f[:-1]
                see(f)
                p = _length(f, closed)
                length[layer] += p
                if closed and len(f) > 2:
                    polys.append((layer, _area(f), p, v, arcs))
            elif t == "CIRCLE":
                c, r = e.dxf.center, e.dxf.radius
                see([(c.x - r, c.y - r), (c.x + r, c.y + r)])
            elif t == "POINT":
                see([tuple(e.dxf.location)[:2]])
            elif t in ("TEXT", "MTEXT"):
                s = " ".join((e.plain_text() if t == "MTEXT" else e.plain_text()).split())
                if s:
                    p = e.dxf.insert
                    see([(p.x, p.y)])
                    texts.append((layer, s, p.x, p.y))
            elif t == "INSERT":
                p = e.dxf.insert
                see([(p.x, p.y)])
                blocks[e.dxf.name].append((p.x, p.y, {a.dxf.tag: a.dxf.text for a in e.attribs if a.dxf.text.strip()}))
            elif t == "DIMENSION":
                dims.append((layer, e.get_measurement(), e.dxf.get("text", "")))
        except Exception:  # noqa: BLE001 — o entitate defectă nu oprește citirea desenului
            continue
    if not per:
        raise CadError("Desenul nu conține nimic în spațiul model.")
    out = [f"Versiune {doc.acad_release}, unități: {unit}. Valorile de mai jos sunt calculate din geometria desenului, în unitățile lui."]
    if seen:
        lo, hi, far = _extent(seen)
        out.append(f"Întindere: X {_n(lo[0])} … {_n(hi[0])}, Y {_n(lo[1])} … {_n(hi[1])} ({_n(hi[0] - lo[0])} × {_n(hi[1] - lo[1])}).")
        if far:
            out.append(f"Atenție: {far} puncte ale desenului sunt rătăcite departe de el (de ex. în origine) și nu intră în întindere.")
        if 100_000 < lo[0] and hi[0] < 900_000 and 200_000 < lo[1] and hi[1] < 800_000:
            out.append("Coordonatele sunt în intervalul Stereo 70 (în desen X = Est, Y = Nord).")
    ro = {"LINE": "linii", "LWPOLYLINE": "polilinii", "POLYLINE": "polilinii vechi", "TEXT": "texte", "MTEXT": "texte lungi", "INSERT": "blocuri",
          "HATCH": "hașuri", "CIRCLE": "cercuri", "ARC": "arce", "POINT": "puncte", "DIMENSION": "cote", "SPLINE": "curbe"}
    out.append(f"\nSTRATURI ({len(per)}):")
    for name, c in sorted(per.items(), key=lambda x: -sum(x[1].values()))[:80]:
        st = doc.layers.get(name) if name in doc.layers else None
        off = " [oprit]" if st and (st.is_off() or st.is_frozen()) else ""
        out.append(f"- {name}{off}: " + ", ".join(f"{n} {ro.get(k, k)}" for k, n in c.most_common(6)) + (f"; lungime totală {_n(length[name])}" if length[name] else ""))
    if polys:
        polys.sort(key=lambda p: -p[1])
        out.append(f"\nCONTURURI ÎNCHISE ({len(polys)}), de la cel mai mare:")
        for i, (layer, a, p, v, arcs) in enumerate(polys[:60], 1):
            row = f"{i}. strat {layer}: suprafață {_n(a)}, perimetru {_n(p)}, {len(v)} vârfuri" + (" (cu arce)" if arcs else "")
            if i <= 12 and len(v) <= 30:
                row += "; coordonate: " + " | ".join(f"{_n(x, 3)}, {_n(y, 3)}" for x, y in v)
            out.append(row)
    if blocks:
        out.append(f"\nBLOCURI ({len(blocks)} tipuri):")
        for name, ins in sorted(blocks.items(), key=lambda x: -len(x[1]))[:40]:
            out.append(f"- {name}: {len(ins)} buc.")
            for x, y, at in [r for r in ins if r[2]][:25]:
                out.append(f"    la {_n(x, 3)}, {_n(y, 3)}: " + ", ".join(f"{k}={v}" for k, v in list(at.items())[:8]))
    if texts:
        out.append(f"\nTEXTE ({len(texts)}):")
        out += [f"- [{layer}] „{s[:300]}” la {_n(x)}, {_n(y)}" for layer, s, x, y in texts[:400]]
    if dims:
        out.append(f"\nCOTE ({len(dims)}): " + "; ".join((f"{_n(m)}" if isinstance(m, float) else "?") + (f" („{t}”)" if t and t != "<>" else "") for _, m, t in dims[:120]))
    sheets = [n for n in doc.layout_names() if n != "Model"]
    if sheets:
        out.append("\nPlanșe (layout): " + ", ".join(sheets[:20]))
    return "\n".join(out)


# ============================================================ imaginea
def draw(doc, target: Path) -> bool:
    import ezdxf.addons.drawing as D
    import numpy as np
    from ezdxf.addons.drawing import config as C
    from ezdxf.addons.drawing.backend import Backend
    from PIL import Image, ImageDraw
    ops = []

    def rgb(c: str):
        v = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
        lum = 0.3 * v[0] + 0.59 * v[1] + 0.11 * v[2]
        return tuple(int(x * 0.55) for x in v) if lum > 150 else tuple(v)          # galben, cyan etc. nu se văd pe alb

    class Pil(Backend):
        def set_background(self, color): pass
        def clear(self): ops.clear()
        def draw_image(self, image_data, properties): pass
        def draw_point(self, pos, properties): ops.append((np.array([[pos.x, pos.y]]), rgb(properties.color), "p"))
        def draw_line(self, start, end, properties): ops.append((np.array([[start.x, start.y], [end.x, end.y]]), rgb(properties.color), "l"))

        def draw_path(self, path, properties):
            ops.append((np.array([[v.x, v.y] for v in path.flattening(0.05, 4)]), rgb(properties.color), "l"))

        def draw_filled_polygon(self, points, properties):
            ops.append((np.array([[v.x, v.y] for v in points.vertices()]), rgb(properties.color), "f"))

        def draw_filled_paths(self, paths, properties):
            for p in paths:
                ops.append((np.array([[v.x, v.y] for v in p.flattening(0.05, 4)]), rgb(properties.color), "f"))
    if len(doc.modelspace()) > MAX_ENTITIES:
        return False
    cfg = C.Configuration(background_policy=C.BackgroundPolicy.WHITE, text_policy=C.TextPolicy.OUTLINE, hatch_policy=C.HatchPolicy.SHOW_SOLID)
    D.Frontend(D.RenderContext(doc), Pil(), config=cfg).draw_layout(doc.modelspace(), finalize=True)
    use = [o for o in ops if len(o[0])]
    if not use:
        return False
    lo, hi, _ = (np.array(v) if isinstance(v, tuple) else v for v in _extent(np.vstack([o[0] for o in use])))
    size = np.maximum(hi - lo, 1e-6)
    k = PX * 2 * 0.96 / size.max()
    w, h = (np.maximum(size * k, 60) + PX * 0.08).astype(int)
    im = Image.new("RGB", (int(w), int(h)), "white")
    d = ImageDraw.Draw(im)
    off = PX * 0.04
    for kind in "flp":                                                             # umplerile dedesubt
        for p, c, t in use:
            if t != kind:
                continue
            q = (p - lo) * k + off
            q[:, 1] = h - q[:, 1]
            if q[:, 0].max() < 0 or q[:, 0].min() > w or q[:, 1].max() < 0 or q[:, 1].min() > h:
                continue
            pts = [tuple(x) for x in np.clip(q, -20000, 20000)]
            if t == "p" or len(pts) == 1:
                d.ellipse([pts[0][0] - 3, pts[0][1] - 3, pts[0][0] + 3, pts[0][1] + 3], fill=c)
            elif t == "f" and len(pts) > 2:
                d.polygon(pts, fill=tuple((x + 2 * 255) // 3 for x in c))
            else:
                d.line(pts, fill=c, width=3)
    im.resize((max(1, im.width // 2), max(1, im.height // 2)), Image.LANCZOS).save(target, "JPEG", quality=88)
    return True


def analyse(src: Path, out: Path, work: Path, step) -> dict:
    if src.suffix.lower() == ".dwg":
        step("Transform DWG în DXF")
        src = dwg_to_dxf(src, work)
    step("Citesc desenul")
    doc = _open(src)
    text = describe(doc)
    step("Desenez planul")
    images, note = [], ""
    try:
        if draw(doc, out / "1.jpg"):
            images.append({"file": "1.jpg", "title": "Planul (spațiul model)"})
    except Exception as e:  # noqa: BLE001 — fără imagine rămân datele citite din desen
        note = f"imaginea planului nu a putut fi desenată ({type(e).__name__})"
    return {"text": text, "images": images, "note": note}
