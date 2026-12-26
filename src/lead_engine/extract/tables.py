"""Step d: HTML tables, with merged cells, header rows of any kind, and several tables of the same shape joined into one."""
import re
import urllib.parse
from collections import Counter

from .dom import clean
from .rows import C, Cand, HEAD, grid_rows, tidy


def link_of(n, base):
    for a in n.iter():
        h = a.a.get("href", "") if a.tag == "a" else ""
        if h and not h.lower().startswith(("#", "javascript:", "data:")):
            try:
                return urllib.parse.urljoin(base, h.strip())
            except ValueError:
                return None
    return None


def rows_of(t):
    """The table's own rows, not those of tables inside it"""
    out = []
    for k in t.els():
        if k.tag == "tr":
            out.append((k, False))
        elif k.tag in ("thead", "tbody", "tfoot"):
            out += [(r, k.tag == "thead") for r in k.els() if r.tag == "tr"]
    return out


def grid_of(t, base):
    grid, carry = [], {}
    for tr, thead in rows_of(t)[:20000]:
        row, col = [], 0
        cells = [k for k in tr.els() if k.tag in ("td", "th")]
        it = iter(cells)
        k = next(it, None)
        while k is not None or any(c >= col for c in carry):
            if col in carry:
                c, left = carry.pop(col)
                row.append(C(c.v, c.link, c.th, c.bold, c.span, c.down, True))
                if left > 1:
                    carry[col] = (c, left - 1)
                col += 1
                continue
            if k is None:
                row.append(C())
                col += 1
                if col > 400:
                    break
                continue
            txt = k.text(20000)
            if not txt:
                txt = next((clean(i.a.get("alt") or i.a.get("title")) for i in k.find("img") if i.a.get("alt") or i.a.get("title")), "")
            span, down = _int(k.a.get("colspan")), _int(k.a.get("rowspan"))
            strong = sum(b.tlen for b in k.iter() if b.tag in ("b", "strong", "h3", "h4", "h5", "h6") and b.up.tag not in ("b", "strong")) >= 0.9 * k.tlen > 0
            c = C(txt, link_of(k, base), k.tag == "th" or thead, strong or bool(re.search(r"head|title|th\b", f"{k.a.get('class', '')} {tr.a.get('class', '')}", re.I)), span, down)
            for i in range(span):
                x = c if i == 0 else C(c.v, None, c.th, c.bold, span, down, True)
                row.append(x)
                if down > 1:
                    carry[col] = (x, down - 1)
                col += 1
            k = next(it, None)
        if row:
            grid.append(row)
    return grid


def _int(s):
    m = re.match(r"\s*(\d+)", s or "")
    return max(1, min(int(m.group(1)), 200)) if m else 1


def data_tables(page):
    """Tables that hold data: layout tables (big cells, forms, tables inside carrying the content) are left out"""
    out = []
    for t in page.nodes:
        if t.tag != "table" or t.reg < 0.3 or t.a.get("role") == "presentation" and t.find("table"):
            continue
        rs = rows_of(t)
        if len(rs) < 2:
            continue
        inner = [x for x in t.find("table") if x is not t and len(rows_of(x)) >= 2]
        if inner and sum(x.tlen for x in inner if not any(u in inner for u in x.ups())) > 0.5 * t.tlen:
            continue
        widths = [sum(k.tag in ("td", "th") for k in r.els()) for r, _ in rs]
        if max(widths) < 2:
            continue
        out.append(t)
    return out


