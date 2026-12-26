"""data/jobs.sqlite: one row per board, one row per job ever seen on it. One transaction per board, so a kill loses nothing.

A job is open when it was on the board the last time the board gave a clear, complete answer (`closed_at IS NULL`).
"""
import time

from ..config import DATA
from ..fetch.ledger import connect
from .ats import _date as iso
from .india import india_rule, is_tech

PATH = DATA / "jobs.sqlite"
SCHEMA = """
CREATE TABLE IF NOT EXISTS board(
  ats TEXT, slug TEXT, company TEXT, url TEXT, feed_url TEXT, lead TEXT, state TEXT NOT NULL DEFAULT 'not_checked', http_status INT, note TEXT,
  checked_at REAL, jobs_open INT, jobs_india INT, jobs_india_tech INT, complete INT, site TEXT, tried_at REAL, PRIMARY KEY(ats, slug)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS board_site ON board(site);
CREATE TABLE IF NOT EXISTS job(
  ats TEXT, slug TEXT, job_id TEXT, title TEXT, location TEXT, city TEXT, country TEXT, remote INT, department TEXT, url TEXT,
  posted_at TEXT, updated_at TEXT, is_india INT, india_rule TEXT, is_tech INT, first_seen REAL, last_seen REAL, closed_at REAL,
  source_url TEXT, method TEXT, PRIMARY KEY(ats, slug, job_id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS job_india ON job(is_india, is_tech) WHERE is_india=1;
"""
# state: open = the feed lists jobs; empty = the feed answered in its normal shape with none; gone = 404/410 or the ATS's own "not found";
#        not_checked = no clear answer (never asked, parked, closed by robots.txt, timed out, unexpected answer). `note` says which.


