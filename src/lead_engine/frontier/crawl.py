"""Resumable crawl over many sites at once. One SQLite file per run, one writer, every answer committed as it comes in.

A site is handled by one coroutine at a time, so the one-in-flight rule holds by construction; speed comes from many
sites. `handler.on_page(reply, row)` returns the next URLs; it sees each URL once, with its final answer. Kill it at any
moment: starting the same run again continues, parked sites stay parked (they live in the shared ledger).

A refusal is final. Silence is not: a URL that timed out waits some minutes and gets one more chance, two when our own
line is bad; a site that never answered waits as a whole (state 'waiting').
"""
import asyncio
import hashlib
import json
import os
import re
import signal
import sqlite3
import time
import zlib
from collections import deque

import psutil

from ..config import MAX_PARALLEL, RUNS, STEPS
from ..fetch.client import Fetcher
from ..fetch.guard import host_of, site_of
from ..fetch.ledger import connect

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS site(site TEXT PRIMARY KEY, prio REAL DEFAULT 0, state TEXT DEFAULT 'queued', pages INT DEFAULT 0, note TEXT,
  ready_at REAL DEFAULT 0, urls INT DEFAULT 0);
CREATE INDEX IF NOT EXISTS site_q ON site(state, prio DESC);
CREATE TABLE IF NOT EXISTS url(id INTEGER PRIMARY KEY, url TEXT UNIQUE, site TEXT, kind TEXT, prio REAL DEFAULT 0, depth INT DEFAULT 0,
  parent TEXT, ref TEXT, state TEXT DEFAULT 'queued', outcome TEXT, status INT, at REAL, tries INT DEFAULT 0, ready_at REAL DEFAULT 0);
CREATE INDEX IF NOT EXISTS url_q ON url(site, state, prio DESC);
CREATE TABLE IF NOT EXISTS page(url_id INTEGER PRIMARY KEY, url TEXT, final_url TEXT, site TEXT, kind TEXT, ref TEXT, at REAL, ctype TEXT,
  headers TEXT, nbytes INT, truncated INT, sha1 TEXT, body BLOB);
