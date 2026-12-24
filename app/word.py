"""Documente Word (.docx) simple, scrise direct: paragrafe, liste numerotate, tabele, coloane, chenar de pagină.

Fără bibliotecă în plus: formatul e un ZIP cu câteva fișiere XML. Tot textul trece prin `_t`, deci nimic din datele
lucrării nu poate strica documentul.
"""
import io
import re
import zipfile
from xml.sax.saxutils import escape

_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_JC = {"center": "center", "right": "right", "both": "both", "left": "left"}


def _t(s) -> str:
    return escape(re.sub(r"[^\t\n\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", " ", str(s)))


def _run(text, bold=False, italic=False, under=False, size=None, color="", font="", strike=False) -> str:
    pr = (f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}" w:eastAsia="{font}"/>' if font else "") + ("<w:b/><w:bCs/>" if bold else "") + ("<w:i/><w:iCs/>" if italic else "") + ("<w:strike/>" if strike else "") + (f'<w:color w:val="{color}"/>' if color else "")
    pr += (f'<w:sz w:val="{round(size * 2)}"/><w:szCs w:val="{round(size * 2)}"/>' if size else "") + ('<w:u w:val="single"/>' if under else "")
    body = "<w:tab/>".join(f'<w:t xml:space="preserve">{_t(x)}</w:t>' for x in str(text).replace("\n", " ").split("\t"))
    return f"<w:r>{f'<w:rPr>{pr}</w:rPr>' if pr else ''}{body}</w:r>"


