"""CSV, XLSX, JSON, TXT and Parquet from the same rows. Every file goes through `write_rows`, which leaves out everybody on
the removal list, hides personal addresses, and makes every text safe for a spreadsheet."""
import csv
import json
import re
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from ..config import DATA, EXPORTS
from ..extract.contacts import email_type
from ..fetch.guard import host_of, owner_domain

SUPPRESS = DATA / "suppression.txt"      # one website, email or phone per line, in any spelling; # starts a comment
COLUMNS = ["name", "level", "score", "category", "website", "phone", "phone_type", "phone_method", "phone_source", "phone_seen",
           "email", "email_type", "email_method", "email_source", "email_seen", "more_phones", "more_emails", "whatsapp", "more_sources",
           "address", "city", "postcode", "region", "country", "careers_url", "contact_url", "about", "why", "places",
           "checked_at", "found_by", "source", "source_id", "licence"]
HOW = {"tel_link": "phone link on the page", "mailto_link": "email link on the page", "json_ld": "data block in the page", "microdata": "data block in the page",
       "page_text": "text of the page"}
OWN_PAGES = "Read from the company's own public pages; no dataset licence applies"
MOBILE = ("mobile", "fixed_or_mobile")
_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_EMAIL = re.compile(r"[\w.+%-]+@[\w-]+(?:\.[\w-]+)+")
_DIGITS = re.compile(r"\+?\d[\d\s().\-/]{5,20}\d")
_HOST = re.compile(r"(?:https?://)?((?:[\w-]+\.)+[a-z]{2,})", re.I)
_IN_MOBILE = re.compile(r"(?<![\d.])(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")


class Block:
    """The removal list. A phone matches on its last ten digits, so it may be typed with spaces, 0 or +91."""

    def __init__(self, lines=()):
        self.emails, self.sites, self.phones = set(), set(), set()
        for x in lines:
            x = x.split("#", 1)[0].strip().lower()
            if not x:
                continue
            if "@" in x.strip("@"):
                self.emails.add(x)
            elif re.fullmatch(r"\+?[\d\s().\-/]{6,}", x):
                self.phones.add(re.sub(r"\D", "", x)[-10:])
            else:
                h = host_of(x if "://" in x else "http://" + x.lstrip("@"))
                self.sites.add(h[4:] if h.startswith("www.") else h or x)

    def __bool__(self):
        return bool(self.emails or self.sites or self.phones)

    def phone(self, v):
        d = re.sub(r"\D", "", v or "")
        return len(d) >= 6 and any(d.endswith(p) for p in self.phones)

    def site(self, v):
        h = host_of(v if "://" in (v or "") else "http://" + (v or ""))
        return bool(h) and (owner_domain(h) in self.sites or any(h == s or h.endswith("." + s) for s in self.sites))

    def email(self, v):
        v = (v or "").lower()
        return v in self.emails or self.site(v.split("@")[-1])

    def text(self, v):
        v = str(v)
        return bool(self) and (any(self.email(x) for x in _EMAIL.findall(v)) or any(self.phone(x) for x in _DIGITS.findall(v)) or
                               bool(self.sites) and any(self.site(x) for x in _HOST.findall(v)))


def suppressed():
    return Block(SUPPRESS.read_text(encoding="utf-8").splitlines() if SUPPRESS.exists() else ())


def flat(rec, mobiles=True, people=False, block=Block()):
    """One company as one output row, or None when the company is on the removal list."""
    block = block if isinstance(block, Block) else Block(block)
    if any(block.site(x) for x in (rec["key"], rec.get("website"), rec.get("final_url")) if x and not x.startswith(("tel:", "place:"))):
        return None
    ph = [p for p in rec["phones"] if not block.phone(p["value"]) and (mobiles or p.get("type") not in MOBILE)]
    em = [e for e in rec["emails"] if not block.email(e["value"]) and (people or e.get("type") in ("role", "brand"))]
    wa = (rec.get("social") or {}).get("whatsapp") if mobiles else None
    wa = None if wa and block.phone(wa) else wa
    wf = (rec.get("social_from") or {}).get("whatsapp") or {}
    p, e = (ph or [{}])[0], (em or [{}])[0]
    how = lambda x: HOW.get(x.get("how"), x.get("how"))  # noqa: E731
    src = lambda v, x: f"{x.get('url') or 'page not noted'} gave {v}, {how(x) or 'link on the page'}, {x.get('at') or rec.get('checked_at') or 'date not noted'}"  # noqa: E731
    about = rec.get("about")
    return {"name": rec["name"], "level": rec["level"], "score": rec.get("score"), "category": rec.get("category"), "website": rec.get("final_url") or rec.get("website"),
            "phone": p.get("value"), "phone_type": p.get("type"), "phone_method": how(p), "phone_source": p.get("url"), "phone_seen": p.get("at"),
            "email": e.get("value"), "email_type": e.get("type"), "email_method": how(e), "email_source": e.get("url"), "email_seen": e.get("at"),
            "more_phones": ", ".join(f"{x['value']} ({x.get('type') or 'unknown'})" for x in ph[1:5]), "more_emails": ", ".join(x["value"] for x in em[1:5]), "whatsapp": wa,
            "more_sources": "; ".join([src(x["value"], x) for x in ph[1:5] + em[1:5]] + ([src("whatsapp", wf)] if wa else [])),
            "address": rec.get("address"), "city": rec.get("city"), "postcode": rec.get("postcode"), "region": rec.get("region"), "country": rec.get("country"),
            "careers_url": rec.get("careers_url"), "contact_url": rec.get("contact_url"),
            "about": None if about and block.text(about) else about, "why": rec.get("why") or rec.get("why_level"), "places": rec.get("places"), "checked_at": rec.get("checked_at"),
            "found_by": rec.get("found_by") or "open place data", "source": rec.get("source"), "source_id": rec.get("source_id"), "licence": rec.get("licence") or OWN_PAGES}


