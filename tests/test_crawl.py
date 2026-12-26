"""The queue: nothing lost, nothing asked twice, no site opened again after it was closed, a quick and clean stop."""
import asyncio
import json
import os
import subprocess
import sys
import time

import psutil
import pytest
from fakeweb import manners

from lead_engine.fetch.guard import site_of
from lead_engine.fetch.ledger import Ledger
from lead_engine.frontier.crawl import Crawl, RunLocked, canon


class By:
    """Handler from a function."""
    def __init__(self, f=None, **attrs):
        self.f, self.seen = f, []
        self.__dict__.update(attrs)

    def on_page(self, r, row):
        self.seen.append((row["url"], r.outcome))
        return self.f(r, row) if self.f else None


@pytest.fixture
def crawl(make, tmp_path):
    def one(handler, urls, run="r", **kw):
        c = Crawl(run, handler, root=tmp_path / "runs", fetcher=make(run, **{k: kw.pop(k) for k in ("timeout", "parallel", "dns") if k in kw}), step_secs=kw.pop("step_secs", 3600), say=lambda *_: None, waits=(1, 1), **kw)
        c.add((u, "page", 1.0, 0, None, None) for u in urls)
        return c
    return one


def go(c, **kw):
    return asyncio.run(asyncio.wait_for(c.go(**kw), 100))


def states(c, table="url"):
    return dict(c.db.execute(f"SELECT state, count(*) FROM {table} GROUP BY 1"))


def test_url_found_while_its_site_is_finishing(web, crawl):
    """a.com links to b.com at the very moment b.com has just answered its last URL. (Lost wake-up.)"""
    def links(r, row):
        if row["url"] == "http://a.com/":
            c.db.execute("UPDATE site SET state='active' WHERE site='b.com'")             # b.com's coroutine is still "there" ...
            c.buf.append(("add", "http://b.com/late", "page", 1.0, 1, None, None))
            c._leave("b.com")                                                             # ... and ends after the URL came in
    c = crawl(By(links), ["http://a.com/", "http://b.com/"])
    assert go(c) == "queue empty"
    assert ("http://b.com/late", "ok") in c.handler.seen and states(c) == {"done": 3}


def test_many_sites_feeding_each_other(web, crawl):
    """120 sites, every page names pages on three other sites: everything named is fetched, once."""
    def links(r, row):
        i = int(row["url"].split("-")[1].split(".")[0])
        d = row["depth"]
        return [(f"http://fast-{(i * 7 + k) % 120}.com/d{d}k{k}", "page", 1.0, d + 1, None, None) for k in range(3)] if d < 2 else ()
    c = crawl(By(links), [f"http://fast-{i}.com/" for i in range(120)], per_site=0)
    assert go(c) == "queue empty"
    n = c.db.execute("SELECT count(*) FROM url").fetchone()[0]
    paths = [(x[2], x[3]) for x in web.log if x[3] != "/robots.txt"]
    assert states(c) == {"done": n} and len(paths) == len(set(paths)) == n > 500 and set(states(c, "site")) == {"done"}
    assert manners(web.log, site_of)[0] >= 1.0


def test_page_limit_stays_closed(web, crawl):
    def links(r, row):
        return [(f"http://big.com/{row['url'][-1]}{i}", "page", 1.0, 1, None, None) for i in range(5)]
    c = crawl(By(links), ["http://big.com/a", "http://slow-1.com/b", "http://slow-1.com/c"], per_site=3)
    assert go(c) == "queue empty"
    assert len([x for x in web.hits("big.com") if x[3] != "/robots.txt"]) == 3
    assert dict(c.db.execute("SELECT state, count(*) FROM url WHERE site='big.com' GROUP BY 1"))["dropped"] > 5
    assert c.db.execute("SELECT state, pages FROM site WHERE site='big.com'").fetchone() == ("full", 3)


def test_page_limit_counts_pages_from_before_a_kill(web, crawl):
    c = crawl(By(), [f"http://big.com/{i}" for i in range(6)], per_site=3)
    c.db.execute("INSERT INTO page(url_id,url,site) VALUES(1,'http://big.com/0','big.com')")
    c.db.execute("UPDATE site SET pages=1, state='active'")                               # what a kill leaves behind
    c.db.execute("UPDATE url SET state='done', outcome='ok' WHERE id=1")
    go(c)
    assert len(web.hits("big.com")) == 1 + 2


