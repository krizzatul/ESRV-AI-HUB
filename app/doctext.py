"""Textul din documente: PDF (și scanat), Word, text, RTF, HTML, imagini; apoi împărțirea lui în fragmente.

Actele normative se împart pe articole, ca răspunsul să poată cita articolul exact; anexele sunt urmărite separat
(„anexa 1, art. 5” nu e același lucru cu „art. 5”). Restul documentelor se împart la sfârșit de paragraf sau de frază.
"""
import base64
import html
import io
import re
import unicodedata
import zipfile
from pathlib import Path

from . import ollama
from .config import CONFIG

MAX_PAGES = 3000
MAX_XML = 100 * 1024 * 1024
OCR_PX = 1800             # latura mare a paginii trimise modelului
CHUNK, OVERLAP = 1400, 200
ART_CHUNK = 2400          # un articol întreg, dacă încape
OCR_PROMPT = ("Transcrie fidel tot textul din această pagină scanată, în ordinea de citire. Păstrează diacriticele, "
              "numerele, datele, numerele cadastrale și de carte funciară exact cum apar. Tabelele le scrii rând cu rând, "
              "cu coloanele separate prin |. Nu adăuga comentarii, explicații sau rezumate. "
              "Dacă pagina nu conține text, răspunde doar: [fără text]")


def _stuck(t: str) -> int:
    """De unde începe coada în care modelul repetă la nesfârșit același lucru (cod de bare, linii de puncte); 0 = nu repetă."""
    m = re.search(r"(?s)(.{1,60}?)\1{9,}.{0,60}$", t[-4000:])
    if not m or len(m[0]) < 300:
        return 0
    n, k = len(t) - len(t[-4000:]) + m.start(), len(m[1])
    while n >= k and t[n - k:n] == m[1]:
        n -= k
    return n + k


class NoText(ValueError):
    """Modelul a răspuns, dar fără textul paginii. Altceva decât o pagină goală, la care răspunde „[fără text]”."""


class TextError(ValueError):
    """Documentul nu poate fi citit (motivul e pentru utilizator)."""


def clean(t: str) -> str:
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "")
    t = re.sub("[\ufffe\x02\u00ad]\n?", "", t)                       # despărțirea în silabe marcată de PDF
    t = re.sub(r"([a-zăâîșț])-\n([a-zăâîșț])", r"\1\2", t)
    t = t.translate(str.maketrans("şţŞŢ\u00a0", "șțȘȚ "))
    t = t.translate(str.maketrans({"¹": "^1", "²": "^2", "³": "^3"})) if re.search(r"(?i)\bart(?:icolul|\.)\s*\d+[¹²³]", t) else t
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", t)).strip()


def _unreadable(t: str) -> bool:
    """Strat de text fără sens (fonturi fără tabel Unicode): mai bine citim pagina ca imagine."""
    s = [c for c in t if not c.isspace()]
    bad = sum(1 for c in s if c == "\ufffd" or unicodedata.category(c) in ("Co", "Cn", "Cc"))
    return bool(s) and bad / len(s) > 0.2


# ============================================================ PDF și imagini
class Pdf:
    """pdfium nu suportă fire de execuție paralele: se folosește doar din firul de indexare."""

    def __init__(self, path: Path):
        import pypdfium2 as pdfium
        try:
            self.doc = pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError as e:
            raise TextError("PDF protejat cu parolă; salvează-l fără parolă și încarcă-l din nou." if "assword" in str(e)
                            else "PDF stricat: nu poate fi deschis.") from None
        self.pages = len(self.doc)
        if self.pages > MAX_PAGES:
            self.close()
            raise TextError(f"PDF-ul are {self.pages} pagini; limita e {MAX_PAGES}. Împarte-l în mai multe fișiere.")

    def text(self, n: int) -> tuple:
        """(text, trebuie citită ca imagine?) pentru pagina n (de la 1)."""
        page = self.doc[n - 1]
        try:
            tp = page.get_textpage()
            try:
                t = clean(tp.get_text_range())
            finally:
                tp.close()
            if len(t) >= 30 and not _unreadable(t):
                return t, False
            return ("" if _unreadable(t) else t), next(iter(page.get_objects(max_depth=1)), None) is not None
        finally:
            page.close()

    def image(self, n: int):
        page = self.doc[n - 1]
        try:
            w, h = page.get_size()
            return page.render(scale=max(0.3, min(4.0, OCR_PX / max(w, h, 1)))).to_pil()
        finally:
            page.close()

    def close(self):
        self.doc.close()


