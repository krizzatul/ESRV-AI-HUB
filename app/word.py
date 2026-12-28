"""Documente Word (.docx) simple, scrise direct: paragrafe, liste numerotate, tabele, coloane, chenar de pagină.

Fără bibliotecă în plus: formatul e un ZIP cu câteva fișiere XML. Tot textul trece prin `_t`, deci nimic din datele
lucrării nu poate strica documentul.
"""
import io
import re
import struct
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


def _stamp(png: bytes, at: tuple) -> str:
    """Ștampila, în spatele textului, pe fiecare pagină: 4 cm, ca pe piesele depuse până acum. at: colțul ei din stânga sus, în centimetri de la marginea paginii."""
    left, top = (round(v * 360000) for v in at)
    w, h = struct.unpack(">II", png[16:24])
    k = 1444755 / max(w, h)
    cx, cy = round(w * k), round(h * k)
    a, p = "http://schemas.openxmlformats.org/drawingml/2006/main", "http://schemas.openxmlformats.org/drawingml/2006/picture"
    return ('<w:r><w:drawing><wp:anchor xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="251658240" '
            f'behindDoc="1" locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="page"><wp:posOffset>{left}</wp:posOffset></wp:positionH>'
            f'<wp:positionV relativeFrom="page"><wp:posOffset>{top}</wp:posOffset></wp:positionV><wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
            f'<wp:docPr id="1" name="Stampila" descr="Ștampila și semnătura executantului"/><wp:cNvGraphicFramePr/><a:graphic xmlns:a="{a}"><a:graphicData uri="{p}"><pic:pic xmlns:pic="{p}">'
            '<pic:nvPicPr><pic:cNvPr id="1" name="stampila.png"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="rId1"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:anchor></w:drawing></w:r>')


class Doc:
    """Unități: puncte tipografice pentru spații și mărimi, centimetri pentru retrageri și coloane."""

    def __init__(self, font="Times New Roman", size=11, margin=1.27, line=1.0, footer="", border=False, stamp=None, stamp_at=(16.19, 25.08), foot=None):
        self.font, self.size, self.margin, self.line, self.footer, self.border, self.stamp, self.stamp_at = font, size, margin, line, footer, border, stamp, stamp_at
        self.foot = foot if foot is not None else margin          # la câți centimetri de marginea de jos stă textul din subsol
        self.body: list = []

    def p(self, *parts, align="left", before=0, after=0, left=0.0, first=0.0, line=None, num=None, keep=False, tabs=(), rule=False, page=False, pin=None, **fmt):
        """parts: texte sau (text, {bold, italic, under, size, color}); num: „1.” sau „-” (liste); pin: la câți cm de marginea de sus a paginii stă
        blocul (rândurile vecine cu același pin stau împreună); textul paginii se oprește deasupra lui."""
        pr = ("<w:keepNext/>" if keep else "") + ("<w:pageBreakBefore/>" if page else "")
        if pin:
            pr += (f'<w:framePr w:w="{11906 - 2 * round(self.margin * 567)}" w:h="{round((29.7 - self.margin - pin) * 567)}" w:hRule="exact" w:hSpace="0" w:wrap="around" w:vAnchor="page" '
                   f'w:hAnchor="margin" w:x="1" w:y="{round(pin * 567)}"/>')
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
        """rows: liste de texte; head: câte rânduri de antet se repetă pe fiecare pagină; last: un rând unit la final.
        Tabelul trece pe două pagini doar cu cel puțin un rând de date pe fiecare: antetul stă cu primul rând, iar rândul final cu ultimul."""
        w = [round(x * 567) for x in widths]
        side = "".join(f'<w:{k} w:val="{"single" if grid else "nil"}" w:sz="4" w:space="0" w:color="auto"/>' for k in ("top", "left", "bottom", "right", "insideH", "insideV"))
        out = [f'<w:tbl><w:tblPr><w:tblW w:w="{sum(w)}" w:type="dxa"/><w:jc w:val="center"/><w:tblBorders>{side}</w:tblBorders><w:tblLayout w:type="fixed"/>'
               '<w:tblCellMar><w:left w:w="70" w:type="dxa"/><w:right w:w="70" w:type="dxa"/></w:tblCellMar></w:tblPr>'
               f'<w:tblGrid>{"".join(f"<w:gridCol w:w={chr(34)}{x}{chr(34)}/>" for x in w)}</w:tblGrid>']

        def cell(text, width, bold, span=1, al=None, keep=False):
            jc = al or (align if isinstance(align, str) else "left")
            return (f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{f"<w:gridSpan w:val={chr(34)}{span}{chr(34)}/>" if span > 1 else ""}<w:vAlign w:val="center"/></w:tcPr>'
                    f'<w:p><w:pPr>{"<w:keepNext/>" if keep else ""}<w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/><w:ind w:left="0" w:firstLine="0"/><w:jc w:val="{jc}"/></w:pPr>{_run(text, bold=bold, size=size)}</w:p></w:tc>')
        for i, r in enumerate(rows):
            tr = '<w:trPr><w:cantSplit/>' + ("<w:tblHeader/>" if i < head else "") + "</w:trPr>"
            keep = i < min(head, len(rows) - 1) or bool(last) and i == len(rows) - 1
            out.append(f"<w:tr>{tr}" + "".join(cell(c, w[k], i < head, keep=keep, al=None if isinstance(align, str) or i < head else align[k]) for k, c in enumerate(r)) + "</w:tr>")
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
        return ('<w:sectPr>' + ('<w:footerReference w:type="default" r:id="rId3"/>' if self.footer or self.stamp else "") + ('<w:type w:val="continuous"/>' if cont else "")
                + f'<w:pgSz w:w="11906" w:h="16838" w:code="9"/><w:pgMar w:top="{m}" w:right="{m}" w:bottom="{m}" w:left="{m}" w:header="0" w:footer="{round(self.foot * 567) if self.footer else 0}" w:gutter="0"/>'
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
        if self.footer or self.stamp:
            parts["word/footer1.xml"] = f'<w:ftr {_NS}><w:p><w:pPr><w:jc w:val="right"/></w:pPr>{_stamp(self.stamp, self.stamp_at) if self.stamp else ""}{_run(self.footer) if self.footer else ""}</w:p></w:ftr>'
            rels.append(("rId3", "footer"))
        types = {"document": "document.main", "styles": "styles", "numbering": "numbering", "footer1": "footer"}
        parts["[Content_Types].xml"] = ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>' + ('<Default Extension="png" ContentType="image/png"/>' if self.stamp else "")
            + "".join(f'<Override PartName="/word/{k}.xml" ContentType="{wt}.{v}+xml"/>' for k, v in types.items() if f"word/{k}.xml" in parts) + "</Types>")
        r = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        parts["_rels/.rels"] = r + f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="word/document.xml"/></Relationships>'
        parts["word/_rels/document.xml.rels"] = r + "".join(f'<Relationship Id="{i}" Type="{rel}/{k}" Target="{k + "1" if k == "footer" else k}.xml"/>' for i, k in rels) + "</Relationships>"
        if self.stamp:
            parts["word/_rels/footer1.xml.rels"] = r + f'<Relationship Id="rId1" Type="{rel}/image" Target="media/stampila.png"/></Relationships>'
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name in ("[Content_Types].xml", "_rels/.rels", *(k for k in parts if k.startswith("word/"))):
                z.writestr(name, _HEAD + parts[name])
            if self.stamp:
                z.writestr("word/media/stampila.png", self.stamp, zipfile.ZIP_STORED)
        return out.getvalue()
