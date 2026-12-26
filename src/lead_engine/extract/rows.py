"""What every step shares: value types, column names, grids (HTML, Excel, PDF, CSV) to rows, JSON objects to rows, and one scorer."""
import html as _html
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime

from .dom import clean

MON = r"(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]{0,6}\.?"
DATE = re.compile(rf"(?:\b\d{{4}}-\d{{1,2}}-\d{{1,2}}(?:[T ]\d{{2}}:\d{{2}}\S*)?|\b\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{2,4}}\b|\b\d{{1,2}}(?:st|nd|rd|th)?[\s,.-]*{MON}(?:[\s,.-]*'?\d{{2,4}})?\b|"
                  rf"\b{MON}\s*\d{{1,2}}(?:st|nd|rd|th)?\b(?:,?\s*\d{{4}})?|\b{MON}\s*\d{{4}}\b|\b\d+\s*(?:sec(?:ond)?|min(?:ute)?|hour|hr|day|week|month|year)s?\s+ago\b|\b(?:yesterday|today)\b)", re.I)
WEEKDAY = re.compile(r"(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?\.?", re.I)
PRICE = re.compile(r"(?:₹|\bRs\.?|\bINR|US\$|A\$|C\$|\$|€|£|¥|\bAED|\bUSD|\bEUR|\bGBP|\bSGD)\s?\d[\d,.]*(?:\s?(?:k|m|bn|lakhs?|crores?|cr|lpa|mn))?\b|\b\d[\d,.]*\s?(?:INR|USD|EUR|GBP|AED|€|£|/-|lakhs?|crores?|LPA)\b", re.I)
NUM = re.compile(r"^[\s(+\-−#]*[\d][\d,.\s]*[%)]?$")
EMAILISH = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONEISH = re.compile(r"^[+(]?\d[\d\s()./-]{7,20}$")
URLISH = re.compile(r"^(?:https?://|www\.)\S+$", re.I)
LABEL = re.compile(r"^([^\W\d_][\w /&.()'’#-]{1,38}?)\s*[:：]\s*(\S.*)$", re.S)
PEOPLE = re.compile(r"^(person|author|authors|byline|by|instructors?|teachers?|faculty|speakers?|staff|professors?|creator|dc_creator|user|username|user_name|posted_by|poster|reporter|journalist|written_by|author_name|commenter|contact_(name|person)|key_contact)(_\d+)?$")
HONOUR = re.compile(r"^(Mr|Mrs|Ms|Miss|Dr|Prof(essor)?|Sir|Shri|Smt)\b\.? [A-Z]")
SEMANTIC = [("title", r"title|headline|heading|subject"), ("name", r"name"), ("company", r"company|employer|organi[sz]ation|organiser|organizer|agency|brand|vendor|publisher|source"),
            ("location", r"location|city|place|address|venue|region|country|locality"), ("date", r"date|time|posted|published|updated|deadline|when|day"),
            ("price", r"price|amount|cost|salary|fee|stipend|mrp"), ("person", r"authors?|byline|user(name)?|poster|instructors?|teachers?|speakers?|faculty|professors?|staff"),
            ("summary", r"desc|description|summary|excerpt|intro|teaser|dek|standfirst|abstract|snippet|blurb|content|text|body|copy|details?"),
            ("category", r"category|categories|tags?|topics?|section|type|label|kicker|department|sector|industry"), ("rating", r"rating|stars?"), ("reviews", r"reviews?"),
            ("comments", r"comments?|replies"), ("views", r"views?"), ("score", r"score|points|votes?"), ("phone", r"phone|tel|mobile"), ("email", r"e?mail"), ("status", r"status|badge|availability|stock"),
            ("duration", r"duration|length"), ("sku", r"sku|model"), ("count", r"count|total|number|qty|quantity")]