def test_parked_site_drops_later_urls(web, crawl):
    web.on("no.com", "/a", (429, {}, ""))
    c = crawl(By(lambda r, row: [("http://no.com/later", "page", 1.0, 1, None, None)] if "fast" in row["url"] else None), ["http://no.com/a", "http://no.com/b", "http://fast-1.com/", "http://fast-1.com/2", "http://fast-1.com/3"])
    assert go(c) == "queue empty"
    assert len(web.hits("no.com")) == 2 and states(c, "site") == {"done": 1, "parked": 1}
    assert not c.db.execute("SELECT count(*) FROM url WHERE state='queued'").fetchone()[0]


def test_traps_with_links(web, crawl):
    """Thousands of links to itself; a new session number on every link; an address space without end."""
    n = [0]

    def session(req):
        n[0] += 1
        return "".join(f'<a href="/shop;jsessionid={n[0]}{i}?PHPSESSID={n[0]}x{i}&p={i % 3}&sid={(n[0] * 1000 + i):032x}">' for i in range(300))
    web.on("self.com", "*", "".join(f'<a href="/#{i}">' for i in range(5000)))
    web.on("session.com", "*", session)
    web.on("maze.com", "*", lambda req: "".join(f'<a href="{req.path}/{i}">' for i in range(300)))

    def links(r, row):
        import re
        import urllib.parse
        return [(urllib.parse.urljoin(r.final_url, h), "page", 1.0, row["depth"] + 1, None, None) for h in re.findall(r'href="([^"]+)"', r.text)]
    c = crawl(By(links), ["http://self.com/", "http://session.com/shop", "http://maze.com/m"], per_site=8, max_site_urls=500)
    assert go(c) == "queue empty"
    count = dict(c.db.execute("SELECT site, count(*) FROM url GROUP BY 1"))
    assert count["self.com"] == 1 and count["session.com"] == 4 and count["maze.com"] <= 501 + 300, count
    assert len(web.hits("maze.com")) == 9


@pytest.mark.parametrize("u, want", [
    ("http://a.com/x#top", "http://a.com/x"), ("http://a.com/x;jsessionid=AB12?b=2", "http://a.com/x?b=2"), ("http://a.com/?PHPSESSID=1&b=2", "http://a.com/?b=2"),
    ("http://a.com/?sid=12&s=shoes", "http://a.com/?sid=12&s=shoes"), ("http://a.com/?sid=0123456789abcdef0123", "http://a.com/"), ("http://a.com/?a=1&&b", "http://a.com/?a=1&&b"),
    ("http://a.com/?q=a%20b+c", "http://a.com/?q=a%20b+c"), ("http://a.com/p?utm_source=x&id=7&utm_medium=y&fbclid=Z", "http://a.com/p?id=7"),
    ("http://a.com/?gclid=1&msclkid=2&_ga=3&mc_cid=4&UTM_ID=5", "http://a.com/"), ("http://a.com/?_gallery=1&gclidx=2&autm_a=3", "http://a.com/?_gallery=1&gclidx=2&autm_a=3"),
    ("http://a.com/caf\udce9", "http://a.com/caf%E9")])
def test_canon(u, want):
    assert canon(u) == want == canon(want)


def test_retry_comes_once(web, crawl):
    web.on("t.com", "/a", web.never)
    c = crawl(By(), ["http://t.com/a", "http://t.com/b"], timeout=1)
    assert go(c) == "queue empty"
    assert [x[3] for x in web.hits("t.com")] == ["/robots.txt", "/a", "/b", "/a"] and c.handler.seen == [("http://t.com/b", "ok"), ("http://t.com/a", "timeout")]


def test_clean_stop(web, crawl):
    """200 sites are waiting for a slot when the page limit comes. Only what is already on its way is finished."""
    web.latency = (0.3, 0.3)
    c = crawl(By(), [f"http://fast-{i}.com/" for i in range(300)], parallel=10)
    t = time.time()
    assert go(c, max_pages=20) == "page limit 20"
    sent = len(web.log)
    assert 20 <= c.pages <= 30 and all(x[1] for x in web.log)
    assert c.db.execute("SELECT count(*) FROM page").fetchone()[0] == c.pages and states(c)["queued"] == 300 - c.pages
    assert "active" not in states(c, "site") and time.time() - t < 15
    time.sleep(0.5)
    assert len(web.log) == sent
    assert go(c, max_pages=1000) == "queue empty" and states(c) == {"done": 300}          # the same object can go on
    assert len(web.log) == 600