class Picture:
    """O imagine sau un TIF cu mai multe pagini, cu aceeași interfață ca Pdf."""

    def __init__(self, path: Path):
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = 200_000_000                         # planșe mari, dar nu „bombe” de pixeli
        try:
            self.im = Image.open(path, formats=("JPEG", "PNG", "TIFF", "WEBP", "BMP"))
            self.pages = min(getattr(self.im, "n_frames", 1), MAX_PAGES)
        except Exception:  # noqa: BLE001 — Pillow are multe tipuri de erori pentru fișiere stricate
            raise TextError("Imaginea nu poate fi deschisă.") from None

    def text(self, n: int) -> tuple:
        return "", True

    def image(self, n: int):
        from PIL import ImageOps
        try:
            self.im.seek(n - 1)
            return ImageOps.exif_transpose(self.im.copy())
        except Exception:  # noqa: BLE001
            raise TextError(f"Pagina {n} a imaginii nu poate fi citită.") from None

    def close(self):
        self.im.close()


def _jpeg(img, px: int = OCR_PX) -> bytes:
    from PIL import Image
    k = min(1.0, px / max(img.size))
    if k < 1:
        img = img.resize((max(1, int(img.size[0] * k)), max(1, int(img.size[1] * k))))
    if img.mode in ("RGBA", "LA", "P", "PA"):
        rgba = img.convert("RGBA")
        img = Image.new("RGB", rgba.size, "white")
        img.paste(rgba, mask=rgba.split()[-1])
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=88)
    return buf.getvalue()


def ocr_model() -> str:
    """Modelul care citește scanările, dacă e descărcat și înțelege imagini; altfel „”."""
    want = CONFIG.get("ocr_model") or ""
    names = [want]
    if m := re.fullmatch(r"(qwen3-vl)(?::(\d+b))?(-instruct)?", want):   # „qwen3-vl:8b” e varianta care raționează; „-instruct” scrie direct textul
        base = f"{m[1]}:{m[2] or '8b'}"
        names = [base + "-instruct", want, base]
    return next((n for x in names if (n := ollama.installed(x)) and "vision" in ollama.caps(n)), "")


