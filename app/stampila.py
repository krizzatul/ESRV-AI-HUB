"""Ștampila cu semnătura executantului, pusă de Hub pe memoriu și pe carnetele de teren.

Imaginea stă doar în folderul de date al serverului: nu e în cod și nu ajunge pe GitHub. O încarcă și o scoate administratorul.
"""
import io
import os

from PIL import Image

from .config import DATA_DIR

FILE = DATA_DIR / "stampila.png"
MAX = 5 * 1024 * 1024
_SIDE = 1200                                                      # la 4 cm tipăriți înseamnă peste 700 dpi


def save(raw: bytes) -> None:
    """Imaginea se redesenează ca PNG, deci în documente nu ajunge nimic altceva din fișierul încărcat."""
    try:
        im = Image.open(io.BytesIO(raw))
        if im.format not in ("PNG", "JPEG"):
            raise ValueError
        if max(im.size) > 8000 or min(im.size) < 100:
            raise ValueError
        im = im.convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise ValueError("Alege o imagine PNG sau JPG, de cel puțin 100 × 100 pixeli.") from e
    im.thumbnail((_SIDE, _SIDE))
    tmp = FILE.with_suffix(".tmp")
    im.save(tmp, "PNG")
    os.replace(tmp, FILE)


def load() -> bytes | None:
    try:
        return FILE.read_bytes()
    except FileNotFoundError:
        return None


def remove() -> None:
    FILE.unlink(missing_ok=True)
