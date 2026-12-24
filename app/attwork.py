"""Procesul separat care citește un fișier atașat în chat: python -m app.attwork <fișier> <dosar rezultat> <dosar lucru>.

Un fișier stricat sau rău intenționat poate opri cel mult acest proces, nu Hub-ul. Rezultatul e result.json + imagini;
pașii se scriu pe ieșirea standard, câte unul pe rând.
"""
import json
import sys
from pathlib import Path

IMG_PX = 1400
MAX_IMAGES = 8


def _step(text: str, done: int = 0, total: int = 0):
    print(json.dumps({"step": text, "done": done, "total": total}), flush=True)


def _save(img, path: Path):
    from . import doctext
    path.write_bytes(doctext._jpeg(img, IMG_PX))


def _pages(src: Path, out: Path) -> dict:
    """PDF și imagini: textul paginilor și imaginile celor care trebuie văzute (scanate sau, la PDF-urile scurte, toate)."""
    from . import doctext
    pdf = src.suffix.lower() == ".pdf"
    if pdf:
        from . import extras
        try:                                                     # extras de carte funciară: datele exacte, din tabele, în locul textului amestecat
            _step("Verific documentul")
            return {"pages": [[0, extras.summary(extras.read(src))]], "images": [], "note": "extras CF citit exact de program", "count": 1}
        except Exception:  # noqa: BLE001 — orice alt PDF se citește obișnuit
            pass
    doc = doctext.Pdf(src) if pdf else doctext.Picture(src)
    try:
        pages, scans, images = [], [], []
        for n in range(1, doc.pages + 1):
            if n % 20 == 1:
                _step("Citesc paginile", n - 1, doc.pages)
            t, need = doc.text(n)
            pages.append([n, t])
            if need:
                scans.append(n)
        show = scans[:MAX_IMAGES] or (list(range(1, doc.pages + 1)) if doc.pages <= 3 else [])
        for n in show:
            _step("Pregătesc imaginile", len(images), len(show))
            name = f"{len(images) + 1}.jpg"
            _save(doc.image(n), out / name)
            images.append({"file": name, "title": f"Pagina {n}" if doc.pages > 1 or pdf else "Imaginea", "page": n, "scan": n in scans})
        left = len(scans) - sum(1 for i in images if i["scan"])
        note = f"{left} pagini scanate nu au fost citite; pentru un document lung, încarcă-l în Documente" if left > 0 else ""
        return {"pages": pages if pdf else [], "count": doc.pages, "images": images, "note": note}
    finally:
        doc.close()


def main(src: Path, out: Path, work: Path) -> dict:
    from . import cad, cloud, doctext, geodata
    from .attach import CAD, CLOUD, IMG
    ext = src.suffix.lower()
    try:
        if ext in CAD:
            return cad.analyse(src, out, work, _step)
        if ext in CLOUD:
            return cloud.analyse(src, out, _step)
        if ext in IMG or ext == ".pdf":
            return _pages(src, out)
        if ext in geodata.EXT:
            _step("Citesc datele")
            return geodata.read(src)
        _step("Citesc textul")
        t = doctext.simple_text(src)
        return {"pages": [[0, t]], "images": [], "note": ""} if t.strip() else {"error": "Documentul nu conține text."}
    except (cad.CadError, cloud.CloudError, doctext.TextError, geodata.GeoError) as e:
        return {"error": str(e)}
    except MemoryError:
        return {"error": "Fișierul e prea mare pentru memoria disponibilă."}


if __name__ == "__main__":
    a, b, c = map(Path, sys.argv[1:4])
    (b / "result.json").write_text(json.dumps(main(a, b, c), ensure_ascii=False), encoding="utf-8")
