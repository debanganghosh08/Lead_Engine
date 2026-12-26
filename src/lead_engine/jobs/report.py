"""Counts from data/jobs.sqlite, each with the SQL that made it."""
import time

from .store import Store

DAY = "strftime('%Y-%m-%d %H:%M', {}, 'unixepoch', 'localtime')"
SQL = {
    "boards by state": "SELECT state, count(*) AS boards FROM board GROUP BY state ORDER BY boards DESC",
    "boards checked (clear answer)": "SELECT count(*) AS checked FROM board WHERE state IN ('open','empty','gone')",
    "boards by system": "SELECT ats, count(*) AS known, sum(state='open') AS open, sum(state='empty') AS empty, sum(state='gone') AS gone, sum(state='not_checked') AS not_checked,"
                        " sum(jobs_open) AS open_jobs, sum(jobs_india) AS india, sum(jobs_india_tech) AS india_tech FROM board GROUP BY ats ORDER BY open_jobs DESC",
    "why not checked": "SELECT ats, coalesce(note,'?') AS reason, count(*) AS boards FROM board WHERE state='not_checked' GROUP BY 1,2 ORDER BY 3 DESC",
    "open jobs": "SELECT count(*) AS rows, count(DISTINCT url) AS different_links FROM job WHERE closed_at IS NULL",
    "open jobs in India": "SELECT count(*) AS rows, count(DISTINCT url) AS different_links, count(DISTINCT ats||' '||slug) AS boards FROM job WHERE closed_at IS NULL AND is_india=1",
    "open tech jobs in India": "SELECT count(*) AS rows, count(DISTINCT url) AS different_links, count(DISTINCT ats||' '||slug) AS boards FROM job WHERE closed_at IS NULL AND is_india=1 AND is_tech=1",
    "India rule used": "SELECT CASE WHEN india_rule LIKE 'place:%' THEN 'a place name' ELSE india_rule END AS rule, count(*) AS jobs FROM job WHERE closed_at IS NULL AND is_india=1 GROUP BY 1 ORDER BY 2 DESC",
    "lower-bound boards": "SELECT count(*) AS boards FROM board WHERE complete=0 AND state='open'",
    "check dates": f"SELECT {DAY.format('min(checked_at)')} AS first, {DAY.format('max(checked_at)')} AS last FROM board WHERE checked_at IS NOT NULL",
}


def table(cur):
    names, rows = [c[0] for c in cur.description], cur.fetchall()
    cells = [[("" if v is None else f"{v:,}" if isinstance(v, int) else str(v)) for v in r] for r in rows]
    w = [max(len(n), *(len(r[i]) for r in cells)) if cells else len(n) for i, n in enumerate(names)]
    return "\n".join("  " + "  ".join(x.ljust(w[i]) if i == 0 else x.rjust(w[i]) for i, x in enumerate(r)) for r in [names, *cells])


def report(say=print, show_sql=False):
    s = Store()
    say(f"Job boards and jobs in data/jobs.sqlite, read {time.strftime('%Y-%m-%d %H:%M')}")
    for name, sql in SQL.items():
        say(f"\n{name}" + (f"\n  {sql}" if show_sql else "") + "\n" + table(s.db.execute(sql)))
