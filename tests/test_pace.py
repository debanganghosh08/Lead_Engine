"""Rule 2: one request a second per registrable domain, one in flight, over everything, checked on the server's side."""
import asyncio
import json
import random
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest
from aiohttp import web as aio
from fakeweb import manners

from lead_engine.config import MAX_PARALLEL
from lead_engine.fetch.guard import site_of
from lead_engine.fetch.ledger import Ledger, holder_alive

HERE = Path(__file__).parent


def test_subdomains_redirects_and_robots_share_one_second(web, make):
    """Three sub-domains (three robots.txt files), redirects between them, a slow answer: still one request a second."""
    async def slow(_):
        await asyncio.sleep(1.5)
        return aio.Response(text="slow")
    web.on("a.many.com", "/r", (302, {"Location": "http://b.many.com/x"}, ""))
    web.on("b.many.com", "/slow", slow)

    async def run():
        async with make() as f:
            return await asyncio.gather(*(f.get(u) for u in ("http://a.many.com/r", "http://b.many.com/slow", "http://c.many.com/y", "http://many.com/z")))
    rs = asyncio.run(run())
    assert [r.outcome for r in rs] == ["ok"] * 4
    gap, most = manners(web.log, site_of)
    assert len(web.log) == 9 and gap >= 1.0 and most == 1, (gap, most)


def test_other_sites_do_not_wait(web, make):
    async def run():
        async with make() as f:
            t = time.time()
            await asyncio.gather(*(f.get(f"http://fast{i:05d}.example-a.test/") for i in range(40)))
            return time.time() - t
    assert asyncio.run(run()) < 6
    assert manners(web.log, site_of)[0] >= 1.0


def test_the_second_counts_from_when_the_request_left(web, make):
    """Slow DNS: the request leaves 1.2 s after it was booked. The next one must still wait a full second after that."""
    dns = web.dns()
    real = dns.lookup

    def lookup(host, port):
        time.sleep(1.2)
        return real(host, port)
    dns.lookup = lookup

    async def run():
        f = make()
        f.resolver = dns
        async with f:
            return await f.get("http://late.test/x")
    assert asyncio.run(run()).ok
    assert manners(web.log, site_of)[0] >= 1.0


def test_the_second_counts_from_when_the_request_left_after_a_slow_booking(web, make, tmp_path):
    """The ledger's commit takes 0.2 s (busy disk): that time is no part of the second."""
    class Slow(Ledger):
        def start(self, *a):
            got = super().start(*a)
            time.sleep(0.2 if got[0] and got[0] % 2 else 0)
            return got

    async def run():
        async with make(ledger=Slow("t", path=tmp_path / "slow.sqlite")) as f:
            return await asyncio.gather(*(f.get(f"http://slowdisk.test/{i}") for i in range(4)))
    assert all(r.ok for r in asyncio.run(run()))
    assert manners(web.log, site_of)[0] >= 1.0


def test_a_busy_ledger_never_shortens_the_second(web, make, tmp_path):
    """Another process keeps the ledger's write lock for up to 0.25 s, again and again, as a loader does."""
    led, stop = Ledger("t", path=tmp_path / "busy.sqlite"), threading.Event()

    def hog():
        db = sqlite3.connect(tmp_path / "busy.sqlite", timeout=30, isolation_level=None)
        while not stop.is_set():
            db.execute("BEGIN IMMEDIATE")
            time.sleep(random.uniform(0.05, 0.25))
            db.execute("COMMIT")
            time.sleep(random.uniform(0.02, 0.1))
        db.close()
    t = threading.Thread(target=hog)
    t.start()

    async def run():
        async with make(ledger=led) as f:
            return await asyncio.gather(*(f.get(f"http://fast-{i}.com/{j}") for i in range(12) for j in range(5)))
    try:
        assert all(r.ok for r in asyncio.run(run()))
    finally:
        stop.set()
        t.join()
    gap, most = manners(web.log, site_of)
    assert gap >= 1.0 and most == 1, (gap, most)


def test_a_dropped_idle_connection_is_not_hammered(web, make):
    """The server closes a kept connection when the second request comes. aiohttp alone would send it twice at once."""
    seen = []

    async def flaky(req):
        seen.append(time.perf_counter())
        if len(seen) == 1:
            req.transport.close()
        return aio.Response(text="fine")
    web.on("flaky.test", "/x", flaky)

    async def run():
        async with make() as f:
            return await f.get("http://flaky.test/x")
    assert asyncio.run(run()).ok and len(seen) == 2
    assert manners(web.log, site_of)[0] >= 1.0


def test_two_fetchers_in_one_process(web, make, tmp_path):
    async def run():
        async with make("a") as f, make("b") as g:
            await asyncio.gather(*(x.get(f"http://shared.test/{n}{i}") for n, x in (("f", f), ("g", g)) for i in range(2)))
    asyncio.run(run())
    gap, most = manners(web.log, site_of)
    assert len(web.log) == 6 and gap >= 1.0 and most == 1


def worker(web, tmp_path, run, urls, *more):
    return subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(HERE / "worker.py"), "get", str(web.port), str(tmp_path), run, json.dumps(urls), *more],
                            stdout=subprocess.PIPE, text=True)


def test_two_processes_share_the_second(web, tmp_path):
    ps = [worker(web, tmp_path, r, [f"http://{h}.both.com/{r}{i}" for i in range(3) for h in ("a", "b")]) for r in ("one", "two")]
    out = [json.loads(p.communicate(timeout=90)[0].splitlines()[-1]) for p in ps]
    assert all(o == "ok" for x in out for o in x)
    gap, most = manners(web.log, site_of)
    assert len(web.log) == 16 and gap >= 1.0 and most == 1, (len(web.log), gap, most)


