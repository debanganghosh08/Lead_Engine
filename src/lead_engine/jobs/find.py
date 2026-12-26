"""Company website or board address -> its live jobs.

Order: a board address given directly; a board we already know that links its jobs to this site; board addresses in the home page and
the careers pages; the same systems on the company's own careers host; JobPosting data on the site itself; else the careers link.
"""
import json
import re
import time
import urllib.parse

from selectolax.lexbor import LexborHTMLParser

from ..fetch.client import Fetcher
from ..fetch.guard import host_of, on_never_list, owner_domain
from ..frontier.visit import home_url, quick_links
from .ats import FEED, MAX_BODY, MB, METHOD, NAMES, PAGE, TWO_STEP, _date, _join, _t, own_site, parse, step_two
from .check import PacedLedger
from .recognise import READABLE, boards_in, looks_like, system_of_page
from .store import Store

PAGES = 9                               # most pages of the company's own site we look at before giving up
DETAILS = 25                            # most job pages we open when a site carries its jobs only as JobPosting data
CAREER = re.compile(r"\bcareers?\b|\bjobs?\b|join (?:us|our team|the team)|work (?:with|at|for) |vacanc|we(?:'|’)?re hiring|\bhiring\b|open(?:ings?| positions| roles)|current openings|"
                    r"life at |karriere|stellen|emploi|recrut", re.I)
CAREER_PATH = re.compile(r"career|/jobs?(?:[/?.-]|$)|join-?us|join-our|work-with|vacanc|hiring|openings?|open-(?:roles|positions)|opportunit|karriere|life-at", re.I)
NOT_CAREER = re.compile(r"\.(?:pdf|docx?|zip|jpe?g|png)(?:$|\?)|/(?:blog|news|press|tag|category|product|solutions?)/|job-?(?:scheduling|management|costing)|privacy", re.I)
DETAIL_PATH = re.compile(r"/(?:jobs?|careers?|openings?|positions?|vacanc(?:y|ies)|opportunit(?:y|ies)|roles?)/[^/?#]*[a-z0-9][^/?#]{5,}", re.I)


class Result(dict):
    """ats, board, board_url, method, checked_at, state, company, jobs, notes, careers_url, looked_at."""


async def read_board(f, ats, slug, store=None, must_name=None):
    """One live read of one board -> (state, jobs, company, note, feed address, http status, time read). Saved like the bulk run does.
    `must_name`: a domain the feed itself has to mention; without it the board is not proven to be this company's, and nothing is returned."""
    url, kind = FEED[ats](slug), "home" if ats in TWO_STEP else "feed"
    jobs, company, note, state, first, feed_url, status, at0 = [], None, None, "unclear", True, url, None, None
    if store:
        store.seed([(ats, slug, None, PAGE[ats](slug), url, "found on the company's own site")])
    for _ in range(41):
        r = await f.get(url, kind=kind, max_body=MAX_BODY.get(ats, 2 * MB), headers={"Accept": "application/json, application/xml;q=0.9, */*;q=0.5"})
        status = r.status if first else status
        if kind == "home" and r.ok:
            u = step_two(ats, slug, r)
            if not u:
                note = "its careers page names no feed"
                break
            url, kind = u, "feed"
            continue
        p, at = parse(ats, slug, r), r.at or time.time()
        at0 = at0 or at
        if p.state == "gone" and first:
            state, note = "gone", p.note
            if store:
                store.gone(ats, slug, r.status, p.note, at)
            break
        if p.state not in ("open", "empty"):
            note = p.note if first else f"a later page was not read ({p.note}): the list is not complete"
            if store and first:
                store.miss(ats, slug, r.status, p.note, at)
            break
        if must_name and first and not re.search(r"(?<![\w-])" + re.escape(must_name) + r"(?![\w-])", r.text, re.I):
            return "unproven", [], p.company, f"its feed never names {must_name}", r.final_url, r.status, at
        feed_url = r.final_url if first else feed_url
        jobs += [dict(j, read_at=at, source_url=r.final_url) for j in p.jobs]
        company, state = company or p.company, "open" if jobs else "empty"
        note = "the answer was cut at our size limit: the list is not complete" if p.truncated else note
        if store:
            store.save(ats, slug, r.status, p.jobs, at, r.final_url, METHOD[ats], company=p.company, site=own_site(p.jobs), more=bool(p.next_url), first=first, truncated=p.truncated)
        first = False
        if not p.next_url:
            break
        url = p.next_url
    return state, jobs, company, note, feed_url, status, at0


# --- JobPosting data on the site itself ---------------------------------------------------------------------------------
def _walk(o):
    if isinstance(o, list):
        for x in o:
            yield from _walk(x)
    elif isinstance(o, dict):
        t = o.get("@type")
        if t == "JobPosting" or isinstance(t, list) and "JobPosting" in t:
            yield o
        else:
            for v in o.values():
                if isinstance(v, (dict, list)):
                    yield from _walk(v)


def _one(x):
    return x[0] if isinstance(x, list) and x else x


def postings(html, url):
    """schema.org JobPosting blocks of one page as job rows."""
    out = []
    for m in re.finditer(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", html, re.S | re.I):
        try:
            data = json.loads(m[1].strip().strip(";"), strict=False)
        except ValueError:
            continue
        for p in _walk(data):
            places = p.get("jobLocation") or []
            ads = [l.get("address") for l in (places if isinstance(places, list) else [places]) if isinstance(l, dict)]
            ads = [a if isinstance(a, dict) else {"addressLocality": a} for a in ads if a]
            land = lambda a: a.get("addressCountry", {}).get("name") if isinstance(a.get("addressCountry"), dict) else _one(a.get("addressCountry"))  # noqa: E731
            loc = _join(*(_join(_one(a.get("addressLocality")), _one(a.get("addressRegion")), land(a)) for a in ads), sep="; ")
            ident = p.get("identifier")
            u = _one(p.get("url")) if isinstance(_one(p.get("url")), str) else url
            title = _t(p.get("title") or p.get("name"))
            if title:
                out.append(dict(id=(ident.get("value") if isinstance(ident, dict) else ident) or u + "#" + title, title=title, location=_t(loc, 500),
                                city=_t(_one(ads[0].get("addressLocality"))) if ads else None, country=_t(land(ads[0])) if ads else None, countries=[land(a) for a in ads],
                                url=urllib.parse.urljoin(url, u), posted_at=_date(p.get("datePosted")), remote=1 if "TELECOMMUTE" in str(p.get("jobLocationType")) else None))
    return out


# --- the search -----------------------------------------------------------------------------------------------------------
def career_links(links, domain, seen):
    """Links that look like the way to the jobs, best first. Other hosts are fine when the text says careers."""
    best = {}
    for u, text in links:
        k = u.split("#")[0].rstrip("/")
        if k in seen or on_never_list(u) or NOT_CAREER.search(u):
            continue
        p = urllib.parse.urlsplit(u)
        mine = owner_domain(p.hostname or "") == domain
        s = (3 if len(text) < 45 and CAREER.search(text) else 0) + (2 if CAREER_PATH.search(p.path) else 0) + (2 if re.match(r"(careers?|jobs?|join|work)\.", p.hostname or "") else 0)
        s += (0 if mine else -1.5) - 0.2 * p.path.count("/") - len(p.query) / 200
        if re.search(r"open|current|all jobs|search jobs|view|see|explore|find", text, re.I) and s > 2:
            s += 1
        if s > 1.4 and s > best.get(k, (0,))[0]:
            best[k] = (s, u)
    return [u for _, u in sorted(best.values(), key=lambda x: -x[0])]


def choose(found, domain):
    """[(system, board, score)] best first. found: {(ats, slug): [times, seen on a careers page]}"""
    rank = [(a, s, 3 * looks_like(s, domain) + 2 * careers + min(n, 10) / 10 + (0.5 if a in READABLE else 0)) for (a, s), (n, careers) in found.items()]
    rank.sort(key=lambda x: -x[2])
    return rank


async def find_jobs(url, run=None, say=print, fetcher=None):
    url = url.strip()
    run = run or "jobs-find-" + time.strftime("%Y%m%d")
    f = fetcher or Fetcher(run, 4, ledger=PacedLedger(run))
    if fetcher:
        return await _find(f, url, say)
    async with f:
        return await _find(f, url, say)


async def _find(f, url, say):
    store, res = Store(), Result(ats=None, board=None, board_url=None, method=None, checked_at=None, state="unclear", company=None, jobs=[], notes="", careers_url=None, looked_at=[])
    home = home_url(url) if not boards_in(url) else url
    domain = owner_domain(host_of(home))
    tried, maybe = set(), []

    async def use(ats, slug, how, must_name=None):
        """Read this board; True when it settles the question."""
        if (ats, slug.lower()) in tried:
            return False
        tried.add((ats, slug.lower()))
        name = NAMES.get(ats, ats)
        if ats not in READABLE:
            if not res["ats"]:
                page = slug if "://" in slug else f"https://{slug}" if "." in slug else {"smartrecruiters": f"https://careers.smartrecruiters.com/{slug}", "rippling": f"https://ats.rippling.com/{slug}",
                        "jobvite": f"https://jobs.jobvite.com/{slug}", "gem": f"https://jobs.gem.com/{slug}", "polymer": f"https://jobs.polymer.co/{slug}", "join": f"https://join.com/companies/{slug}"}.get(ats)
                res.update(ats=ats, board=slug, board_url=page, notes=f"{how}: the jobs are on {name}, which we do not read (closed to us, refusing, or no public list). See them here: {page or res['careers_url']}")
            return False
        say(f"  {name} board '{slug}' ({how}): reading it")
        state, jobs, company, note, feed, status, at = await read_board(f, ats, slug, store, must_name)
        if state in ("open", "empty"):
            res.update(ats=ats, board=slug, board_url=PAGE[ats](slug), method=METHOD[ats], checked_at=at, state=state, company=company, jobs=jobs, feed_url=feed,
                       notes=note or ("" if jobs else f"The {name} board is live and lists no open jobs right now."))
            return True
        if state == "unproven":
            maybe.append(f"{name} board '{slug}' has the same name, but {note}, so it is not counted as theirs: {PAGE[ats](slug)}")
        elif not res["ats"]:
            res.update(ats=ats, board=slug, board_url=PAGE[ats](slug), notes=f"{how}: {name} board '{slug}' gave no job list ({note}).")
        return False

    for ats, slug, _ in boards_in(url):                                        # 1. the address is a board
        if await use(ats, slug, "the address itself"):
            return res
    if res["ats"]:
        return res
    for ats, slug in store.db.execute("SELECT ats, slug FROM board WHERE site=? AND state='open' ORDER BY jobs_open DESC LIMIT 2", (domain,)).fetchall():
        if await use(ats, slug, "this board links its jobs to the company's site"):        # 2. known from the bulk run
            return res

    queue, seen, found, own_host, ld, listing, refused = [(home, False)], set(), {}, [], [], [], []
    guessed = False
    while queue and len(res["looked_at"]) < PAGES:                                         # 3. home page, then careers pages
        u, careers = queue.pop(0)
        if u.rstrip("/") in seen:
            continue
        seen.add(u.rstrip("/"))
        r = await f.get(u, max_body=3 * MB)
        res["looked_at"].append({"url": u, "answer": r.outcome, "status": r.status})
        if r.outcome in ("dead_dns", "refused:dead_dns", "conn:ClientConnectorError", "refused:robots_unreachable") and u == home:
            h = host_of(u)
            queue.append((u.replace(h, h[4:] if h.startswith("www.") else "www." + h, 1), False))
            continue
        for a, s, _ in boards_in(r.final_url or ""):                                       # a redirect straight to the board
            found[a, s] = [5, True]
        if not r.ok or not r.body:
            refused.append(f"{u}: {r.outcome}" + (f" {r.status}" if r.status and str(r.status) not in r.outcome else ""))
            if u == home and r.outcome.startswith("refused") and r.outcome not in ("refused:http_403", "refused:http_401"):    # the whole site says no
                break
        else:
            seen.add((r.final_url or u).rstrip("/"))
            if u == home:
                domain = owner_domain(host_of(r.final_url)) or domain                      # the company moved to a new name
            for a, s, n in boards_in(r.text):
                k = found.setdefault((a, s), [0, False])
                k[0] += n
                k[1] |= careers
            sysm = system_of_page(r.text, r.final_url) if careers or host_of(r.final_url) != host_of(home) else None
            if sysm and sysm not in own_host:
                own_host.append(sysm)
            links = quick_links(r.text, r.final_url)
            if careers:
                res["careers_url"] = res["careers_url"] or r.final_url
                ld += postings(r.text, r.final_url)
                listing += [x for x, _ in links if DETAIL_PATH.search(urllib.parse.urlsplit(x).path) and x.rstrip("/") not in seen and not NOT_CAREER.search(x)]
            queue += [(x, True) for x in career_links(links, domain, seen)[:4]]
            say(f"  {r.final_url}: {len(r.body) // 1024} KB, boards seen: {', '.join(f'{a} {s}' for a, s in list(found)[:4]) or 'none'}")
        if found and (careers or not queue):                                               # a careers page named a board: try it now
            for a, s, score in choose(found, domain)[:3]:
                if a in READABLE and await use(a, s, "linked from " + (r.final_url or u)):
                    return res
        if not queue and not guessed and not res["careers_url"]:
            guessed, base = True, f"https://{host_of(home) if not r.ok else host_of(r.final_url)}"
            queue += [(base + p, True) for p in ("/careers", "/jobs") if (base + p) not in seen]
    for a, h in own_host:                                                                  # 4. the system behind the company's own careers host
        if a in ("teamtailor", "recruitee") and await use(a, h, "runs on the company's own careers host"):
            return res
    for a, s, _ in choose(found, domain)[:3]:
        if await use(a, s, "linked from the company's site"):
            return res
    details = []                                                                           # 5. JobPosting data on the site itself
    for i, x in enumerate(dict.fromkeys(listing)):
        if ld and not details and i == 0 and len(ld) > 1 or i >= DETAILS or (i >= 2 and not details):
            break
        r = await f.get(x, max_body=2 * MB)
        res["looked_at"].append({"url": x, "answer": r.outcome, "status": r.status})
        details += postings(r.text, r.final_url) if r.ok else []
        if r.outcome.startswith("refused"):
            break
    rows = {j["url"] + j["title"]: dict(j, read_at=time.time(), source_url=j["url"] if j in details else res["careers_url"]) for j in ld + details}
    if rows:
        res.update(ats=None, state="open", method="job data (schema.org JobPosting) on the company's own site", checked_at=time.time(), jobs=list(rows.values()), board_url=res["careers_url"],
                   notes=f"Read from {len(rows)} job pages; the site links about {len(set(listing))}." if len(set(listing)) > len(rows) else "")
        return res
    if not res["ats"]:                                                                     # 6. a listed board of the same name, if its own feed names this site
        label = domain.split(".")[0]
        same = store.db.execute("SELECT ats, slug FROM board WHERE (lower(slug)=? OR replace(lower(company),' ','')=?) AND state<>'gone' ORDER BY jobs_open DESC LIMIT 3", (label, label)).fetchall()
        for a, s in same:
            if a in READABLE and await use(a, s, f"a listed board with the same name, and its feed names {domain}", domain):
                return res
    if not res["notes"]:
        if own_host:
            a, h = own_host[0]
            res.update(ats=a, board=h, board_url=res["careers_url"], notes=f"The careers page runs on {NAMES.get(a, a)}, which we do not read. See the jobs here: {res['careers_url']}")
        elif res["careers_url"]:
            res["notes"] = f"Careers page found, but no machine-readable job list on it: {res['careers_url']}"
        elif refused and len(refused) == len(res["looked_at"]):
            res["notes"] = "The site gave no page we may read: " + "; ".join(refused[:3])
        else:
            res["notes"] = "No careers page was found from the home page."
    if maybe:
        res["notes"] += " " + " ".join(maybe)
    return res


async def show(url, run=None, say=print):
    from .api import table_of
    t0 = time.time()
    res = await find_jobs(url, run, say)
    t = table_of(res, url)
    say(f"\n{t['title']}  ({t['method']}, {time.time() - t0:.0f}s, {len(res['looked_at'])} pages of the site read)")
    for r in t["rows"][:25]:
        say(f"  {'IN ' if r['in_india'] == 'yes' else '   '}{r['title'][:70]:70}  {(r['location'] or '')[:45]:45}  {(r['posted'] or '')[:10]}  {r['job_url']}")
    if len(t["rows"]) > 25:
        say(f"  ... and {len(t['rows']) - 25} more")
    if t["notes"]:
        say("  " + t["notes"])
    return res