def test_stop_does_not_wait_for_a_slow_pace(web, crawl):
    web.on("lazy.com", "/robots.txt", "User-agent: *\nCrawl-delay: 100")
    c = crawl(By(), ["http://lazy.com/1", "http://lazy.com/2"])
    t = time.time()
    assert go(c, minutes=0.04).startswith("time limit") and time.time() - t < 6 and len(web.log) == 1


def test_bad_rows_and_bad_handlers_cost_one_page_each(web, crawl):
    def links(r, row):
        if row["url"].endswith("/boom"):
            raise RuntimeError("reader is broken")
        return [("http://a.com/caf\udce9", "page", 1.0, 1, None, None), ("http://a.com/x", object(), 1.0, 1, None, None), ("too", "short"), (None, "page", 1.0, 1, None, None),
                ("http://[bad/", "page", 1.0, 1, None, None), ("http://a.com/good", "page", 1.0, 1, None, None)] if row["depth"] == 0 else ()
    c = crawl(By(links), ["http://a.com/", "http://a.com/boom"])
    assert go(c) == "queue empty"
    assert ("http://a.com/good", "ok") in c.handler.seen and c.handler_errors == 1 and c.bad_rows == 3 and c.pages == 4
    assert ("http://a.com/caf%E9", "ok") in c.handler.seen


def test_one_process_per_run(web, crawl, tmp_path):
    c = crawl(By(), [])
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    pid = c.dir / "run.pid"
    try:
        q = psutil.Process(child.pid)
        pid.write_text(f"{q.pid} {q.create_time():.2f}")
        with pytest.raises(RunLocked):
            go(c)
        pid.write_text(f"{q.pid} {q.create_time() - 500:.2f}")                            # same id, other process: the old owner is dead
        assert go(c) == "queue empty" and not pid.exists()
    finally:
        child.kill()
    pid.write_text("999999 1")
    assert go(c) == "queue empty"


def test_a_run_of_the_first_version_opens(web, tmp_path, make):
    import sqlite3
    d = tmp_path / "runs" / "old"
    d.mkdir(parents=True)
    db = sqlite3.connect(d / "crawl.sqlite")
    db.executescript("""CREATE TABLE site(site TEXT PRIMARY KEY, prio REAL DEFAULT 0, state TEXT DEFAULT 'queued', pages INT DEFAULT 0, note TEXT);
      CREATE TABLE url(id INTEGER PRIMARY KEY, url TEXT UNIQUE, site TEXT, kind TEXT, prio REAL DEFAULT 0, depth INT DEFAULT 0, parent TEXT, ref TEXT, state TEXT DEFAULT 'queued', outcome TEXT, status INT, at REAL);
      INSERT INTO site(site) VALUES('a.com'); INSERT INTO url(url,site) VALUES('http://a.com/','a.com');""")
    db.close()
    c = Crawl("old", By(), root=tmp_path / "runs", fetcher=make("old"), say=lambda *_: None)
    assert go(c) == "queue empty" and c.pages == 1


def test_memory_over_many_sites(web, crawl, make):
    """What the engine keeps in memory for a site is given back when the site is done."""
    c = crawl(By(), [f"http://fast-{i}.com/" for i in range(400)])
    go(c)
    f = c.fetcher
    assert c.pages == 400 and len(f._locks) == len(f._robots_locks) == len(f._naps) == 0 and f.permits.used == 0
    f2 = make("m")
    for i in range(5000):
        f2._robots[f"http://{i}.com"] = ("ok", [], 0, [])
    asyncio.run(_one(f2))
    assert len(f2._robots) <= 2000


async def _one(f):
    async with f:
        assert (await f.get("http://fast-1.org/")).ok


def test_the_ladder(web, crawl):
    web.latency = (0.2, 0.2)
    c = crawl(By(), [f"http://fast-{i}.com/{k}" for i in range(400) for k in range(2)], step_secs=1)
    c.fetcher.permits.limit, c.fixed = 6, None
    go(c)
    seen = [p for p, in c.db.execute("SELECT parallel FROM step ORDER BY at")]
    climb = seen[:seen.index(50) + 1]
    assert climb == sorted(climb) and set(climb) == {6, 12, 25, 50}, seen
    assert manners(web.log, site_of)[1] == 1