class Store:
    def __init__(self, path=None):
        self.db = connect(path or PATH, SCHEMA)

    def seed(self, rows):
        """rows: (ats, slug, company, page url, feed url, lead). New boards start as not_checked; known ones keep their state."""
        self.db.execute("BEGIN IMMEDIATE")
        self.db.executemany("INSERT INTO board(ats,slug,company,url,feed_url,lead,note) VALUES(?,?,?,?,?,?,'not asked yet') ON CONFLICT(ats,slug) DO UPDATE SET "
                            "company=coalesce(board.company,excluded.company), feed_url=excluded.feed_url, url=excluded.url", rows)
        self.db.execute("COMMIT")

    def miss(self, ats, slug, status, note, now=None):
        """No clear answer. An older clear answer stays, with the failed try noted beside it."""
        now = now or time.time()
        self.db.execute("UPDATE board SET tried_at=?, note=?, http_status=CASE WHEN checked_at IS NULL THEN ? ELSE http_status END WHERE ats=? AND slug=?",
                        (now, note, status, ats, slug))

    def gone(self, ats, slug, status, note, at):
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("UPDATE board SET state='gone', http_status=?, note=?, checked_at=?, tried_at=?, jobs_open=0, jobs_india=0, jobs_india_tech=0, complete=1 "
                        "WHERE ats=? AND slug=?", (status, note, at, at, ats, slug))
        self.db.execute("UPDATE job SET closed_at=? WHERE ats=? AND slug=? AND closed_at IS NULL", (at, ats, slug))
        self.db.execute("COMMIT")

    def save(self, ats, slug, status, jobs, at, source_url, method, company=None, site=None, more=False, first=True, truncated=False):
        """One answer of one board. `first` starts a new check; `more` = further pages follow; a cut answer never closes old jobs."""
        db = self.db
        db.execute("BEGIN IMMEDIATE")
        try:
            if first:
                db.execute("UPDATE board SET checked_at=?, complete=1 WHERE ats=? AND slug=?", (at, ats, slug))
                t0 = at
            else:
                t0 = db.execute("SELECT checked_at FROM board WHERE ats=? AND slug=?", (ats, slug)).fetchone()[0] or at
            for j in jobs:
                rule = india_rule(j.get("location") or "", j.get("countries") or ())
                db.execute(
                    "INSERT INTO job VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,?,?) ON CONFLICT(ats,slug,job_id) DO UPDATE SET title=excluded.title,"
                    " location=excluded.location, city=excluded.city, country=excluded.country, remote=excluded.remote, department=excluded.department,"
                    " url=excluded.url, posted_at=excluded.posted_at, updated_at=excluded.updated_at, is_india=excluded.is_india, india_rule=excluded.india_rule,"
                    " is_tech=excluded.is_tech, last_seen=excluded.last_seen, closed_at=NULL, source_url=excluded.source_url, method=excluded.method",
                    (ats, slug, str(j["id"]), j["title"], j.get("location"), j.get("city"), j.get("country"), j.get("remote"), j.get("department"), j.get("url"),
                     j.get("posted_at"), j.get("updated_at"), int(bool(rule)), rule, int(is_tech(j["title"])), at, at, source_url, method))
            if truncated:
                db.execute("UPDATE board SET complete=0 WHERE ats=? AND slug=?", (ats, slug))
            whole = db.execute("SELECT complete FROM board WHERE ats=? AND slug=?", (ats, slug)).fetchone()[0]
            if not more and whole:
                db.execute("UPDATE job SET closed_at=? WHERE ats=? AND slug=? AND last_seen<? AND closed_at IS NULL", (at, ats, slug, t0))
            n, ind, tech = db.execute("SELECT count(*), coalesce(sum(is_india),0), coalesce(sum(is_india AND is_tech),0) FROM job WHERE ats=? AND slug=? AND closed_at IS NULL",
                                      (ats, slug)).fetchone()
            note = "more pages to read" if more else ("answer cut at the size limit: counts are a lower bound" if not whole else None)
            db.execute("UPDATE board SET state=?, http_status=?, note=?, tried_at=?, jobs_open=?, jobs_india=?, jobs_india_tech=?, company=coalesce(?,company),"
                       " site=coalesce(?,site) WHERE ats=? AND slug=?", ("open" if n else "empty", status, note, at, n, ind, tech, company, site, ats, slug))
            db.execute("COMMIT")
            return n
        except BaseException:
            db.execute("ROLLBACK")
            raise

    def relabel(self):
        """After a change of the rules: judge every stored job again from its stored text, and bring its dates to ISO form. A yes from the source's own country field stays. -> (rows changed, boards recounted)"""
        db, new = self.db, []
        for ats, slug, jid, title, loc, country, ind, rule, tech, d1, d2 in db.execute("SELECT ats,slug,job_id,title,location,country,is_india,india_rule,is_tech,posted_at,updated_at FROM job").fetchall():
            r, t = "country field" if rule == "country field" else india_rule(loc or "", (country,)), int(is_tech(title))
            if (int(bool(r)), r, t, iso(d1), iso(d2)) != (ind, rule, tech, d1, d2):
                new.append((int(bool(r)), r, t, iso(d1), iso(d2), ats, slug, jid))
        boards = {x[5:7] for x in new}
        db.execute("BEGIN IMMEDIATE")
        try:
            db.executemany("UPDATE job SET is_india=?, india_rule=?, is_tech=?, posted_at=?, updated_at=? WHERE ats=? AND slug=? AND job_id=?", new)
            for b in boards:
                n = db.execute("SELECT count(*), coalesce(sum(is_india),0), coalesce(sum(is_india AND is_tech),0) FROM job WHERE ats=? AND slug=? AND closed_at IS NULL", b).fetchone()
                db.execute("UPDATE board SET jobs_open=?, jobs_india=?, jobs_india_tech=? WHERE ats=? AND slug=?", (*n, *b))
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        return len(new), len(boards)

    def jobs(self, ats, slug):
        cur = self.db.execute("SELECT * FROM job WHERE ats=? AND slug=? AND closed_at IS NULL ORDER BY is_india DESC, posted_at DESC", (ats, slug))
        names = [c[0] for c in cur.description]
        return [dict(zip(names, r)) for r in cur]

    def board(self, ats, slug):
        cur = self.db.execute("SELECT * FROM board WHERE ats=? AND slug=?", (ats, slug))
        names = [c[0] for c in cur.description]
        r = cur.fetchone()
        return dict(zip(names, r)) if r else None
