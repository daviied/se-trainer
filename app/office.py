"""Real Microsoft Office support: per-attempt .xlsx/.docx files served over WebDAV.

Each attempt gets a random token. Its files live in DATA_DIR/dav/<token>/ and are served at
/dav/<token>/<file>. Desktop Excel/Word open them with ms-excel:/ms-word: links and save
straight back (Ctrl+S). The token in the URL is the access secret, so Office never asks
for a password. Writes are refused once the attempt is submitted.
"""
import glob
import logging
import os
import re
import secrets
import shutil
from urllib.parse import quote

import openpyxl
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import store
from .docx_export import _hex, html_to_docx

log = logging.getLogger("office")
DAV_ROOT = os.path.join(store.DATA_DIR, "dav")
os.makedirs(DAV_ROOT, exist_ok=True)
KINDS = {"xlsx": "ms-excel", "docx": "ms-word"}
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
WRITE_METHODS = {"PUT", "DELETE", "MOVE", "COPY", "MKCOL", "PROPPATCH", "LOCK"}


# ---- storage -------------------------------------------------------------------

def token_for(aid, create=False):
    row = store.q("SELECT dav_token FROM attempts WHERE id=?", (aid,), one=True)
    tok = row and row["dav_token"]
    if not tok and create:
        tok = secrets.token_urlsafe(24)
        store.x("UPDATE attempts SET dav_token=? WHERE id=?", (tok, aid))
    if tok:
        os.makedirs(os.path.join(DAV_ROOT, tok), exist_ok=True)
    return tok


def find_file(aid, kind):
    tok = token_for(aid)
    if not tok:
        return None
    files = [f for f in glob.glob(os.path.join(DAV_ROOT, tok, f"*.{kind}"))
             if not os.path.basename(f).startswith(("~$", "."))]
    return max(files, key=os.path.getmtime) if files else None


def file_name(aid, title, kind):
    slug = re.sub(r"[^A-Za-z0-9]+", "-", title or "work").strip("-")[:40] or "work"
    return f"{slug}-{aid}.{kind}"


def remove_files(aid, kind=None):
    tok = token_for(aid)
    if not tok:
        return
    d = os.path.join(DAV_ROOT, tok)
    if kind:
        for f in glob.glob(os.path.join(d, f"*.{kind}")):
            os.remove(f)
    elif os.path.isdir(d) and os.path.dirname(os.path.abspath(d)) == os.path.abspath(DAV_ROOT):
        shutil.rmtree(d)


def status(aid, base_url):
    out = {}
    tok = token_for(aid)
    for kind, scheme in KINDS.items():
        f = find_file(aid, kind)
        if f:
            url = f"{base_url}dav/{tok}/{quote(os.path.basename(f))}"
            out[kind] = {"name": os.path.basename(f), "saved_at": os.path.getmtime(f), "size": os.path.getsize(f),
                         "url": url, "open_uri": f"{scheme}:ofe|u|{url}", "view_uri": f"{scheme}:ofv|u|{url}"}
        else:
            out[kind] = None
    return out


# ---- create from built-in editor content ----------------------------------------

