"""Any public address -> clean rows with a source for each, or a plain reason why not. No AI model.

Order (first good one wins, and the site's last winner is tried first): a feeds, sitemaps, CSV, JSON - b JSON-LD, microdata - c data embedded in
the page - d tables - e repeated blocks - f labels and values - g PDF, Word, Excel - h page text - i why not.

`extract_page(reply)` is pure: bytes in, Result out. `scrape(url, fetcher)` adds fetching, next pages and the site memory.
"""
import difflib
import json
import re
import sqlite3
import time
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..config import DATA
from ..fetch.guard import host_of, on_never_list, site_of
from . import data, docs, place
from .blocks import GOTO, blocks, build, headlines, runs
from .contacts import _loads, read
from .detail import article, detail, h1_of, pairs as label_pairs, prose, title_of
from .dom import MENU, Page, clean
from .rows import HEAD, Cand, rate, snake, tidy, tokens
from .tables import tables

ORDER = ("feed", "sitemap", "csv", "xml", "json", "JSON-LD", "microdata", "data in the page", "table", "repeated blocks", "headlines", "labels", "business", "pdf", "word", "excel", "page text")
WORDS = {"feed": "news feed (RSS, Atom or JSON Feed)", "sitemap": "the site's own list of pages (sitemap)", "sitemap index": "list of sitemaps", "csv file": "CSV file", "xml list": "list in an XML file",
         "json answer": "JSON answer", "data in the page": "data the page carries for its own scripts", "table": "table on the page", "repeated blocks": "list found in the page layout",
         "headlines": "headlines and links on the page", "labels and values": "labels and values on the page", "business contact": "contact details on the company's page", "page text": "text of the page"}
MB = 1024 * 1024


@dataclass
class Result:
    rows: list = field(default_factory=list)
    columns: list = field(default_factory=list)
    method: str = ""
    title: str = ""
    pages: list = field(default_factory=list)        # addresses read
    notes: list = field(default_factory=list)
    tried: list = field(default_factory=list)        # one line per step that was looked at
    recipe: dict | None = None
    single: bool = False
    next_url: str | None = None
    feed_url: str | None = None

    @property
    def ok(self):
        return bool(self.rows)

    @property
    def how(self):
        return plain(self.method)


def plain(m):
    if m in WORDS:
        return WORDS[m]
    if m.startswith(("JSON-LD", "microdata")):
        return f"structured data in the page ({m})"
    return m


def request_kind(url):
    """Documents need another request kind (the fetcher skips binary types for pages) and more room."""
    p = urllib.parse.urlsplit(url).path
    if re.search(r"\.(pdf|docx?|xlsx?|xlsm|csv|tsv|json|geojson|xml|rss|atom|gz|ods)$", p, re.I):
        return "file", 25 * MB
    return "page", 8 * MB


# --- i. why not ---------------------------------------------------------------------------------------------------------
WHY = {"robots": "the site's robots.txt does not allow this address", "robots_closed": "the site's robots.txt answered with an error or a block, so the whole site counts as closed for this run",
       "robots_unreachable": "the site's robots.txt could not be read, so the site counts as closed for this run", "parked": "the site refused an earlier request in this run and is left alone",
       "challenge": "the site shows an anti-bot check; we do not go around it", "never_list": "this site is on the never-fetch list (its terms or a login stand in the way)",
       "private_address": "this address is private or local, not on the public internet", "bad_scheme": "only http and https addresses can be read", "bad_url": "this is not a complete web address",
       "credentials_in_url": "addresses with a user name or password in them are not read", "too_many_redirects": "the address keeps redirecting", "redirect_loop": "the address redirects to itself",
       "http_401": "the page needs a login (401)", "http_403": "the site refused this request (403)", "http_407": "the page needs a login (407)", "http_429": "the site asked us to slow down (429); it is left alone for this run",
       "http_503": "the site is not serving us now (503); it is left alone for this run", "http_451": "not available for legal reasons (451)", "dead_dns": "this web address does not exist (no DNS entry)",
       "dns_timeout": "the name server gave no answer", "timeout": "the site did not answer in time", "tls": "the site's security certificate is not valid", "skipped_type": "this address is a file type we do not read (image, video, archive or program)"}


def why_not(r):
    o = r.outcome.removeprefix("refused:")
    if o == "http_error":
        return f"the page does not exist ({r.status})" if r.status in (404, 410) else f"the site answered with an error ({r.status})"
    if o in WHY:
        return WHY[o]
    if o.startswith("conn:"):
        return "the connection to the site failed"
    if o.startswith("http_"):
        return f"the site refused this request ({o[5:]})"
    if r.status:
        return f"the site answered with an error ({r.status})"
    return f"no answer ({r.outcome})"


def asks_login(page):
    """The page itself is a login form (a small login box in the menu does not count)"""
    return any(n.reg >= 0.5 and n.a.get("type", "").lower() == "password" for n in page.by_tag("input")) or \
        page.main_len < 600 and bool(re.search(r"/(log-?in|sign-?in|logon)(\.\w+)?/?$", urllib.parse.urlsplit(page.url).path, re.I))


GONE = re.compile(r"^\W*(?:error\W*)?404\b|\b(?:error 404|404 (?:error|not found|page)|page (?:was |is |could |can )?(?:not |n.t )(?:be )?found|page (?:does not|doesn.t|no longer) exists?)\b|page (?:you.{3,40})(?:does not|doesn.t|no longer) exist", re.I)


def is_gone(page):
    """"404 Page not found", sent as if it were a normal page"""
    return page.main_len < 700 and bool(GONE.search(h1_of(page) or "") or GONE.search(title_of(page)) or GONE.search(page.main_text()[:120]))


