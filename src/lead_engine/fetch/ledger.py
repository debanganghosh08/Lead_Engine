"""One shared SQLite ledger: when each site was last asked, what it answered, and who is parked.

Every process that fetches uses the same file, so the per-site limit holds across crawls, agents and restarts.
Each request is written before it is sent and completed after, so a killed process still leaves an honest log.
"""
import json
import os
import sqlite3
import time

import psutil

from ..config import GAP_MARGIN, LEDGER, MAX_PARALLEL, MIN_GAP, ROBOTS_TTL
from .guard import Refused, same_page
from .verdict import DROP_URL

SCHEMA = """
CREATE TABLE IF NOT EXISTS site(
  site TEXT PRIMARY KEY, next_at REAL NOT NULL DEFAULT 0, last_start REAL, last_end REAL,
  lease_until REAL NOT NULL DEFAULT 0, lease_pid INT, delay REAL NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS site_lease ON site(lease_until) WHERE lease_until > 0;
CREATE TABLE IF NOT EXISTS parked(
  run TEXT, site TEXT, reason TEXT, at REAL, url TEXT, PRIMARY KEY(run, site)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS strike(run TEXT, site TEXT, n INT, PRIMARY KEY(run, site)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS robots(
  run TEXT, origin TEXT, state TEXT, status INT, rules TEXT, delay REAL, sitemaps TEXT, at REAL,
  PRIMARY KEY(run, origin)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS request(
  id INTEGER PRIMARY KEY, run TEXT, site TEXT, url TEXT, kind TEXT, gap REAL, t0 REAL, t1 REAL, status INT, bytes INT,
  error TEXT, parallel INT, pid INT);
CREATE INDEX IF NOT EXISTS request_run ON request(run, site, t0);
CREATE TABLE IF NOT EXISTS refusal(run TEXT, site TEXT, url TEXT, why TEXT, at REAL);
"""
POLL = 0.25                 # how often to look again while another process or crawl holds the site (or all 50 slots)
_BUSY = set()               # (ledger file, site) this process has a request open on, over all its Fetchers


def connect(path, schema=None):
    db = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.execute("PRAGMA busy_timeout=30000")
    if schema:
        db.executescript(schema)
    return db


def holder_alive(pid, since):
    """Is the process that took a lease at `since` still there? A process id that was handed out again does not count:
    its new owner was born after the lease."""
    try:
        return bool(pid) and psutil.Process(pid).create_time() <= (since or 0) + 1
    except psutil.NoSuchProcess:
        return False
    except psutil.Error:
        return True                                                         # it exists but can't be read: respect the lease


