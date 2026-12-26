"""Builds evidence/jobs/RESULT.md from data/jobs.sqlite and data/ledger.sqlite. Run: $PY -I -X utf8 evidence/jobs/make_result.py"""
import json
import sqlite3
import time
from pathlib import Path

from lead_engine.config import DATA
from lead_engine.jobs.report import SQL

RUN = "boards-20261226"
HERE = Path(__file__).parent
jobs = sqlite3.connect(f"file:{(DATA / 'jobs.sqlite').as_posix()}?mode=ro", uri=True)
ledger = sqlite3.connect(f"file:{(DATA / 'ledger.sqlite').as_posix()}?mode=ro", uri=True)
RUNSQL = {
    "Requests and minutes of the main run": f"SELECT count(*) AS requests, round((max(t0)-min(t0))/60) AS minutes, sum(error IS NOT NULL) AS failed_requests, round(sum(bytes)/1048576.0) AS mb_unzipped FROM request WHERE run='{RUN}'",
    "Requests by host": f"SELECT site, count(*) AS requests, round(min(gap),2) AS set_gap_s, round((max(t0)-min(t0))/count(*),2) AS real_gap_s, round(avg(t1-t0),2) AS avg_answer_s, sum(error IS NOT NULL) AS failed FROM request WHERE run='{RUN}' GROUP BY site HAVING count(*)>=20 ORDER BY requests DESC",
    "Shortest time between two request starts, all runs of the engine that evening": "SELECT site, count(*) AS requests, round(min(g),2) AS shortest_gap_s, sum(g<1.0) AS under_1_s FROM (SELECT site, t0-lag(t0) OVER (PARTITION BY site ORDER BY t0) AS g FROM request WHERE site IN ('greenhouse.io','lever.co','ashbyhq.com','workable.com','personio.de','personio.com','teamtailor.com','recruitee.com','keka.com','zohorecruit.com','zohorecruit.in')) GROUP BY site ORDER BY requests DESC",
    "Hosts that refused, any job run today": "SELECT run, site, reason, datetime(at,'unixepoch','localtime') AS at FROM parked WHERE (run LIKE 'boards-%' OR run LIKE 'jobs-%') ORDER BY at",
}


def md(db, sql):
    cur = db.execute(sql)
    names = [c[0] for c in cur.description]
    fmt = lambda v: "" if v is None else f"{v:,}" if isinstance(v, int) else f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v).replace("|", "/")  # noqa: E731
    return "\n".join(["| " + " | ".join(names) + " |", "|" + "---|" * len(names), *("| " + " | ".join(map(fmt, r)) + " |" for r in cur)])


out = [f"# Job boards: result of the check of 26 December 2026\n\nWritten {time.strftime('%Y-%m-%d %H:%M')} by `evidence/jobs/make_result.py`. Every table is followed by its SQL (`data/jobs.sqlite`; request counts from `data/ledger.sqlite`).\n",
       "A board counts as **checked** only with a clear answer: `open` (the feed lists jobs), `empty` (the normal feed shape with zero jobs) or `gone` (404/410 or the system's own not-found page). Everything else is `not_checked`, with the reason.\n"]
for db, group in ((jobs, SQL), (ledger, RUNSQL)):
    for name, sql in group.items():
        out.append(f"## {name[0].upper() + name[1:]}\n\n{md(db, sql)}\n\n```sql\n{sql}\n```\n")
t = json.loads((HERE / "find_test.json").read_text("utf-8"))
out.append("## Company address -> live jobs: 15 real companies\n\nRead between 18:02 and 18:06. After later changes to the code only CRED (18:14, 15 jobs) and Notion (19:26, 174 jobs, through `lead_engine jobs`) were read again.\n\n| Company | System | Board | Jobs read | In India | What came back |\n|---|---|---|---|---|---|")
for u, d in t.items():
    out.append(f"| {u.split('//')[1]} | {d.get('system') or ''} | {d.get('board') or ''} | {d.get('jobs', 0)} | {d.get('india', 0)} | {(d['notes'] or 'live list read').replace('|', '/')[:260]} |")
notes = HERE / "NOTES.txt"
out.append("\n## Notes\n\n" + (notes.read_text("utf-8") if notes.exists() else ""))
(HERE / "RESULT.md").write_text("\n".join(out), "utf-8")
print("written", HERE / "RESULT.md")