def tidy(rows, people=False, block=None):
    """The last check before a file or the screen, for every kind of row: nobody from the removal list, no personal addresses,
    no mobile numbers inside long texts (an event text often ends with an organiser's own number)."""
    block = suppressed() if block is None else block
    block = block if isinstance(block, Block) else Block(block)
    out = []
    for r in rows:
        if block and any(block.text(v) for v in r.values() if isinstance(v, (str, list, dict))):
            continue
        new = {}
        for k, v in r.items():
            if isinstance(v, str) and not people:
                if "@" in v:
                    v = _EMAIL.sub(lambda m: "[personal address left out]" if email_type(m[0].lower(), m[0].split("@")[1].lower()) == "personal_name" else m[0], v)
                if len(v) > 200 and k not in ("more_sources", "why"):
                    v = _IN_MOBILE.sub("[mobile left out]", v)
            new[k] = v
        out.append(new)
    return out


def guard(v):
    """Spreadsheet formula guard. A phone in E.164 (+digits only) is safe and stays readable; anything else that starts
    like a formula gets a leading apostrophe."""
    if not isinstance(v, str):
        return v
    v = _ILLEGAL.sub(" ", v)
    if re.match(r"^\s*[=+\-@\t\r]", v) and not re.fullmatch(r"\+\d{6,15}( \(\w+\))?(, \+\d{6,15}( \(\w+\))?)*", v):
        return "'" + v
    return v


def write(recs, name, mobiles=True, people=False, formats=("csv", "xlsx", "json", "txt", "parquet"), out=None, title="", columns=None, extra=None):
    """Returns {format: path} and the row count, which is the same in every file."""
    block = suppressed()
    rows = [r for r in (flat(x, mobiles, people, block) if columns is None else x for x in recs) if r]
    return write_rows(rows, name, columns or COLUMNS, formats, out, title, extra, people)


def write_rows(rows, name, columns, formats=("csv", "xlsx", "json", "txt", "parquet"), out=None, title="", extra=None, people=False):
    rows = tidy(rows, people)
    d = Path(out or EXPORTS)
    d.mkdir(parents=True, exist_ok=True)
    files = {}
    safe = re.sub(r"[^\w.-]+", "_", name)[:80]
    P = lambda ext: d / f"{safe}.{ext}"  # noqa: E731
    if "csv" in formats:
        with open(P("csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow([guard(c) for c in columns])
            for r in rows:
                w.writerow([guard(_s(r.get(c))) for c in columns])
        files["csv"] = P("csv")
    if "json" in formats:
        P("json").write_text(json.dumps([{c: r.get(c) for c in columns} for r in rows], ensure_ascii=False, indent=1), encoding="utf-8")
        files["json"] = P("json")
    if "txt" in formats:
        with open(P("txt"), "w", encoding="utf-8") as f:
            for i, r in enumerate(rows, 1):
                f.write(f"{i}. " + "\n   ".join(f"{c}: {_s(r.get(c))}" for c in columns if r.get(c) not in (None, "")) + "\n\n")
        files["txt"] = P("txt")
    if "parquet" in formats:
        num = {"score", "places"}
        arr = {c: pa.array([r.get(c) if c in num and isinstance(r.get(c), (int, float)) else None if c in num else _s(r.get(c)) or None for r in rows],
                           pa.float64() if c in num else pa.string()) for c in columns}
        pq.write_table(pa.table(arr), P("parquet"), compression="zstd")
        files["parquet"] = P("parquet")
    if "xlsx" in formats:
        wb = Workbook()
        ws = wb.active
        ws.title = "Leads"
        ws.append(columns)
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F4E79")
        for r in rows:
            ws.append([_x(r.get(c)) for c in columns])
        for i, c in enumerate(columns, 1):
            longest = max([len(c)] + [len(str(_s(r.get(c)) or "")) for r in rows[:200]])
            ws.column_dimensions[get_column_letter(i)].width = min(max(10, longest + 2), 45)
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
        info = wb.create_sheet("About")
        for a, b in [("List", title or name), ("Rows", len(rows)), *(extra or [])]:
            info.append([a, _x(b)])
        for sheet in wb:
            for row in sheet.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"                 # text, never a formula: headers and the About sheet too
        info.column_dimensions["A"].width, info.column_dimensions["B"].width = 24, 100
        wb.save(P("xlsx"))
        files["xlsx"] = P("xlsx")
    return files, len(rows)


def _s(v):
    return "" if v is None else v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)


def _x(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else _ILLEGAL.sub(" ", _s(v))[:32000] or None
