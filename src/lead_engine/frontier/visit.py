"""Visit a list of companies' own sites: home page first, then the best contact / about / careers / services pages."""
import asyncio
import json
import re
import time
import urllib.parse
from concurrent.futures import ProcessPoolExecutor

from selectolax.lexbor import LexborHTMLParser

from ..extract.contacts import pick_links
from ..fetch.guard import host_of, on_never_list, owner_domain
from .crawl import Crawl, install_ctrl_c

WANT = ("contact", "about", "careers", "services")


def home_url(u):
    u = u.strip()
    u = u if "://" in u else "http://" + u
    p = urllib.parse.urlsplit(u)
    path = p.path if p.path not in ("", "/") and not re.search(r"utm_|index\.(html?|php|aspx?)$", p.path + p.query) else "/"
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), "/" if len(path) > 60 else path or "/", "", ""))


def quick_links(html, url):
    t = LexborHTMLParser(html)
    b = t.css_first("base[href]")
    base = urllib.parse.urljoin(url, b.attributes.get("href") or "") if b else url
    out = []
    for a in t.css("a[href]")[:3000]:
        h = (a.attributes.get("href") or "").strip()
        if h[:1] == "#" or h[:5].lower() in ("javas", "mailt", "tel:+", "data:", "whats", "sms:+") or h[:4].lower() in ("tel:", "sms:"):
            continue
        try:
            full = urllib.parse.urljoin(base, h).split("#")[0]
        except ValueError:
            continue
        if full.startswith("http"):
            out.append((full, re.sub(r"\s+", " ", a.text(separator=" ") or a.attributes.get("title") or "").strip()[:160]))
    for f in t.css("frame[src]")[:3]:
        out.append((urllib.parse.urljoin(base, f.attributes.get("src") or ""), "home frame"))
    return out


class CompanyVisitor:
    """ref = the company key (its own domain). A redirect to somebody else's domain is noted, not followed further."""

    def __init__(self, want=WANT):
        self.want = want

    def on_page(self, r, row):
        ref, out = row["ref"], []
        if row["kind"] == "home":
            if r.outcome in ("dead_dns", "refused:dead_dns", "conn:ClientConnectorError", "refused:robots_unreachable") and row["depth"] == 0:
                h = host_of(row["url"])                                    # one honest second address: with or without www
                other = h[4:] if h.startswith("www.") else "www." + h
                u = urllib.parse.urlsplit(row["url"])
                out.append((urllib.parse.urlunsplit((u.scheme, other, "/", "", "")), "home", row["prio"], 1, row["url"], ref))
            if r.ok and r.ctype in ("text/html", "application/xhtml+xml", "") and r.body:
                own = owner_domain(host_of(r.final_url))
                links = quick_links(r.text, r.final_url)
                for i, (k, u) in enumerate(sorted(pick_links(links, own, self.want).items(), key=lambda x: self.want.index(x[0]))):
                    if u.rstrip("/") != r.final_url.rstrip("/") and not on_never_list(u):
                        out.append((u, k, row["prio"] - 0.1 * (i + 1), 1, r.final_url, ref))
        return out


def seed_rows(companies):
    for i, c in enumerate(companies):
        yield home_url(c["website"]), "home", 1000 - i * 1e-4, 0, None, c["key"]


READY = """SELECT c.key, c.l0 FROM company c WHERE NOT EXISTS(SELECT 1 FROM lead l WHERE l.key=c.key)
  AND EXISTS(SELECT 1 FROM url u WHERE u.ref=c.key) AND NOT EXISTS(SELECT 1 FROM url u WHERE u.ref=c.key AND u.state='queued') LIMIT ?"""


async def _read_ready(c, pool, scorer, limit=64):
    """Companies whose pages are all in -> records, while the crawl goes on. Returns how many were read."""
    from ..extract.enrich import build
    rows = c.db.execute(READY, (limit,)).fetchall()
    if not rows:
        return 0
    jobs = []
    for key, l0 in rows:
        pages = c.db.execute("SELECT url, final_url, kind, at, ctype, body FROM page WHERE ref=? AND body IS NOT NULL", (key,)).fetchall()
        outcomes = dict(c.db.execute("SELECT outcome, count(*) FROM url WHERE ref=? GROUP BY 1", (key,)).fetchall())
        jobs.append((json.loads(l0), pages, outcomes))
    loop = asyncio.get_running_loop()
    recs = await asyncio.gather(*(loop.run_in_executor(pool, build, j) for j in jobs), return_exceptions=True)
    out = []
    for (key, _), rec in zip(rows, recs):
        if isinstance(rec, BaseException):
            rec = {"key": key, "name": key, "level": "L0", "why_level": f"could not read its pages: {rec!r}"[:300], "phones": [], "emails": [], "social": {}}
        rec = scorer(rec) if scorer else rec
        out.append((key, rec["level"], json.dumps(rec, ensure_ascii=False), time.time()))
    c.db.execute("BEGIN IMMEDIATE")
    c.db.executemany("INSERT OR REPLACE INTO lead VALUES(?,?,?,?)", out)
    c.db.execute("COMMIT")
    return len(out)


async def visit(run, companies, minutes=None, max_pages=None, per_site=5, parallel=None, want=WANT, scorer=None, read_live=True, workers=3, say=print, **kw):
    """Crawl the companies' sites and turn each into a record as soon as its pages are in (table `lead`)."""
    from ..extract.enrich import SCHEMA as LEAD
    c = Crawl(run, CompanyVisitor(want), per_site=per_site, parallel=parallel, say=say, **kw)
    c.db.executescript("CREATE TABLE IF NOT EXISTS company(key TEXT PRIMARY KEY, l0 TEXT);" + LEAD + ";CREATE INDEX IF NOT EXISTS url_ref ON url(ref, state);")
    c.db.execute("BEGIN IMMEDIATE")
    c.db.executemany("INSERT OR IGNORE INTO company VALUES(?,?)", [(x["key"], json.dumps(x, ensure_ascii=False)) for x in companies])
    c.db.execute("COMMIT")
    c.add(seed_rows(companies))
    install_ctrl_c(c)
    pool = ProcessPoolExecutor(workers) if read_live else None

    async def reader():
        while True:
            await asyncio.sleep(2)
            while await _read_ready(c, pool, scorer) >= 64:
                pass

    task = asyncio.create_task(reader()) if read_live else None
    try:
        why = await c.go(max_pages=max_pages, minutes=minutes)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            while await _read_ready(c, pool, scorer):
                pass
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
    say(f"crawl stopped: {why}; {c.pages} pages saved")
    return c