def questions(c):
    """A list of questions and answers says which is which"""
    if len(c.rows) < 3 or "question" in c.columns:
        return
    for q in c.columns:
        vs = [str(r.get(q) or "").strip() for r in c.rows]
        if sum(v.endswith("?") for v in vs) >= 0.8 * len(vs):
            a = next((k for k in c.columns if k != q and k not in ("section", "url", "image") and sum(len(str(r.get(k) or "")) > 15 for r in c.rows) >= 0.8 * len(vs)), None)
            if a:
                new = {q: "question", a: "answer"}
                c.columns = [new.get(k, k) for k in c.columns]
                c.columns.sort(key=lambda k: {"section": 0, "question": 1, "answer": 2}.get(k, 3))
                c.rows = [{new.get(k, k): v for k, v in r.items()} for r in c.rows]
                if c.recipe and c.recipe.get("fields"):
                    c.recipe["fields"] = {new.get(k, k): v for k, v in c.recipe["fields"].items()}
            return


def nothing(page, r):
    h, low = page.html, page.html[:400_000].lower()
    if asks_login(page) and page.main_len < 1500 or re.search(r"/(log-?in|sign-?in|logon|sso|auth)([/?.]|$)", urllib.parse.urlsplit(page.url).path, re.I):
        return "this is a login page; pages behind a login are not read"
    scripts = page.parser.css("script[src]") or "<script" in low and len(h) > 40 * max(100, page.main_len)
    if page.main_len < 400 and (scripts or "enable javascript" in low or 'id="app"' in low or 'id="root"' in low):
        return "the page is empty without JavaScript: its content is loaded by scripts after the page opens, so there is nothing to read in the page itself"
    if not h.strip() or page.root.tlen < 30:
        return "the page is empty"
    return "no list, table or text worth saving was found on this page"


# --- deciding -----------------------------------------------------------------------------------------------------------
def rank(c):
    return next((i for i, k in enumerate(ORDER) if c.method.startswith(k)), len(ORDER))


def same_thing(a, b):
    x, y = set(re.findall(r"\w{2,}", (a or "").lower())), set(re.findall(r"\w{2,}", (b or "").lower()))
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.6


def choose(page, cands, singles, want=None):
    """-> (winner or None, lines about what was tried)"""
    lists = [c for c in cands if c.score > 0]
    if want:
        w = [x.lower() for x in want]
        for c in lists:
            c.score *= 1 + 0.5 * sum(any(x in k for k in c.columns) for x in w) / len(w)
    lists.sort(key=lambda c: -c.score)
    top = lists[0].score if lists else 0
    near = [c for c in lists if c.score >= 0.93 * top and rank(c) == rank(lists[0])]
    best = min((c for c in lists if c.score >= 0.7 * top), key=rank, default=None)
    if best is not None and rank(best) == rank(lists[0]):
        best = max(near, key=lambda c: (len(c.rows) >= 0.9 * len(near[0].rows), min(len(c.columns), 12), c.recipe.get("shape") == "one" if c.recipe else False))
    share = prose(page) / max(1, page.main_len)
    h1, head = h1_of(page), title_of(page)
    og = page.parser.css_first('meta[property="og:type"]')
    og = (og.attributes.get("content") or "").lower() if og else ""
    ent = next((c for c in singles if c.method.split()[-1] in ("Product", "JobPosting", "Event", "Recipe", "Course", "Book", "Movie", "App", "Place", "Dataset")
                and (same_thing(c.rows[0].get("name") or c.rows[0].get("title"), h1) or same_thing(c.rows[0].get("name") or c.rows[0].get("title"), head) or same_path(c.rows[0].get("url"), page.url))), None)
    if ent and not (best and best.cov >= 0.55 and len(best.rows) >= 8):
        return ent
    art = next((c for c in singles if c.method.endswith("Article")), None)
    story = "article" in og or (art and (same_thing(art.rows[0].get("title"), h1) or same_path(art.rows[0].get("url"), page.url)))
    if best is not None and getattr(best, "asked", False):
        return best
    if best is not None:
        prosey = best.method == "repeated blocks" and (is_prose(best) or heading_runs(best) and (story or share > 0.6))
        if prosey:
            rest = [c for c in lists if c is not best and c.score >= 0.25 and not is_prose(c) and not heading_runs(c)]
            best = max(rest, key=lambda c: c.score, default=None)
        if best is not None and (best.cov < 0.45 and share > 0.45 or story and best.cov < 0.5) and share > 0.25:
            best = None
        if best is not None and best.score < (0.15 if len(best.rows) < 5 else 0.06):
            best = None
    return best


def same_path(a, b):
    if not isinstance(a, str) or not a.startswith("http"):
        return False
    x, y = urllib.parse.urlsplit(a), urllib.parse.urlsplit(b)
    return x.path.rstrip("/") == y.path.rstrip("/") and x.path.strip("/") != ""


def is_prose(c):
    n, single, words, _ = getattr(c, "shape", (0, 9, 0, 0))
    css = str((c.recipe or {}).get("css", ""))
    if re.search(r"(?:^|[ >])p(\.[^ >]*)?$", css) and words > 200:
        return True                                                          # whole paragraphs with a link in them
    leaf = re.search(r"(?:^|> )(p|ul > li|ol > li|ul\.[^ >]* > li)$", css) and not {"url", "email", "phone", "date", "price"} & set(c.columns)
    return single < 1.6 and words > (60 if leaf else 90) or 0 < n <= 5 and words > 700     # plain paragraphs and bullet points; three long chapters are an article too


