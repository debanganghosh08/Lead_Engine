"""One small reader per job-board system: where its public feed is, and how one answer becomes clean rows.

Only the listed fields are kept. Descriptions, recruiter names and mailbox addresses in the feeds are dropped here.
What each endpoint answered when it was tried, and its robots.txt, is in lab/sources/jobs.md.
"""
import html
import json
import re
import time
import urllib.parse
from collections import Counter
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime

from ..fetch.guard import host_of, owner_domain
from .india import india_rule

NAMES = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workable": "Workable", "personio": "Personio", "teamtailor": "Teamtailor",
         "recruitee": "Recruitee", "zoho": "Zoho Recruit", "workday": "Workday", "smartrecruiters": "SmartRecruiters", "keka": "Keka", "freshteam": "Freshteam",
         "darwinbox": "Darwinbox", "bamboohr": "BambooHR", "breezy": "Breezy", "icims": "iCIMS", "jobvite": "Jobvite", "successfactors": "SAP SuccessFactors",
         "oracle": "Oracle Recruiting", "eightfold": "Eightfold", "phenom": "Phenom", "pinpoint": "Pinpoint", "rippling": "Rippling", "peoplestrong": "PeopleStrong",
         "trakstar": "Trakstar", "jazzhr": "JazzHR", "taleo": "Oracle Taleo", "zwayam": "Zwayam", "turbohire": "TurboHire", "ripplehire": "RippleHire",
         "skillate": "Skillate", "dover": "Dover", "gem": "Gem", "join": "JOIN", "avature": "Avature", "instahyre": "Instahyre", "wellfound": "Wellfound",
         "greythr": "greytHR", "cutshort": "Cutshort", "notion": "Notion page", "polymer": "Polymer", "comeet": "Comeet", "ultipro": "UKG", "adp": "ADP", "paylocity": "Paylocity"}


@dataclass
class Parsed:
    state: str                       # open | empty | gone | unclear
    jobs: list = field(default_factory=list)
    company: str | None = None
    note: str | None = None
    truncated: bool = False
    next_url: str | None = None


def q(slug):
    return urllib.parse.quote(slug, safe="")


def _eu(slug, host, eu_host):
    """Boards kept in the European data region have their own hosts; we write them "eu:<name>"."""
    return (eu_host, q(slug[3:])) if slug.startswith("eu:") else (host, q(slug))


def _tenant(slug, domain):
    """A tenant name, or (with a dot) the company's own careers host that the same system serves."""
    return slug if "." in slug else f"{slug}.{domain}"


FEED = {
    "greenhouse": lambda s: "https://{}/v1/boards/{}/jobs".format(*_eu(s, "boards-api.greenhouse.io", "boards-api.greenhouse.io")),    # one feed host for both regions
    "lever": lambda s: "https://{}/v0/postings/{}?mode=json&limit=".format(*_eu(s, "api.lever.co", "api.eu.lever.co")) + str(LEVER_PAGE),
    "ashby": lambda s: f"https://api.ashbyhq.com/posting-api/job-board/{q(s)}",
    "workable": lambda s: f"https://apply.workable.com/api/v1/widget/accounts/{q(s)}",
    "personio": lambda s: f"https://{s}/search.json",                       # slug = host: the same tenant name can live on .de or .com
    "teamtailor": lambda s: f"https://{_tenant(s, 'teamtailor.com')}/jobs.json",
    "recruitee": lambda s: f"https://{_tenant(s, 'recruitee.com')}/api/offers/",
    "zoho": lambda s: f"https://{s}/jobs/Careers/rss",
    "keka": lambda s: f"https://{s}/careers",                               # step one: this page names the portal id the feed needs
}
TWO_STEP = {"keka"}
PAGE = {
    "greenhouse": lambda s: "https://{}/{}".format(*_eu(s, "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io")),
    "lever": lambda s: "https://{}/{}".format(*_eu(s, "jobs.lever.co", "jobs.eu.lever.co")),
    "ashby": lambda s: f"https://jobs.ashbyhq.com/{q(s)}",
    "workable": lambda s: f"https://apply.workable.com/{q(s)}/",
    "personio": lambda s: f"https://{s}/",
    "teamtailor": lambda s: f"https://{_tenant(s, 'teamtailor.com')}/jobs",
    "recruitee": lambda s: f"https://{_tenant(s, 'recruitee.com')}/",
    "zoho": lambda s: f"https://{s}/jobs/Careers",
    "keka": lambda s: f"https://{s}/careers",
}
LEVER_PAGE = 100
METHOD = {"greenhouse": "Greenhouse public job board feed", "lever": "Lever public postings feed", "ashby": "Ashby public job board feed",
          "workable": "Workable public widget feed", "personio": "Personio public job list (search.json)", "teamtailor": "Teamtailor public jobs.json feed",
          "recruitee": "Recruitee public offers feed", "zoho": "Zoho Recruit public RSS feed", "keka": "Keka public careers feed"}