def _css(st):
    d = {}
    for part in (st or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            d[k.strip().lower()] = v.strip().lower()
    return d


def _cell_xy(name):
    m = re.match(r"^([A-Z]+)(\d+)$", name.upper())
    x = 0
    for ch in m.group(1):
        x = x * 26 + ord(ch) - 64
    return x, int(m.group(2))  # 1-based column, row


def sheet_to_xlsx(sheet, path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    sheet = sheet or {}
    for r, row in enumerate(sheet.get("data") or [], start=1):
        for c, v in enumerate(row, start=1):
            if v is None or v == "":
                continue
            s = str(v)
            if not s.startswith("="):
                try:
                    v = float(s) if any(ch in s for ch in ".eE") else int(s)
                except ValueError:
                    v = s
            ws.cell(row=r, column=c, value=v)
    for name, st in (sheet.get("style") or {}).items():
        try:
            c, r = _cell_xy(name)
        except (AttributeError, ValueError):
            continue
        d, cell = _css(st), ws.cell(row=r, column=c)
        bg, fg = _hex(d.get("background-color")), _hex(d.get("color"))
        if bg:
            cell.fill = PatternFill("solid", fgColor=bg)
        if fg or d.get("font-weight") == "bold" or d.get("font-style") == "italic":
            cell.font = Font(color=fg, bold=d.get("font-weight") == "bold", italic=d.get("font-style") == "italic")
        if d.get("text-align") in ("left", "center", "right"):
            cell.alignment = Alignment(horizontal=d["text-align"])
    for name, (cs, rs) in (sheet.get("merge") or {}).items():
        try:
            c, r = _cell_xy(name)
            ws.merge_cells(start_row=r, start_column=c, end_row=r + int(rs) - 1, end_column=c + int(cs) - 1)
        except (AttributeError, ValueError, TypeError):
            continue
    for i, w in enumerate(sheet.get("widths") or [], start=1):
        try:
            ws.column_dimensions[get_column_letter(i)].width = max(4, float(w) / 7)
        except (TypeError, ValueError):
            pass
    wb.save(path)


def create(aid, kind, title, attempt):
    """Create the Office file from the built-in editor content (if none exists yet)."""
    existing = find_file(aid, kind)
    if existing:
        return existing
    tok = token_for(aid, create=True)
    path = os.path.join(DAV_ROOT, tok, file_name(aid, title, kind))
    if kind == "xlsx":
        import json
        sheet = json.loads(attempt["sheet"]) if attempt.get("sheet") else {}
        sheet_to_xlsx(sheet, path)
    else:
        with open(path, "wb") as fh:
            fh.write(html_to_docx(attempt.get("doc_html") or "", title).getvalue())
    return path


def save_upload(aid, kind, title, data):
    """Validate and store an uploaded .xlsx/.docx (replaces the current file)."""
    if not data.startswith(b"PK"):
        raise ValueError("Not a valid Office file.")
    tok = token_for(aid, create=True)
    tmp = os.path.join(DAV_ROOT, tok, f".upload.{kind}")
    with open(tmp, "wb") as fh:
        fh.write(data)
    try:
        (openpyxl.load_workbook if kind == "xlsx" else Document)(tmp)
    except Exception:  # noqa: BLE001
        os.remove(tmp)
        raise ValueError(f"Could not read the .{kind} file.")
    remove_files(aid, kind)
    path = os.path.join(DAV_ROOT, tok, file_name(aid, title, kind))
    os.replace(tmp, path)
    return path


# ---- read for grading ----------------------------------------------------------

def xlsx_text(path, max_rows=80, max_cols=26):
    wf = openpyxl.load_workbook(path, data_only=False)
    wv = openpyxl.load_workbook(path, data_only=True)
    parts = []
    for ws in wf.worksheets:
        wsv = wv[ws.title]
        nr, nc = min(ws.max_row, max_rows), min(ws.max_column, max_cols)
        rows, formulas = [], []
        rows.append("|   | " + " | ".join(get_column_letter(c) for c in range(1, nc + 1)) + " |")
        for r in range(1, nr + 1):
            cells = []
            for c in range(1, nc + 1):
                raw, val = ws.cell(r, c).value, wsv.cell(r, c).value
                if isinstance(raw, str) and raw.startswith("="):
                    formulas.append(f"{get_column_letter(c)}{r}: {raw} -> {val if val is not None else '(not calculated)'}")
                    shown = val if val is not None else raw
                else:
                    shown = raw
                cells.append("" if shown is None else str(shown).replace("|", "/").replace("\n", " "))
            if any(cells):
                rows.append(f"| {r} | " + " | ".join(cells) + " |")
        txt = f"### Sheet: {ws.title}\n" + "\n".join(rows)
        if ws.merged_cells.ranges:
            txt += "\nMerged: " + ", ".join(str(m) for m in ws.merged_cells.ranges)
        if formulas:
            txt += "\nFormulas:\n" + "\n".join(formulas)
        parts.append(txt)
    return "\n\n".join(parts)


def docx_text(path):
    doc = Document(path)
    out = []
    for el in doc.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(el, doc)
            t = p.text.strip()
            if not t:
                continue
            sn = (p.style.name or "").lower() if p.style is not None else ""
            if sn.startswith("heading") or sn == "title":
                lvl = re.sub(r"\D", "", sn) or "1"
                out.append("#" * int(lvl) + " " + t)
            elif "list" in sn:
                out.append("- " + t)
            else:
                out.append(t)
        elif tag == "tbl":
            for row in Table(el, doc).rows:
                seen, cells = set(), []
                for cell in row.cells:
                    if id(cell._tc) in seen:
                        continue
                    seen.add(id(cell._tc))
                    cells.append(cell.text.strip().replace("|", "/").replace("\n", " "))
                out.append("| " + " | ".join(cells) + " |")
            out.append("")
    return "\n".join(out).strip()


# ---- WebDAV --------------------------------------------------------------------

def make_dav_app():
    from wsgidav.fs_dav_provider import FilesystemProvider
    from wsgidav.wsgidav_app import WsgiDAVApp
    config = {
        "provider_mapping": {"/": FilesystemProvider(DAV_ROOT)},
        "mount_path": "/dav",
        "http_authenticator": {"domain_controller": None, "accept_basic": False, "accept_digest": False,
                               "default_to_digest": False},
        "simple_dc": {"user_mapping": {"*": True}},  # access is controlled by the token guard below
        "dir_browser": {"enable": False},
        "property_manager": True,
        "lock_storage": True,
        "verbose": 1,
        "logging": {"enable": True, "enable_loggers": []},
        "suppress_version_info": True,
    }
    dav = WsgiDAVApp(config)

    def guard(environ, start_response):
        path = environ.get("PATH_INFO", "")
        method = environ.get("REQUEST_METHOD", "GET").upper()
        parts = [p for p in path.split("/") if p]  # PATH_INFO is already relative to /dav
        if not parts:
            if method == "OPTIONS":
                return dav(environ, start_response)
            start_response("404 Not Found", [("Content-Type", "text/plain")])
            return [b"Not found"]
        tok = parts[0]
        row = store.q("SELECT id,status FROM attempts WHERE dav_token=?", (tok,), one=True) if TOKEN_RE.match(tok) else None
        if not row or len(parts) > 2:
            start_response("404 Not Found", [("Content-Type", "text/plain")])
            return [b"Not found"]
        if method in WRITE_METHODS:
            name = parts[1] if len(parts) == 2 else ""
            ok_name = name.lower().endswith((".xlsx", ".docx")) or method in ("LOCK", "PROPPATCH")
            if row["status"] not in ("draft", "error") or method in ("MKCOL", "DELETE", "MOVE", "COPY") or not ok_name:
                start_response("403 Forbidden", [("Content-Type", "text/plain")])
                return [b"Read-only"]
        result = dav(environ, start_response)
        if method == "PUT":
            store.x("UPDATE attempts SET updated_at=? WHERE id=?", (store.now(), row["id"]))
        return result

    return guard