SEMANTIC = [(k, re.compile(rf"^(?:{p})$", re.I)) for k, p in SEMANTIC]
UTIL = re.compile(r"^(col|cols|row|flex|grid|text|font|bg|p|m|w|h|mt|mb|ml|mr|mx|my|pt|pb|pl|pr|px|py|d|item|items|inner|outer|wrap|wrapper|container|block|box|card|list|left|right|center|"
                  r"top|bottom|main|sm|md|lg|xl|xs|small|large|big|bold|full|half|span|div|btn|button|link|links|media|elementor|widget|wp|et|vc|css|style|styles|sc|fw|fs|lh|rounded|shadow|"
                  r"background|foreground|visually|opens?|toggle|content|description-?text|uppercase|lowercase|capitalize|italic|underline|hidden|visible|only|columns|colou?r|light|dark|white|black|gr[ae]y|blue|red|green|yellow|orange|muted|accent|\w*text\w*|\w*block\w*|\w*wrap\w*|"
                  r"heading|paragraph|copy|rich|editor|wysiwyg|absolute|relative|static|sticky|inline|auto|truncate|clamp|leading|tracking|space|gap|justify|start|end|between|self|opacity|transition|desktop|"
                  r"border|align|float|clear|no|is|has|js|u|c|o|a|b|s|t|i|e|field|value|data|info|group|cell|column|section|entry|post|single|element|component|unit|module|default|primary|secondary)$", re.I)


def snake(s, cap=48):
    s = _html.unescape(str(s)).strip()
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
    s = s.replace("%", " percent ").replace("#", " no ")
    s = re.sub(r"[^\w]+", "_", s, flags=re.U)
    return re.sub(r"_+", "_", s).strip("_").lower()[:cap].strip("_")


def class_name(classes, tag=""):
    """A readable column name out of class names, or ''."""
    best = ""
    for c in sorted(classes):                                            # a set has another order in every run; names must not
        toks = [t for t in re.split(r"[-_]+|(?<=[a-z])(?=[A-Z])", c) if t]
        found = [k for t in reversed(toks) for k, rx in SEMANTIC if rx.match(t)]
        if found:                                                           # "company-name" is a company, "job-title" is a title
            return found[1] if found[0] in ("name", "title") and len(found) > 1 and found[1] in ("company", "location", "person") else found[0]
        long = re.fullmatch(r"[a-z]+", c) and next((k for k in ("instructors", "speakers", "author", "location", "company", "category", "price", "title", "date", "phone", "email") if c.endswith(k)), None)
        if long:                                                            # "courseblockinstructors"
            return "person" if long in ("instructors", "speakers", "author") else long
        words = [t.lower() for t in toks if re.fullmatch(r"[A-Za-z]{4,16}", t) and not UTIL.match(t)]
        if words and not best and not re.search(r"\d", c) and len(words) <= 3 and not re.search(r"btn|button", c):
            best = words[-1]
    return best


def kind_of(vals):
    """date | price | number | email | phone | url | long | text, by what most values look like"""
    vals = [v for v in vals if v]
    if not vals:
        return "text"
    share = lambda f: sum(bool(f(v)) for v in vals) / len(vals)  # noqa: E731
    if share(lambda v: EMAILISH.fullmatch(v)) > 0.6:
        return "email"
    if share(URLISH.match) > 0.6:
        return "url"
    if share(lambda v: (m := PRICE.search(v)) and len(v) < 60 and len(m.group(0)) > 0.3 * len(v)) > 0.6:
        return "price"
    if share(lambda v: (m := DATE.search(v)) and len(v) < 90 and len(m.group(0)) > 0.25 * len(v)) > 0.6:
        return "date"
    if share(lambda v: PHONEISH.match(v) and 8 <= sum(c.isdigit() for c in v) <= 13 and not DATE.search(v)) > 0.6:
        return "phone"
    if share(NUM.match) > 0.7:
        return "number"
    if sum(map(len, vals)) / len(vals) > 90:
        return "long"
    return "text"


@dataclass
class Cand:
    """One possible answer for a page."""
    method: str
    rows: list
    columns: list = field(default_factory=list)
    title: str = ""
    single: bool = False                 # one thing described on the page, not a list
    recipe: dict | None = None
    notes: list = field(default_factory=list)
    score: float = 0.0
    why: str = ""
    cov: float = 0.0


