"""Step e: find the list on any page. Elements that sit in the same place of the layout and look alike are one group (see dom.py);
a group is a list of records when its members are many, different from each other and hold most of the page's own text.

Two shapes: one element per record (cards, list items, rows), and several neighbours per record (title row + detail row, heading +
paragraph, dt + dd)."""
import math
import re
import urllib.parse
from collections import Counter

from ..fetch.guard import host_of, site_of
from .dom import INLINE, clean
from .rows import Cand, LABEL, class_name, kind_of, snake, tidy

NOREC = {"td", "th", "tbody", "thead", "tfoot", "colgroup", "col", "br", "hr", "img", "input", "button", "source", "picture", "figure", "figcaption", "caption", "html", "body", "form", "fieldset", "path"}
HEADS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BUTTON = re.compile(r"^(read|view|see|learn|know|show|find out|get|shop|buy|add|apply|book|order|click|more|details?|explore|download|continue|full|visit|open|go|share|save|reply|register|sign|log|quick|select|choose|"
                    r"compare|enquire|enquiry|contact|call|watch|play|next|prev|remove|follow|subscribe|website|link|hide|discuss)\b.{0,28}$", re.I)
GOTO = re.compile(r"^(visit|view|go to|read|learn|find out|see|open|download|click|website|more)\b", re.I)
PARTS = {"p", "br", "strong", "b", "em", "i", "span"}                        # several of these in one record are its text, not a list inside it
BULLET = re.compile(r"^[\s|·•,;:/\\\-–—>»«<()\[\]*+&.…]*$")
CONNECT = re.compile(r"^\W*(?:by|in|at|on|posted|from|and|via|published|updated|under|with|for|added|submitted|written|filed)?(?:\W+(?:by|in|at|on|from|under))?\W*$", re.I)
IMG_ATTRS = ("data-src", "data-lazy-src", "data-original", "data-lazy", "data-image", "src", "data-srcset", "srcset")


def link(n, base):
    h = (n.a.get("href") or "").strip()
    if not h or h[0] == "#" or h.lower().startswith(("javascript:", "data:")):
        return None
    m = re.fullmatch(r"(?:https?://)?([\w.+-]+@[\w-]+(?:\.[\w-]+)+)/?", h)       # typed into the link box without mailto: or tel:
    if m:
        return "mailto:" + m.group(1)
    m = re.fullmatch(r"(?:https?://)?((?:\+|%2B|0|\()?[\d\s().-]{8,18}|\+?(?:%20|[\d().-]){9,30})/?", h, re.I)
    if m and 8 <= sum(c.isdigit() for c in urllib.parse.unquote(m.group(1))) <= 13 and m.group(1).count(".") < 3:
        return "tel:" + urllib.parse.unquote(m.group(1)).strip()
    try:
        return urllib.parse.urljoin(base, h)
    except ValueError:
        return None


def picture(n, base):
    for a in IMG_ATTRS:
        v = (n.a.get(a) or "").strip()
        if v and not v.startswith("data:") and not re.search(r"(blank|spacer|placeholder|pixel|loading|loader)[\w-]*\.(gif|png|svg)", v, re.I):
            v = v.split(",")[0].split(" ")[0] if "srcset" in a else v
            try:
                return urllib.parse.urljoin(base, v)
            except ValueError:
                return None
    return None