MB = 1 << 20
# Most bytes (unzipped) we take from one answer. Texts squeeze about 7:1 on the wire; a longer list is cut and marked as a lower bound.
MAX_BODY = {"greenhouse": 12 * MB, "lever": 6 * MB, "ashby": 6 * MB, "workable": 4 * MB, "personio": 2 * MB, "teamtailor": 4 * MB, "recruitee": 4 * MB, "zoho": MB,
            "keka": 4 * MB}
ATS_SITES = {"greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "personio.de", "personio.com", "teamtailor.com", "recruitee.com", "zohorecruit.com",
             "zohorecruit.in", "myworkdayjobs.com", "smartrecruiters.com", "keka.com"}


# --- small helpers ---------------------------------------------------------------------------------------------------
def _t(v, n=300):
    """One clean line of text or None."""
    if isinstance(v, (list, tuple)):
        v = ", ".join(str(x) for x in v if x)
    v = re.sub(r"\s+", " ", html.unescape(str(v))).strip() if v not in (None, "", [], {}) else ""
    return v[:n] or None


def _join(*parts, sep=", "):
    return sep.join(dict.fromkeys(str(p).strip() for p in parts if p and str(p).strip())) or None


def _remote(*flags, text=""):
    for f in flags:
        if f is True or (isinstance(f, str) and f.lower() in ("remote", "fully", "fully_remote", "fully remote", "telecommute")):
            return 1
    if re.search(r"\bremote\b|work from home|\bwfh\b", text or "", re.I):
        return 1
    return 0 if any(f is False or isinstance(f, str) and f for f in flags) else None


def _date(v):
    """The source's own date as ISO text, so that dates of all systems sort together. A text we cannot read stays as it is."""
    if isinstance(v, (int, float)) and v > 1e11:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(v / 1000))
    v = _t(v, 40)
    if not v or re.match(r"\d{4}-\d\d-\d\d(T|$)", v):
        return v
    m = re.fullmatch(r"(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d) UTC", v)          # Recruitee
    if m:
        return f"{m[1]}T{m[2]}Z"
    try:
        return parsedate_to_datetime(v).isoformat()                       # Zoho's feed: Fri, 04 Dec 2026 12:00:00 PST
    except (ValueError, TypeError):
        return v


def _objects(text, key):
    """Complete objects of a cut JSON list. `key` = name of the list, or None for a top-level list."""
    m = re.search(r'"%s"\s*:\s*\[' % key, text) if key else re.match(r"\s*\[", text)
    out, i, dec = [], m.end() if m else len(text), json.JSONDecoder()
    while i < len(text):
        while i < len(text) and text[i] in " \r\n\t,":
            i += 1
        try:
            o, i = dec.raw_decode(text, i)
        except ValueError:
            break
        out.append(o)
    return out


def _load(r, key):
    """-> (the list, the whole document or None, truncated). ValueError when the answer is not the shape this feed has."""
    if r.truncated:
        return _objects(r.text, key), None, True
    d = json.loads(r.text)
    x = d.get(key) if key and isinstance(d, dict) else d
    if not isinstance(x, list):
        raise ValueError(f"no list '{key}' in the answer")
    return [o for o in x if isinstance(o, dict)], d if isinstance(d, dict) else None, False


# --- one reader per system: (reply, slug) -> rows, company, truncated, next url ----------------------------------------
def greenhouse(r, slug):
    xs, _, cut = _load(r, "jobs")
    rows = [dict(id=x["id"], title=_t(x.get("title")), location=_t((x.get("location") or {}).get("name"), 500), url=x.get("absolute_url"),
                 posted_at=_date(x.get("first_published")), updated_at=_date(x.get("updated_at")), remote=_remote(text=(x.get("location") or {}).get("name")),
                 department=None) for x in xs]
    return rows, next((_t(x.get("company_name")) for x in xs if x.get("company_name")), None), cut, None


def lever(r, slug):
    xs, _, cut = _load(r, None)
    rows = []
    for x in xs:
        c = x.get("categories") or {}
        loc = _join(c.get("location"), *(c.get("allLocations") or []), sep="; ")
        rows.append(dict(id=x["id"], title=_t(x.get("text")), location=_t(loc, 500), country=_t(x.get("country")), countries=[x.get("country")],
                         url=x.get("hostedUrl"), posted_at=_date(x.get("createdAt")), remote=_remote(x.get("workplaceType"), text=loc),
                         department=_t(_join(c.get("department"), c.get("team"), sep=" / "))))
    nxt = None
    if len(xs) >= LEVER_PAGE or cut:
        skip = int((re.search(r"[?&]skip=(\d+)", r.url) or [0, 0])[1])
        nxt = f"{FEED['lever'](slug)}&skip={skip + len(xs)}" if xs else None
    return rows, None, cut and not nxt, nxt