def cell(v):
    if isinstance(v, bool):
        return "yes" if v else "no"
    if v is None or isinstance(v, (int, float)):
        return v
    if isinstance(v, datetime):
        return v.isoformat(sep=" ")[:16].removesuffix(" 00:00")
    if isinstance(v, date):
        return v.isoformat()
    s = str(v).replace("\\'", "'").replace('\\"', '"')
    if "&" in s and re.search(r"&(?:[a-z]{2,8}|#\d{2,5});", s):              # escaped twice
        s = _html.unescape(s)
    if s.startswith("1970-01-01"):                                           # an empty date field written out as "zero"
        return None
    if len(s) > 200 and "\n" in s:                                          # long text keeps its paragraphs
        return "\n".join(x for x in map(clean, s.split("\n")) if x)[:200_000] or None
    return clean(s)[:20000] or None


def tidy(rows, columns=None, people=False):
    """Clean values, drop empty columns and identical rows, order columns. -> rows, columns, notes"""
    cols = list(dict.fromkeys(columns or [k for r in rows for k in r]))
    out, seen, notes = [], set(), []
    for r in rows:
        x = {c: cell(r.get(c)) for c in cols}
        if not any(v not in (None, "") for k, v in x.items() if k != "section"):
            continue
        k = tuple(x.values())
        if k not in seen:
            seen.add(k)
            out.append(x)
    fill = Counter(c for r in out for c, v in r.items() if v not in (None, ""))
    cols = [c for c in cols if fill[c]]
    gone = [c for c in cols if PEOPLE.match(c) or c != "title" and sum(bool(HONOUR.match(str(r[c]))) for r in out if r[c]) > 0.5 * fill[c]] if not people else []
    if gone:
        notes.append(f"left out: {', '.join(gone)} (named people are off by default)")
        cols = [c for c in cols if c not in gone]
    return [{c: r[c] for c in cols} for r in out], cols, notes


def uniq(names):
    seen, out = Counter(), []
    for n in names:
        n = n or "col"
        seen[n] += 1
        out.append(n if seen[n] == 1 else f"{n}_{seen[n]}")
    return out


# --- grids ------------------------------------------------------------------------------------------------------------
HEAD = re.compile(r"^(?:s(?:r|l|\.)?\s*\.?\s*(?:no|n|#)\.?.*|#|no\.?|name\b.*|.*\bname|title.*|date.*|.*\bdate|state.*|city.*|district.*|address.*|phone.*|tel.*|mobile.*|contact.*|e-?mail.*|"
                  r"website.*|web.*|type.*|category.*|description.*|particulars.*|details?.*|status.*|price.*|rate.*|amount.*|qty.*|quantity.*|total.*|year.*|month.*|code.*|.*\bcode|"
                  r"location.*|department.*|designation.*|organi[sz]ation.*|company.*|remarks?.*|reference.*|ref\b.*|tender.*|closing.*|opening.*|subject.*|sector.*|country.*|region.*|"
                  r"rank.*|.*number.*|value.*|unit.*|links?|download.*|view|action|time.*|venue.*|course.*|credits?.*|fee.*|size.*|id|.*\bid|version.*|bank.*|branch.*)$", re.I)


@dataclass
class C:
    """one grid cell"""
    v: object = None
    link: str | None = None
    th: bool = False
    bold: bool = False
    span: int = 1                        # columns it covers
    down: int = 1                        # rows it covers
    copy: bool = False                   # filled in from a merged neighbour


def _s(c):
    return "" if c is None or c.v is None else clean(str(c.v)) if isinstance(c.v, str) else str(c.v)


