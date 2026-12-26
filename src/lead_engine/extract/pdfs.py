"""Tables in PDF files: every table of every page, with or without drawn lines, joined over page breaks and over sections, and an account of what was read
and what was left out.

A page gives tables (T). A table knows its columns as x-ranges, its heading row if it has one, and the title above it. Tables with the same headings are one
list with the titles as a `section` column; a table without headings that goes on at the top of the next page belongs to the one before it."""
import re
import time
import unicodedata
from bisect import bisect
from collections import Counter
from dataclasses import dataclass, field

from .dom import clean
from .rows import C, Cand, NUM, grid_rows, header_like, tidy

ARABIC = re.compile(r"[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]")
FORMS = re.compile(r"[\ufb1d-\ufdff\ufe70-\ufeff]")


@dataclass
class T:
    page: int
    top: float
    cols: list                            # [(x0, x1)]
    rows: list = field(default_factory=list)      # [[text]] or a string: a line across the table
    head: list | None = None
    section: str = ""
    lined: bool = True


def turn(s):
    """Arabic and Hebrew stand in a PDF the way they look, last letter first: put them in reading order"""
    if not s or not FORMS.search(s):
        return s
    out = []
    for line in s.split("\n"):
        if FORMS.search(line) and len(ARABIC.findall(line)) > 0.4 * len(re.findall(r"\w", line)):
            line = re.sub(r"[A-Za-z0-9][A-Za-z0-9.,:/&'-]*(?: [A-Za-z0-9.,:/&'-]*[A-Za-z0-9])*", lambda m: m.group(0)[::-1], line)[::-1]
            line = line.translate(str.maketrans("()[]", ")(]["))
        out.append(unicodedata.normalize("NFKC", line) if FORMS.search(line) else line)
    return "\n".join(out)


def text_of(s):
    return clean(turn(s or "").replace("\n", " "))


def norm(s):
    return re.sub(r"\W+", "", str(s or "")).lower()


def alike(a, b):
    """Two heading rows for the same columns? Small differences in spelling and in foreign letters do not matter."""
    if not a or not b or len(a) != len(b):
        return False
    both = [(norm(x), norm(y)) for x, y in zip(a, b) if norm(x) or norm(y)]
    return len(both) >= 1 and sum(x == y or (len(x) > 3 and len(y) > 3 and (x in y or y in x)) for x, y in both) >= 0.6 * len(both)


# --- drawn tables ----------------------------------------------------------------------------------------------------------
def inside(a, b):
    return a is not b and a[0] >= b[0] - 1 and a[2] <= b[2] + 1 and a[1] >= b[1] - 1 and a[3] <= b[3] + 1 and (a[2] - a[0]) * (a[3] - a[1]) < 0.9 * (b[2] - b[0]) * (b[3] - b[1])


def looks(page, box):
    """The commonest way of writing (font, size, colour) of the letters in a box"""
    x0, y0, x1, y1 = box
    c = Counter((ch["fontname"].split("+")[-1], round(ch["size"]), str(ch.get("non_stroking_color"))) for ch in page._letters_at(y0, y1) if x0 <= (ch["x0"] + ch["x1"]) / 2 <= x1)
    return c.most_common(1)[0][0] if c else None