def _shown_elsewhere(shown, a):
    """d-Matrix shows "Santa Clara" and has Bangalore in the postal address of the same job: the shown place counts, the address is not used."""
    return bool(a.get("addressLocality") and shown and india_rule("", [a.get("addressCountry")]) and not india_rule(shown) and not re.search(r"remote|anywhere|multiple|hybrid", shown, re.I))


def ashby(r, slug):
    xs, _, cut = _load(r, "jobs")
    rows = []
    for x in xs:
        if x.get("isListed") is False:
            continue
        a = ((x.get("address") or {}).get("postalAddress")) or {}
        more = x.get("secondaryLocations") or []
        sub = [((s.get("address") or {}).get("postalAddress") or s.get("address") or {}) for s in more if isinstance(s, dict)]
        loc = _join(x.get("location"), *(s.get("location") for s in more if isinstance(s, dict)), sep="; ")
        if _shown_elsewhere(_t(x.get("location")), a):
            a = {}
        rows.append(dict(id=x["id"], title=_t(x.get("title")), location=_t(loc, 500), city=_t(a.get("addressLocality")), country=_t(a.get("addressCountry")),
                         countries=[a.get("addressCountry"), *(s.get("addressCountry") for s in sub if isinstance(s, dict))], url=x.get("jobUrl"),
                         posted_at=_date(x.get("publishedAt")), remote=_remote(x.get("isRemote"), x.get("workplaceType"), text=loc), department=_t(x.get("department"))))
    return rows, None, cut, None


def workable(r, slug):
    xs, d, cut = _load(r, "jobs")
    rows = []
    for x in xs:
        ls = [l for l in x.get("locations") or [] if isinstance(l, dict)]
        loc = _join(*(_join(l.get("city"), l.get("region"), l.get("country")) for l in ls), sep="; ") or _join(x.get("city"), x.get("state"), x.get("country"))
        rows.append(dict(id=x.get("shortcode") or x["url"], title=_t(x.get("title")), location=_t(loc, 500), city=_t(x.get("city")), country=_t(x.get("country")),
                         countries=[x.get("country"), *(l.get("countryCode") or l.get("country") for l in ls)], url=x.get("url"),
                         posted_at=_date(x.get("published_on") or x.get("created_at")), remote=_remote(x.get("telecommuting"), text=loc), department=_t(x.get("department"))))
    return rows, _t((d or {}).get("name")), cut, None


def personio(r, slug):
    xs, _, cut = _load(r, None)
    rows = [dict(id=x["id"], title=_t(x.get("name")), location=_t(_join(*(x.get("offices") or [x.get("office")]), sep="; "), 500),
                 url=f"https://{slug}/job/{x['id']}", remote=_remote(text=str(x.get("offices") or x.get("office") or "")), department=_t(x.get("department"))) for x in xs]
    return rows, None, cut, None


def teamtailor(r, slug):
    xs, d, cut = _load(r, "items")
    rows = []
    for x in xs:
        p = x.get("_jobposting") or {}
        places = p.get("jobLocation") or []
        ads = [(l.get("address") or {}) for l in (places if isinstance(places, list) else [places]) if isinstance(l, dict)]
        ads = [a for a in ads if isinstance(a, dict)]
        loc = _join(*(_join(a.get("addressLocality"), a.get("addressRegion"), a.get("addressCountry")) for a in ads), sep="; ")
        rows.append(dict(id=(p.get("identifier") or {}).get("value") or x["id"], title=_t(x.get("title")), location=_t(loc, 500),
                         city=_t(ads[0].get("addressLocality")) if ads else None, country=_t(ads[0].get("addressCountry")) if ads else None,
                         countries=[a.get("addressCountry") for a in ads], url=x.get("url"), posted_at=_date(x.get("date_published") or p.get("datePosted")),
                         remote=_remote(p.get("jobLocationType"), text=loc or "")))
    nxt = (d or {}).get("next_url")
    return rows, _t((d or {}).get("title")), cut, nxt if isinstance(nxt, str) and nxt.startswith("http") else None