class Ledger:
    def __init__(self, run, path=None, min_gap=MIN_GAP, clock=time.time):
        self.path = str(path or LEDGER)
        self.run, self.db, self.min_gap, self.clock = run, connect(self.path, SCHEMA), max(min_gap, MIN_GAP), clock
        self.parked_sites = dict(self.db.execute("SELECT site, reason FROM parked WHERE run=?", (run,)))
        self.strikes = dict(self.db.execute("SELECT site, n FROM strike WHERE run=?", (run,)))
        self.dropped, self._read = {}, 0                                     # address -> why; how far the table `refusal` has been read
        for u, s in self.db.execute("SELECT url, status FROM request WHERE run=? AND status IN (%s)" % ",".join(map(str, DROP_URL)), (run,)):
            self._drop(u, f"http_{s}")
        self._news()

    # --- parking -------------------------------------------------------------------------------------------------
    def parked(self, site):
        return self.parked_sites.get(site)

    def park(self, site, reason, url=""):
        """Written and committed at once: a crash one millisecond later still finds the site parked."""
        if site not in self.parked_sites:
            self.parked_sites[site] = reason
            self.db.execute("INSERT OR IGNORE INTO parked VALUES(?,?,?,?,?)", (self.run, site, reason, self.clock(), url))

    def _drop(self, url, why):
        try:
            self.dropped[same_page(url)] = why
        except Refused:                                                      # an address cut off in the middle of an escape
            pass

    def _news(self):
        """What other processes of this run have been refused since the last look. Reads new rows only."""
        for n, run, url, why in self.db.execute("SELECT rowid, run, url, why FROM refusal WHERE rowid>? ORDER BY rowid", (self._read,)).fetchall():
            self._read = n
            if run == self.run and why.startswith("http_"):
                self._drop(url, why)

    def refused_before(self, url):
        """Why this address was refused in this run (401, 403 ...), or None. It is never asked for again, however we come to it."""
        return self.dropped.get(same_page(url)) if self.dropped else None

    def drop(self, site, url, status):
        self._drop(url, f"http_{status}")
        self.refuse(site, url, f"http_{status}")

    def strike(self, site, url=""):
        """A 401/403. The second in a row parks the site."""
        n = self.strikes.get(site, 0) + 1
        self.strikes[site] = n
        self.db.execute("INSERT OR REPLACE INTO strike VALUES(?,?,?)", (self.run, site, n))
        if n >= 2:
            self.park(site, "two_refusals", url)

    def clear_strikes(self, site):
        if self.strikes.pop(site, 0):
            self.db.execute("DELETE FROM strike WHERE run=? AND site=?", (self.run, site))

    # --- pacing --------------------------------------------------------------------------------------------------
    _ROW = "SELECT next_at, lease_until, lease_pid, last_start, delay FROM site WHERE site=?"

    def _held(self, r, site, now):
        """Is somebody asking right now? "dead" = its process is gone, and nobody knows when its request really left."""
        _, lease_until, pid, last, _ = r
        if lease_until <= now:
            return ""
        return "live" if (((self.path, site) in _BUSY) if pid == os.getpid() else holder_alive(pid, last)) else "dead"

    def _gap(self, r, delay, now):
        """Seconds between two starts. The largest Crawl-delay anybody has read on this site counts for everything on it, its
        other origins and its robots.txt files too, for as long as a robots.txt is valid."""
        known = r[4] if r and r[3] and now - r[3] < ROBOTS_TTL else 0
        return max(self.min_gap, delay, known)

    def _wait(self, r, site, delay, now):
        """Seconds until this site may be asked, from its row."""
        if not r:
            return 0.0
        next_at, lease_until, _, last, _ = r
        gap = self._gap(r, delay, now)
        pace = max(next_at, (last or 0) + gap + GAP_MARGIN) - now
        pace = min(pace, gap + GAP_MARGIN)                   # a laptop clock that was set back never blocks a site
        if self._held(r, site, now) == "live":
            return max(pace, min(POLL, lease_until - now))                  # somebody is asking right now: look again soon
        return max(0.0, pace)

    def ready_in(self, site, delay=0.0):
        """Seconds until this site may be asked again, counting other processes."""
        return self._wait(self.db.execute(self._ROW, (site,)).fetchone(), site, delay, self.clock())

    def slower(self, site, delay):
        """A robots.txt of this site asks for `delay` seconds."""
        self.db.execute("UPDATE site SET delay=max(delay,?) WHERE site=?", (delay, site))

    def was_too_fast(self, site):
        """Did this site answer 429 or 503 to any run in the last week? Then the next run starts slower."""
        return bool(self.db.execute("SELECT 1 FROM parked WHERE site=? AND at>? AND reason IN ('http_429','http_503') LIMIT 1", (site, self.clock() - 7 * 86400)).fetchone())

    def _slots_full(self, now):
        """Are 50 requests open on this laptop, over all processes? Requests of dead processes don't count."""
        held = self.db.execute("SELECT lease_pid, last_start FROM site WHERE lease_until > 0 AND lease_until > ?", (now,)).fetchall()
        if len(held) < MAX_PARALLEL:
            return False
        oldest = {}
        for pid, last in held:
            oldest[pid] = min(last, oldest.get(pid, last))
        alive = {pid for pid, last in oldest.items() if pid == os.getpid() or holder_alive(pid, last)}
        return sum(pid in alive for pid, _ in held) >= MAX_PARALLEL

    def start(self, site, url, kind, delay, timeout, parallel):
        """Claim the site and log the request, in one transaction. Returns (request id, 0) or (None, seconds to wait)."""
        db = self.db
        db.execute("BEGIN IMMEDIATE")
        try:
            r = db.execute(self._ROW, (site,)).fetchone()
            now = self.clock()
            wait = self._wait(r, site, delay, now)
            if wait <= 0 and r and self._held(r, site, now) == "dead":        # killed with a request open: a full gap from here
                wait = self._gap(r, delay, now) + GAP_MARGIN
                db.execute("UPDATE site SET next_at=?, lease_until=0 WHERE site=?", (now + wait, site))
                db.execute("COMMIT")
                return None, wait
            if wait <= 0:
                p = db.execute("SELECT reason FROM parked WHERE run=? AND site=?", (self.run, site)).fetchone()
                if p:                                                       # parked by another process of the same run
                    self.parked_sites[site] = p[0]
                    wait = 0.001
                elif self._news() or self.refused_before(url):              # the caller looks again and finds the reason
                    wait = 0.001
                elif self._slots_full(now):
                    wait = POLL
            if wait > 0:
                db.execute("ROLLBACK")
                return None, wait
            gap = self._gap(r, delay, now)
            db.execute("INSERT INTO site(site,next_at,last_start,lease_until,lease_pid,delay) VALUES(?,?,?,?,?,?) ON CONFLICT(site) "
                       "DO UPDATE SET next_at=excluded.next_at, last_start=excluded.last_start, lease_until=excluded.lease_until,"
                       " lease_pid=excluded.lease_pid, delay=excluded.delay",
                       (site, now + gap + GAP_MARGIN, now, now + timeout + 5, os.getpid(), gap if gap > self.min_gap else 0))
            rid = db.execute("INSERT INTO request(run,site,url,kind,gap,t0,parallel,pid) VALUES(?,?,?,?,?,?,?,?)",
                             (self.run, site, url[:2000], kind, gap, now, parallel, os.getpid())).lastrowid
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        _BUSY.add((self.path, site))
        return rid, 0.0

    def end(self, rid, site, status, nbytes, error, left=None):
        """`left`: seconds since the request really left the laptop. After a slow booking, DNS or connect that is later than its
        start here, and the site's second counts from there. Nobody can ask in between: the lease is still held, and a
        process that dies with it costs a full second more (see start)."""
        now = self.clock()
        sent = now - left if left is not None else 0
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("UPDATE request SET t1=?, status=?, bytes=?, error=? WHERE id=?", (now, status, nbytes, error, rid))
        self.db.execute("UPDATE site SET last_end=?, lease_until=0, last_start=max(last_start,?), next_at=max(next_at, ? + max(delay,?)) WHERE site=? AND lease_pid=?",
                        (now, sent, sent + GAP_MARGIN, self.min_gap, site, os.getpid()))
        self.db.execute("COMMIT")
        _BUSY.discard((self.path, site))

    def refuse(self, site, url, why):
        self.db.execute("INSERT INTO refusal VALUES(?,?,?,?,?)", (self.run, site, url[:2000], why, self.clock()))

    # --- robots --------------------------------------------------------------------------------------------------
    def robots_get(self, origin):
        r = self.db.execute("SELECT state,rules,delay,sitemaps,at FROM robots WHERE run=? AND origin=?", (self.run, origin)).fetchone()
        if r and not r[0].startswith("silent:") and self.clock() - r[4] < ROBOTS_TTL:
            return r[0], [tuple(x) for x in json.loads(r[1])], r[2], json.loads(r[3])
        return None

    def robots_put(self, origin, state, status, rules, delay, sitemaps):
        self.db.execute("INSERT OR REPLACE INTO robots VALUES(?,?,?,?,?,?,?,?)",
                        (self.run, origin, state, status, json.dumps(rules), delay, json.dumps(sitemaps[:50]), self.clock()))

    def robots_copy(self, origin, other):
        """The answer found for `origin` was given by `other`: it is that one's answer too."""
        self.db.execute("INSERT OR REPLACE INTO robots SELECT run,?,state,status,rules,delay,sitemaps,at FROM robots WHERE run=? AND origin=?", (other, self.run, origin))

    def robots_silent(self, origin):
        """(times its robots.txt did not arrive, seconds since the last time, why). Not an answer, so not "closed" yet."""
        r = self.db.execute("SELECT state, at FROM robots WHERE run=? AND origin=?", (self.run, origin)).fetchone()
        if not r or not r[0].startswith("silent:"):
            return 0, 0.0, ""
        _, n, why = r[0].split(":", 2)
        return int(n), self.clock() - r[1], why

    def close(self):
        self.db.close()
