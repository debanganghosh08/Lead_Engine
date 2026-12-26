"""Step g: PDF, Word and Excel to tables, or to text when there is no table."""
import io
import re
import zipfile

from .dom import clean
from .rows import C, Cand, cell, grid_rows, tidy

PDF_SECONDS = 60


def sniff(body, ctype="", url=""):
    """What the bytes really are: pdf | xlsx | docx | xls | None"""
    if body[:1024].lstrip()[:5] == b"%PDF-":
        return "pdf"
    if body[:4] == b"PK\x03\x04":
        try:
            names = zipfile.ZipFile(io.BytesIO(body)).namelist()
        except (zipfile.BadZipFile, OSError):
            return "broken zip"
        return "xlsx" if any(n.startswith("xl/") for n in names) else "docx" if any(n.startswith("word/") for n in names) else "zip"
    if body[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "xls" if "xls" in url.lower() or "excel" in ctype else "old office file"
    return None


def _best(parts, method, title="", pdf=False):
    """[(name, grid)] -> Cand: parts with the same columns are joined, otherwise the biggest one wins and the others are named"""
    groups = {}
    for name, grid in parts:
        rows, cols, t, head, notes = grid_rows(grid, pdf=pdf)
        if rows:
            groups.setdefault(tuple(cols), []).append((name, rows, t, notes))
    if not groups:
        return None
    k = max(groups, key=lambda k: sum(len(x[1]) for x in groups[k]) * min(6, len(k)))
    g = groups[k]
    rows = [({"section": n, **r} if len(g) > 1 and len({x[0] for x in g}) > 1 else r) for n, rs, _, _ in g for r in rs]
    rows, cols, more = tidy(rows, (["section"] if rows and "section" in rows[0] else []) + list(k))
    notes = [n for x in g for n in x[3]][:3] + more
    rest = [f"{x[0]} ({len(x[1])} rows)" for kk, gg in groups.items() if kk != k for x in gg]
    if rest:
        notes.append("also in this file: " + ", ".join(rest[:8]))
    return Cand(method, rows, cols, next((x[2] for x in g if x[2]), "") or title, notes=notes)


def excel(body):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(body), data_only=True)
    parts = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible" or ws.max_row > 200_000:
            continue
        merged = {}
        for m in list(ws.merged_cells.ranges)[:20000]:
            for r in range(m.min_row, min(m.max_row, m.min_row + 500) + 1):
                for c in range(m.min_col, min(m.max_col, m.min_col + 100) + 1):
                    merged[(r, c)] = m
        grid = []
        for row in ws.iter_rows():
            out = []
            for x in row:
                m, y = merged.get((x.row, x.column)), x
                if m:
                    y = ws.cell(m.min_row, m.min_col)
                v = cell(y.value)
                out.append(C(v, y.hyperlink.target if y.hyperlink else None, False, bool(y.font and y.font.b) and v is not None, m.max_col - m.min_col + 1 if m else 1, m.max_row - m.min_row + 1 if m else 1,
                             bool(m) and (x.row, x.column) != (m.min_row, m.min_col)))
            grid.append(out)
        parts.append((ws.title, grid))
    return _best(parts, "excel file")


def excel_old(body):
    import xlrd
    wb = xlrd.open_workbook(file_contents=body)
    parts = []
    for ws in wb.sheets():
        grid = []
        for i in range(ws.nrows):
            row = []
            for x in ws.row(i):
                v = x.value
                if x.ctype == xlrd.XL_CELL_DATE:
                    try:
                        v = xlrd.xldate_as_datetime(v, wb.datemode)
                    except (ValueError, OverflowError):
                        pass
                elif x.ctype == xlrd.XL_CELL_NUMBER and v == int(v):
                    v = int(v)
                row.append(C(cell(v)))
            grid.append(row)
        parts.append((ws.name, grid))
    return _best(parts, "excel file")


def word(body):
    import docx
    d = docx.Document(io.BytesIO(body))
    parts, text, last = [], [], ""
    for x in d.iter_inner_content():
        if hasattr(x, "rows"):
            grid = []
            for i, r in enumerate(x.rows):
                seen, row = None, []
                for c in r.cells:
                    row.append(C(clean(c.text), None, False, bool(c.paragraphs and c.paragraphs[0].runs and c.paragraphs[0].runs[0].bold), 1, 1, c._tc is seen))
                    seen = c._tc
                grid.append(row)
            parts.append((last[:120] or f"table {len(parts) + 1}", grid))
        elif clean(x.text):
            text.append(clean(x.text))
            last = text[-1]
    title = clean(d.core_properties.title or "") or (text[0][:200] if text else "")
    c = _best(parts, "word file", title) if parts else None
    if c and len(c.rows) >= 3:
        return c
    body_text = "\n".join(text)
    return Cand("word file, text", [{"title": title, "text": body_text[:100_000]}], ["title", "text"], title, single=True) if text else None


def pdf(body, max_pages=120, seconds=PDF_SECONDS):
    import pdfplumber

    from .pdfs import tables
    with pdfplumber.open(io.BytesIO(body)) as d:
        title = clean(str((d.metadata or {}).get("Title") or ""))
        out, text, notes, n = tables(d, title, max_pages, seconds)
    full = "\n".join(text).strip()
    if len(full) < 30 and not out:
        return Cand("pdf", [], notes=notes + ["this PDF is a scan (pictures of text); reading it needs OCR"])
    numbered = _pdf_lines(text)
    if out and (len(out.rows) >= 3 or out.lined and len(out.rows) == 2) and not (numbered and not out.lined and len(numbered.rows) > len(out.rows)):
        out.notes = notes + out.notes
        return out
    lines = [x for x in full.split("\n") if x.strip()]
    if numbered:
        numbered.notes += notes
        return numbered
    return Cand("pdf, text", [{"title": title or clean(lines[0])[:200], "pages": n, "text": full[:200_000]}], ["title", "pages", "text"], title or clean(lines[0])[:200], single=True, notes=notes)


def _pdf_lines(pages):
    """Numbered lists without drawn lines: '1. Something ...' lines become rows"""
    text = "\n".join(pages)
    items = re.findall(r"(?m)^\s*(\d{1,4})[.)]?\s+(\S.*(?:\n(?!\s*\d{1,4}[.)]?\s+\S).*){0,6})", text)
    nums = [int(a) for a, _ in items]
    run = [(n, clean(b)) for (n, (_, b)) in zip(nums, items)]
    good, want = [], 1
    for n, b in run:
        if n == want:
            good.append({"no": n, "text": b})
            want += 1
    if len(good) >= 8 and sum(len(g["text"]) for g in good) > 0.5 * len(text):
        return Cand("pdf, numbered list", good, ["no", "text"])
    return None