def record_facts(c):
    """Rows that are label and value pairs of one thing -> [(label, value, link)]; rows that are only a phone, a mail address and a web
    address -> the same with their kind as the label; a real list -> None"""
    rows, cols = c.rows, [k for k in c.columns if k not in ("section", "url", "image") and not k.endswith("_url")]
    if len(rows) < 3 or len(cols) > 3:
        return None
    for k in cols:
        t = [str(r.get(k) or "").rstrip(": ") for r in rows]
        if not all(t) or len(set(t)) < 0.9 * len(t) or max(map(len, t)) > 45 or sum(bool(HEAD.match(x)) for x in t) < 0.5 * len(t):
            continue
        if len({x.split()[0].lower() for x in t}) < 0.7 * len(t) or k == "title" and sum(bool(r.get("url")) for r in rows) > 0.5 * len(rows):
            continue                                                        # "Title number 1, Title number 2" or linked titles: these are things, not labels
        out = []
        for a, r in zip(t, rows):
            v = next((r[x] for x in cols if x != k and r.get(x)), None) or r.get("url")
            if v:
                out.append((a, str(v), None))
        if len(out) >= 0.7 * len(rows) and sum(len(v) for _, v, _ in out) < 90 * len(out):
            return out
    if len(rows) <= 6:
        t = [(str(r.get("title") or r.get(cols[0]) or "") if cols else str(r.get("url") or "")) for r in rows]
        kinds = [next((k for k, rx in (("email", r"\S+@\S+\.\w+"), ("website", r"(https?://|www\.)\S+"), ("phone", r"[\w ./]{0,16}:?\s*[+(\d][\d ()./+-]{7,}\d")) if re.fullmatch(rx, x.strip())), "") for x in t]
        if sum(map(bool, kinds)) >= 0.4 * len(t) and len({k for k in kinds if k}) >= 2:
            return [(k, x, None) for k, x in zip(kinds, t) if k]
    return None


def is_menu(rows):
    words = [w.strip() for r in rows for k, v in r.items() if isinstance(v, str) and k not in ("url", "image") and not k.endswith("_url") and len(v) < 600 for w in v.split(",")]
    hits = {w.lower() for w in words if MENU.match(w)}
    return len(hits) >= 3 or len(hits) == 2 and len(words) <= 24


def is_people(c, url=""):
    """A list of persons (staff, board, team): off by default"""
    k = next((x for x in ("title", "name") if x in c.columns), None)
    if sum(any(len(DEGREES.findall(str(v))) >= 3 for v in r.values()) for r in c.rows) >= 0.6 * len(c.rows):
        return True                                                          # A-C: Ann Abel, PhD, Ben Bose, MD ...
    if not k:
        return False
    t = [re.split(r"\s*[,|–(]", str(r.get(k) or ""))[0] for r in c.rows]
    jobs = sum(any(ROLES.search(str(v)[:80]) for j, v in r.items() if v and j not in ("url", "image", "section")) for r in c.rows)
    if sum(bool(ROLES.search(x)) for x in t) > 0.2 * len(t) or not (c.recipe and (PERSONS.search(str(c.recipe.get("css", ""))) or re.search(r"person|people|staff|team-?member", str(c.recipe), re.I)) or jobs >= 0.25 * len(t) or sum(bool(DEGREES.search(str(r.get(k) or ""))) for r in c.rows) >= 0.3 * len(t) or
                                                                    re.search(r"/[\w-]*(board|team|staff|people|trustees|leadership|faculty|committee)[\w-]*/?$", urllib.parse.urlsplit(url).path, re.I)):
        return False
    return sum(bool(re.fullmatch(r"(?:(?:Mr|Mrs|Ms|Dr|Prof|Sir)\.? )?[A-Z][\w.'’-]*(?: [A-Z][\w.'’-]*){1,3}(?:,? [A-Z.]{2,8})*", x)) for x in t) >= 0.7 * len(t)


DEGREES = re.compile(r", (?:Ph\.?D|M\.?D|M\.?B\.?A|M\.?Sc?i?|DPhil|FRCP|Esq|CPA|LL\.?M)\b")
ROLES = re.compile(r"\b(president|chair(man|woman|person)?|directors?|manager|secretary|treasurer|head of|officer|trustee|(co-?)?founder|CEO|CTO|CFO|professor|lecturer|partner|coordinator|administrator|(council|board|committee) member)\b", re.I)
PERSONS = re.compile(r"person|staff|(?:^|[^a-z])team|people|trustee|director(?!y|ies|ist)|speaker|faculty|author|employee", re.I)


def heading_runs(c):
    """h2 + paragraphs, again and again: that is how an article looks. A numbered list of things is not one."""
    if not c.recipe or c.recipe.get("shape") != "run" or not re.search(r"(?:^|> )(h[1-6]|p)\b[^>]*$", c.recipe.get("css", "")):
        return False
    t = [str(r.get("title") or "") for r in c.rows]
    return sum(bool(re.match(r"^\W*\d{1,3}\W", x)) for x in t) < 0.7 * len(t)