def grid_rows(grid, title="", pdf=False):
    """Rectangular list of C rows -> (rows, columns, title, header found?, notes). Finds title lines, the header (one or more rows, with or
    without th), section lines inside the body and foot notes under it."""
    grid = [r for r in grid if any(_s(c) or (c and c.link) for c in r)]
    if not grid:
        return [], [], title, False, []
    w = max(len(r) for r in grid)
    grid = [list(r) + [C()] * (w - len(r)) for r in grid]
    keep = []
    for i in range(w):
        if not any(_s(r[i]) or (r[i].link and not r[i].copy) for r in grid):
            continue
        if keep and all((r[i].copy and r[i].span > 1) or not _s(r[i]) for r in grid):   # a column that only repeats merged cells
            continue
        keep.append(i)
    grid = [[r[i] for i in keep] for r in grid]
    w, notes = len(keep), []
    grid, w = stack(grid, w)

    def alone(r):
        full = [c for c in r if _s(c)]
        return w > 1 and len({_s(c) for c in full}) == 1 and (len(full) == 1 or full[0].span >= 0.75 * w)

    top = 0
    while top < len(grid) - 1 and alone(grid[top]) and (not (w == 2 and not grid[top][0].th and grid[top][0].span == 1) or
                                                        len(grid) - top > 3 and header_like(grid[top + 1], grid[top + 2:]) >= 0.5):   # two columns: a title only when the header follows
        title = " - ".join(x for x in (title, next(_s(c) for c in grid[top] if _s(c))) if x)[:300]
        top += 1
    grid = grid[top:]
    nh = 0                                                                  # how many rows make the header
    while nh < min(4, len(grid) - 1) and any(_s(c) for c in grid[nh]) and all(c.th or not _s(c) for c in grid[nh]):
        nh += 1
    merged = lambda r: any((1 < c.span < w or c.down > 1) and not c.copy and _s(c) for c in r)      # noqa: E731
    if not nh and len(grid) > 1 and (header_like(grid[0], grid[1:]) >= 0.5 or
                                     len(grid) > 4 and merged(grid[0]) and sum(bool(_s(c)) for c in grid[0]) >= 0.6 * w and not any(map(merged, grid[2:]))):   # merged cells at the top only
        nh = 1
    if nh == 1:
        while nh < min(4, len(grid) - 1) and sum(bool(_s(c)) for c in grid[nh]) >= 2 and \
                (any(c.down > nh and not c.copy for c in grid[0]) or any(1 < c.span < w and not c.copy for c in grid[nh - 1]) and under_header(grid[nh - 1], grid[nh], grid[nh + 1:])):
            nh += 1
    names, body = [""] * w, grid[nh:]
    if nh:
        for i in range(w):
            parts = []
            for r in grid[:nh]:
                x = _s(r[i])
                if x and x not in parts:
                    parts.append(x)
            names[i] = snake(" ".join(parts), 60)
    head = {i: _s(c).lower() for i, c in enumerate(grid[0])} if nh else {}
    whole = lambda r: len({_s(c) for c in r}) == 1 and len(_s(r[0])) > 12      # noqa: E731  one merged cell from edge to edge, read as a value in every column
    while len(body) > 3 and w > 2 and (alone(body[-1]) and not body[-1][0].bold or whole(body[-1])):
        notes.insert(0, next(_s(c) for c in body[-1] if _s(c))[:300])
        body = body[:-1]
    for i, n in enumerate(names):
        if not n:
            v = [x for x in (_s(r[i]) for r in body if not alone(r)) if x]
            k = kind_of(v)
            ints = [int(x.rstrip(".")) for x in v if x.rstrip(".").isdigit() and len(x) < 6]
            names[i] = "no" if ints and len(ints) >= 0.9 * len(v) and ints and ints[0] in (0, 1) and ints == sorted(ints) and (len(ints) > 2 or w > 1) else \
                k if k in ("date", "price", "email", "phone", "url") else f"col_{i + 1}"
    if not nh and "title" not in names and not any(HEAD.match(x) for x in names if not x.startswith(("col_", "no", "date", "price", "email", "phone", "url"))):
        def worth(i):                                                         # no header: the column with the most telling words is the title
            v = [_s(r[i]) for r in body if not alone(r) and _s(r[i])]
            return len(set(v)) / max(1, len(body)) + 0.5 * (sum(bool(r[i].link) for r in body) >= 0.5 * len(body)) - 0.02 * i - (9 if not v or kind_of(v) != "text" and kind_of(v) != "long" else 0)
        i = max(range(w), key=worth)
        if worth(i) > 0.5:
            names[i] = "title"
    for n in {n for n in names if n and names.count(n) > 1}:                  # one heading over "* | January 1 | Friday"
        for i in [i for i, x in enumerate(names) if x == n]:
            v = [x for x in (_s(r[i]) for r in body) if x]
            if names.count(n) > 1 and not any(re.search(r"\w", x) for x in v):
                names[i] = "mark"
            elif v and names.count(n) > 1 and all(WEEKDAY.fullmatch(x) for x in v):
                names[i] = "weekday"
    names = uniq(names)
    rows, section, any_section = [], None, False
    calm = sum(alone(r) for r in body) <= 0.4 * len(body)                      # section lines are the exception, or they are not section lines
    for j, r in enumerate(body):
        lone = alone(r)
        if pdf and lone and rows and not _s(r[0]):                            # the rest of a cell that ran over the page break
            i = next(i for i, c in enumerate(r) if _s(c))
            rows[-1][names[i]] = clean(f"{rows[-1].get(names[i]) or ''} {_s(r[i])}")
            continue
        if lone and calm and j + 1 < len(body) and (w > 2 and _s(r[0]) or w == 2 and (_s(r[0]) and r[0].span > 1 or r[0].th or r[1].th or not _s(r[0]) and r[1].bold and not r[1].link)):
            section, any_section = next(_s(c) for c in r if _s(c))[:300], True
            continue
        if head and sum(_s(c).lower() == head[i] for i, c in enumerate(r) if head[i]) >= max(2, 0.7 * sum(bool(x) for x in head.values())):
            continue                                                        # header printed again (next PDF page)
        d = {"section": section} if any_section else {}
        for n, c in zip(names, r):
            d[n] = clean(c.v) if isinstance(c.v, str) else c.v
            if c.link:
                d[n + "_url"] = c.link
        rows.append(d)
    for n in names:                                                          # links that are rare or the same everywhere say nothing
        v = [d[n + "_url"] for d in rows if d.get(n + "_url")]
        if v and (len(v) < 0.3 * len(rows) or (len(set(v)) == 1 and len(rows) > 2)):
            for d in rows:
                d.pop(n + "_url", None)
    cols = (["section"] if any_section else []) + [x for n in names for x in (n, n + "_url")]
    return rows, [c for c in cols if any(d.get(c) not in (None, "") for d in rows)], title, bool(nh), notes