def pairs_of(grid):
    """label | value tables -> [(label, value, link)] or None"""
    w = max(len(r) for r in grid)
    if w not in (2, 4) or len(grid) > 80 or len(grid) * (w // 2) < 3:
        return None
    body = [r for r in grid if len(r) == w and not (r[0].span >= w)]
    flat = [(r[i], r[i + 1]) for r in body for i in range(0, w, 2) if clean(str(r[i].v or ""))]
    if len(flat) < 3 or len(body) < 0.7 * len(grid):
        return None
    lab = [clean(str(a.v)) for a, _ in flat]
    if any(b.th for _, b in flat) or max(map(len, lab)) > 70 or len(set(lab)) < 0.9 * len(lab):
        return None
    if all(a.th for a, _ in flat) or sum(x.endswith(":") for x in lab) >= 0.6 * len(lab) or \
            (sum(bool(HEAD.match(x.rstrip(":").strip())) for x in lab) >= 0.4 * len(lab) and not all(re.fullmatch(r"[\d.]+", x) for x in lab)) or \
            all(a.bold and not b.bold for a, b in flat):
        return [(x.rstrip(":").strip(), b.v, b.link) for x, (_, b) in zip(lab, flat)]
    return None


def line_before(page, t, after):
    """A bold line of its own right above the table, below the last heading and the last table"""
    i = t.pos - 1
    while i > after:
        n = page.nodes[i]
        if any(u.tag == "table" for u in (n, *n.ups())) and not any(u is n for u in t.ups()):
            return ""
        if n.tag in ("p", "div", "strong", "b", "center", "font") and n.end < t.pos and n.tlen:
            strong = sum(b.tlen for b in n.iter() if b.tag in ("b", "strong") and b.up.tag not in ("b", "strong"))
            while n.up is not None and n.up.end < t.pos and n.up.tlen == n.tlen:
                n = n.up
            return n.text() if 3 <= n.tlen <= 160 and strong >= 0.9 * n.tlen and n.up is not None and not (n.tag in ("strong", "b", "font") and n.up.end < t.pos and n.up.tag == "p") else ""
        i -= 1
    return ""


def heading_of(page, t):
    cap = next((clean(k.text()) for k in t.els() if k.tag == "caption"), "")
    if cap:
        return cap[:200]
    h = page.heading_before(t.pos)
    line = line_before(page, t, h.pos if h is not None else -1)
    if line:
        return line[:200]
    if h is not None and not any(o.tag == "table" and h.pos < o.pos < t.pos and o.cid != t.cid and len(rows_of(o)) > 2 for o in page.by_tag("table")):
        return h.text()[:200]
    return ""


SERIAL = re.compile(r"^(s|sr|sl|ser|serial)?_?(no|n|number)$")


def join(groups):
    """'Sr. No. | Name of bank' and 'Sl. No. | Name of the RRB' on one page are one list in several parts: same width, the serial number in
    the same place, and the other headers alike (or missing)."""
    out = []
    for g in groups.values():
        cols = [c for c in g[0][2] if c != "section" and not c.endswith("_url")]
        sig, head = tuple(bool(SERIAL.match(c)) for c in cols), g[0][5]
        for o in out:
            a = [c for c in o[0][2] if c != "section" and not c.endswith("_url")]
            both = set(a) & set(cols)
            if head and o[0][5] and len(both) >= 2 and len(both) == min(len(a), len(cols)) and len(both) >= 0.75 * max(len(a), len(cols)):
                o.extend(g)                                                 # one of them only has a column more
                break
            if len(a) == len(cols) and len(cols) >= 2 and tuple(bool(SERIAL.match(c)) for c in a) == sig and any(sig) and \
                    all(SERIAL.match(x) or not head or not o[0][5] or x.split("_")[0] == y.split("_")[0] for x, y in zip(a, cols)):
                names = a if o[0][5] or not head else cols
                for x in o + g:
                    mine = [c for c in x[2] if c != "section" and not c.endswith("_url")]
                    to = {m + s: n + s for m, n in zip(mine, names) for s in ("", "_url")}
                    x[1][:] = [{to.get(k, k): v for k, v in r.items()} for r in x[1]]
                    x[2][:] = [to.get(k, k) for k in x[2]]
                o.extend(g)
                break
        else:
            out.append(list(g))
    return out


def melt(rows, cols):
    """A table without a header that only sets links side by side is one list drawn in several columns"""
    names = [c for c in cols if c != "section" and not c.endswith("_url")]
    if len(names) < 2 or any(sum(bool(r.get(c + "_url")) for r in rows) < 0.7 * max(1, sum(bool(r.get(c)) for r in rows)) for c in names):
        return rows, cols
    out = [{**({"section": r.get("section")} if "section" in cols else {}), "title": r[c], "url": r.get(c + "_url")} for r in rows for c in names if r.get(c)]
    return out, [*(["section"] if "section" in cols else []), "title", "url"]


def tables(page):
    """-> ([Cand], [pairs])"""
    groups, pairs = {}, []
    for t in data_tables(page):
        grid = grid_of(t, page.url)
        p = pairs_of(grid) if grid else None
        if p:
            pairs.append((t, p))
            continue
        rows, cols, title, head, notes = grid_rows(grid)
        if not rows:
            continue
        if not head:
            rows, cols = melt(rows, cols)
        names = tuple(c for c in cols if c != "section" and not c.endswith("_url"))
        key = names if head else (t.cid, len(names))
        groups.setdefault(key, []).append((t, rows, cols, title or heading_of(page, t), notes, head))
    out = []
    for g in join(groups):
        t0, rows, cols, title, notes, head = g[0]
        if len(g) > 1:
            heads = [x[3] for x in g]
            if len(set(heads)) > 1:
                cols = ["section"] + [c for c in dict.fromkeys(c for x in g for c in x[2]) if c != "section"]
                rows = [{**r, "section": " / ".join(x for x in (h, r.get("section")) if x) or None} for h, x in zip(heads, g) for r in x[1]]
                title = ""
            else:
                cols = list(dict.fromkeys(c for x in g for c in x[2]))
                rows = [r for x in g for r in x[1]]
            notes = [n for x in g for n in x[4]][:3]
        rows, cols, more = tidy(rows, cols)
        c = Cand("table", rows, cols, title, notes=notes + more)
        c.recipe = {"css": page.css(t0.cid)}
        c.reg = max(x[0].reg for x in g)
        c.head = head
        shapes = Counter(tuple(r.get(k) not in (None, "") for k in cols) for r in rows)
        c.even = shapes.most_common(1)[0][1] / len(rows) if rows else 0      # rows filled in the same way: low when a "table" is only a page layout
        out.append(c)
    return out, pairs