def recruitee(r, slug):
    xs, _, cut = _load(r, "offers")
    rows = []
    for x in xs:
        if x.get("status", "published") != "published":
            continue
        ls = [l for l in x.get("locations") or [] if isinstance(l, dict)]
        loc = _join(x.get("location"), *(_join(l.get("city"), l.get("state"), l.get("country")) for l in ls), sep="; ")
        rows.append(dict(id=x["id"], title=_t(x.get("title")), location=_t(loc, 500), city=_t(x.get("city")), country=_t(x.get("country_code") or x.get("country")),
                         countries=[x.get("country_code") or x.get("country"), *(l.get("country_code") for l in ls)], url=x.get("careers_url"),
                         posted_at=_date(x.get("published_at") or x.get("created_at")), updated_at=_date(x.get("updated_at")),
                         remote=_remote(x.get("remote"), text=loc), department=_t(x.get("department"))))
    return rows, next((_t(x.get("company_name")) for x in xs if x.get("company_name")), None), cut, None


def keka(r, slug):
    xs, _, cut = _load(r, None)
    rows = []
    for x in xs:
        ls = [l for l in x.get("jobLocations") or [] if isinstance(l, dict)]
        loc = _join(*(_join(l.get("name"), l.get("city"), l.get("state"), l.get("countryName")) for l in ls), sep="; ")
        rows.append(dict(id=x["id"], title=_t(x.get("title")), location=_t(loc, 500), city=_t(ls[0].get("city")) if ls else None,
                         country=_t(ls[0].get("countryName") or ls[0].get("countryCode")) if ls else None, countries=[l.get("countryCode") or l.get("countryName") for l in ls],
                         url=f"https://{slug}/careers/jobdetails/{x['id']}", posted_at=_date(x.get("publishedOn")), remote=_remote(text=loc), department=_t(x.get("departmentName"))))
    return rows, None, cut, None


def step_two(ats, slug, r):
    """The feed address named by the board's own page, or None."""
    m = re.search(r"/ats/documents/([0-9a-f]{8}-[0-9a-f-]{27})/", r.text) if ats == "keka" and r.ok else None
    return f"https://{slug}/careers/api/embedjobs/default/active/{m[1]}" if m else None


def zoho(r, slug):
    t = r.text
    if "joblist has been removed" in t[:200]:
        raise ValueError("the company has switched this feed off")
    if "<rss" not in t[:500] or "<channel" not in t[:2000]:
        raise ValueError("not an RSS feed")
    rows = []
    for it in re.findall(r"<item>(.*?)</item>", t, re.S):
        g = lambda tag: re.sub(r"^<!\[CDATA\[|\]\]>$", "", (re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", it, re.S) or ["", ""])[1].strip())  # noqa: B023, E731
        m = re.search(r"Location:\s*(.*?)\s*<br", html.unescape(g("description")), re.S)
        link = html.unescape(g("link")).split("?source=")[0]
        rows.append(dict(id=g("guid") or link, title=_t(html.unescape(g("title"))), location=_t(m[1], 500) if m else None, url=link, posted_at=_date(g("pubDate")),
                         remote=_remote(text=m[1] if m else "")))
    c = re.search(r"<channel>\s*<title>(.*?)</title>", t, re.S)
    return rows, _t(re.sub(r"\s*-\s*Careers\s*$", "", html.unescape(c[1]))) if c else None, r.truncated, None


READ = {f.__name__: f for f in (greenhouse, lever, ashby, workable, personio, teamtailor, recruitee, zoho, keka)}
SOFT_404 = re.compile(r"/src/404\.css|<title>\s*(?:404|page not found|not found)", re.I)


def parse(ats, slug, r):
    """One Fetcher reply -> Parsed. "empty" needs the feed's normal shape with zero jobs; anything odd is "unclear"."""
    if r.outcome == "http_error" and r.status in (404, 410):
        return Parsed("gone", note=f"http {r.status}")
    if not r.ok:
        return Parsed("unclear", note=r.outcome if r.outcome != "http_error" else f"http {r.status}")
    if SOFT_404.search(r.text[:4000]):
        return Parsed("gone", note="the system's own not-found page")
    try:
        rows, company, cut, nxt = READ[ats](r, slug)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        return Parsed("unclear", note=f"unexpected answer ({r.ctype}): {type(e).__name__} {str(e)[:80]}")
    rows = [x for x in rows if x["title"]]
    if cut and not rows:
        return Parsed("unclear", note="answer cut before the first job")
    return Parsed("open" if rows else "empty", rows, company, None, cut, nxt)


def own_site(jobs):
    """The company's own domain, when the feed itself links its jobs there. Never derived from the board name."""
    c = Counter(owner_domain(host_of(j.get("url") or "")) for j in jobs)
    for d, _ in c.most_common(1):
        if d and not any(d == a or d.endswith("." + a) for a in ATS_SITES):
            return d
    return None