def stack(grid, w):
    """No | Name | No | Name side by side is one table printed in two halves: put the halves under each other"""
    num = lambda c: int(_s(c).rstrip(".")) if _s(c).rstrip(".").isdigit() and len(_s(c)) < 6 else None  # noqa: E731
    for k in (2, 3, 4):
        if w % k or w // k < 2 or len(grid) < 3:
            continue
        p, first = w // k, [_s(c).lower() for c in grid[0]]
        part = [first[i * p:(i + 1) * p] for i in range(k)]
        same = all(part[0]) and all(x == part[0] for x in part) and not any(c.span > 1 for c in grid[0])
        body = grid[1:] if same else grid
        whole = [any(c.span >= 0.75 * w and _s(c) for c in r) for r in body]
        cols = [[num(r[i * p]) for r, x in zip(body, whole) if not x] for i in range(k)]
        n = max(1, len(cols[0]))
        serial = all(sum(v is not None for v in x) >= 0.5 * n for x in cols)
        across = serial and sum(a is not None and b == a + 1 for a, b in zip(cols[0], cols[1])) >= 0.6 * n
        down = serial and [v for x in cols for v in x if v is not None] == sorted({v for x in cols for v in x if v is not None})
        if not (same or across or down):
            continue
        out, part = [grid[0][:p]] if same else [], []

        def flush():
            out.extend([r[i * p:(i + 1) * p] for r in part for i in range(k)] if across else [r[i * p:(i + 1) * p] for i in range(k) for r in part])
            part.clear()

        for r, x in zip(body, whole):
            if x:                                                           # a line across the whole width stays where it is
                flush()
                out.append([C(c.v, c.link if i == 0 else None, c.th, c.bold, p, 1, i > 0) for i, c in enumerate([next(c for c in r if _s(c))] * p)])
            else:
                part.append(r)
        flush()
        return [r for r in out if any(_s(c) for c in r)], p
    return grid, w


