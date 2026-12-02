"""Convert the document editor's HTML into a real .docx file."""
import io
import re
from html.parser import HTMLParser

from docx import Document
from docx.shared import Pt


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
            self.row.append("".join(self.cell_text).strip())
        elif tag == "tr" and self.row is not None:
            self.table_rows.append(self.row)
            self.row = None
        elif tag == "table" and self.table_rows is not None:
            rows = [r for r in self.table_rows if r]
            if rows:
                ncol = max(len(r) for r in rows)
                t = self.doc.add_table(rows=len(rows), cols=ncol)
                t.style = "Table Grid"
                for i, r in enumerate(rows):
                    for j, v in enumerate(r):
                        t.cell(i, j).text = v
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