def drawn(page, i):
    """Tables with lines around the cells -> [T]"""
    found = page.find_tables()
    found = [t for t in found if not any(inside(t.bbox, u.bbox) for u in found)]
    out = []
    for t in sorted(found, key=lambda t: (t.bbox[1], t.bbox[0])):
        texts = t.extract()
        lines = []
        for r, tx in zip(t.rows, texts):
            cs = [(c[0], c[2], c[1], c[3], x or "") for c, x in zip(r.cells, tx) if c and (c[2] - c[0] >= 8 or (x or "").strip())]
            if cs:
                lines.append(cs)
        if not lines:
            continue
        shape = Counter(tuple(round(c[0] / 4) for c in cs) for cs in lines)
        often = [k for k, n in shape.items() if n >= max(2, 0.1 * len(lines))] or list(shape)
        k = max(often, key=lambda k: (len(k), shape[k]))
        cols = [(c[0], c[1]) for c in next(cs for cs in lines if tuple(round(c[0] / 4) for c in cs) == k)]
        w = len(cols)
        if w < 2:
            continue
        out.append(T(i, t.bbox[1], cols))
        rows, boxes, hold = out[-1].rows, [], [None] * w                        # hold: the cell above that reaches down into this row
        for cs in lines:
            y0, y1 = min(c[2] for c in cs), max(c[3] for c in cs)
            row, covers = [""] * w, []
            for x0, x1, a, b, s in cs:
                hit = [j for j, (l, r) in enumerate(cols) if x0 - 2 <= (l + r) / 2 <= x1 + 2]
                if not hit:
                    hit = [min(range(w), key=lambda j: abs((cols[j][0] + cols[j][1]) / 2 - (x0 + x1) / 2))]
                covers.append((hit, s))
                row[hit[0]] = (row[hit[0]] + "\n" + s).strip() if row[hit[0]] else s
            deep = [j for j in range(w) if hold[j] and hold[j][1] >= y1 - 2 and not any(j in h for h, _ in covers)]
            if rows and isinstance(rows[-1], list) and len(deep) >= 0.6 * w:        # a heading cell with lines of its own inside: the same row
                rows[-1] = [(a + "\n" + b).strip() if b else a for a, b in zip(rows[-1], row)]
                continue
            for j in deep:                                                      # a cell that covers several rows counts in each
                row[j] = hold[j][0]
            said = [(h, s) for h, s in covers if s.strip()]
            if deep and not said:                                               # only the lower half of the cells above
                continue
            line = " ".join(dict.fromkeys(text_of(s) for _, s in said))
            if w > 2 and said and len(said) <= 2 and sum(len(h) for h, _ in said) >= 0.6 * w and all(len(h) > 1 for h, _ in said):
                rows.append(line)
            elif w > 2 and rows and isinstance(rows[-1], str) and line and norm(line) in norm(rows[-1]):
                continue                                                        # part of the line above, in a box of its own
            else:
                rows.append(row)
            boxes.append((len(rows) - 1, (t.bbox[0], y0, t.bbox[2], y1)))
            for x0, x1, a, b, s in cs:
                for j, (l, r) in enumerate(cols):
                    if x0 - 2 <= (l + r) / 2 <= x1 + 2:
                        hold[j] = (s, b)
        out[-1].boxes = boxes
        out[-1].bottom = t.bbox[3]
    return out


# --- tables that are only set in columns -------------------------------------------------------------------------------------
def spaced(page, i, taken=()):
    """Text that stands in columns without vertical lines -> [T]"""
    words = [w for w in page.extract_words(extra_attrs=["size"], keep_blank_chars=False) if not any(a - 2 <= w["top"] <= b + 2 for a, b in taken)]
    if len(words) < 12:
        return []
    lines = []
    for w in sorted(words, key=lambda w: (w["bottom"], w["x0"])):
        if lines and abs(lines[-1][0]["bottom"] - w["bottom"]) <= 0.35 * w["size"]:
            lines[-1].append(w)
        else:
            lines.append([w])
    segs = []
    for ln in lines:
        ln.sort(key=lambda w: w["x0"])
        s = [[ln[0]["x0"], ln[0]["x1"], ln[0]["text"]]]
        for w in ln[1:]:
            if w["x0"] - s[-1][1] > 0.85 * w["size"]:
                s.append([w["x0"], w["x1"], w["text"]])
            else:
                s[-1][1], s[-1][2] = w["x1"], f"{s[-1][2]} {w['text']}"
        segs.append((min(w["top"] for w in ln), max(w["bottom"] for w in ln), s, max(w["size"] for w in ln)))
    out, k = [], 0
    while k < len(segs):
        if len(segs[k][2]) < 2:
            k += 1
            continue
        e, miss = k + 1, 0
        while e < len(segs) and miss <= 3 and segs[e][0] - segs[e - 1][1] < 3.2 * segs[e][3]:
            miss = 0 if len(segs[e][2]) >= 2 else miss + 1
            e += 1
        while len(segs[e - 1][2]) < 2:
            e -= 1
        block = segs[k:e]
        t = columns(block, i, page)
        if t:
            out.append(t)
        k = e
    return out