def fields(els, base):
    """The atoms of one record, in page order: [(key, value, node)]. key = (kind, layout place, line number)."""
    out = []
    spot = lambda u: {"mailto:": "mail", "tel:": "tel"}.get(u[:7].lower() if u[0] in "mM" else u[:4].lower(), 0)  # noqa: E731  one place can hold addresses of pages and of people

    def run(n, parts, line):
        s = clean("".join(p if isinstance(p, str) else p[0] for p in parts))
        big = [p for p in parts if not isinstance(p, str)]
        if len(big) == 1 and len(clean(big[0][0])) >= 4:
            rest = clean("".join(p for p in parts if isinstance(p, str)))
            if 0 < len(rest) <= 12 and rest.isalpha():
                out.append((("t", n.cid, f"badge{line}"), rest, n))
                s = clean(big[0][0])
        if s and not BULLET.match(s):
            out.append((("t", n.cid, line), s, n))

    def visit(n, depth=0):
        if depth > 60:
            return
        if n.tag == "a":
            u = link(n, base)
            if u:
                out.append((("a", n.cid, spot(u)), u, n))
        elif n.tag == "img":
            u = picture(n, base)
            if u:
                out.append((("i", n.cid, 0), u, n))
            alt = clean(n.a.get("alt") or n.a.get("title") or "")
            if alt:
                out.append((("alt", n.cid, 0), alt, n))
            return
        elif n.tag == "time" and n.a.get("datetime"):
            out.append((("d", n.cid, 0), n.a["datetime"], n))
        elif n.tag in ("button", "input", "form") and n.tlen < 60:
            return
        own = [k for k in n.kids if isinstance(k, str) and not BULLET.match(k)]
        if not own and n.tag in HEADS and sum(k.tlen > 0 for k in n.els()) > 1 and all((x.tag in INLINE or x.tag == "span") and not class_name(x.cls) for x in n.iter() if x is not n):
            own = [n.text()]                                                # a heading drawn in several colours is one heading
        if own and all(CONNECT.match(k) for k in own) and len(n.els()) >= 2:
            own = []                                                        # "12 points by <a> | <a>": the words only join the pieces
        if own:
            parts, line = [], 0
            for k in n.kids:
                if isinstance(k, str):
                    parts.append(k)
                elif k.tag == "br":
                    run(n, parts, line)
                    parts, line = [], line + 1
                elif k.tag in INLINE or k.tag in ("a", "span", "time", "img") and not any(x.tag not in INLINE and x.tag not in ("a", "span", "img", "time") for x in k.iter() if x is not k):
                    parts.append((k.text(),) if k.tag == "a" else (" " if k.tag == "span" else "") + k.text() + (" " if k.tag == "span" else ""))
                    for x in k.iter():
                        if x.tag == "a" and link(x, base):
                            out.append((("a", x.cid, spot(link(x, base))), link(x, base), x))
                        elif x.tag == "time" and x.a.get("datetime"):
                            out.append((("d", x.cid, 0), x.a["datetime"], x))
                        elif x.tag == "img" and picture(x, base):
                            out.append((("i", x.cid, 0), picture(x, base), x))
                else:
                    run(n, parts, line)
                    parts, line = [], line + 1
                    visit(k, depth + 1)
            run(n, parts, line)
            return
        ks = n.els()
        if n.tag == "dl":
            lab = None
            for k in n.iter():
                if k.tag == "dt":
                    lab = clean(k.text()).rstrip(": ")
                elif k.tag == "dd" and lab:
                    if k.tlen:
                        out.append((("l", n.cid, lab), k.text(), k))
                    lab = None
            return
        if n.tag == "tr" and len(ks) == 2 and ks[0].tag == "th" and ks[1].tag == "td" and ks[0].tlen:
            out.append((("l", n.cid, clean(ks[0].text()).rstrip(": ")), ks[1].text(), ks[1]))
            return
        for k in ks:
            visit(k, depth + 1)

    for e in els:
        visit(e)
    return out


def unit_of(vals):
    """The word that follows the number in nearly every value, or ''"""
    ms = [re.match(r"^\W*[\d,.]+[kKmM+]*\s+([a-z]{3,14})\b.{0,12}$", v) for v in vals]
    c = Counter(m.group(1) for m in ms if m).most_common(2)
    if not c or sum(k for _, k in c) < 0.7 * len(vals) or len(c) == 2 and c[0][0].rstrip("s") != c[1][0].rstrip("s"):
        return ""
    w = max((x for x, _ in c), key=len)
    return "" if w in ("the", "and", "for", "new", "more", "item", "items") else w


