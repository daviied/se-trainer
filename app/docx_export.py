"""Convert the document editor's HTML into a real .docx file."""
import io
import re
from html.parser import HTMLParser

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor


def _int(v):
    try:
        return max(1, min(50, int(v)))
    except (TypeError, ValueError):
        return 1


def _parse_style(st):
    out = {}
    for d in st.split(";"):
        if ":" in d:
            k, v = d.split(":", 1)
            out[k.strip().lower()] = v.strip().lower()
    return out


def _hex(c):
    """CSS color (#rgb, #rrggbb, rgb(r,g,b)) -> 'RRGGBB' or None."""
    if not c:
        return None
    m = re.match(r"^#([0-9a-f]{3})$", c)
    if m:
        return "".join(ch * 2 for ch in m.group(1)).upper()
    m = re.match(r"^#([0-9a-f]{6})$", c)
    if m:
        return m.group(1).upper()
    m = re.match(r"^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", c)
    if m:
        return "".join(f"{min(255, int(v)):02X}" for v in m.groups())
    return None


ALIGN = {"center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT, "left": WD_ALIGN_PARAGRAPH.LEFT}


def _add_table(doc, rows):
    """Rows of cell dicts (text, cs, rs, style, th) -> Word table with merges, fill, text color, bold, alignment."""
    if not rows:
        return
    occupied, placed = set(), []
    ncol = 0
    for r, row in enumerate(rows):
        c = 0
        for cell in row:
            while (r, c) in occupied:
                c += 1
            for dr in range(cell["rs"]):
                for dc in range(cell["cs"]):
                    occupied.add((r + dr, c + dc))
            placed.append((r, c, cell))
            c += cell["cs"]
            ncol = max(ncol, c)
    nrow = max(r for r, _ in occupied) + 1
    t = doc.add_table(rows=nrow, cols=ncol)
    t.style = "Table Grid"
    for r, c, cell in placed:
        tc = t.cell(r, c)
        r2, c2 = min(nrow - 1, r + cell["rs"] - 1), min(ncol - 1, c + cell["cs"] - 1)
        if (r2, c2) != (r, c):
            tc = tc.merge(t.cell(r2, c2))
        par = tc.paragraphs[0]
        run = par.add_run(cell["text"])
        st = cell["style"]
        run.bold = cell["th"] or st.get("font-weight") in ("bold", "700", "800", "900")
        run.italic = st.get("font-style") == "italic"
        fg = _hex(st.get("color"))
        if fg:
            run.font.color.rgb = RGBColor.from_string(fg)
        if st.get("text-align") in ALIGN:
            par.alignment = ALIGN[st["text-align"]]
        bg = _hex(st.get("background-color"))
        if bg:
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:color"), "auto")
            shd.set(qn("w:fill"), bg)
            tc._tc.get_or_add_tcPr().append(shd)



class _Builder(HTMLParser):
    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        self.par = None
        self.fmt = {"b": 0, "i": 0, "u": 0}
        self.lists = []
        self.table_rows = None
        self.row = None
        self.cell = None
        self.cell_text = []

    def _new_par(self, style=None):
        try:
            self.par = self.doc.add_paragraph(style=style)
        except KeyError:
            self.par = self.doc.add_paragraph()

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3", "h4"):
            self.par = self.doc.add_heading(level=int(tag[1]))
        elif tag in ("p", "div"):
            if self.table_rows is None:
                self._new_par()
        elif tag in ("ul", "ol"):
            self.lists.append(tag)
        elif tag == "li":
            self._new_par("List Number" if self.lists and self.lists[-1] == "ol" else "List Bullet")
        elif tag == "br":
            if self.table_rows is not None:
                self.cell_text.append("\n")
            elif self.par is not None:
                self.par.add_run().add_break()
        elif tag in ("b", "strong"):
            self.fmt["b"] += 1
        elif tag in ("i", "em"):
            self.fmt["i"] += 1
        elif tag == "u":
            self.fmt["u"] += 1
        elif tag == "table":
            self.table_rows = []
        elif tag == "tr" and self.table_rows is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell_text = []
            a = dict(attrs)
            self.cell_attrs = {"cs": _int(a.get("colspan")), "rs": _int(a.get("rowspan")),
                               "style": _parse_style(a.get("style") or ""), "th": tag == "th"}

    def handle_endtag(self, tag):
        if tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        elif tag in ("b", "strong"):
            self.fmt["b"] = max(0, self.fmt["b"] - 1)
        elif tag in ("i", "em"):
            self.fmt["i"] = max(0, self.fmt["i"] - 1)
        elif tag == "u":
            self.fmt["u"] = max(0, self.fmt["u"] - 1)
        elif tag in ("td", "th") and self.row is not None:
            self.row.append(dict(self.cell_attrs, text="".join(self.cell_text).strip()))
        elif tag == "tr" and self.row is not None:
            self.table_rows.append(self.row)
            self.row = None
        elif tag == "table" and self.table_rows is not None:
            _add_table(self.doc, [r for r in self.table_rows if r])
            self.table_rows = None
            self.par = None
        elif tag in ("p", "div", "li", "h1", "h2", "h3", "h4"):
            self.par = None

    def handle_data(self, data):
        if self.table_rows is not None:
            self.cell_text.append(data)
            return
        text = re.sub(r"\s+", " ", data)
        if not text.strip() and self.par is None:
            return
        if self.par is None:
            self._new_par()
        run = self.par.add_run(text)
        run.bold = self.fmt["b"] > 0
        run.italic = self.fmt["i"] > 0
        run.underline = self.fmt["u"] > 0


def html_to_docx(html, title=None):
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    if title:
        doc.add_heading(title, level=0)
    b = _Builder(doc)
    b.feed(html or "")
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf
