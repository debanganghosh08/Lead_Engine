"""Check the listed job boards: every board gets one clear answer or an honest "not checked". Resumable.

The board names come from two lists (see lab/sources/jobs.md for credit and licence). Each board is written to data/jobs.sqlite
before its address counts as done, so stopping at any moment loses nothing.
"""
import csv
import hashlib
import re
import time

from ..config import GAP_MARGIN, HOME
from ..fetch.client import Fetcher
from ..fetch.guard import host_of, site_of
from ..fetch.ledger import Ledger
from ..frontier.crawl import Crawl, install_ctrl_c
from .ats import ATS_SITES, FEED, MAX_BODY, MB, METHOD, PAGE, TWO_STEP, own_site, parse, step_two
from .store import Store

LISTS = HOME.parent / "Content_System" / "research" / "lead_engine_2026-12-26" / "tools" / "boards"
DIRECTORY, CC = "ats_directory_ccby4 (LastRound AI, CC BY 4.0)", "names seen in Common Crawl CC-MAIN-2026-51"

# Seconds between two request starts, slower than the engine's 1.05 s so that a shared host is never near its own limit.
FLOOR = {"greenhouse.io": 1.2, "lever.co": 1.5, "ashbyhq.com": 1.5, "workable.com": 1.8, "personio.de": 1.5, "personio.com": 1.5, "teamtailor.com": 1.5,
         "recruitee.com": 2.0, "zohorecruit.com": 2.5, "zohorecruit.in": 2.5, "keka.com": 1.5}
FIRST = {"greenhouse": "stripe", "lever": "palantir", "ashby": "0x", "workable": "huggingface", "recruitee": "12build", "teamtailor": "4subsea"}    # known good: asked first
NOT_A_BOARD = {"llms.txt", "robots.txt", "sitemap.xml", "favicon.ico", "embed", "assets", "api", "static", "www", "app", "help", "docs", "support"}
VENDOR_HOST = NOT_A_BOARD | {"cdn", "login", "developers", "documentation", "blog", "status", "resources", "academy", "mcp", "accounts", "recruit", "demo"}
HOST_SLUGS = {"keka", "zoho", "darwinbox", "freshteam"}      # here the vendor's own pages sit beside its customers' hosts
STEP_BACK = 0.6                         # seconds; more than two of the ledger's 0.25 s looks
CLOSED_DAY = 20 * 3600                  # a host that refused in this time is not asked again by a new run


class PacedLedger(Ledger):
    """The shared ledger with a slower pace for the shared job-board hosts. It can only slow down, never speed up.
    A site that refused any of our job runs in the last 20 hours stays closed here too, whatever this run is called. Only a
    company site's 5xx is not carried over: that is a fault on their side, and the next lookup may ask again.
    `bulk`: this run steps back for a moment after each of its requests, so that a person's single lookup gets the next turn."""

    def __init__(self, run, *a, bulk=False, **kw):
        super().__init__(run, *a, **kw)
        self.bulk, self.ended = bulk, {}
        since = self.clock() - CLOSED_DAY
        for site, reason in self.db.execute("SELECT site, reason FROM parked WHERE at>? AND (run LIKE 'boards-%' OR run LIKE 'jobs-%')", (since,)).fetchall():
            if site in ATS_SITES or site in ("darwinbox.in", "freshteam.com") or not reason.startswith("http_5"):
                self.parked_sites.setdefault(site, reason)

    def _wait(self, r, site, delay, now):
        w = super()._wait(r, site, delay, now)
        if self.bulk and r:
            free = max(r[0], min(self.ended.get(site, 0), now))              # when anybody could have asked: pace over and our last answer in
            w = max(w, min(w, 60) + STEP_BACK if r[0] > now else free + STEP_BACK - now)
        return w

    def end(self, rid, site, *a, **kw):
        super().end(rid, site, *a, **kw)
        self.ended[site] = self.clock()

    def start(self, site, url, kind, delay, timeout, parallel):
        return super().start(site, url, kind, max(delay, FLOOR.get(site, 0) - GAP_MARGIN), timeout, parallel)