def table_of(page, recs):
    """records (lists of elements) -> (rows, columns, column recipe). Same place in the layout = same column."""
    base, n = page.url, len(recs)
    raw = [fields(r, base) for r in recs]
    # "Label: value" pieces: a label seen in enough records is a column of its own
    labs = Counter()
    for fs in raw:
        labs.update({m.group(1).lower() for (k, *_), v, _ in fs if k == "t" and (m := LABEL.match(v)) and len(m.group(1).split()) <= 4})
    labs = {k for k, c in labs.items() if c >= max(2, 0.25 * n) and not re.match(r"^(https?|note|read more|more|learn more|view|continue reading)$", k)}
    data, order, node = [], {}, {}
    for fs in raw:
        d = {}

        def add(key, v, nd):
            node.setdefault((key, len(d.setdefault(key, []))), nd)
            d[key].append(v)

        for key, v, nd in fs:
            if key[0] == "t" and "|" in v:
                ps = [LABEL.match(x.strip()) for x in v.split("|")]
                if len(ps) >= 2 and all(ps):                                # "Views: 12 | Updated: May 2026"
                    for m in ps:
                        add(("l", 0, snake(m.group(1))), clean(m.group(2)), nd)
                    continue
            if key[0] == "t" and labs:
                m = LABEL.match(v)
                if m and m.group(1).lower() in labs:
                    key, v = ("l", nd.up.cid if nd.up else 0, m.group(1)), clean(m.group(2))
            if key[0] == "l":
                key = ("l", 0, snake(key[2]))
            add(key, v, nd)
        data.append(d)
        for i, k in enumerate(d):
            order.setdefault(k, []).append(i)
    # one place several times in a record: numbered columns when the count is steady, one joined value otherwise
    cols = {}
    for k in sorted(order, key=lambda k: (sum(order[k]) / len(order[k]))):
        lens = [len(d[k]) for d in data if k in d]
        m, c = Counter(lens).most_common(1)[0]
        if m > 1 and m <= 6 and c >= 0.8 * len(lens) and k[0] == "t":
            for i in range(m):
                cols[(*k, i)] = [d[k][i] if k in d and len(d[k]) > i else None for d in data]
        elif k[0] in ("a", "i", "d", "alt"):
            cols[(*k, 0)] = [d[k][0] if k in d else None for d in data]
        else:
            cols[(*k, None)] = [", ".join(dict.fromkeys(d[k]))[:5000] if k in d else None for d in data]
    node = {k: node[(k[:3], k[3] or 0)] for k in cols}
    fill = {k: sum(v is not None for v in vs) for k, vs in cols.items()}
    dist = {k: len({v for v in vs if v is not None}) for k, vs in cols.items()}
    # a constant short text followed by a changing one is that one's label
    label, drop, ks = {}, set(), [k for k in cols if k[0] == "t"]
    for a, b in zip(ks, ks[1:]):
        va = next(v for v in cols[a] if v is not None)
        if dist[a] == 1 and fill[a] >= max(3, 0.3 * n) and len(va) <= 30 and dist[b] > 1 and abs(fill[a] - fill[b]) <= 0.15 * n and node[a].up is not None and \
                (va.endswith(":") or node[a].up.cid == (node[b].up.cid if node[b].up else -1)) and not BUTTON.match(va):
            label[b] = snake(va)
            drop.add(a)
    for k in cols:
        if k in drop:
            continue
        v = next((x for x in cols[k] if x is not None), "")
        if fill[k] < max(1, 0.04 * n) and k[0] != "l" or fill[k] < 2 and n > 8:
            drop.add(k)
        elif k[0] in ("t", "alt") and dist[k] == 1 and n >= 3 and (BUTTON.match(v) or fill[k] >= 0.9 * n and len(v) < 25):
            drop.add(k)
        elif k[0] in ("t",) and dist[k] <= max(2, 0.1 * n) and all(BUTTON.match(x) for x in cols[k] if x) :
            drop.add(k)
        elif k[0] in ("i", "a") and dist[k] == 1 and n >= 3:
            drop.add(k)
    use = [k for k in cols if k not in drop]
    # the title
    best = (0, None)
    for i, k in enumerate(x for x in use if x[0] in ("t", "alt")):
        vs = [v for v in cols[k] if v]
        nd = node[k]
        kind, avg = kind_of(vs), sum(map(len, vs)) / len(vs)
        if kind in ("date", "price", "number", "phone", "email", "url") or avg < 2 or not any(c.isalpha() for c in "".join(vs[:20])):
            continue
        up = [nd, *list(nd.ups())[:4]]
        cls = " ".join(x.a.get("class", "") + " " + x.a.get("itemprop", "") for x in up[:2])
        s = 2 * fill[k] / n + 2 * dist[k] / max(1, fill[k]) + (2.5 if any(x.tag in HEADS for x in up[:3]) or any(x.tag in HEADS for x in nd.els()) else 0) + \
            (1.5 if re.search(r"title|name|heading|headline|subject", cls, re.I) else 0) + (1.0 if any(x.tag == "a" for x in up[:3]) or any(x.tag == "a" for x in nd.els()) else 0) + \
            (0.6 if nd.tag in ("b", "strong") else 0) - (0.15 * i) - (1.5 if avg > 160 else 0) - (0.8 if k[0] == "alt" else 0) - (1.2 if avg < 4 else 0)
        if s > best[0]:
            best = (s, k)
    tk = best[1]
    out, used = {}, Counter()

    def put(name, k):
        used[name] += 1
        out[name if used[name] == 1 else f"{name}_{used[name]}"] = k

    def vals(k):
        return [v for v in cols[k] if v]

    def same(x, y, f=lambda v: v):
        both = [(f(u).lower(), f(v).lower()) for u, v in zip(cols[x], cols[y]) if u and v]
        return len(both) >= 0.9 * max(1, min(fill[x], fill[y])) and sum(u == v for u, v in both) >= 0.75 * len(both)

    def around(nd):
        return [nd, *list(nd.ups())[:2], *nd.els()]

    tops = {r[0].up.cid if r[0].up else 0 for r in recs[:50]}
    if tk:
        put("title", tk)
    reach = [k for k in use if k[0] == "a" and k[2] and fill[k] >= 0.1 * n]
    links = [k for k in use if k[0] == "a" and not k[2] and fill[k] >= 0.25 * n]
    main = None
    if links:                                                                # the link of the title first
        tn = node[tk] if tk else None
        near = {x.cid for x in ([tn, *list(tn.ups()), *tn.iter()] if tn is not None else [])}
        main = max(links, key=lambda k: ((k[1] in near) * 2 + fill[k] / n + dist[k] / max(1, fill[k]) - 0.01 * links.index(k)))
        put("url", main)
    where = {}                                                               # layout place of a link -> name of the text column it carries
    for k in use:
        if k == tk or k[0] in ("a", "i"):
            continue
        vs, nd = vals(k), node[k]
        if tk and k[0] in ("t", "alt") and same(k, tk):
            continue
        if k[0] == "t" and any(x[0] == "t" and x != tk and fill[k] <= fill[x] and all(u == v or not u for u, v in zip(cols[k], cols[x])) for x in out.values()):
            continue                                                         # the same words again (one for phones, one for wide screens)
        if tk and k[0] == "t" and all(GOTO.match(v) and (not t or len(v.lower().replace(t.lower(), "")) < 60) for v, t in zip(cols[k], cols[tk]) if v):
            continue                                                         # "Visit website for ACME (opens in a new tab)"
        if k[0] == "l":
            nm = k[2] or "value"
        elif k[0] == "d":
            nm = "date"
        elif k[0] == "alt":
            if tk or not (kind_of(vs) == "text" and dist[k] > 1 and fill[k] >= 0.5 * n):
                continue
            nm = "image_text"
        elif k in label:
            nm = label[k] or "value"
        else:
            kd = kind_of(vs)
            hrefs = [x.a.get("href", "") for x in around(nd) if x.tag == "a"]
            own = clean(nd.a.get("itemprop") or nd.a.get("data-label") or nd.a.get("data-title") or nd.a.get("data-field") or "")
            if any(re.search(r"/(authors?|profiles?|users?|columnists?|reporters?|contributors?)/|user\?id=", h) for h in hrefs):
                nm = "person"
            elif kd in ("date", "price", "phone", "email"):
                nm = kd
            elif unit_of(vs):                                               # "32 points", "4 comments", "33 employees"
                nm = unit_of(vs)
            elif kd == "number" and any(re.search(r"price|amount|cost|mrp|money", " ".join(x.cls), re.I) for x in [nd, *list(nd.ups())[:3]]):
                nm = "price"
            else:
                nm, x = snake(own)[:30], nd
                while not nm and x is not None and x.tlen <= nd.tlen + 3 and x.cid not in tops:
                    nm, x = class_name(x.cls), x.up
                if nm == "summary" and kd != "long" and sum(map(len, vs)) < 40 * len(vs):
                    nm = "text"
                if nm in ("title", "name") and tk:
                    nm = "subtitle"
                elif nm in ("", "date", "price", "url", "image", "email", "phone"):
                    nm = "address" if nd.tag == "address" else "summary" if kd == "long" else "number" if kd == "number" else "text"
        put(nm, k)
        got = next(c for c, x in out.items() if x == k)
        for x in around(nd):
            if x.tag == "a":
                where.setdefault(x.cid, got)
    for k in reach:
        nm = "email" if k[2] == "mail" else "phone"
        if nm not in out:
            put(nm, k)
        else:                                                                # shown as words and as link: the link fills the gaps
            x = out[nm]
            if x[0] in ("t", "a"):
                cols[x] = [u or v for u, v in zip(cols[x], cols[k])]
    extra, kept = 0, [main] if main else []
    for k in links:
        if k == main or any(same(k, x) or same(k, x, lambda v: v.split("?")[0].rstrip("/").rsplit("/", 1)[-1]) for x in kept):
            continue
        vs, nd = vals(k), node[k]
        ours = sum(site_of(host_of(v)) == site_of(host_of(base)) for v in vs) > 0.5 * len(vs)
        words = clean(nd.text(60))
        if dist[k] < 0.3 * fill[k] or extra >= 5 or (ours and (BUTTON.match(words) or not words)) or where.get(nd.cid) == "person" or re.search(r"/(authors?|profiles?|users?)/|user\?id=", vs[0]):
            continue
        nm = f"{where[nd.cid]}_url" if nd.cid in where else "website" if not ours and (fill[k] >= 0.3 * n) else (f"{class_name(nd.cls)}_url" if class_name(nd.cls) else "link")
        put(nm, k)
        kept.append(k)
        extra += 1
    pics = [k for k in use if k[0] == "i" and fill[k] >= 0.3 * n]
    if pics:
        put("image", max(pics, key=lambda k: (fill[k], dist[k])))
    # two columns of one name that never meet in a record are one column drawn in two styles
    for nm in list(out):
        m = re.fullmatch(r"(.+)_(\d+)", nm)
        if not m or nm not in out:
            continue
        for first in [m.group(1)] + [f"{m.group(1)}_{i}" for i in range(2, int(m.group(2)))]:
            x, y = out.get(first), out[nm]
            if x and x != tk and x[0] == y[0] and not any(u and v for u, v in zip(cols[x], cols[y])) and \
                    (page.info[x[1]][1] == page.info[y[1]][1] or m.group(1) not in ("text", "summary", "number", "subtitle")):
                cols[x] = [u or v for u, v in zip(cols[x], cols[y])]
                fill[x] += fill[y]
                del out[nm]
                break
    rows = []
    for i in range(n):
        r = {}
        for nm, k in out.items():
            v = cols[k][i]
            if v and v[:7].lower().startswith(("mailto:", "tel:")):
                v = re.sub(r"^(mailto|tel):", "", urllib.parse.unquote(v), flags=re.I).split("?")[0]
            r[nm] = v
        rows.append(r)
    names = list(out)
    for nm in list(names):                                                   # category, category_3 -> category, category_2
        m = re.fullmatch(r"(.+?)_(\d)(_url)?", nm)
        if m and int(m.group(2)) > 2 and f"{m.group(1)}_2{m.group(3) or ''}" not in names:
            new = f"{m.group(1)}_2{m.group(3) or ''}"
            names[names.index(nm)] = new
            out[new] = out.pop(nm)
            for r in rows:
                r[new] = r.pop(nm)
    if "date" in out and out["date"][0] == "d":                              # <time datetime> wins over the same date as text
        for nm in [x for x in names if re.fullmatch(r"date_\d", x)]:
            if all(not r[nm] or r["date"] for r in rows):
                names.remove(nm)
    many = sum(len(set(d.get(tk[:3], ()))) > 1 for d in data) / n if tk else 0       # records with several titles: each of them holds a list itself
    return rows, names, {c: page.css(out[c][1]) for c in names if out[c][1]}, many