def under_header(top, row, rest):
    """A heading cell covers several columns: does the next row name those columns, or is it the first row of data?"""
    wide = [i for i, c in enumerate(top) if c.span > 1]
    subs = [_s(row[i]) for i in wide]
    if all(not _s(row[i]) for i in range(len(top)) if i not in wide) and len(wide) < len(top) and all(subs):
        return True                                                         # nothing under the single cells, a word under each covered column
    years = [int(x) for x in subs if re.fullmatch(r"(?:19|20)\d\d", x)]
    if len(years) >= 2 and len(years) >= 0.6 * len(subs) and len({b - a for a, b in zip(years, years[1:])}) <= 2:
        return True
    return header_like(row, rest) >= 0.5


HEADWORD = re.compile(r"\b(?:no|name|title|date|day|time|state|city|district|address|phone|tel|mobile|contact|e-?mail|website|type|category|description|particulars|details?|status|price|rate|amount|cost|charges|qty|quantity|total|year|month|code|"
                      r"location|department|designation|organi[sz]ation|company|remarks?|reference|tender|subject|sector|country|region|rank|number|value|units?|links?|download|view|action|venue|course|credits?|fees?|size|id|version|bank|branch|"
                      r"features?|parameters?|specifications?|items?|products?|services?|topics?|criteria|aspects?|factors?|benefits?|purpose|use|range|level|duration|distance|position|role|qualification|salary|capacity|material|model|notes?|comments?|"
                      r"replies|views|author|holiday|event|occasion|activity|speaker|session|room|area|class|grade|group|result|score|points?|percentage|average|minimum|maximum|weight|length|width|height|period|validity|licen[sc]e|office|identification|"
                      r"what|how|why|which|who|when|where|best|typical|key|s|sr|sl|nom|nombre|nome|datum|fecha|data|preis|prix|precio|prezzo|adresse|direcci[oó]n|ort|lieu|ville|stadt|ciudad|telefon|tel[eé]fono|t[ií]tulo|titel|beschreibung|bezeichnung)\b", re.I)
SAYS = re.compile(r"^(?:yes|no|n/?a|nil|-+|–|—|✓|✔|✗|✘|×|x|true|false|(?:not )?included|free|available)\W*$", re.I)
# Fitted on 244 tables whose heading is marked with <th> (mark taken away), checked on 268 tables of other sites: 85 % of the headings found, 3 % of the
# data rows taken for one. `one` is set so that 0.5 is the careful side.
SIGNS = {"word": 2.2, "start": 0.29, "digit": -1.68, "long": -1.11, "few": 1.56, "other": 1.38, "seen": -2.1, "cat": 1.6, "short": 2.16, "longer": 1.6, "nolink": 0.73, "link": -1.11}
SIGNS_ANY = {"other": 1.94, "same": -1.26, "value": -1.76}
SIGNS_ONE, SIGNS_STYLE = -2.89, 2.5


def header_like(first, rest, style=None):
    """0..1: is the first row the names of the columns under it? It is when its cells differ in kind from the cells below: words over numbers and dates,
    a word that never comes back in a column that repeats itself, short over long. Dates, numbers, links and long names in it mean data.
    style: True when it is written differently from the rows below (None = look at the bold cells)."""
    cells = [(i, _s(c), c) for i, c in enumerate(first) if _s(c) and not (c.copy and c.span > 1)]
    if sum(bool(_s(c)) for c in first) < max(1, 0.6 * len(first)) or not rest or not cells:
        return 0.0
    if any(len(t) > 120 for _, t, _ in cells) or len({t.lower() for _, t, _ in cells}) < 0.7 * len(cells):
        return 0.0
    f = Counter()
    for i, t, c in cells:
        under = [r[i] for r in rest[:60] if i < len(r) and _s(r[i])]
        col, digit = [_s(x) for x in under], bool(re.search(r"\d", t))
        f["word"] += bool(HEADWORD.search(t)) and len(t) < 60
        f["start"] += bool(HEAD.match(t))
        f["value"] += bool(NUM.match(t) or DATE.fullmatch(t) or EMAILISH.search(t) or PRICE.search(t) or SAYS.match(t)) and not re.fullmatch(r"#|no\.?", t, re.I)
        f["digit"] += digit
        f["long"] += len(t) > 60
        f["few"] += len(t.split()) <= 3
        if not col:
            continue
        n, mean = len(col), sum(map(len, col)) / len(col)
        typed = kind_of(col) in ("number", "price", "date", "email", "phone", "url") or sum(bool(re.search(r"\d", x)) for x in col) >= 0.8 * n
        f["other"] += typed and not digit and not EMAILISH.search(t)
        f["same"] += typed and digit
        f["seen"] += t.lower() in {x.lower() for x in col}
        f["cat"] += n >= 4 and len(set(col)) <= 0.5 * n and t not in col
        f["short"] += len(t) < 0.45 * mean
        f["longer"] += len(t) > 1.6 * mean and len(t) > 12
        linked = sum(bool(x.link) for x in under) >= 0.6 * n
        f["nolink"] += linked and not c.link
        f["link"] += linked and bool(c.link)
    z = SIGNS_ONE + sum(w * f[k] / len(cells) for k, w in SIGNS.items()) + sum(w for k, w in SIGNS_ANY.items() if f[k])
    if style is None:
        style = all(c.bold for c in first if _s(c)) and sum(c.bold for r in rest[:20] for c in r) < 0.3 * sum(len(r) for r in rest[:20])
    return 1 / (1 + math.exp(-z - SIGNS_STYLE * style))