def columns(block, i, page):
    many = [b for b in block if len(b[2]) >= 2]
    if len(many) < 4:
        return None
    size = sorted(b[3] for b in block)[len(block) // 2]
    spans = sorted((x0, x1) for b in many for x0, x1, _ in b[2])
    lo, hi = spans[0][0], max(x for _, x in spans)
    steps = int((hi - lo) / 2) + 1
    dens = [0] * (steps + 1)
    for b in many:
        for x0, x1, _ in b[2]:
            for q in range(int((x0 - lo) / 2), int((x1 - lo) / 2) + 1):
                dens[q] += 1
    free, cols, start = 0.04 * len(many), [], None                              # a strip nothing (or hardly anything) stands in divides two columns
    for q in range(steps + 1):
        if dens[q] > free and start is None:
            start = q
        elif dens[q] <= free and start is not None:
            z = q
            while z <= steps and dens[z] <= free:
                z += 1
            if (z - q) * 2 >= 0.6 * size or z > steps:
                cols.append((lo + 2 * start, lo + 2 * q))
                start = None
    if start is not None:
        cols.append((lo + 2 * start, hi))
    w = len(cols)
    if w < 2:
        return None
    grid, tops, bottoms = [], [], []
    for top, bottom, ss, _ in block:
        row = [""] * w
        for x0, x1, s in ss:
            over = [max(0, min(x1, r) - max(x0, l)) for l, r in cols]
            j = over.index(max(over)) if max(over) > 0 else min(range(w), key=lambda j: min(abs(cols[j][0] - x0), abs(cols[j][1] - x1)))
            row[j] = f"{row[j]} {s}".strip()
        wide = len(ss) == 1 and sum(min(ss[0][1], r) - max(ss[0][0], l) > 0.5 * min(r - l, 40) for l, r in cols) >= 2
        grid.append(ss[0][2] if wide else row)
        tops.append(top)
        bottoms.append(bottom)
    rules = sorted({round(o["top"]) for o in page.edges if o["orientation"] == "h" and o["x1"] - o["x0"] > 0.15 * (hi - lo) and block[0][0] - 20 < o["top"] < block[-1][1] + 20})
    rules = [y for n, y in enumerate(rules) if not n or y - rules[n - 1] > 3]
    rows, last = [], None
    gaps = [b - a for a, b in zip(bottoms, tops[1:])]
    small = min(gaps, default=0)
    twofold = bool(gaps) and max(gaps) > small + 0.35 * size and 0.15 < sum(g > small + 0.35 * size for g in gaps) / len(gaps) < 0.95
    ruled = len(rules) >= max(4, 0.25 * len(grid))
    for n, r in enumerate(grid):
        if isinstance(r, str):
            rows.append(r)
            last = None
            continue
        if last is None:
            new = True
        elif ruled:
            new = bisect(rules, tops[n] + 2) != bisect(rules, tops[last] + 2)
        elif twofold:
            new = tops[n] - bottoms[n - 1] > small + 0.35 * size or sum(map(bool, r)) >= max(2, 0.8 * w) and bool(r[0])
        else:
            new = bool(r[0]) and sum(map(bool, r)) >= 2
        if new or not rows or isinstance(rows[-1], str):
            rows.append(r)
        else:
            rows[-1] = [f"{a} {b}".strip() for a, b in zip(rows[-1], r)]
        last = n
    full = [r for r in rows if isinstance(r, list)]
    if len(full) < 4 or sum(sum(map(bool, r)) >= max(2, 0.5 * w) for r in full) < 0.6 * len(full):
        return None
    mean = [sum(len(r[j]) for r in full) / len(full) for j in range(w)]
    if w == 2 and (min(mean) > 38 or sum(bool(re.search(r"\.{4,}|(?:\. ){4,}", " ".join(r))) for r in full) > 0.3 * len(full)):
        return None                                                             # a page printed in two columns, or a table of contents
    t = T(i, tops[0], cols, rows, lined=False)
    t.bottom = bottoms[-1]
    return t


# --- the whole file ----------------------------------------------------------------------------------------------------------
class Letters:
    """page + its letters sorted from top to bottom"""

    def __init__(self, page):
        self.p, self.ch = page, sorted(page.chars, key=lambda c: c["top"])
        self.tops = [c["top"] for c in self.ch]

    def __getattr__(self, k):
        return getattr(self.p, k)

    def _letters_at(self, y0, y1):
        return [c for c in self.ch[bisect(self.tops, y0 - 3):bisect(self.tops, y1)] if y0 <= (c["top"] + c["bottom"]) / 2 <= y1]


def twins(t):
    """Drawn tables often come out with half-empty twin columns: a column that is never filled together with its neighbour belongs to it"""
    full = [r for r in t.rows if isinstance(r, list)]
    if sum(sum(bool(r[j].strip()) for r in full) < 0.5 * len(full) for j in range(len(t.cols))) < 0.3 * len(t.cols):
        return
    j = 1
    while j < len(t.cols):
        if len(t.cols) > 2 and not any(r[j - 1].strip() and r[j].strip() for r in full):
            for r in full:
                r[j - 1:j + 1] = [r[j - 1] if r[j - 1].strip() else r[j]]
            t.cols[j - 1:j + 1] = [(t.cols[j - 1][0], t.cols[j][1])]
        else:
            j += 1


def stacked(rows):
    """Heading words spread over several lines with gaps -> (heading, how many rows) or None"""
    full = lambda r: isinstance(r, list) and all(x.strip() for x in r)  # noqa: E731
    k = next((i for i, r in enumerate(rows) if full(r) or isinstance(r, str)), 0)
    if not 0 < k <= 9 or not full(rows[k]) or len(rows) - k < 2 or sum(map(full, rows[k:])) < 0.6 * (len(rows) - k):
        return None
    said = [x for r in rows[:k] for x in r if x.strip()]
    if len(said) < 2 or any(NUM.match(x.strip()) for x in said) or k > 3 and len(said) >= 0.6 * k * len(rows[0]):
        return None
    grid = [[C(text_of(x) or None) for x in r] for r in rows[k + 1:k + 61] if isinstance(r, list)]
    if k < len(rows) - 2 and header_like([C(text_of(x)) for x in rows[k]], grid) >= 0.5:
        k += 1
    return [" ".join(dict.fromkeys(text_of(r[j]) for r in rows[:k] if r[j].strip())) for j in range(len(rows[0]))], k


def headings(t, page, known):
    """Takes the heading row off the table. It is one when it is written differently from the rows below, reads like one, or is a repetition."""
    twins(t)
    rows = t.rows
    lead = []
    while rows and isinstance(rows[0], str):
        lead.append(rows.pop(0))
    if lead:
        t.section = " - ".join([t.section, *lead] if t.section else lead)[:300]
    if not rows:
        return
    first = [text_of(x) for x in rows[0]]
    rest = [r for r in rows[1:] if isinstance(r, list)]
    said = sum(map(bool, first))
    if any(alike(first, k) for k in known):
        t.head = first
    elif said >= max(2, 0.6 * len(first)) and rest:
        g = [[C(text_of(x) or None) for x in r] for r in rest[:60]]
        style = None
        if getattr(t, "boxes", None) and len(rest) >= 2:
            boxes = dict(t.boxes)
            off = len(lead)
            mine = looks(page, boxes[off]) if off in boxes else None
            others = [looks(page, boxes[off + 1 + n]) for n, r in enumerate(rows[1:]) if off + 1 + n in boxes]
            style = bool(mine and others and sum(x == mine for x in others) <= 0.2 * len(others))
        if header_like([C(x or None) for x in first], g, style) >= 0.5:
            t.head = first
    if t.head:
        rows.pop(0)
    elif found := stacked(rows):
        t.head = found[0]
        del rows[:found[1]]


def between(page, y0, y1):
    """The lines of text in a strip of the page -> [str]"""
    ws = [w for w in page.words if y0 - 1 <= w["top"] and w["bottom"] <= y1 + 2]
    out = []
    for w in sorted(ws, key=lambda w: (round(w["bottom"] / 4), w["x0"])):
        if out and abs(out[-1][0] - w["bottom"]) <= 4:
            out[-1][1].append(w["text"])
        else:
            out.append((w["bottom"], [w["text"]]))
    return [clean(" ".join(turn(x) for x in ln)) for _, ln in out]


def read(d, max_pages, seconds):
    """-> tables [T], text of each page, notes, pages read"""
    t0, ts, text, notes, strips = time.time(), [], [], [], []
    n = len(d.pages)
    for i, p in enumerate(d.pages):
        if i >= max_pages or time.time() - t0 > seconds:
            notes.append(f"NOT COMPLETE: only the first {i} of {n} pages were read ({'time limit' if i < max_pages else 'page limit'}); the rest is missing here")
            break
        page = Letters(p)
        page.words = p.extract_words()
        here = drawn(page, i) if page.edges else []
        here = [t for t in here if len(t.rows) > 1 or len(t.cols) > 2]
        free = [(t.top, t.bottom) for t in here]
        here = sorted(here + spaced(page, i, free), key=lambda t: t.top)
        y = 0
        for t in here:
            strips.append((t, between(page, y, t.top)))
            y = t.bottom
        for t in here:
            headings(t, page, [u.head for u in ts if u.head][-6:])
            ts.append(t)
        text.append(p.extract_text(x_tolerance=1.5) or "")
        p.close()
    often = Counter(k for tx in text for k in {re.sub(r"\d+", "0", clean(x)) for x in tx.split("\n")})
    for t, ls in strips:
        ls = [x for x in ls if x and often[re.sub(r"\d+", "0", x)] < max(3, 0.3 * len(text)) and not re.fullmatch(r"[\W\d]+|page \d+.*", x, re.I)]
        if ls and len(ls[-1]) <= 160 and not (t.section and t.section in ls[-1]):
            t.section = " - ".join(x for x in (ls[-1], t.section) if x)[:300]
    return ts, text, notes, n


def tables(d, title="", max_pages=80, seconds=60):
    """-> (Cand or None, texts, notes, pages)"""
    ts, text, notes, n = read(d, max_pages, seconds)
    groups, last = [], None                                                     # group = {"head", "cols", "segs": [(section, rows, page)]}
    width = max((t.cols[-1][1] for t in ts), default=1)
    for t in ts:
        g, on = None, last and t.page == last["page"] + 1                       # on: the first table of the next page, it may go on from the last one
        if t.head:
            g = next((g for g in groups if alike(g["head"], t.head)), None)
            on = on and g is last and (not t.section or t.section == g["segs"][-1][0])
        elif last and len(last["cols"]) == len(t.cols) and t.page <= last["page"] + 1 and sum(abs(a[0] - b[0]) for a, b in zip(last["cols"], t.cols)) / len(t.cols) < 0.04 * width:
            g = last
            on = not t.section or not t.lined
        else:
            on = False
        if g is None:
            g = {"head": t.head, "segs": [], "count": 0}
            groups.append(g)
        rows = list(t.rows)
        if on:
            seg = g["segs"][-1][1]
            if rows and seg and t.page > g["page"] and isinstance(rows[0], list) and isinstance(seg[-1], list) and not rows[0][0].strip() and seg[-1][0].strip() and \
                    0 < sum(bool(x.strip()) for x in rows[0]) <= 0.5 * len(rows[0]):          # a row that ran over the page break
                seg[-1] = [(a + "\n" + b).strip() for a, b in zip(seg[-1], rows.pop(0))]
            seg.extend(rows)
        else:
            g["segs"].append((t.section, rows, t.page))
        g["cols"], g["page"], g["count"] = t.cols, t.page, g["count"] + 1
        last = g
    done = []
    for g in groups:
        r = build(g)
        if r and r[0]:
            done.append((g, *r))
    if not done:
        return None, text, notes, n
    done.sort(key=lambda x: -len(x[1]) * min(6, len(x[2])))
    g0, rows, cols, more = done[0]
    used, left, k = g0["count"], [], len([c for c in cols if c != "section"])
    for g, rs, cs, nt in done[1:]:
        own, same = [c for c in cs if c != "section"], [c for c in cs if c in cols and c != "section" and not re.fullmatch(r"col_\d+", c)]
        if g["head"] and g0["head"] and len(same) >= 0.6 * max(len(own), k):
            if "section" in cs and "section" not in cols:
                cols = ["section", *cols]
            cols = [*cols, *(c for c in cs if c not in cols)]
            rows, used = rows + rs, used + g["count"]
        else:
            s = next((s for s, _, _ in g["segs"] if s), "")
            left.append(f"{len(rs)} rows on page {g['segs'][0][2] + 1}" + (f" ({s[:60]})" if s else f" ({', '.join(cs[:4])})"))
    rows, cols, tn = tidy(rows, cols)
    count = sum(g["count"] for g, *_ in done)
    read_n = len(text)
    have = {t.page for t in ts}
    bare = [i + 1 for i, x in enumerate(text) if i not in have and len(x) > 200]
    says = [f"read {read_n} of {n} pages and {count} tables or parts of tables; {used} of them are in these {len(rows)} rows"]
    if left:
        says.append(f"LEFT OUT because their columns are different: {'; '.join(left[:8])}" + (f" and {len(left) - 8} more" if len(left) > 8 else ""))
    if bare:
        says.append(f"pages with text but no table, not in the rows: {', '.join(map(str, bare[:15]))}" + (" ..." if len(bare) > 15 else ""))
    c = Cand("pdf table", rows, cols, title, notes=notes + says + (more + tn)[:4])
    c.lined = any(t.lined for t in ts)
    return c, text, notes, n


def build(g):
    """A group of table parts -> rows, columns, notes"""
    parts = []
    for section, rows, _ in g["segs"]:                                          # a line across the table opens a section of its own
        cur, sub = [], section
        for r in rows:
            if isinstance(r, str):
                if cur:
                    parts.append((sub, cur))
                cur, sub = [], " - ".join(x for x in (section if section and norm(section) not in norm(r) else "", r) if x)[:300]
            elif not (g["head"] and alike([text_of(x) for x in r], g["head"])):
                cur.append([C(text_of(x) or None) for x in r])
        if cur:
            parts.append((sub, cur))
    if not parts:
        return None
    several = len({s for s, _ in parts}) > 1
    if g["head"]:
        out, cols, notes = [], [], []
        head = [C(x or None, th=True) for x in g["head"]]
        for s, rs in parts:
            rows, cs, _, _, nt = grid_rows([[C(h.v, th=True) for h in head], *rs], pdf=True) if len(rs) > 0 else ([], [], "", False, [])
            if not rows and rs:                                                 # one single row under the headings
                rows, cs, _, _, nt = grid_rows([[C(h.v, th=True) for h in head], *rs, *rs], pdf=True)
                rows = rows[:1]
            if several:
                rows = [{**r, "section": " - ".join(x for x in (s, r.get("section")) if x) or None} for r in rows]
                cs = ["section", *(c for c in cs if c != "section")]
            out += rows
            cols += [c for c in cs if c not in cols]
            notes += nt
        return out, cols, notes
    grid = [r for _, rs in parts for r in rs]
    rows, cols, _, _, notes = grid_rows(grid, pdf=True)
    if several and len(rows) == len(grid) and "section" not in cols:
        tags = [s for s, rs in parts for _ in rs]
        rows, cols = [{"section": s or None, **r} for s, r in zip(tags, rows)], ["section", *cols]
    return rows, cols, notes