def records(page, cid):
    """The group's elements as records; None when they are not at least 3"""
    return [[m] for m in page.by_cid.get(cid, []) if m.tlen or any(x.tag == "img" for x in m.iter())]


def runs(page, cid):
    """Records made of several neighbours: each member of the group plus what follows it, up to the next member"""
    out, orphan, first = [], 0, Counter()
    ms = page.by_cid.get(cid, [])
    cnt = Counter()
    for p in {id(m.up): m.up for m in ms}.values():
        cur = None
        for k in p.els():
            if k.cid == cid:
                cur = [k]
                out.append(cur)
            elif cur is None:
                orphan += k.tlen > 0
                if not out or out[-1][0].up is not p:
                    first[k.cid] += 1
            elif k.tag in HEADS and ms[0].tag in HEADS and k.tag < ms[0].tag or k.tag in HEADS and ms[0].tag not in HEADS and ms[0].tag != "dt":
                cur = None                                                  # a bigger heading starts another section
            elif k.tlen or k.els():
                cur.append(k)
                cnt[k.cid] += 1
    if any(first[c] and v >= 0.6 * len(out) for c, v in cnt.items()):       # the piece in front of the first member is the kind that follows each one:
        orphan = len(out)                                                    # the records start there, and this group would pair each value with the next label
    return out, cnt, orphan