def html_cands(page, main, total, low, only=None, people=False):
    """All list candidates of an HTML page, each with the same score. `only` runs a single step (site memory)."""
    out, singles, pairs, tried, persons = [], [], [], [], []
    h1_pos = next((h.pos for h in page.by_tag("h1") if h.tlen and h.reg >= 0.5), 0)

    def step(name, f):
        if only and name != only:
            return
        t0 = time.time()
        try:
            got = f()
        except Exception as e:  # noqa: BLE001  one step that breaks on odd input must not cost the others
            tried.append(f"{name}: failed ({type(e).__name__}: {str(e)[:80]})")
            return
        whole = [c for c in got if c.method == "repeated blocks"]
        for c in got:
            bare = c.cov == -1.0
            rate(c, main, total)
            if name == "structured data" and not c.single and page.main_len < 400 and c.cov < 0.1 and len(c.rows) >= 3 and len([k for k in c.columns if k != "section"]) >= 2:
                bare = True
                c.notes.append("the page itself shows this only with JavaScript; the rows come from the structured data it carries")
            if bare and len(c.rows) >= 3:
                c.score, c.cov = 0.5, 0.0
                c.why += " (page is empty without scripts)"
            if c.method == "repeated blocks":
                n, single, words, linkshare = c.shape
                fill = sum(v not in (None, "") for r in c.rows for k, v in r.items() if k != "section") / max(1, len(c.rows) * len([k for k in c.columns if k != "section"]))
                named = sum(bool(r.get("title")) for r in c.rows) / max(1, n)
                if n < 6 and fill < 0.6 or n < 15 and (fill < 0.5 or named < 0.6) or n < 30 and fill < 0.45 or named < 0.5:   # unlike boxes are a page layout, not a list
                    c.score *= 0.05
                if {x for x in c.columns if x != "section"} <= {"title", "url", "image"} and c.last < h1_pos and sum(len(r.get("title") or "") for r in c.rows) < 30 * n:
                    c.score *= 0.1                                           # short links above the page's heading: a menu without the name
                c.score *= (0.45 + 0.55 * min(1, fill / 0.6)) * (1 - 0.6 * c.nested) * min(1, 0.35 + 0.22 * single)
                if c.last < h1_pos and words < 60 and linkshare > 0.5 and not {"price", "date", "phone", "email", "count", "rating"} & set(c.columns):
                    c.score *= 0.1                                           # the same, for a big drop-down menu with headings in it
                if linkshare > 0.8 and not {"price", "date", "phone", "email", "count", "rating"} & set(c.columns) and is_menu(c.rows):
                    c.score *= 0.05
                if sum(bool(GOTO.match(str(r.get("title") or "")) and re.search(r"\b(website|web ?site|new (tab|window)|details|profile|more|here)\b", str(r["title"]), re.I)) for r in c.rows) > 0.6 * len(c.rows):
                    c.score *= 0.1                                           # the buttons of the records, not the records
                if people and is_people(c, page.url):
                    c.asked = True
                    c.score = max(c.score, 0.3)
                if not people and is_people(c, page.url):
                    c.score *= 0.05
                    persons.append(c)
                    tried.append(f"left out: a list of {len(c.rows)} people (named people are off by default)")
                if len(c.rows) <= 40:                                        # Buyer: ..., City: ..., Closing date: ... is one thing with four facts, not four things
                    facts = record_facts(c)
                    if facts:
                        c.score *= 0.05
                        known = {snake(a) for a, _, _ in label_pairs(page, pairs)}
                        if sum(snake(a) in known for a, _, _ in facts) < 0.5 * len(facts):
                            pairs.append((page.by_cid[c.node][0], facts))
            if c.method == "table" and not people and "name" in c.columns and is_people(c, page.url):
                c.columns = [x for x in c.columns if x not in ("name", "name_url")]
                c.rows = [{k: v for k, v in r.items() if k in c.columns} for r in c.rows]
                c.notes = [x for x in c.notes if len(x) > 40 or not re.fullmatch(r"[A-Z][\w.'’-]+( [A-Z][\w.'’-]+){1,3}", x)] + ['left out: name (named people are off by default); ask for the column "name" to get it']
            if c.method == "headlines" and set(c.columns) <= {"title", "url", "image", "section"} and is_menu(c.rows):
                c.score *= 0.05
            if c.method == "table" and not c.head and c.even < 0.75:
                c.score *= 0.6
            if getattr(c, "reg", 1) < 0.5:
                c.score *= 0.3
            (singles if c.single else out).append(c)
        for c in whole:                                                      # the employers of the people that were left out are no list of their own
            css = str((c.recipe or {}).get("css", "")).rsplit(" > ", 1)
            if c not in persons and len(css) == 2 and set(c.columns) <= {"section", "title", "url", "image", "text", "subtitle", "summary"} and \
                    any(len(c.rows) <= 1.2 * len(d.rows) and str(d.recipe.get("css", "")).rsplit(" > ", 1)[0] == css[0] for d in persons if d.recipe):
                c.score *= 0.05
        for c in whole:                                                      # the right size of a record
            if c.many > 0.5 and any(len(d.rows) >= 1.8 * len(c.rows) and d.cov >= 0.45 * c.cov and d.many <= 0.5 and d.score > 0.3 * c.score for d in whole):
                c.score *= 0.4                                               # A: Acme, Alfa, Avon / B: Beta, Bell: the names are the records, the letters are not
            if c.halves and any(len(d.rows) <= 0.6 * len(c.rows) and d.cov >= 0.7 * c.cov and d.score > 0.3 * c.score for d in whole):
                c.score *= 0.3
        b = max(got, key=lambda c: c.score, default=None)
        tried.append(f"{name}: " + (f"{b.why}; score {b.score:.2f}" if b else "nothing") + f" ({time.time() - t0:.2f}s)")

    def tab():
        cs, ps = tables(page)
        pairs.extend(ps)
        return cs

    step("structured data", lambda: data.ld(page) + data.micro(page))
    step("data in the page", lambda: data.embedded(page, low))
    step("table", tab)
    step("repeated blocks", lambda: blocks(page))
    step("headlines", lambda: [c for c in [headlines(page)] if c])
    return out, singles, pairs, tried


STEP = {"JSON-LD": "structured data", "microdata": "structured data", "data in the page": "data in the page", "table": "table", "repeated blocks": "repeated blocks", "headlines": "headlines"}


FACT = re.compile(r"(company_|office_|main_|head_|registered_)?(web_?site|web|e_?mail(_address)?|(tele)?phone(_number)?|tel|mobile|fax|address|location|city|town|county|country|region|post_?code|founded|established|year\w*|sectors?|"
                  r"industry|categor(y|ies)|type|\w*members(hip)?\w*|employees|status|company|organi[sz]ation|company_number|opening_hours|services|products|accreditations?|price|published|updated|date\w*)(_url|_\d)?$")
COMPANY = re.compile(r"^/?$|^/(index\.\w+|home|en|in)/?$|(contact|about|reach-?us|locate-?us)[^/]*/?$", re.I)     # the last part of the path: /about-us/our-members is a list


def has_contacts(c):
    """Branch and dealer lists carry their own phone or address in each row"""
    for k in c.columns:
        if re.match(r"(phone|email|address|location)", k):
            v = [str(r[k]) for r in c.rows if r.get(k)]
            if len(v) >= max(3, 0.6 * len(c.rows)) and len(set(v)) >= 0.7 * len(v):
                return True
    return False