# --- JSON objects -----------------------------------------------------------------------------------------------------
NAMEK = ("name", "title", "label", "heading", "headline", "question", "displayName", "display_name", "text", "value", "fullName", "companyName", "company_name", "jobTitle", "job_title", "product_name", "productName",
         "event_name", "summary", "subject")
TAGS = re.compile(r"<[^>]{1,2000}>")
JUNKKEY = re.compile(r"^(__typename|typename|__v|_id|_rev|_type|_key|cursor|className|class_name|css|style|theme|tracking.*|analytics.*|csrf.*|checksum|etag|blurhash|lqip|i18n.*)$", re.I)


def unhtml(s):
    if "<" in s and ">" in s:
        s = TAGS.sub(" ", s)
    return clean(_html.unescape(s)) if "&" in s else clean(s)


def scalar(v):
    return v is None or isinstance(v, (str, int, float, bool))


def label_of(o):
    if isinstance(o, dict):
        for k in NAMEK:
            v = o.get(k)
            if isinstance(v, (str, int, float)) and not isinstance(v, bool) and str(v).strip():
                return unhtml(str(v))
            if isinstance(v, dict) and isinstance(v.get("rendered") or v.get("en"), str):
                return unhtml(v.get("rendered") or v["en"])
        return ""
    return unhtml(str(o)) if scalar(o) and o is not None else ""


def flatten(o, pre="", depth=0):
    """One JSON object -> flat {column: value}. Nested things become their name, or prefixed columns when small."""
    out = {}
    for k, v in o.items():
        if not isinstance(k, str) or k[:1] in "@$" or JUNKKEY.match(k) or v in (None, "", [], {}):
            continue
        n = snake(pre + k)
        if not n:
            continue
        if scalar(v):
            out[n] = unhtml(v) if isinstance(v, str) else v
        elif isinstance(v, dict):
            if isinstance(v.get("rendered"), str):
                out[n] = unhtml(v["rendered"])
                continue
            lab = label_of(v)
            rest = [x for x in v if x[:1] not in "@$_" and scalar(v[x]) and v[x] not in (None, "")]
            if lab and (len(rest) <= 4 or depth >= 1):
                out[n] = lab
            elif depth < 2 and len(v) <= 40:
                out.update(flatten(v, pre + k + "_", depth + 1))
        elif isinstance(v, list):
            labs = [label_of(x) for x in v[:30]]
            if any(labs):
                out[n] = ", ".join(dict.fromkeys(x for x in labs if x and len(x) < 200))
    return out


def unwrap(o):
    """{node: {...}} and {attributes: {...}} wrappers used by GraphQL and JSON:API answers"""
    for _ in range(3):
        if not isinstance(o, dict):
            return o
        inner = [k for k, v in o.items() if isinstance(v, dict)]
        if len(o) <= 2 and len(inner) == 1:
            o = o[inner[0]]
            continue
        k = next((k for k in ("attributes", "_source", "node", "fields") if isinstance(o.get(k), dict) and len(o[k]) >= 2 and len(o) <= 6), None)
        if not k:
            return o
        o = {**{a: b for a, b in o.items() if a != k and scalar(b)}, **o[k]}
    return o