CREATE INDEX IF NOT EXISTS page_ref ON page(ref);
CREATE TABLE IF NOT EXISTS step(at REAL, parallel INT, secs REAL, requests INT, pages INT, dns_timeouts INT, cpu REAL, rss_gb REAL, free_gb REAL, kbps REAL, action TEXT);
"""
# site.state: queued -> active -> done | waiting (all its URLs wait for their second chance) | full (page limit) | parked (refused us)
NEW_COLUMNS = (("site", "ready_at", "REAL DEFAULT 0"), ("site", "urls", "INT DEFAULT 0"), ("url", "tries", "INT DEFAULT 0"), ("url", "ready_at", "REAL DEFAULT 0"))

_SID_PATH = re.compile(r";(?:jsessionid|phpsessid|sid)=[^/?#;]*", re.I)
_SID = re.compile(r"(?:jsessionid|phpsessid|aspsessionid\w*|sessionid|session_id|cfid|cftoken)=|(?:sid|s|session|oscsid|zenid)=[0-9a-f]{16,}$", re.I)
_TRACK = re.compile(r"(?:utm_\w*|fbclid|gclid|msclkid|_ga|mc_cid)(?:=|$)", re.I)


def canon(u):
    """One spelling per page: no fragment, no advert tags (utm_*, gclid ...), no visitor's session number (or every visit
    makes "new" pages without end)."""
    u = u.split("#", 1)[0].strip()
    if not u.isascii():                                                      # raw bytes of a page in an old charset, as guard.wire_url sends them
        u = re.sub("[\udc80-\udcff]", lambda m: f"%{ord(m[0]) - 0xDC00:02X}", u)
    if ";" in u:
        u = _SID_PATH.sub("", u)
    if "?" in u:
        path, q = u.split("?", 1)
        keep = [x for x in q.split("&") if not _SID.match(x) and not _TRACK.match(x)]
        if len(keep) != q.count("&") + 1:
            u = path + ("?" + "&".join(keep) if keep else "")
    return u


class RunLocked(Exception):
    pass


class Crawl:
    def __init__(self, run, handler, per_site=6, parallel=None, max_parallel=MAX_PARALLEL, root=RUNS, fetcher=None, step_secs=20,
                 save_body=True, flush_pages=1, say=print, waits=(120.0, 240.0), max_site_urls=50_000):
        self.dir = root / run
        self.dir.mkdir(parents=True, exist_ok=True)
        self.run, self.handler, self.per_site, self.say = run, handler, per_site, say
        self.db = connect(self.dir / "crawl.sqlite", SCHEMA)
        for table, col, kind in NEW_COLUMNS:                                 # a run made by an older version
            if col not in {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
        self.fetcher = fetcher or Fetcher(run, parallel or STEPS[0])
        self.fetcher.on_line = self._line_event
        self.fixed, self.max_parallel, self.step_secs = parallel, min(max_parallel, MAX_PARALLEL), step_secs
        self.save_body, self.flush_pages, self.waits, self.max_site_urls = save_body, flush_pages, waits, max_site_urls
        self.buf, self.buf_urls, self.stop, self.stop_reason = [], 0, asyncio.Event(), None
        self.pages = self.done_urls = self.handler_errors = self.bad_rows = 0
        self.proc = psutil.Process()
        self.peak_rss = 0

    # --- queue ---------------------------------------------------------------------------------------------------
    def add(self, rows):
        """rows: (url, kind, prio, depth, parent, ref). Committed at once. Returns how many are new."""
        n = 0
        self.db.execute("BEGIN IMMEDIATE")
        try:
            for u, kind, prio, depth, parent, ref in rows:
                n += self._add_one(u, kind, prio, depth, parent, ref, cap=None)
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return n

    def _add_one(self, u, kind, prio, depth, parent, ref, cap=None):
        u = canon(u)
        s = site_of(host_of(u))
        if not s or len(u) > 4000:
            return 0
        old = self.db.execute("SELECT state, urls FROM site WHERE site=?", (s,)).fetchone()
        if old and cap and old[1] >= cap:                                    # a site that makes up addresses faster than we read them
            return 0
        closed = {"full": "site page limit", "parked": "site parked"}.get(old[0]) if old else None
        c = self.db.execute("INSERT OR IGNORE INTO url(url,site,kind,prio,depth,parent,ref,state,outcome) VALUES(?,?,?,?,?,?,?,?,?)",
                            (u, s, kind, prio, depth, parent, ref, "dropped" if closed else "queued", closed))
        if c.rowcount:
            self.db.execute("INSERT INTO site(site,prio,urls) VALUES(?,?,1) ON CONFLICT(site) DO UPDATE SET prio=max(prio,excluded.prio),"
                            " urls=urls+1, state=CASE WHEN state='done' THEN 'queued' ELSE state END", (s, prio))
        return c.rowcount

    def flush(self):
        """Everything one answer changed goes in together: the page, the state of its URL and the URLs found on it."""
        if not self.buf:
            return
        buf, self.buf, self.buf_urls = self.buf, [], 0
        try:
            self.db.execute("BEGIN IMMEDIATE")
            for op in buf:
                try:
                    if op[0] == "sql":
                        self.db.execute(op[1], op[2])
                    else:
                        self._add_one(*op[1:], cap=self.max_site_urls)
                except (sqlite3.InterfaceError, sqlite3.ProgrammingError, ValueError, TypeError, AttributeError) as e:
                    self.bad_rows += 1                                       # one unusable link must not hold up everybody else's pages
                    if self.bad_rows <= 5:
                        self.say(f"  skipped a row that can't be stored: {e!r}"[:200])
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            self.buf = buf + self.buf
            raise

    # --- lock ----------------------------------------------------------------------------------------------------
    def _lock(self):
        """One process per run. A lock left by a killed process is taken over, also when its process id was given away again."""
        p = self.dir / "run.pid"
        for _ in range(20):
            try:
                fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.getpid()} {self.proc.create_time():.2f}".encode())
                os.close(fd)
                return p
            except FileExistsError:
                pass
            try:
                old = p.read_text().split()
                if not old and time.time() - p.stat().st_mtime < 2:          # being written this moment
                    time.sleep(0.1)
                    continue
                q = psutil.Process(int(old[0]))
                alive = abs(q.create_time() - float(old[1])) < 1 if len(old) > 1 else "python" in q.name().lower()
            except (ValueError, IndexError, FileNotFoundError, psutil.NoSuchProcess):
                alive = False
            except psutil.Error:
                alive = True
            if alive:
                raise RunLocked(f"run {self.run} is already being worked on by process {old[0]}")
            p.unlink(missing_ok=True)
        raise RunLocked(f"run {self.run}: could not take the lock {p}")

    # --- main loop -----------------------------------------------------------------------------------------------
    async def go(self, max_pages=None, minutes=None):
        lock = self._lock()
        self.stop.clear()
        self.stop_reason, self.fetcher.stopping = None, False
        self.db.execute("UPDATE site SET state='queued' WHERE state='active'")
        self.t0, self.max_pages = time.time(), max_pages
        active, finished, wake, told = {}, deque(), asyncio.Event(), False
        ramp, flusher = asyncio.create_task(self._ramp()), asyncio.create_task(self._flusher())
        try:
            async with self.fetcher as f:
                while True:
                    if minutes and time.time() - self.t0 > minutes * 60:
                        self.halt(f"time limit {minutes} min")
                    if self.stop.is_set():
                        break
                    room = f.permits.limit * 6 - len(active)
                    if room > 0:
                        self.flush()
                        for s in self._take(room, active):
                            t = active[s] = asyncio.create_task(self._site(s))
                            t.add_done_callback(lambda t, s=s: (finished.append((s, t)), wake.set()))
                    if not active and not self.db.execute("SELECT 1 FROM site WHERE state='queued' LIMIT 1").fetchone():
                        n, at = self.db.execute("SELECT count(*), min(ready_at) FROM site WHERE state='waiting'").fetchone()
                        if not n:
                            self.halt("queue empty")
                            continue
                        if not told:
                            self.say(f"  only {n} silent sites are left; they get their second chance, the first in {max(0, at - time.time()):.0f}s")
                        told = True
                    if not finished:
                        wake.clear()
                        try:
                            await asyncio.wait_for(wake.wait(), 1.0)
                        except asyncio.TimeoutError:
                            pass
                    while finished:
                        s, t = finished.popleft()
                        active.pop(s, None)
                        e = t.exception()
                        if isinstance(e, sqlite3.Error):
                            self.halt(f"database error: {e}")                # nothing is marked done: the same run can go on later
                        elif e:
                            self.say(f"  site {s} failed: {e!r}")
                            self.buf.append(("sql", "UPDATE site SET state='done', note=? WHERE site=?", (repr(e)[:300], s)))
                f.stop()
                if active:                                                   # let requests in flight finish, start no new ones
                    await asyncio.wait(active.values(), timeout=45)
                    for t in active.values():
                        t.cancel()
                    await asyncio.gather(*active.values(), return_exceptions=True)
        finally:
            ramp.cancel()
            flusher.cancel()
            try:
                self.flush()
                self.db.execute("INSERT OR REPLACE INTO meta VALUES('last_stop',?)", (json.dumps([time.time(), self.stop_reason, self.pages]),))
            finally:
                lock.unlink(missing_ok=True)
        return self.stop_reason

    def _take(self, room, active):
        """The next sites to work on, best first. Sites whose waiting time is over come back into the queue here."""
        now = time.time()
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("UPDATE site SET state='queued' WHERE state='waiting' AND ready_at<=?", (now,))
        rows = [s for s, in self.db.execute("SELECT site FROM site WHERE state='queued' ORDER BY prio DESC, rowid LIMIT ?", (room,)) if s not in active]
        self.db.executemany("UPDATE site SET state='active' WHERE site=?", [(s,) for s in rows])
        self.db.execute("COMMIT")
        return rows

    def halt(self, why):
        if not self.stop.is_set():
            self.stop_reason = why
            self.fetcher.stopping = True                                     # nothing new is sent from this moment
            self.stop.set()

    async def _flusher(self):
        while True:
            await asyncio.sleep(0.5)
            try:
                self.flush()
            except sqlite3.Error as e:
                self.halt(f"database error: {e}")

    async def _site(self, site):
        n = self.db.execute("SELECT pages FROM site WHERE site=?", (site,)).fetchone()[0]
        limit = self.handler.site_limit(site) if hasattr(self.handler, "site_limit") else self.per_site
        silent = 0
        while True:
            self.flush()
            queue = self.db.execute("SELECT id,url,kind,prio,depth,ref,tries FROM url WHERE site=? AND state='queued' AND ready_at<=?"
                                    " ORDER BY prio DESC, id LIMIT 200", (site, time.time())).fetchall()
            if not queue:
                return self._leave(site)
            for row in queue:
                if self.stop.is_set():
                    return self._leave(site)
                if limit and n >= limit:
                    return self._close(site, "full", "site page limit")
                uid, url, kind, prio, depth, ref, tries = row
                try:
                    r = await self.fetcher.get(url, kind=kind, **(self.handler.request(row[:6]) if hasattr(self.handler, "request") else {}))
                except sqlite3.Error:
                    raise
                except Exception as e:                                       # noqa: BLE001  one impossible URL is one lost URL, not a lost site
                    self._done(uid, f"error:{type(e).__name__}", None)
                    self.say(f"  {url[:100]}: {e!r}"[:250])
                    continue
                if r.outcome == "refused:stopped":
                    return self._leave(site)
                if r.soft:                                                   # no answer. Its robots.txt: the fetcher counts the chances
                    silent += 1
                    robots = r.outcome.startswith("refused:")
                    if robots or tries < (2 if self.fetcher.line.doubtful else 1):
                        later = time.time() + self.waits[min(tries, len(self.waits) - 1)]
                        self.buf.append(("sql", "UPDATE url SET tries=tries+1, ready_at=?, prio=prio-1, outcome=? WHERE id=?", (later, r.outcome, uid)))
                        if robots or silent > 1:                             # the whole site is silent: leave it alone meanwhile
                            self.buf.append(("sql", "UPDATE url SET ready_at=max(ready_at,?) WHERE site=? AND state='queued'", (later, site)))
                            return self._leave(site)
                        continue
                else:
                    silent = 0
                self.done_urls += 1
                if r.outcome == "ok" and r.body:
                    n += 1
                    self.pages += 1
                    self.buf.append(("sql", "INSERT OR REPLACE INTO page VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                     (uid, url, r.final_url, site, kind, ref, r.at, r.ctype, json.dumps({k: r.headers[k] for k in ("content-type", "last-modified", "etag", "server") if k in r.headers}),
                                      len(r.body), int(r.truncated), hashlib.sha1(r.body).hexdigest(),
                                      zlib.compress(r.body, 6) if self.save_body else None)))
                    self.buf.append(("sql", "UPDATE site SET pages=pages+1 WHERE site=?", (site,)))
                    if self.max_pages and self.pages >= self.max_pages:
                        self.halt(f"page limit {self.max_pages}")
                self._done(uid, r.outcome, r.status, r.at)
                found = 0
                try:
                    for x in self.handler.on_page(r, {"url": url, "kind": kind, "prio": prio, "depth": depth, "ref": ref, "site": site}) or ():
                        self.buf.append(("add", *x))
                        found += 1
                except sqlite3.Error:
                    raise
                except Exception as e:                                       # noqa: BLE001  the page is saved: a better reader can run on it later
                    self.handler_errors += 1
                    if self.handler_errors <= 5:
                        self.say(f"  reading {url[:100]} failed: {e!r}"[:250])
                self.buf_urls += 1
                if found or self.buf_urls >= self.flush_pages:
                    self.flush()
                if r.outcome == "refused:parked" or self.fetcher.ledger.parked(site):
                    return self._close(site, "parked", "site parked")
                if found:
                    break                                                    # a better URL of this site may have come in

    def _done(self, uid, outcome, status, at=None):
        self.buf.append(("sql", "UPDATE url SET state='done', outcome=?, status=?, at=? WHERE id=?", (outcome, status, at or time.time(), uid)))

    def _leave(self, site):
        """The coroutine ends here. The state is worked out from the queue in the same transaction, so a URL that another site
        added a moment ago is not forgotten."""
        now = time.time()
        self.buf.append(("sql", "UPDATE site SET ready_at=coalesce((SELECT min(ready_at) FROM url WHERE site=? AND state='queued'),-1) WHERE site=?", (site, site)))
        self.buf.append(("sql", "UPDATE site SET state=CASE WHEN ready_at<0 THEN 'done' WHEN ready_at<=? THEN 'queued' ELSE 'waiting' END WHERE site=?", (now, site)))

    def _close(self, site, state, why):
        """No more requests to this site in this run. URLs found for it later are written down as dropped."""
        self.buf.append(("sql", "UPDATE url SET state='dropped', outcome=? WHERE site=? AND state='queued'", (why, site)))
        self.buf.append(("sql", "UPDATE site SET state=? WHERE site=?", (state, site)))
        self.flush()

    def _line_event(self, text):
        self.db.execute("INSERT INTO step(at,parallel,free_gb,action) VALUES(?,?,?,?)",
                        (time.time(), self.fetcher.permits.limit, psutil.virtual_memory().available / 2**30, text))
        self.say(f"  {time.strftime('%H:%M:%S')} {text}")

    # --- parallel ladder ----------------------------------------------------------------------------------------
    async def _ramp(self):
        """6 -> 12 -> 25 -> 50: one step up when the last window was clean, down when our line or the laptop is the problem."""
        f, last = self.fetcher, (0, 0, 0, 0, 0)
        top = min(self.fixed or self.max_parallel, MAX_PARALLEL)
        steps = [s for s in STEPS if s < top] + [top]
        psutil.cpu_percent()
        held = pauses = 0
        while True:
            await asyncio.sleep(self.step_secs)
            t = getattr(f.resolver, "stats", {})
            now = (f.stats["requests"], self.pages, t.get("timeout", 0), f.stats["bytes"], f.stats["timeouts"])
            d = [a - b for a, b in zip(now, last)]
            last = now
            cpu, rss, free = psutil.cpu_percent(), self.proc.memory_info().rss / 2**30, psutil.virtual_memory().available / 2**30
            self.peak_rss = max(self.peak_rss, rss)
            looked = t.get("ok", 0) + t.get("dead", 0) + t.get("timeout", 0)
            dns_bad = d[2] > max(1, 0.02 * d[0])
            slow = d[4] > max(2, 0.08 * d[0])                          # our own line is full: more parallel only makes more timeouts
            cur, action = f.permits.limit, "hold"
            if f.line.pauses > pauses:                                 # the Fetcher has just halved it
                pauses, held = f.line.pauses, 3
            if free < 3.0:
                f.permits.limit = max(3, cur // 2)
                action, held = "half: low memory", 3
            elif (dns_bad or slow) and cur > STEPS[0] and not self.fixed:
                f.permits.limit = max([s for s in steps if s < cur] or [steps[0]])
                action, held = "down: " + ("DNS timeouts" if dns_bad else "read timeouts"), 3
            elif held > 0:
                held -= 1
            elif cur < top and cpu < 80 and rss < 8 and not dns_bad and not slow and d[0] > 0 and f.line.up.is_set() and f.permits.used >= cur * 0.6:
                f.permits.limit = min(s for s in steps if s > cur)
                action = "up"
            self.db.execute("INSERT INTO step VALUES(?,?,?,?,?,?,?,?,?,?,?)", (time.time(), cur, self.step_secs, d[0], d[1], d[2], cpu, rss, free, d[3] / self.step_secs / 1024, action))
            self.say(f"  {time.strftime('%H:%M:%S')} parallel {cur} ({f.permits.used} busy) | +{d[0]} requests +{d[1]} pages | total {self.pages} pages "
                     f"{self.done_urls} urls | dns timeouts {d[2]} of {looked}, read timeouts {d[4]} | cpu {cpu:.0f}% rss {rss:.2f}GB free {free:.1f}GB | {d[3] / self.step_secs / 1024:.0f} KB/s | {action}")


def install_ctrl_c(crawl):
    try:
        signal.signal(signal.SIGINT, lambda *_: crawl.halt("stopped by user"))
    except ValueError:
        pass