def company_name(page, c):
    """What the site calls itself: structured data, site name, or the part of title or heading that looks like the web address"""
    dom = re.sub(r"\W", "", site_of(host_of(page.url)).split(".")[0]).lower()
    parts = [x.strip() for x in re.split(r"\s*[|–—•·»:]\s*|\s+-\s+", c["title"]) if x.strip()]
    like = lambda s: difflib.SequenceMatcher(None, re.sub(r"\W", "", s.lower()), dom).find_longest_match().size / max(4, len(dom))  # noqa: E731
    given = [x for x in (c["org"].get("name"), c["site_name"]) if x and not re.match(r"https?:|www\.", x)]
    given = [max((y.strip() for y in x.split("|")), key=lambda s: (round(like(s), 1), len(s))) if "|" in x else x for x in given]
    for x in given:
        if like(x) >= 0.5:
            return x
    best = max([*parts, *([h1_of(page)] if len(h1_of(page).split()) <= 8 else [])], key=lambda s: (round(like(s), 1), -len(s)), default="")
    return best if like(best) >= 0.5 else given[0] if given else parts[0] if parts else h1_of(page)


ABOUT_US = re.compile(r"(?:^|[/_-])(?:contact|about|reach|locat|find-?us|visit|our-?story|who-?we-?are|opening|hours|directions|info(?:rmation)?|company|profile|store|shop|clinic|practice|studio)[^/]*$", re.I)


def business(page, r, singles):
    """Home, contact and about pages of a company, and any other page of its site that shows how to reach it: name, phones, emails, address, opening hours, links"""
    path = urllib.parse.urlsplit(page.url).path.strip("/").lower()
    ent = next((c for c in singles if c.method.endswith("Business")), None)
    own = path in ("", "index.html", "index.php", "home", "en") or ABOUT_US.search(path)
    if not own and ent and len(ent.columns) >= 4 and same_thing(ent.rows[0].get("name"), h1_of(page)):      # a member's page in a directory is not about the directory
        own = True
    c = read(page.html, page.url)
    where, when = place.addresses(c["text"], c["region"]), place.hours(c["text"])
    if not own and not (where and c["phones"] and len(where) <= 2 and page.main_len < 6000):
        return None
    row = {"name": company_name(page, c)}
    if ent:
        row.update({k: v for k, v in ent.rows[0].items() if k in ("name", "address", "opening_hours", "price_range", "rating", "reviews", "lat", "lon")})
    row["name"] = re.sub(r"^(.{2,40}?) \1$", r"\1", row["name"] or "")       # "NFRC NFRC"
    row["phone"] = ", ".join(p["value"] for p in c["phones"][:5])
    row["email"] = ", ".join(e["value"] for e in c["emails"] if e["type"] in ("role", "brand"))[:300]
    if where:                                                               # what a visitor reads goes before what is only written for machines
        row["address"] = where[0]
        if len(where) > 1:
            row["more_addresses"] = " | ".join(where[1:])
    if when:
        row["opening_hours"] = when
    row["about"] = c["description"]
    row["website"] = "{0.scheme}://{0.netloc}/".format(urllib.parse.urlsplit(page.url))
    row.update(c["social"])
    if not (row["phone"] or row["email"] or row.get("address")):
        return None
    rows, cols, notes = tidy([row])
    lead = [k for k in ("name", "phone", "email", "address", "more_addresses", "opening_hours") if k in cols]
    b = Cand("business contact", rows, lead + [k for k in cols if k not in lead], row["name"], single=True, notes=notes)
    b.own = bool(own)
    return b


RENAME = {"score": "points", "places": "place_count"}                       # the file writer keeps these two names for its own numbers


# --- one page -----------------------------------------------------------------------------------------------------------
def extract_page(r, want=None, memory=None):
    """Reply -> Result. No network."""
    url = r.final_url or r.url
    res = Result(pages=[url])
    if not r.ok:
        res.notes, res.tried = [why_not(r)], [f"fetch: {r.outcome}"]
        return res
    body, ct = data.gunzip(r.body), r.ctype
    if not body.strip():
        res.notes = ["the site sent an empty answer"]
        return res
    path = urllib.parse.urlsplit(url).path.lower()

    def win(c, tried=()):
        for bad, good in RENAME.items():
            if bad in c.columns and good not in c.columns:
                c.columns = [good if x == bad else x for x in c.columns]
                c.rows = [{good if k == bad else k: v for k, v in x.items()} for x in c.rows]
                if c.recipe and bad in (c.recipe.get("fields") or {}):
                    c.recipe["fields"][good] = c.recipe["fields"].pop(bad)
        if c.method == "repeated blocks":
            questions(c)
        res.rows, res.columns, res.method, res.title, res.recipe, res.single = c.rows, c.columns, c.method, c.title, c.recipe, c.single
        res.notes += c.notes
        res.tried += list(tried) + [f"won: {c.method}"]
        return res

    kind = docs.sniff(body, ct, url)
    if kind:
        res.tried.append(f"file: {kind}")
        if r.truncated:
            res.notes = [f"the file is larger than our limit ({len(r.body) // MB} MB read); a cut-off {kind} file is not parsed"]
            return res
        f = {"pdf": docs.pdf, "xlsx": docs.excel, "xls": docs.excel_old, "docx": docs.word}.get(kind)
        if not f:
            res.notes = [f"this is a {kind}, which we do not read"]
            return res
        try:
            c = f(body)
        except Exception as e:  # noqa: BLE001  a damaged or password-protected file is an answer, not a crash
            res.notes = [f"the {kind} file could not be opened ({type(e).__name__})"]
            return res
        if not c or not c.rows:
            res.notes = (c.notes if c else []) or [f"no table or text was found in this {kind} file"]
            return res
        return win(c)
    head = body[:3000].lstrip(b"\xef\xbb\xbf \r\n\t").lower()
    ishtml = b"<html" in head or b"<!doctype html" in head or b"<body" in head
    if not ishtml and (head.startswith(b"<?xml") or re.match(rb"<(rss|feed|rdf:rdf|urlset|sitemapindex)\b", head) or "xml" in ct and "html" not in ct):
        c = data.feed(body, url)
        if c and c.rows:
            if r.truncated:
                c.notes.append("the file was cut at our size limit")
            return win(c)
        res.tried.append("xml: no list in it")
    if head[:1] in b"{[" and not ishtml:
        o = _loads(body.decode("utf-8-sig", "replace"))
        if o is not None:
            c = data.json_answer(o, url)
            if c and c.rows:
                return win(c)
            res.notes = ["the JSON answer holds no list"]
            return res
    if not ishtml and (ct in ("text/csv", "application/csv", "text/tab-separated-values", "application/vnd.ms-excel") or path.endswith((".csv", ".tsv")) or ct == "text/plain"):
        c = data.table_text(body, url, sure=ct != "text/plain" or path.endswith((".csv", ".tsv")))
        if c and len(c.rows) >= 2:
            return win(c)
    if not ishtml and (ct == "text/plain" or ct in ("text/markdown", "application/rtf")):
        t = r.text.strip()
        return win(Cand("plain text", [{"title": clean(t.split("\n", 1)[0])[:200], "text": t[:200_000]}], ["title", "text"], single=True)) if t else res
    if not ishtml and ct and "html" not in ct and "xml" not in ct and b"<" not in head:
        res.notes = [f"this address is a {ct} file, which we do not read"]
        return res
    page = Page(data_text(r, body), url)
    if page.base:
        page.url = urllib.parse.urljoin(url, page.base)
    return html_page(page, r, res, win, want, memory)