def ocr_page(img, model: str, prompt: str = "") -> tuple:
    """(textul paginii, dacă e întreg). Cel mult trei cereri: cea obișnuită, apoi câte una pentru fiecare fel de eșec.

    Un răspuns terminat normal are întâietate față de unul tăiat, oricât de lung ar fi acela.
    """
    prompt = "Text Recognition:" if "glm-ocr" in model.lower() else prompt or OCR_PROMPT
    msgs = [{"role": "user", "content": prompt, "images": [base64.b64encode(_jpeg(img)).decode()]}]
    thinks, more, best = "thinking" in ollama.caps(model), {}, ""
    for _ in range(3):
        d = ollama.api("/api/chat", {"model": model, "stream": False, "keep_alive": CONFIG.get("keep_alive", "30m"),
                                     "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 6000, **more}, "messages": msgs}, timeout=900)
        t = re.sub(r"(?s)^\s*<think>.*?(</think>|$)", "", (d.get("message") or {}).get("content") or "").strip()
        t = re.sub(r"^```\w*\n|\n```$", "", t)
        full = d.get("done_reason") != "length"
        n = 0 if full else _stuck(t)
        t = clean(t[:n] if n else t).strip()
        if t and full:
            if t.strip("[] .").lower() not in ("fără text", "fara text"):
                return t, True
            return best, not best                                 # „fără text” după un fragment citit se contrazice cu el: rămâne fragmentul, ca necomplet
        best = max(best, t, key=len)
        if not t:
            if not thinks or len(msgs) > 1:
                break
            msgs = [*msgs, {"role": "assistant", "content": "Textul paginii:\n"}]      # răspunsul e deja început, ca modelul să nu mai raționeze
        elif more:
            break
        else:                                                     # s-a blocat repetând același lucru sau pagina e mai lungă decât limita
            more = {"repeat_penalty": 1.15} if n else {"num_ctx": 16384, "num_predict": 12000}
    if best:
        return best, False
    raise NoText(f"Modelul „{model}” nu a scos niciun text din pagină." + (" El raționează înainte să scrie și uneori nu mai ajunge la text; descarcă din Server Manager varianta „qwen3-vl:8b-instruct”."
                                                                          if thinks else ""))


def ocr(img, model: str, prompt: str = "") -> str:
    """Textul unei pagini, pentru bibliotecă și chat; dacă e tăiat, scrie la capăt."""
    t, full = ocr_page(img, model, prompt)
    return t if full else f"{t}\n[pagina a fost citită doar parțial]"


# ============================================================ Word, text
def _docx(path: Path) -> str:
    import xml.etree.ElementTree as ET
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(path) as z:
            if z.getinfo("word/document.xml").file_size > MAX_XML:
                raise TextError("Documentul Word e neobișnuit de mare.")
            data = z.read("word/document.xml")
        if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data[:5000]:
            raise TextError("Document Word nevalid.")
        root = ET.fromstring(data)  # noqa: S314 — entitățile sunt refuzate mai sus
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError):
        raise TextError("Documentul Word e stricat: nu poate fi deschis.") from None

    def para(p) -> str:
        out = []
        for e in p.iter():
            if e.tag == w + "t":
                out.append(e.text or "")
            elif e.tag == w + "tab":
                out.append(" ")
            elif e.tag in (w + "br", w + "cr"):
                out.append("\n")
        return "".join(out)

    def walk(node) -> list:
        lines = []
        for e in node:
            if e.tag == w + "p":
                lines.append(para(e))
            elif e.tag == w + "tbl":
                for tr in e.iter(w + "tr"):
                    lines.append(" | ".join(" ".join(para(p) for p in tc.iter(w + "p")).strip() for tc in tr.findall(w + "tc")))
            elif e.tag in (w + "sdt", w + "sdtContent", w + "body"):
                lines += walk(e)
        return lines
    return clean("\n".join(walk(root)))


def _plain(path: Path) -> str:
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        t = raw.decode("utf-16", "replace")
    else:
        try:
            t = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            t = raw.decode("cp1250", "replace")
    ext = path.suffix.lower()
    if ext in (".html", ".htm"):
        t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t)
        t = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?i)<(br|/p|/tr|/li|/h\d|/div)\b[^>]*>", "\n", t)))
    if ext == ".rtf":
        t = re.sub(r"\{\\(?:\*|fonttbl|colortbl|stylesheet|info|pict)(?:[^{}]|\{[^{}]*\})*\}", "", t)
        t = re.sub(r"\\u(-?\d+) ?(?:\\'[0-9a-fA-F]{2}|\?)?", lambda m: chr(int(m[1]) % 65536), t)
        t = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes.fromhex(m[1]).decode("cp1250", "replace"), t)
        t = re.sub(r"\\(?:par|line)\b ?", "\n", t)
        t = re.sub(r"\\[a-z]+-?\d* ?|[{}]", "", t)
    return clean(t)


def simple_text(path: Path) -> str:
    """Documentele fără pagini (Word, text, RTF, HTML)."""
    return _docx(path) if path.suffix.lower() == ".docx" else _plain(path)


