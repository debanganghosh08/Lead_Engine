"""What the app and the command line call."""
import re
import time
import urllib.parse

from ..fetch.client import Fetcher
from ..fetch.guard import host_of
from .find import PacedLedger, find_jobs
from .india import india_rule, is_tech

COLUMNS = ["title", "location", "in_india", "tech", "remote", "department", "posted", "job_url", "source_url", "read_at", "method"]
YES = {1: "yes", 0: "no", True: "yes", False: "no", None: ""}


def table_of(res, url):
    name = res.get("company") or res.get("board") or host_of(url if "://" in url else "http://" + url).removeprefix("www.")
    rows = []
    for j in res["jobs"]:
        rows.append({"title": j["title"], "location": j.get("location") or "", "in_india": YES[bool(india_rule(j.get("location") or "", j.get("countries") or ()))],
                     "tech": YES[is_tech(j["title"])], "remote": YES[j.get("remote")], "department": j.get("department") or "", "posted": j.get("posted_at") or "", "job_url": j.get("url") or "",
                     "source_url": j.get("source_url") or res.get("feed_url") or "", "read_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(j.get("read_at") or res["checked_at"])),
                     "method": res["method"]})
    rows.sort(key=lambda r: r["posted"] or "", reverse=True)
    rows.sort(key=lambda r: r["in_india"] != "yes")
    india = sum(r["in_india"] == "yes" for r in rows)
    title = f"{name}: {len(rows)} live jobs" + (f", {india} in India" if rows else "")
    return {"columns": COLUMNS, "rows": rows, "method": res["method"] or "no job list read", "title": title if rows else f"{name}: live jobs", "notes": res["notes"]}


ROLE = re.compile(r"\b(?:engineer\w*|developer|programmer|architect|scientist|analyst|designer|manager|director|lead|head|officer|executive|specialist|consultant|co-?ordinator|administrator|assistant|associate|accountant|sales|representative|technician|"
                  r"operator|operative|driver|nurse|doctor|physician|dentist|teacher|lecturer|professor|researcher|writer|editor|recruiter|intern(?:ship)?s?|trainee|apprentice\w*|graduate|clerk|cashier|cook|chef|waiter|waitress|barista|bartender|cleaner|"
                  r"supervisor|strategist|planner|buyer|support|counsel|lawyer|paralegal|solicitor|surveyor|fitter|welder|mechanic|electrician|plumber|machinist|installer|worker|labou?rer|receptionist|secretary|therapist|pharmacist|fellow(?:ship)?|"
                  r"postdoc\w*|ph\.?d|chief|president|vp|producer|copywriter|marketer|advis[eo]r|agent|tutor|instructor|guard|host(?:ess)?|steward|butcher|baker|curator|librarian|\w*entwickler\w*|\w*ingenieur\w*|\w*mitarbeiter\w*|\w*leiter\w*|m/[wf]/[dx]|[wf]/m/[dx]|h/f|f/h)\b", re.I)
JOB_PATH = re.compile(r"/(?:[\w-]*(?:job|career|position|vacanc|opening|opportunit|role|stellen|karriere|recruit)[\w-]*)/[^/]+", re.I)
CAREERS = re.compile(r"job|career|vacanc|opening|position|join|work-?(?:with|for|at)|recruit|stellen|karriere|hiring", re.I)
PAGES = 5


class Kept:
    """The same fetcher for both ways of reading: a page that was already opened is not asked for again"""

    def __init__(self, f):
        self.f, self.got = f, {}

    async def get(self, url, **kw):
        if set(kw) & {"method", "json", "data"} or kw.get("kind", "page") != "page":
            return await self.f.get(url, **kw)
        if url not in self.got:
            r = await self.f.get(url, **kw)
            if not r.ok or r.truncated:
                return r
            self.got[url] = self.got[r.final_url] = r
        return self.got[url]

    def __getattr__(self, k):
        return getattr(self.f, k)


def as_jobs(x, page_url):
    """Rows of the page reader -> (job rows, how many rows are something else). Empty when the list on the page is not a list of jobs."""
    name = next((c for c in ("title", "job_title", "position", "role", "name") if c in x.columns), None) or next((c for c in x.columns if sum(bool(ROLE.search(str(r.get(c) or ""))) for r in x.rows) >= 0.5 * len(x.rows)), None)
    if not name or not x.rows or x.single and not x.method.endswith("JobPosting"):
        return [], 0
    pick = lambda r, *names: next((str(r[c]) for n in names for c in x.columns if (c == n or c.startswith(n + "_") and not c.endswith("_url")) and r.get(c)), "")  # noqa: E731
    out = []
    for r in x.rows:
        t, u = str(r.get(name) or "").strip(), r.get(name + "_url") or r.get("url") or ""
        if t and (ROLE.search(t) or JOB_PATH.search(urllib.parse.urlsplit(u).path) and u.rstrip("/") != page_url.rstrip("/")) and len(t) < 160:
            out.append({"title": t, "location": pick(r, "location", "city", "place", "office", "country"), "department": pick(r, "department", "team", "category", "section"), "posted_at": pick(r, "posted", "date"), "url": u or page_url,
                        "remote": True if re.search(r"\bremote\b", " ".join(str(v) for v in r.values() if v)[:600], re.I) else None, "source_url": r.get("_source_url") or page_url, "read_at": time.time()})
    return (out, len(x.rows) - len(out)) if len(out) >= 0.6 * len(x.rows) else ([], len(x.rows))


async def from_page(res, url, f, say):
    """No job system and no JobPosting data: read the list that a visitor sees on the careers page. -> True when it gave jobs"""
    from ..extract.ladder import scrape
    given = url if "://" in url else "https://" + url
    asked = [given] if CAREERS.search(urllib.parse.urlsplit(given).path) else []
    asked += [res["careers_url"]] if res["careers_url"] else []
    asked += [p["url"] for p in res["looked_at"] if p["answer"] == "ok" and CAREERS.search(urllib.parse.urlsplit(p["url"]).path)]
    for u in list({x.rstrip("/"): x for x in reversed(asked)}.values())[::-1][:4]:
        x = await scrape(u, f, max_pages=PAGES, memory=None)
        jobs, other = as_jobs(x, u)
        if jobs:
            say(f"  no job system found, so the page itself was read: {len(jobs)} jobs on {u}")
            more = next((n for n in x.notes if n.startswith("there are more pages")), "")
            res.update(jobs=jobs, state="open", board_url=u, checked_at=time.time(), method=f"read from the careers page itself ({x.how})",
                       notes=f"No machine-readable job list was found, so these are the jobs shown on {u}." + (f" {other} other lines on that page do not look like jobs and were left out." if other else "") + (f" {more}." if more else ""))
            return True
    return False


async def jobs_for(url, run, say=print):
    """Any company website or board address -> its live jobs as a plain table."""
    async with Fetcher(run, 4, ledger=PacedLedger(run)) as f:
        f = Kept(f)
        res = await find_jobs(url, run, say, fetcher=f)
        if not res["jobs"] and res["state"] != "empty":
            await from_page(res, url, f, say)
        return table_of(res, url)