def data_text(r, body):
    from ..fetch.client import decode
    return r.text if body is r.body else decode(body, r.headers.get("content-type", ""))


def kind_meta(page):
    n = page.parser.css_first('meta[property="og:type"]')
    return (n.attributes.get("content") or "").lower() if n else ""


def html_page(page, r, res, win, want, memory):
    low = page.main_text().lower()
    main = tokens(low)
    total = sum(main.values())
    res.next_url, res.feed_url = next_page(page), feed_link(page)
    known = memory.get(page.url) if memory else None
    if known:
        c = again(page, known, main, total, low)
        if c:
            memory.good(known)
            res.tried.append(f"site memory: {known['step']} (version {known['version']}) worked again")
            c.title = c.title or title_of(page)
            return win(c)
        res.tried.append(f"site memory: {known['step']} (version {known['version']}) no longer fits; searching again")
    people = any(re.search(r"name|person|people|staff|team", x, re.I) for x in want or [])
    cands, singles, pairs, tried = html_cands(page, main, total, low, people=people)
    left = next((x for x in tried if x.startswith("left out: a list")), "")
    if left:
        res.notes.append(left.split(": ", 1)[1].replace("a list", "left out: a list", 1) + '; ask for the column "name" to get it')
    best = choose(page, cands, singles, want)
    path = urllib.parse.urlsplit(page.url).path
    if best is not None and not best.single and not want and best.method in ("repeated blocks", "headlines", "data in the page", "JSON-LD FAQ") and COMPANY.search(path) and \
            (len(best.rows) < 15 and best.cov < 0.5 or path.strip("/") and len(best.rows) < 40) and not has_contacts(best):
        b = business(page, r, singles)                                       # a company's own home or contact page: who they are and how to reach them
        if b and (b.rows[0].get("phone") or b.rows[0].get("email")):
            res.notes.append(f"this is a company's own page, so the row is the company; the page also shows a list of {len(best.rows)} ({', '.join(best.columns[:4])}): ask for a column to get it")
            best = b
    if is_gone(page) and (best is None or best.single or len(best.rows) < 5):
        res.tried += tried
        res.notes.append("the page says it does not exist (404), although the server sent it as a normal page")
        return res
    if asks_login(page) and page.main_len < 1200 and (best is None or len(best.rows) < 5):
        res.tried += tried
        res.notes.append(nothing(page, r))
        return res
    if best is None:
        d = detail(page, pairs)
        rich = d and len(d.columns) >= 4
        share = prose(page) / max(1, page.main_len)
        ent = next((c for c in singles if c.method.split()[-1] not in ("Business", "Article") and len(c.columns) >= 4 and same_thing(c.rows[0].get("name") or c.rows[0].get("title"), h1_of(page))), None)
        b = business(page, r, singles)
        best = ent or (d if rich and share < 0.5 and not (b and len(b.columns) > len(d.columns)) else None) or b or None
        if best is None or (best is b and share > 0.6 and not (COMPANY.search(path) and "about" not in path and b.rows[0].get("phone"))):
            art = article(page)
            if art and len(str(art.rows[0].get("text") or "")) >= 200:
                best = art
                if b and "date" not in art.columns and not re.search(r"article|blog", kind_meta(page)):
                    more = {k: v for k, v in art.rows[0].items() if k in ("title", "text")}      # the page about the business: who, how to reach them, then its text
                    b.rows[0].update(more)
                    b.columns = [k for k in b.columns if k not in more] + list(more)
                    best, d = b, None
                if d and "date" not in art.columns:                          # a member's profile: website, phone and founding year stand beside the text
                    facts = [k for k in d.columns if k not in art.columns and FACT.match(k) and len(str(d.rows[0].get(k) or "")) <= 160]
                    art.rows[0].update({k: d.rows[0][k] for k in facts})
                    art.columns = [k for k in art.columns if k != "text"] + facts + ["text"]
            elif best is None:
                best = d if d else art if art and page.main_len >= 80 else None
    elif best.single and not best.method.endswith("Article"):
        d = detail(page, pairs)
        if d:                                                                # the visible label: value pairs complete the structured record
            extra = [k for k in d.columns if k not in best.columns and k != "title"][:25]
            best.rows[0].update({k: d.rows[0][k] for k in extra})
            best.columns = best.columns + extra
    if best is None:
        res.tried += tried
        res.notes.append(nothing(page, r))
        return res
    if best.method == "table":
        others = [c for c in cands if c.method == "table" and c is not best and len(c.rows) >= 3]
        if others:
            res.notes.append("other tables on this page: " + "; ".join(f"{c.title or ', '.join(c.columns[:3])} ({len(c.rows)} rows)" for c in others[:6]))
    best.title = best.title or title_of(page)
    if r.truncated:
        res.notes.append("the page was cut at our size limit, rows may be missing")
    if memory and not best.single and best.method.split()[0] != "business":
        memory.put(page.url, best)
    res.tried += tried
    return win(best)