# ============================================================ fragmente
_ART = r"(?:ARTICOLUL|Articolul|ART\.|Art\.)[ \t]*(?P<art>\d{1,4}(?:[ \t]?\^[ \t]?\d{1,3})?)(?=[ \t]*(?:[.\-–—:(]|\n|$))"
_ANEXA = r"(?P<anexa>ANEXA|Anexa|ANEXĂ|Anexă)(?:[ \t]*(?:NR\.|Nr\.|nr\.)?[ \t]*(?P<anr>\d{1,3}[A-Za-z]?))?(?=[ \t]*(?:\n|$|[:\-–—]))"
_HEAD = re.compile(rf"(?:^|(?<=\n))[ \t]*(?:{_ART}|{_ANEXA})")


def art_num(a: str) -> float:
    """„32^1” → 32.001, ca articolele să se poată compara."""
    x, _, y = re.sub(r"\s", "", a).partition("^")
    return int(x) + (int(y) / 1000 if y else 0)


def _split(text: str, size: int) -> list:
    """[(poziție, bucată)], tăiate la sfârșit de paragraf sau de frază, cu o mică suprapunere."""
    out, i = [], 0
    while i < len(text):
        end = min(len(text), i + size)
        if end < len(text):
            cut = max(text.rfind("\n", i + size // 2, end), text.rfind(". ", i + size // 2, end))
            end = cut + 1 if cut > i else end
        out.append((i, text[i:end]))
        if end >= len(text):
            break
        i = max(end - OVERLAP, i + 1)
        sp = text.find(" ", i, i + 40)          # nu începem în mijlocul unui cuvânt
        i = sp + 1 if sp > 0 else i
    return out


def chunks(pages: list) -> list[dict]:
    """[(nr. pagină sau None, text)] → [{page, label, art, text}]."""
    full, starts = "", []
    for n, t in pages:
        if not t.strip():
            continue
        starts.append((len(full), n))
        full += t.strip() + "\n"

    def page_at(pos: int):
        cur = None
        for s, n in starts:
            if s > pos:
                break
            cur = n
        return cur

    heads = list(_HEAD.finditer(full))
    out = []
    if sum(1 for h in heads if h["art"]) < 3:                         # nu e act normativ
        for pos, piece in _split(full, CHUNK):
            if len(piece.strip()) > 20:
                out.append({"page": page_at(pos), "label": "", "art": None, "text": piece.strip()})
        return out
    marks = [(0, "", None)]
    annex = ""
    for h in heads:
        if h["anexa"]:
            annex = "anexa" + (f" {h['anr']}" if h["anr"] else "")
            marks.append((h.start(), annex, None))
        else:
            a = re.sub(r"\s", "", h["art"])
            marks.append((h.start(), (annex + ", " if annex else "") + f"art. {a}", art_num(a)))
    for i, (pos, label, art) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(full)
        for k, (off, piece) in enumerate(_split(full[pos:end], ART_CHUNK if art is not None else CHUNK)):
            piece = piece.strip()
            if len(piece) < 15:
                continue
            out.append({"page": page_at(pos + off + (len(full[pos + off:end]) - len(full[pos + off:end].lstrip()))), "label": label,
                        "art": art, "text": piece if not k or not label else f"({label}, continuare) {piece}"})
    return out


# ============================================================ cuvinte (pentru căutarea exactă)
_STOP = set("si sau in la de pe cu din care ce este sunt al ai ale un una unei unui prin pentru fie nu se sa ca mai iar "
            "lui lor cel cea cei cele acest aceasta acesta aceste acestor fost fi va vor poate pot dupa catre cum cat cand art articol articolul".split())


def tokens(text: str) -> list:
    t = unicodedata.normalize("NFD", (text or "").lower())
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    out = []
    for w in re.findall(r"[a-z]+|\d+", t):
        if w.isdigit():
            out.append(w)
        elif len(w) > 1 and w not in _STOP:
            out.append(w[:7])                                         # „rădăcină” simplă: cadastrală/cadastrale → cadastr
    return out