def json_lists(o, path="", depth=0, out=None):
    """Every list (or id -> object map) of similar objects in a JSON tree -> [(path, [objects])]"""
    out = [] if out is None else out
    if depth > 14 or len(out) > 400:
        return out
    if isinstance(o, list):
        ds = [x for x in map(unwrap, o) if isinstance(x, dict) and len(x) >= 2]
        if len(ds) >= 3 and len(ds) >= 0.7 * len(o):
            out.append((path, ds))
        for x in o[:3000]:
            if isinstance(x, (dict, list)):
                json_lists(x, f"{path}[]", depth + 1, out)
    elif isinstance(o, dict):
        ds = [unwrap(x) for x in o.values() if isinstance(x, dict) and len(x) >= 2]
        ds = [d for d in ds if isinstance(d, dict)]
        if len(ds) >= 3 and len(ds) >= 0.8 * len(o):
            ks = Counter(k for d in ds for k in d)
            if sum(v >= 0.8 * len(ds) for v in ks.values()) >= 0.6 * len(ks):
                out.append((path + "{}", ds))
        for k, x in o.items():
            if isinstance(x, (dict, list)):
                json_lists(x, f"{path}.{k}", depth + 1, out)
    return out


def objects(ds, method, title=""):
    """list of JSON objects -> Cand"""
    rows = [flatten(d) for d in ds]
    fill, n = Counter(k for r in rows for k in r), len(rows)
    ks = [k for k in dict.fromkeys(k for r in rows for k in r) if fill[k] >= max(1, 0.1 * n)]
    good = []
    for k in ks:
        v = [r[k] for r in rows if k in r]
        if len(v) > 4 and len(set(map(str, v))) == 1 and (isinstance(v[0], bool) or len(str(v[0])) < 3):
            continue                                                        # a switch that is the same everywhere
        good.append(k)
    lead = [k for k in map(snake, NAMEK) if k in good][:1]
    if len(good) > 40:
        good = sorted(good, key=lambda k: (-fill[k], ks.index(k)))[:40]
    good.sort(key=lambda k: (k not in lead, ks.index(k)))
    rows, cols, notes = tidy(rows, good)
    return Cand(method, rows, cols, title, notes=notes)


# --- one scorer for every step ----------------------------------------------------------------------------------------
TOK = re.compile(r"\w+", re.U)
NOTTEXT = re.compile(r"(^|_)(url|image|link|href|src|id)(_\d+)?$|^_")


def tokens(s):
    return Counter(t.lower() for t in TOK.findall(s) if len(t) > 1 or t.isdigit())


def rate(c, main, total):
    """Fills c.cov (share of the page's main words that are inside the rows), c.score (0..1) and c.why."""
    rows, n = c.rows, len(c.rows)
    c.score = c.cov = 0.0
    if not rows:
        c.why = "no rows"
        return c
    text = [k for k in c.columns if not NOTTEXT.search(k)]
    got = Counter()
    for r in rows:
        for k in text:
            if r.get(k) not in (None, ""):
                got.update(tokens(str(r[k])[:4000]))
    fold = getattr(c, "fold", 1)                                            # the same records under several headings
    c.cov = sum(min(m * fold, main[t]) for t, m in got.items() if t in main) / total if total else 0.0
    cols = [k for k in c.columns if k != "section"]
    full = sum(r.get(k) not in (None, "") for r in rows for k in cols) / n
    key = max((len({str(r.get(k)) for r in rows if r.get(k) not in (None, "")}) for k in cols), default=0) / n
    fill = full / max(1, len(cols))
    c.why = f"{n} rows, {len(c.columns)} columns, fill {fill:.0%}, distinct {key:.0%}, covers {c.cov:.0%} of the page's main text"
    if c.single or (n >= 3 and key >= 0.5):
        c.score = c.cov * (0.4 + 0.6 * key) * (0.55 + 0.45 * min(1, full / 3)) * (0.7 + 0.3 * fill)
    return c