# --- site memory --------------------------------------------------------------------------------------------------------
def pattern(url):
    """/jobs/8239/ -> /jobs/*: pages of one kind share a recipe"""
    p = [x for x in urllib.parse.urlsplit(url).path.split("/") if x]
    out = [x if i == 0 and not re.search(r"\d{3,}", x) and len(p) > 1 or (len(p) == 1 and not re.search(r"\d", x) and x.count("-") < 3) else "*" for i, x in enumerate(p)]
    return "/" + "/".join(out)


class Memory:
    """data/recipes.sqlite: which step worked for this kind of page of this site. Old versions stay."""

    def __init__(self, path=None):
        self.db = sqlite3.connect(path or DATA / "recipes.sqlite", timeout=30, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS recipe(site TEXT, pattern TEXT, version INT, step TEXT, method TEXT, recipe TEXT, columns TEXT, filled REAL, rows INT, url TEXT, made REAL, used INT DEFAULT 0, "
                        "last_used REAL, PRIMARY KEY(site, pattern, version))")

    def key(self, url):
        return host_of(url), pattern(url)

    def get(self, url):
        r = self.db.execute("SELECT version, step, method, recipe, columns, filled, rows FROM recipe WHERE site=? AND pattern=? ORDER BY version DESC LIMIT 1", self.key(url)).fetchone()
        return r and dict(zip(("version", "step", "method", "recipe", "columns", "filled", "rows"), r), key=self.key(url), recipe=json.loads(r[3] or "{}"), columns=json.loads(r[4]))

    def put(self, url, c):
        old = self.get(url)
        step = next((v for k, v in STEP.items() if c.method.startswith(k)), None)
        if not step:
            return
        rec = json.dumps(c.recipe or {}, ensure_ascii=False)
        if old and old["step"] == step and json.dumps(old["recipe"], ensure_ascii=False) == rec:
            return
        self.db.execute("INSERT OR REPLACE INTO recipe(site,pattern,version,step,method,recipe,columns,filled,rows,url,made) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (*self.key(url), (old["version"] + 1 if old else 1), step, c.method, rec, json.dumps(c.columns), filled(c), len(c.rows), url, time.time()))

    def good(self, k):
        self.db.execute("UPDATE recipe SET used=used+1, last_used=? WHERE site=? AND pattern=? AND version=?", (time.time(), *k["key"], k["version"]))

    def close(self):
        self.db.close()


def filled(c):
    """average number of filled columns per row"""
    return sum(v not in (None, "") for r in c.rows for v in r.values()) / max(1, len(c.rows))


def again(page, known, main, total, low):
    """Use the remembered step only. None when it gives fewer than half the expected fields: then the full search runs again."""
    if known["step"] == "repeated blocks" and known["recipe"].get("css"):
        css, shape = known["recipe"]["css"], known["recipe"].get("shape", "one")
        best = None
        for cid, ms in page.by_cid.items():
            if len(ms) >= 2 and ms[0].reg >= 0.3 and page.css(cid) == css:
                recs = [[m] for m in ms if m.tlen or m.find("img")] if shape == "one" else runs(page, cid)[0]
                c = build(page, cid, shape, recs) if len(recs) >= 3 else None
                if c and (best is None or len(c.rows) > len(best.rows)):
                    best = c
        if best is None:
            return None
        rename(best, known["recipe"].get("fields") or {})
        rate(best, main, total)
        cands = [best]
    else:
        cands, singles, *_ = html_cands(page, main, total, low, only=known["step"])
        cands = [c for c in cands if c.method == known["method"]] or cands
    c = max(cands, key=lambda c: c.score, default=None)
    if not c or c.score <= 0.05 or len(set(c.columns) & set(known["columns"])) < 0.5 * len(known["columns"]) or filled(c) < 0.5 * (known["filled"] or 1):
        return None
    return c


def rename(c, names):
    """Columns keep the names of the saved recipe, so page 2 has the same columns as page 1"""
    mine, back = (c.recipe or {}).get("fields") or {}, {}
    for nm, css in names.items():
        back.setdefault(css, []).append(nm)
    todo = {}
    for col, css in mine.items():
        if back.get(css):
            todo[col] = back[css].pop(0)
    if len(set(todo.values()) | (set(c.columns) - set(todo))) != len(c.columns):
        return
    c.rows = [{todo.get(k, k): v for k, v in r.items()} for r in c.rows]
    c.columns = [todo.get(k, k) for k in c.columns]


# --- next page ----------------------------------------------------------------------------------------------------------
NEXT = re.compile(r"^\W*(next( page| »| ›| →| >)?|older( posts| entries)?|more results|›|»|→|>|>>|next\W+)\W*$", re.I)
PAGED = re.compile(r"([?&](?:page|p|pg|paged|pageno|page_no|pagenumber|pageindex|currentpage|start|offset)=|/page/|/page-|/p/)(\d+)", re.I)


def feed_link(page):
    n = page.parser.css_first('link[type="application/rss+xml"]') or page.parser.css_first('link[type="application/atom+xml"]')
    h = n.attributes.get("href") if n else None
    return urllib.parse.urljoin(page.url, h) if h else None


def next_page(page):
    here = page.url.split("#")[0]

    def ok(h):
        if not h or h.startswith(("#", "javascript:")):
            return None
        try:
            u = urllib.parse.urljoin(here, h.strip()).split("#")[0]
        except ValueError:
            return None
        return u if u.startswith("http") and u != here and site_of(host_of(u)) == site_of(host_of(here)) and not on_never_list(u) else None

    for sel in ('link[rel="next"]', 'a[rel~="next"]'):
        n = page.parser.css_first(sel)
        u = ok(n.attributes.get("href")) if n else None
        if u:
            return u
    m = PAGED.search(here)
    step = {"start", "offset"}
    now = int(m.group(2)) if m else 1
    best = None
    for a in page.by_tag("a"):
        u = ok(a.a.get("href"))
        if not u:
            continue
        t = a.text(40) or a.a.get("aria-label") or a.a.get("title") or ""
        lab = a.a.get("aria-label") or ""
        if NEXT.match(t) or NEXT.match(lab) or (re.search(r"(^|[\s_-])next([\s_-]|$)", a.a.get("class", ""), re.I) and a.tlen < 20 and PAGED.search(u)):
            if len(t) > 2 or PAGED.search(u) or NEXT.match(lab):
                return u
        x = PAGED.search(u)
        if x and not any(s in x.group(1).lower() for s in step) and int(x.group(2)) == now + 1 and (t.strip().isdigit() or not t):
            best = best or u
    return best


# --- public functions ---------------------------------------------------------------------------------------------------
def stamp(res, r):
    seen = datetime.fromtimestamp(r.at or time.time(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for x in res.rows:
        x["_source_url"], x["_seen_at"], x["_method"] = r.final_url or r.url, seen, res.method


async def scrape(url, fetcher, want=None, max_pages=1, memory=True, say=None):
    """Any address -> Result(rows, columns, method, title, pages, notes, tried). `memory`: True = data/recipes.sqlite, a Memory, or None."""
    mem = Memory() if memory is True else memory or None
    say = say or (lambda s: None)
    try:
        url = url.strip()
        url = url if "://" in url else "https://" + url
        kind, cap = request_kind(url)
        r = await fetcher.get(url, kind=kind, max_body=cap)
        if r.outcome == "skipped_type" and re.search(r"pdf|excel|spreadsheet|word|octet-stream|csv", r.ctype) and re.search(r"\.(pdf|xlsx?|docx?|csv)\b", r.headers.get("content-disposition", "") + r.final_url, re.I):
            r = await fetcher.get(url, kind="file", max_body=25 * MB)
        res = extract_page(r, want, mem)
        stamp(res, r)
        say(f"{res.how or 'nothing'}: {len(res.rows)} rows from {r.final_url or url}")
        if not res.rows and r.ok and res.feed_url and max_pages >= 1:         # the page is empty, but it names its feed
            f = await fetcher.get(res.feed_url, kind="file", max_body=5 * MB)
            x = extract_page(f, want, None)
            res.tried.append(f"linked feed {res.feed_url}: {len(x.rows)} rows")
            if x.rows:
                stamp(x, f)
                x.notes = [res.notes[0] if res.notes else "", f"the rows come from the feed this page names: {res.feed_url}"]
                x.pages, x.tried = [r.final_url, f.final_url], res.tried + x.tried
                return x
        seen, asked = {key(x) for x in res.rows}, {url, r.final_url}
        nxt, index = res.next_url if not res.single else None, res.method == "sitemap index"
        todo = [x["url"] for x in res.rows if x.get("url")] if index else []
        got = []
        while res.rows and len(res.pages) < max_pages and (nxt or todo):
            u = nxt or todo.pop(0)
            nxt = None
            if u in asked or site_of(host_of(u)) != site_of(host_of(r.final_url)):
                continue
            asked.add(u)
            k, cap = request_kind(u)
            p = await fetcher.get(u, kind=k, max_body=cap)
            x = extract_page(p, want, mem)
            if not x.rows:
                res.notes.append(f"stopped at {u}: {x.notes[0] if x.notes else 'no rows'}")
                break
            stamp(x, p)
            new = [y for y in x.rows if key(y) not in seen]
            res.pages.append(p.final_url)
            say(f"page {len(res.pages)}: {len(new)} new rows from {u}")
            if not new and not index:
                break
            seen |= {key(y) for y in new}
            if index:
                got += new
                res.columns, res.method = x.columns, x.method
                continue
            res.rows += new
            res.columns = list(dict.fromkeys(res.columns + x.columns))
            nxt = x.next_url
        if got:
            res.rows = got
        elif len(res.pages) == 1 and nxt and not res.single:
            res.notes.append(f"there are more pages (next: {nxt})")
        res.rows = [{**{c: x.get(c) for c in res.columns}, **{k: x[k] for k in ("_source_url", "_seen_at", "_method")}} for x in res.rows]
        return res
    finally:
        if mem and memory is True:
            mem.close()


def key(r):
    return tuple(str(v) for k, v in r.items() if not k.startswith("_"))[:12]


async def read_url(url, run, say=print, max_pages=1, want=None):
    """For the app and the command line. Never raises for a refused, blocked, broken or empty page: rows is [] and notes says why."""
    from ..fetch.client import Fetcher
    try:
        async with Fetcher(run, parallel=6) as f:
            say(f"Opening {url}")
            r = await scrape(url, f, want=want, max_pages=max_pages, say=say)
    except Exception as e:  # noqa: BLE001  the caller shows a reason, never a traceback
        return {"columns": [], "rows": [], "method": "", "title": "", "notes": f"This page could not be read: {type(e).__name__}: {e}"[:300]}
    notes = "; ".join(n for n in r.notes if n)
    cols = [*r.columns, "_source_url", "_seen_at", "_method"] if r.rows else []
    return {"columns": cols, "rows": r.rows, "method": r.how, "title": r.title, "notes": notes[:1].upper() + notes[1:] if notes else ""}