class Doc:
    """Unități: puncte tipografice pentru spații și mărimi, centimetri pentru retrageri și coloane."""

    def __init__(self, font="Times New Roman", size=11, margin=1.27, line=1.0, footer="", border=False):
        self.font, self.size, self.margin, self.line, self.footer, self.border = font, size, margin, line, footer, border
        self.body: list = []

    def p(self, *parts, align="left", before=0, after=0, left=0.0, first=0.0, line=None, num=None, keep=False, tabs=(), rule=False, page=False, **fmt):
        """parts: texte sau (text, {bold, italic, under, size, color}); num: „1.” sau „-” (liste)."""
        pr = ("<w:keepNext/>" if keep else "") + ("<w:pageBreakBefore/>" if page else "")
        if num:
            pr += f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{ {"1.": 1, "-": 2}[num] }"/></w:numPr>'
        pr += '<w:pBdr><w:bottom w:val="single" w:sz="8" w:space="4" w:color="auto"/></w:pBdr>' if rule else ""
        pr += "<w:tabs>" + "".join(f'<w:tab w:val="{k}" w:pos="{round(cm * 567)}"/>' for k, cm in tabs) + "</w:tabs>" if tabs else ""
        pr += f'<w:spacing w:before="{round(before * 20)}" w:after="{round(after * 20)}" w:line="{round((line or self.line) * 240)}" w:lineRule="auto"/>'
        ind = f'w:left="{round(left * 567)}" ' + (f'w:hanging="{round(-first * 567)}"' if first < 0 else f'w:firstLine="{round(first * 567)}"')
        pr += f"<w:ind {ind}/>" + (f'<w:jc w:val="{_JC[align]}"/>' if align != "left" else "")
        runs = "".join(_run(x[0], **{**fmt, **x[1]}) if isinstance(x, tuple) else _run(x, **fmt) for x in parts if x != "")
        self.body.append(f"<w:p><w:pPr>{pr}</w:pPr>{runs}</w:p>")

    def table(self, rows, widths, head=1, align="center", size=None, last="", grid=True):
        """rows: liste de texte; head: câte rânduri de antet se repetă pe fiecare pagină; last: un rând unit la final."""
        w = [round(x * 567) for x in widths]
        side = "".join(f'<w:{k} w:val="{"single" if grid else "nil"}" w:sz="4" w:space="0" w:color="auto"/>' for k in ("top", "left", "bottom", "right", "insideH", "insideV"))
        out = [f'<w:tbl><w:tblPr><w:tblW w:w="{sum(w)}" w:type="dxa"/><w:jc w:val="center"/><w:tblBorders>{side}</w:tblBorders><w:tblLayout w:type="fixed"/>'
               '<w:tblCellMar><w:left w:w="70" w:type="dxa"/><w:right w:w="70" w:type="dxa"/></w:tblCellMar></w:tblPr>'
               f'<w:tblGrid>{"".join(f"<w:gridCol w:w={chr(34)}{x}{chr(34)}/>" for x in w)}</w:tblGrid>']

        def cell(text, width, bold, span=1, al=None):
            jc = al or (align if isinstance(align, str) else "left")
            return (f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{f"<w:gridSpan w:val={chr(34)}{span}{chr(34)}/>" if span > 1 else ""}<w:vAlign w:val="center"/></w:tcPr>'
                    f'<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:ind w:left="0" w:firstLine="0"/><w:jc w:val="{jc}"/></w:pPr>{_run(text, bold=bold, size=size)}</w:p></w:tc>')
        for i, r in enumerate(rows):
            tr = '<w:trPr><w:cantSplit/>' + ("<w:tblHeader/>" if i < head else "") + "</w:trPr>"
            out.append(f"<w:tr>{tr}" + "".join(cell(c, w[k], i < head, al=None if isinstance(align, str) or i < head else align[k]) for k, c in enumerate(r)) + "</w:tr>")
        if last:
            out.append(f'<w:tr>{cell(last, sum(w), True, len(w), "left")}</w:tr>')
        self.body.append("".join(out) + "</w:tbl>")

    def cells(self, rows, widths, border=False):
        """Tabel cu conținut liber: fiecare celulă e o funcție care scrie paragrafe cu p()."""
        w, kind = [round(x * 567) for x in widths], "single" if border else "nil"
        side = "".join(f'<w:{k} w:val="{kind}" w:sz="4" w:space="0" w:color="auto"/>' for k in ("top", "left", "bottom", "right", "insideH", "insideV"))
        grid = "".join(f'<w:gridCol w:w="{x}"/>' for x in w)
        out, keep = [f'<w:tbl><w:tblPr><w:tblW w:w="{sum(w)}" w:type="dxa"/><w:jc w:val="center"/><w:tblBorders>{side}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>{grid}</w:tblGrid>'], self.body
        for r in rows:
            out.append('<w:tr><w:trPr><w:cantSplit/></w:trPr>')
            for k, f in enumerate(r):
                self.body = []
                f()
                out.append(f'<w:tc><w:tcPr><w:tcW w:w="{w[k]}" w:type="dxa"/></w:tcPr>{"".join(self.body) or "<w:p/>"}</w:tc>')
            out.append("</w:tr>")
        self.body = keep
        self.body.append("".join(out) + "</w:tbl>")

    def _sect(self, cols=1, cont=False) -> str:
        m = round(self.margin * 567)
        b = "".join(f'<w:{k} w:val="single" w:sz="6" w:space="12" w:color="auto"/>' for k in ("top", "left", "bottom", "right"))
        return ('<w:sectPr>' + ('<w:footerReference w:type="default" r:id="rId3"/>' if self.footer else "") + ('<w:type w:val="continuous"/>' if cont else "")
                + f'<w:pgSz w:w="11906" w:h="16838" w:code="9"/><w:pgMar w:top="{m}" w:right="{m}" w:bottom="{m}" w:left="{m}" w:header="0" w:footer="{m}" w:gutter="0"/>'
                + (f'<w:pgBorders w:offsetFrom="page">{b}</w:pgBorders>' if self.border else "")
                + (f'<w:cols w:num="{cols}" w:space="567"/>' if cols > 1 else '<w:cols w:space="720"/>') + "</w:sectPr>")

    def columns(self, n: int):
        """Tot ce urmează se scrie pe n coloane, pe aceeași pagină."""
        self.body.append(f"<w:p><w:pPr>{self._sect()}</w:pPr></w:p>")
        self._cols = n

    def save(self) -> bytes:
        n = getattr(self, "_cols", 1)
        f = f'<w:rFonts w:ascii="{self.font}" w:hAnsi="{self.font}" w:cs="{self.font}" w:eastAsia="{self.font}"/>'
        s2 = round(self.size * 2)
        styles = (f'<w:styles {_NS}><w:docDefaults><w:rPrDefault><w:rPr>{f}<w:sz w:val="{s2}"/><w:szCs w:val="{s2}"/><w:lang w:val="ro-RO"/></w:rPr></w:rPrDefault>'
                  '<w:pPrDefault/></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style></w:styles>')
        numb = f'<w:numbering {_NS}>' + "".join(
            f'<w:abstractNum w:abstractNumId="{i}"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="{k}"/><w:lvlText w:val="{t}"/><w:lvlJc w:val="left"/>{x}</w:lvl></w:abstractNum>'
            for i, k, t, x in ((1, "decimal", "%1.", "<w:rPr><w:b/></w:rPr>"), (2, "bullet", "-", ""))) + "".join(
            f'<w:num w:numId="{i}"><w:abstractNumId w:val="{i}"/></w:num>' for i in (1, 2)) + "</w:numbering>"
        doc = f"<w:document {_NS}><w:body>{''.join(self.body)}{self._sect(n, n > 1)}</w:body></w:document>"
        rel, wt = "http://schemas.openxmlformats.org/officeDocument/2006/relationships", "application/vnd.openxmlformats-officedocument.wordprocessingml"
        parts = {"word/document.xml": doc, "word/styles.xml": styles, "word/numbering.xml": numb}
        rels = [("rId1", "styles"), ("rId2", "numbering")]
        if self.footer:
            parts["word/footer1.xml"] = f'<w:ftr {_NS}><w:p><w:pPr><w:jc w:val="right"/></w:pPr>{_run(self.footer)}</w:p></w:ftr>'
            rels.append(("rId3", "footer"))
        types = {"document": "document.main", "styles": "styles", "numbering": "numbering", "footer1": "footer"}
        parts["[Content_Types].xml"] = ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
            + "".join(f'<Override PartName="/word/{k}.xml" ContentType="{wt}.{v}+xml"/>' for k, v in types.items() if f"word/{k}.xml" in parts) + "</Types>")
        r = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        parts["_rels/.rels"] = r + f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="word/document.xml"/></Relationships>'
        parts["word/_rels/document.xml.rels"] = r + "".join(f'<Relationship Id="{i}" Type="{rel}/{k}" Target="{k + "1" if k == "footer" else k}.xml"/>' for i, k in rels) + "</Relationships>"
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name in ("[Content_Types].xml", "_rels/.rels", *(k for k in parts if k.startswith("word/"))):
                z.writestr(name, _HEAD + parts[name])
        return out.getvalue()