def boards():
    """Every known board name once: (ats, slug, company, lead)."""
    seen = {}

    def put(ats, slug, company, lead):
        slug = slug.strip()
        vendor = "." in slug and ats in HOST_SLUGS and slug.lower().split(".")[0] in VENDOR_HOST      # www.keka.com is the vendor, not a customer
        if slug and slug.lower() not in NOT_A_BOARD and not vendor and (ats, slug.lower()) not in seen:
            seen[ats, slug.lower()] = (ats, slug, company, lead)

    with open(LISTS / "ats_directory_ccby4.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            put(r["ats_vendor"], r["board_slug"], r["company_name"].strip() or None, DIRECTORY)

    def lines(name):
        return (LISTS / f"cc_{name}.txt").read_text("utf-8").split()

    for ats, name in (("greenhouse", "gh_job-boards"), ("ashby", "ashby"), ("workable", "workable")):
        for s in lines(name):
            put(ats, s, None, CC)
    for ats in ("teamtailor", "recruitee"):
        for h in lines(ats):
            put(ats, h.split(".")[0], None, CC)
    tenants = set()
    for tld in ("de", "com"):
        for h in lines(f"personio_{tld}"):
            t = h.split(".")[0]
            if t not in tenants:                                # the same tenant on both endings is one board
                tenants.add(t)
                put("personio", h, None, CC)
    for z in ("zoho_in", "zoho_com"):
        for h in lines(z):
            put("zoho", h, None, CC)
    for ats in ("workday", "darwinbox", "keka", "freshteam"):
        for h in lines(ats):
            put(ats, h, None, CC)
    return list(seen.values())


# Known boards we do not ask, with the reason that goes into the table. See lab/sources/jobs.md.
LEFT_OUT = {"workday": "robots.txt answered 429 on 26 Dec 2026: closed for this run", "darwinbox": "robots.txt answered with a Cloudflare challenge on 26 Dec 2026: closed for this run",
            "freshteam": "no public feed verified: robots.txt closes the JSON feed; job pages answered 'not found'"}


class BoardHandler:
    """ref = "<ats> <slug>"."""

    def __init__(self, store, say=print):
        self.store, self.say, self.n = store, say, {}

    def site_limit(self, site):
        return 0

    def request(self, row):
        ref = row[5] if isinstance(row, tuple) else row["ref"]
        return {"max_body": MAX_BODY.get(ref.split(" ", 1)[0], 2 * MB), "headers": {"Accept": "application/json, application/xml;q=0.9, */*;q=0.5"}}

    def on_page(self, r, row):
        ats, slug = row["ref"].split(" ", 1)
        if row["kind"] == "home" and r.ok:                       # a board whose page names the feed address
            u = step_two(ats, slug, r)
            if u:
                return [(u, "feed", 3, row["depth"] + 1, row["url"], row["ref"])]
            self.store.miss(ats, slug, r.status, "its careers page names no feed", r.at)
            return ()
        first = row["kind"] in ("feed", "home")
        p = parse(ats, slug, r)
        at = r.at or time.time()
        self.n[p.state] = self.n.get(p.state, 0) + 1
        if p.state == "gone" and first:
            self.store.gone(ats, slug, r.status, p.note, at)
        elif p.state in ("open", "empty"):
            nxt = p.next_url if p.next_url and row["depth"] < 40 and site_of(host_of(p.next_url)) == site_of(host_of(r.final_url)) else None
            self.store.save(ats, slug, r.status, p.jobs, at, r.final_url or row["url"], METHOD[ats], company=p.company, site=own_site(p.jobs),
                            more=bool(nxt), first=first, truncated=p.truncated or bool(p.next_url and not nxt))
            if nxt:
                return [(nxt, "feed_page", 3, row["depth"] + 1, row["url"], row["ref"])]
        elif first:
            self.store.miss(ats, slug, r.status, p.note, at)
        else:                                                    # a later page failed: what we have is a lower bound
            self.store.db.execute("UPDATE board SET complete=0, note=? WHERE ats=? AND slug=?", (f"later page not read ({p.note}): counts are a lower bound", ats, slug))
        return ()


def _prio(ats, slug):
    """A fixed shuffle, so a run cut short is still a fair sample; one known-good board goes first."""
    return 2.0 if FIRST.get(ats) == slug else int(hashlib.sha1(f"{ats} {slug}".encode()).hexdigest()[:8], 16) / 2**32


async def check_boards(ats=None, limit=None, minutes=None, run=None, parallel=12, max_age_h=20, say=print):
    """Ask every board that has no clear answer from the last `max_age_h` hours. The same `run` name resumes."""
    if isinstance(ats, str):
        ats = [a.strip() for a in re.split(r"[ ,]+", ats) if a.strip()]
    run = run or "boards-" + time.strftime("%Y%m%d") + ("-" + "-".join(ats) if ats else "") + (f"-first{limit}" if limit else "")
    store, now = Store(), time.time()
    everything = boards()
    store.seed([(a, s, c, PAGE[a](s) if a in PAGE else f"https://{s}/", FEED[a](s) if a in FEED else None, lead) for a, s, c, lead in everything])
    for a, why in LEFT_OUT.items():
        store.db.execute("UPDATE board SET note=? WHERE ats=? AND checked_at IS NULL", (why, a))
    fresh = set(store.db.execute("SELECT ats, slug FROM board WHERE checked_at>? AND note IS NOT 'more pages to read'", (now - max_age_h * 3600,)))
    ledger = PacedLedger(run, bulk=True)
    closed = dict(ledger.db.execute("SELECT site, reason FROM parked WHERE at>? AND run LIKE 'boards-%' OR at>? AND run LIKE 'jobs-%'", (now - CLOSED_DAY, now - CLOSED_DAY)))
    todo, per = [], {}
    for a, s, _, _ in sorted(everything, key=lambda b: -_prio(b[0], b[1])):
        if a not in FEED or (ats and a not in ats) or (a, s) in fresh or (limit and per.get(a, 0) >= limit):
            continue
        u = FEED[a](s)
        if site_of(host_of(u)) in closed:
            store.db.execute("UPDATE board SET note=? WHERE ats=? AND slug=? AND checked_at IS NULL AND tried_at IS NULL AND note='not asked yet'",
                             (f"{site_of(host_of(u))} refused today ({closed[site_of(host_of(u))]}): not asked", a, s))
            continue
        per[a] = per.get(a, 0) + 1
        todo.append((u, "home" if a in TWO_STEP else "feed", _prio(a, s), 0, None, f"{a} {s}"))
    handler = BoardHandler(store, say)
    crawl = Crawl(run, handler, parallel=parallel, fetcher=Fetcher(run, parallel, ledger=ledger), save_body=False, say=say, step_secs=30)
    new = crawl.add(todo)
    say(f"run {run}: {len(everything)} boards known, {len(todo)} to ask ({new} new in the queue): " + ", ".join(f"{k} {v}" for k, v in sorted(per.items())))
    install_ctrl_c(crawl)
    why = await crawl.go(minutes=minutes)
    for site, reason in ledger.parked_sites.items():             # boards stranded behind a refusal say so
        for (ref,) in crawl.db.execute("SELECT ref FROM url WHERE site=? AND outcome='site parked'", (site,)).fetchall():
            a, s = ref.split(" ", 1)
            store.db.execute("UPDATE board SET note=? WHERE ats=? AND slug=? AND checked_at IS NULL", (f"{site} refused ({reason}): not asked", a, s))
    say(f"stopped: {why}. answers this run: {handler.n}. parked: {ledger.parked_sites or 'none'}")
    return crawl, handler