def test_fifty_in_total_over_all_processes(web, tmp_path):
    """Two processes with 50 slots each: together never more than 50 requests open, and both get their share."""
    web.latency = (0.8, 0.8)
    ps = [worker(web, tmp_path, r, [f"http://{r}-{i}.com/" for i in range(60)]) for r in ("one", "two")]
    out = [json.loads(p.communicate(timeout=120)[0].splitlines()[-1]) for p in ps]
    assert out == [["ok"] * 60] * 2 and len(web.log) == 240
    edges = sorted([(x[0], 1, x[2][:3]) for x in web.log] + [(x[1], -1, x[2][:3]) for x in web.log])
    n, top, together = {"one": 0, "two": 0}, 0, 0
    for _, d, who in edges:
        n[who] += d
        top, together = max(top, sum(n.values())), max(together, min(n.values()))
    assert 40 <= top <= MAX_PARALLEL and together >= 5, (top, together)


def test_dead_processes_use_no_slots(tmp_path):
    led, now = Ledger("x", path=tmp_path / "l.sqlite"), time.time()
    me = psutil.Process()

    def hold(pid, born):
        led.db.execute("DELETE FROM site")
        led.db.executemany("INSERT INTO site VALUES(?,?,?,NULL,?,?,0)", [(f"{i}.com", now + 1, born, now + 800, pid) for i in range(MAX_PARALLEL)])
        return led.start("new.com", "http://new.com/", "page", 0, 20, 50)
    assert hold(999_999, now)[0] and hold(me.pid, now)[0] is None             # nobody has that id; and 50 of a live one
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        assert hold(child.pid, now - 500)[0]                                       # the id lives on in a younger process
        assert hold(child.pid, now + 5) == (None, 0.25)
        t = time.perf_counter()
        for _ in range(200):
            led.start("new.com", "http://new.com/", "page", 0, 20, 50)
        assert (time.perf_counter() - t) / 200 < 0.005                             # it runs on every request
    finally:
        child.kill()


def test_killed_process_leaves_the_site_free(web, tmp_path, make):
    """Process A is killed with a request open (time limit 900 s). B may ask after the normal gap, not after the lease."""
    web.on("held.test", "/robots.txt", web.never)
    p = worker(web, tmp_path, "a", ["http://held.test/x"], "900")
    pid = int(p.stdout.readline())
    while not web.hits("held.test"):
        time.sleep(0.02)
    asked = web.log[0][0]
    psutil.Process(pid).kill()
    p.wait()
    web.on("held.test", "/robots.txt", "User-agent: *\nAllow: /")

    async def run():
        async with make("b") as f:
            return await f.get("http://held.test/x")
    assert asyncio.run(run()).ok
    waited = web.log[1][0] - asked
    assert 1.0 <= waited < 6, waited


def test_a_dead_process_took_its_last_send_time_with_it(tmp_path):
    """Killed after the request left and before that was written down: the next one waits a full second from when it finds out."""
    led, now = Ledger("x", path=tmp_path / "l.sqlite"), time.time()
    led.db.execute("INSERT INTO site VALUES('s.com',?,?,NULL,?,999999,0)", (now - 0.01, now - 1.06, now + 80))
    rid, wait = led.start("s.com", "http://s.com/", "page", 0, 20, 50)
    assert rid is None and 1.0 < wait <= 1.05 and led.start("s.com", "http://s.com/", "page", 0, 20, 50)[1] > 0.9
    time.sleep(wait)
    assert led.start("s.com", "http://s.com/", "page", 0, 20, 50)[0]


def test_a_reused_process_id_holds_nothing(tmp_path):
    """The lease of a dead process whose id now belongs to a younger process."""
    me = psutil.Process().create_time()
    assert holder_alive(psutil.Process().pid, me + 5) and not holder_alive(psutil.Process().pid, me - 60)
    led = Ledger("x", path=tmp_path / "l.sqlite")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        now = time.time()
        led.db.execute("INSERT INTO site VALUES('s.com',?,?,NULL,?,?,0)", (now - 5, now - 100, now + 800, child.pid))
        assert led.ready_in("s.com") == 0
        led.db.execute("UPDATE site SET last_start=?", (now + 5,))
        assert 0 < led.ready_in("s.com") <= 0.25 or led.ready_in("s.com") <= 1.1   # really held: looks again soon
    finally:
        child.kill()


def test_clock_set_back(tmp_path):
    t = [1_000_000.0]
    led = Ledger("x", path=tmp_path / "l.sqlite", clock=lambda: t[0])
    rid, _ = led.start("s.com", "u", "page", 0, 90, 1)
    led.end(rid, "s.com", 200, 1, None)
    t[0] -= 86400
    assert led.ready_in("s.com") < 1.2


def test_never_more_than_fifty_over_all_processes(tmp_path):
    a, b = (Ledger(n, path=tmp_path / "l.sqlite") for n in "ab")
    rids = [a.start(f"s{i}.com", "u", "page", 0, 90, 50)[0] for i in range(MAX_PARALLEL)]
    assert all(rids) and b.start("other.com", "u", "page", 0, 90, 1)[0] is None
    a.end(rids[0], "s0.com", 200, 0, None)
    assert b.start("other.com", "u", "page", 0, 90, 1)[0]


@pytest.mark.parametrize("ask", [51, 500, 10**6])
def test_the_limit_can_not_be_raised(make, ask):
    f = make(parallel=ask)
    assert f.permits.limit == MAX_PARALLEL
    f.permits.limit = ask
    asyncio.run(f.permits.resize(ask))
    assert f.permits.limit == MAX_PARALLEL
