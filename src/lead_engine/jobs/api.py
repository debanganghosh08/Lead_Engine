"""What the app and the command line call."""
import time

from ..fetch.guard import host_of
from .find import find_jobs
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


async def jobs_for(url, run, say=print):
    """Any company website or board address -> its live jobs as a plain table."""
    return table_of(await find_jobs(url, run, say), url)