def sections(page, recs):
    """The heading above each record, when the list has several"""
    names = []
    for r in recs:
        h = page.heading_before(r[0].pos)
        inside = h is not None and any(x[0].pos <= h.pos <= x[-1].end for x in recs[max(0, len(names) - 1):len(names) + 1])
        names.append(None if h is None or inside else h)
    ids = [h.pos if h else None for h in names]
    if None in ids or not 2 <= len(set(ids)) <= max(2, len(recs) // 2) or any(h.tag == "h1" for h in names[1:]):
        return None
    return [h.text()[:200] for h in names]


def asks(x):
    return x.tag in ("textarea", "select") or x.tag == "input" and x.a.get("type", "text").lower() in ("text", "email", "tel", "date", "url", "password", "file", "number")


def blocks(page, want_css=None):
    """-> [Cand], best first by a quick measure; the ladder's scorer has the last word"""
    groups, total = [], max(1, page.main_len)
    for cid, ms in page.by_cid.items():
        if len(ms) < 3 or ms[0].tag in NOREC:
            continue
        ms = [m for m in ms if m.reg >= 0.3]
        if len(ms) < 3 or ms[0].tag == "dd" and len(page.by_tag("dt")) > 0.5 * len(ms):     # values without their labels
            continue
        if any(u.tag == "form" for u in ms[0].ups()) and sum(any(asks(x) for x in m.iter()) for m in ms[:30]) >= 0.5 * len(ms[:30]):
            continue                                                         # questions of a form
        size = sum(m.tlen * m.reg for m in ms)
        imgs = 0 if size > 0.1 * total else sum(any(x.tag == "img" for x in m.iter()) for m in ms[:50])
        if size < 0.04 * total and imgs < 0.8 * min(50, len(ms)):
            continue
        groups.append((size * math.log2(1 + len(ms)), cid, ms, size))
    groups.sort(key=lambda g: -g[0])
    out, seen = [], set()
    for _, cid, ms, size in groups[:40]:
        shapes = []
        sig = (len(ms), size)                                               # a wrapper and its only child say the same thing: keep the outer one
        one = [m for m in ms if m.tlen or any(x.tag == "img" for x in m.iter())]
        if len(one) >= 3 and sig not in seen:
            seen.add(sig)
            shapes.append(("one", [[m] for m in one]))
        rs, cnt, orphan = runs(page, cid)
        extra = sum(x.tlen for r in rs for x in r[1:])
        if len(rs) >= 3 and extra > 0.2 * size and orphan <= 0.34 * len(rs) and any(c >= 0.6 * len(rs) for c in cnt.values()):
            shapes = [("run", rs)] if ms[0].tag == "dt" else [*shapes, ("run", rs)]
        for shape, recs in shapes:
            c = build(page, cid, shape, recs)
            if c:
                out.append(c)
    return out


def settle(rows, cols, recs):
    """Two things editors do by hand: a heading between the records sits in a box of its own (it names the section), and some records have
    their name in another style (then it lands in another column)."""
    text = [c for c in cols if c not in ("url", "image") and not c.endswith("_url")]
    size = lambda r: sum(r.get(c) not in (None, "") for c in cols)  # noqa: E731
    big = [r for r in rows if size(r) >= 3]
    if "title" in cols and len(big) >= 3:
        for c in text:
            v = [str(r[c]) for r in big if r.get(c)]
            need = [r for r in big if not r.get("title")]
            if c != "title" and v and len(need) >= 1 and not any(r.get("title") and r.get(c) for r in big) and sum(bool(r.get(c)) for r in need) >= 0.5 * len(need) and \
                    kind_of(v) == "text" and sum(map(len, v)) < 80 * len(v) and not any(BUTTON.match(x) for x in v):
                for r in need:
                    r["title"], r[c] = r.get(c), None
    lone = [size(r) == 1 and any(r.get(c) for c in text) for r in rows]
    if not any(lone) or len(big) < max(3, 0.55 * len(rows)):
        return rows, recs, None
    out, keep, sec, now = [], [], [], None
    for r, e, x in zip(rows, recs, lone):
        if x:
            v = next(str(r[c]) for c in text if r.get(c))
            now = v if len(v) < 80 and any(c.isalpha() for c in v) else now
        else:
            out.append(r)
            keep.append(e)
            sec.append(now)
    return out, keep, sec if any(sec) else None


def halves(rows, cols):
    """Name and address in one box, phone and mail in the next, again and again: the boxes are pieces of a record, not records"""
    n = len(rows)
    for k in (2, 3):
        if n % k or n < 3 * k:
            continue
        f = [[sum(rows[i].get(c) not in (None, "") for i in range(j, n, k)) / (n // k) for c in cols] for j in range(k)]
        size = [math.sqrt(sum(x * x for x in v)) or 1 for v in f]
        if all(sum(x * y for x, y in zip(f[a], f[b])) / size[a] / size[b] < 0.45 for a in range(k) for b in range(a)):
            return True
    return False


def once(rows, cols, n):
    """A member listed under each of its sectors is one member. Rows with one title and one link that differ in a single text column are
    put together; a course on three dates stays three rows. -> rows, how many times each was there on average"""
    if "title" not in cols:
        return rows, 1
    names, fold = {r["title"] for r in rows}, n / len(rows)
    if fold >= 1.6 and len(rows) >= 8 and len([c for c in cols if c != "section"]) >= 2 and len(names) >= 0.9 * len(rows) and None not in names:       # the copies were identical and are gone already
        return rows, fold if fold <= (4 if set(cols) <= {"section", "title", "url", "image"} else 12) else 1
    if len(names) > 0.6 * len(rows) or len(rows) < 12:
        return rows, 1
    groups = {}
    for r in rows:
        groups.setdefault((r["title"], r.get("url")), []).append(r)
    if len(groups) > 0.6 * len(rows) or None in {k[0] for k in groups} or len({k[0] for k in groups}) < 0.8 * len(groups) or len(groups) < 3:
        return rows, 1
    differ = {c for g in groups.values() for c in cols if c != "image" and len({r[c] for r in g if r[c] not in (None, "")}) > 1}
    if len(differ - {"section"}) > 1 or any(re.search(r"date|time|price|location|address|phone|email|day|month|year", c) for c in differ):
        return rows, 1
    out = []
    for g in groups.values():
        r = {c: next((x[c] for x in g if x[c] not in (None, "")), None) for c in cols}
        for c in differ:
            r[c] = ", ".join(dict.fromkeys(str(x[c]) for x in g if x[c] not in (None, "")))[:500] or None
        out.append(r)
    return out, n / len(out)


def build(page, cid, shape, recs):
    recs = recs[:5000]
    rows, cols, css, many = table_of(page, recs)
    if not cols:
        return None
    rows, recs, lone = settle(rows, cols, recs)
    sec = lone or sections(page, recs)
    if sec:
        rows = [{"section": s, **r} for s, r in zip(sec, rows)]
        cols = ["section", *cols]
    n = len(rows)
    rows, cols, notes = tidy(rows, cols)
    if len(rows) < 3:
        return None
    rows, fold = once(rows, cols, n)
    if fold > 1:
        n = len(rows)
        notes.append("the page shows the same entries under several headings; each is given once")
    c = Cand("repeated blocks", rows, cols, notes=notes, recipe={"css": page.css(cid), "shape": shape, "fields": css})
    c.reg = sum(r[0].reg for r in recs) / len(recs)
    words = sum(x.tlen for r in recs for x in r) / len(recs)
    text = [k for k in cols if k != "section"]
    single = sum(sum(bool(r.get(k)) for k in text) for r in rows) / n
    c.shape = (n, single, words, sum(x.llen for r in recs for x in r) / max(1, sum(x.tlen for r in recs for x in r)))
    c.node, c.last = cid, max(r[-1].end for r in recs)
    c.inner = Counter()
    for r in recs[:200]:                                                    # does one record hold a list itself? then it is a section, not a record
        for x, k in Counter(y.cid for e in r for y in e.iter() if y is not e and y.tlen > 15 and y.tag not in PARTS).items():
            if k >= 3:
                c.inner[x] += 1
    c.nested = max((v for v in c.inner.values()), default=0) / min(200, len(recs))
    c.many, c.halves, c.fold = many, halves(rows, text), fold
    return c


def headlines(page):
    """News fronts and link lists mix many layouts. One record = the biggest piece of the page that points to one address only."""
    base, own, best = page.url, {}, {}
    for a in page.by_tag("a"):
        if a.reg < 0.5:
            continue
        u, t = link(a, base), a.text(400)
        if not u or not u.startswith("http") or GOTO.match(t) and re.search(r"\b(website|web ?site|new (tab|window)|page|details|profile|here)\b", t, re.I):
            continue
        head = any(x.tag in HEADS for x in list(a.ups())[:3]) or any(x.tag in HEADS for x in a.els())
        u = u.split("#")[0]
        if (len(t) >= 25 and len(t.split()) >= 4 or head and len(t) >= 8) and not BUTTON.match(t) or u in own:
            own.setdefault(u, []).append(a)
    if len(own) < 5:
        return None
    big = {id(a): u for u, al in own.items() for a in al}
    below = {}
    for n in reversed(page.nodes):                                           # which big addresses lie below each element (one, or "several")
        s = big.get(id(n))
        for k in n.els():
            b = below.get(id(k))
            if b:
                s = b if s in (None, b) else "*"
        if s:
            below[id(n)] = s
    rows = []
    for u, al in own.items():
        a = max(al, key=lambda x: (any(y.tag in HEADS for y in [*list(x.ups())[:3], *x.els()]), x.tlen))
        box = a
        while box.up is not None and below.get(id(box.up)) == u and box.up.tag != "body":
            box = box.up
        inner = next((y for y in a.iter() if y.tag in HEADS and y.tlen), None)
        title = (inner or a).text(400)
        r = {"title": title, "url": u}
        for (k, *_), v, nd in fields([box], base):
            if k == "d":
                r.setdefault("date", v)
            elif k == "i":
                r.setdefault("image", v)
            elif k == "t" and v != title and v not in title and title not in v:
                href = next((x.a.get("href", "") for x in [nd, *list(nd.ups())[:3], *nd.els()] if x.tag == "a"), "")
                if re.search(r"/(author|profile|people|reporter|columnist|by)/", href):
                    continue
                kd = kind_of([v])
                if kd == "date":
                    r.setdefault("date", v)
                elif len(v) >= 45:
                    r.setdefault("summary", v)
                elif 2 < len(v) < 30 and not BUTTON.match(v) and href and any(c.isalpha() for c in v):
                    r.setdefault("category", v)
        best[u] = r
        rows.append((a.pos, r))
    rows = [r for _, r in sorted(rows, key=lambda x: x[0])]
    n = len(rows)
    cols = [c for c in ("title", "url", "category", "date", "summary", "image") if sum(c in r for r in rows) >= max(1, 0.1 * n)]
    rows, cols, notes = tidy(rows, cols)
    return Cand("headlines", rows, cols, notes=notes, recipe={"css": "a"})
