"""Steps f and h: a page about one thing (label: value) becomes one row; a text page becomes title, date, organisation and text."""
import re

from .dom import clean
from .rows import Cand, LABEL, kind_of, snake, tidy

NOLABEL = re.compile(r"^(https?|note|warning|tip|example|copyright|follow us|share|tags?|filed under|by|step \d+|q\d*|a\d*|usage|see also|c|p\.?s\.?|\d+)$", re.I)


def h1_of(page):
    hs = [h for h in page.by_tag("h1") if h.tlen]
    hs = [h for h in hs if h.reg >= 0.5] or hs
    if len(hs) > 1:                                                         # "BOOK NOW" can be an h1 too: take the one the page title repeats
        t = page.parser.css_first("title")
        t = set(re.findall(r"\w{3,}", t.text().lower())) if t else set()
        hs.sort(key=lambda h: -len(t & set(re.findall(r"\w{3,}", h.text().lower()))))
    return hs[0].text()[:300].rstrip("¶# ") if hs else ""


def title_of(page):
    m = page.parser.css_first('meta[property="og:title"]')
    t = page.parser.css_first("title")
    return clean((t.text() if t else "") or (m.attributes.get("content") if m else "") or h1_of(page))[:300]


def meta(page, *names):
    for n in names:
        m = page.parser.css_first(f'meta[property="{n}"]') or page.parser.css_first(f'meta[name="{n}"]')
        v = clean(m.attributes.get("content") or "") if m else ""
        if v:
            return v
    return ""


def pairs(page, table_pairs):
    """Label and value pairs on the page, in page order -> [(label, value, link)]"""
    out = [(t.pos, x) for t, ps in table_pairs if t.reg >= 0.5 for x in ps]
    for d in page.by_tag("dl"):
        if d.reg < 0.5:
            continue
        lab = None
        for k in d.iter():
            if k.tag == "dt":
                lab = clean(k.text()).rstrip(":").strip()
            elif k.tag == "dd" and lab:
                out.append((k.pos, (lab, k.text()[:5000], None)))
                lab = None
    taken = [(t.pos, t.end) for t, _ in table_pairs] + [(d.pos, d.end) for d in page.by_tag("dl")]
    for n in page.nodes:
        if n.reg < 0.5 or n.tag not in ("p", "li", "div", "span", "td", "h4", "h5", "h6", "strong", "b") or not 3 < n.tlen < 400 or any(a <= n.pos <= b for a, b in taken):
            continue
        ks = n.els()
        if any(k.tag in ("p", "li", "div", "ul", "ol", "table", "dl", "h1", "h2", "h3", "h4") for k in ks):
            blocks = [k for k in ks if k.tlen]                              # <div><div>Label</div><div>Value</div></div>
            if len(blocks) == 2 and 2 < blocks[0].tlen <= 40 and blocks[1].tlen <= 300 and blocks[0].text().endswith(":"):
                out.append((n.pos, (blocks[0].text().rstrip(": "), blocks[1].text(), None)))
                taken.append((n.pos, n.end))
            continue
        for line in re.split(r"\s*\n\s*", _lines(n)):
            m = LABEL.match(clean(line))
            if m and not NOLABEL.match(m.group(1)) and len(m.group(1).split()) <= 5 and len(line) < 400:
                out.append((n.pos, (m.group(1), clean(m.group(2)), None)))
                taken.append((n.pos, n.end))
    out.sort(key=lambda x: x[0])
    return [x for _, x in out]


def _lines(n):
    s = []
    for k in n.iter():
        if k.tag == "br":
            s.append("\n")
        s += [x for x in k.kids if isinstance(x, str)] if k.tag != "br" else []
    if "\n" not in s:
        return n.text()
    out, st = [], [n]
    while st:
        k = st.pop()
        if isinstance(k, str):
            out.append(re.sub(r"\s+", " ", k))
        elif k.tag == "br":
            out.append("\n")
        else:
            st.extend(reversed(k.kids))
    return "".join(out)


def detail(page, table_pairs):
    ps = pairs(page, table_pairs)
    names = [snake(a) for a, _, _ in ps]
    if len(set(names)) < 3 or len(set(names)) < 0.6 * len(names):
        return None                                                         # the same labels again and again = a list, not one thing
    row, h = {}, h1_of(page)
    if h:
        row["title"] = h
    for n, (_, v, link) in zip(names, ps):
        if n and n not in row and clean(str(v or "")):
            row[n] = v
            if link and kind_of([str(v)]) not in ("email", "phone", "url"):
                row[n + "_url"] = link
    if len(row) < 4:
        return None
    if len(row) > 60:
        return None
    rows, cols, notes = tidy([row])
    return Cand("labels and values", rows, cols, h, single=True, notes=notes)


def article(page):
    import trafilatura
    try:
        d = trafilatura.bare_extraction(page.html, url=page.url or None, with_metadata=True, include_comments=False)
    except Exception:  # noqa: BLE001
        d = None
    text = clean_lines(getattr(d, "text", "") or "") if d else ""
    if len(text) < 200:
        paras = [n.text() for n in page.nodes if n.tag in ("p", "li", "pre", "blockquote", "h2", "h3") and n.reg >= 0.5 and n.llen < 0.6 * max(1, n.tlen)]
        text2 = "\n".join(p for p in paras if p)
        text = text2 if len(text2) > len(text) else text
    key = lambda s: re.sub(r"\W+", "", s).lower()                             # noqa: E731
    seen = key(page.main_text())
    if len(seen) < 80:
        around = key(" ".join(k for n in page.nodes if n.reg < 0.5 for k in n.kids if isinstance(k, str)))
        text = "\n".join(x for x in text.split("\n") if len(x) >= 80 and key(x) not in around)
    else:                                          # the reader library also takes menus and cookie notices when a page has little text
        text = "\n".join(x for x in text.split("\n") if key(x) in seen or len(x) > 200 and key(x[:60]) in seen)
    if len(text) < 80:
        text = page.main_text()                                              # what stands on the page, without the lines
    if len(text) < 80:
        return None
    named = (getattr(d, "title", None) or "") if d else ""
    if key(named) not in key(title_of(page) + meta(page, "og:title")):       # the library took a heading of a form for the title
        named = ""
    row = {"title": h1_of(page) or named or title_of(page), "date": getattr(d, "date", None) if d and stated_date(page) else None,
           "organisation": (getattr(d, "sitename", None) if d else None) or meta(page, "og:site_name"), "summary": meta(page, "og:description", "description") or (getattr(d, "description", None) if d else None), "text": text[:200_000]}
    rows, cols, _ = tidy([row])
    return Cand("page text", rows, cols, row["title"], single=True)


def stated_date(page):
    """A date is only given when the page states one (metadata, <time>, JSON-LD), never when a library guessed it"""
    return bool(meta(page, "article:published_time", "date", "datePublished", "og:published_time", "publish-date", "DC.date.issued", "article:modified_time") or
                re.search(r'"date(Published|Modified|Created)"', page.html) or page.by_tag("time"))


def clean_lines(s):
    return "\n".join(x for x in map(clean, s.split("\n")) if x)


def prose(page):
    """Characters of running text: long pieces that are not links"""
    return sum(n.tlen for n in page.nodes if n.tag in ("p", "li", "blockquote", "pre", "dd") and n.reg >= 0.5 and n.tlen >= 80 and n.llen < 0.5 * n.tlen
               and not any(k.tag in ("p", "li", "blockquote", "pre", "dd", "table") for k in n.els()))
