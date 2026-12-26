"""Our own line failing must not count against a site."""
import asyncio
import time

from lead_engine.fetch.line import ENOUGH, Line
from lead_engine.frontier.crawl import Crawl


class Home:
    def __init__(self):
        self.seen = []

    def on_page(self, r, row):
        self.seen.append((row["url"], r.outcome))


def crawl(make, tmp_path, urls, waits=(1.5, 1.5), timeout=2, soft_wait=0.5, parallel=50, **kw):
    f = make(timeout=timeout, parallel=parallel, dns=kw.pop("dns", None))
    f.soft_wait = soft_wait
    h, said = Home(), []
    c = Crawl("r", h, root=tmp_path / "runs", fetcher=f, waits=waits, step_secs=3600, say=said.append, **kw)
    c.add((u, "home", 1.0, 0, None, None) for u in urls)
    return c, h, said


def test_when_is_the_line_in_doubt():
    n = Line()
    assert not any(n.note(f"s{i}.com", i % 10 == 0) for i in range(200))             # 10 % dead servers are normal
    assert not n.doubtful
    assert any(n.note(f"t{i}.com", i % 3 == 0) for i in range(ENOUGH * 2))
    n = Line()
    assert not any(n.note("same.com", True) for _ in range(100))                     # one site can not do it alone
    n = Line()
    assert [n.note(f"u{i}.com", True) for i in range(9)].index(True) == 7            # eight in a row: don't wait for twenty


def test_a_bad_line_costs_no_site(web, make, tmp_path):
    """40 sites, the line dies after the first ones, comes back after a while. Every site must end with its page."""
    c, h, said = crawl(make, tmp_path, [f"http://fast-{i:05d}.example-a.test/" for i in range(40)], parallel=20)
    state = {"down_until": None, "probes": 0}
    usual = web.answer

    async def answer(req):
        if state["down_until"] and time.monotonic() < state["down_until"]:
            await asyncio.sleep(60)
        return await usual(req)
    web.answer = answer
    web._runner.server.request_handler = answer

    async def probe():
        state["probes"] += 1
        return time.monotonic() > state["down_until"]
    c.fetcher.line.probe = probe
    c.fetcher.line.wait_until_good.__func__.__defaults__ = (600.0, 0.2)

    async def run():
        state["down_until"] = time.monotonic() + 4
        return await c.go(minutes=1)
    try:
        assert asyncio.run(run()) == "queue empty"
    finally:
        c.fetcher.line.wait_until_good.__func__.__defaults__ = (600.0, 5.0)
    assert state["probes"] >= 2 and c.pages == 40, (state, c.pages, said)
    steps = [a for a, in c.db.execute("SELECT action FROM step")]
    assert any("sending paused" in a for a in steps) and any(a.startswith("line good after") for a in steps), steps
    assert c.fetcher.permits.limit == 10                                             # went on with half
    assert {o for _, o in h.seen} == {"ok"}


def test_nothing_is_sent_while_the_line_is_checked(web, make):
    async def run():
        async with make() as f:
            gate = asyncio.Event()

            async def probe():
                await gate.wait()
                return True
            f.line.probe = probe
            f._mending = asyncio.create_task(f._mend())
            await asyncio.sleep(0.05)
            t = asyncio.create_task(f.get("http://a.com/x"))
            await asyncio.sleep(0.5)
            n = len(web.log)
            gate.set()
            return n, await t
    n, r = asyncio.run(run())
    assert n == 0 and r.ok


def test_second_chance(web, make, tmp_path):
    """robots.txt silence, page silence, DNS silence: minutes later (here 1.5 s) one more try, and it works."""
    web.on("rob.com", "/robots.txt", web.never)
    web.on("pag.com", "/", web.never)
    c, h, _ = crawl(make, tmp_path, ["http://rob.com/", "http://rob.com/two", "http://pag.com/", "http://quiet.com/", "http://dead-1.com/", "http://hole-1.com/", "http://r403-1.com/"],
                    dns={"silent": ["quiet.com"]})

    async def run():
        async def heal():
            await asyncio.sleep(3)
            web.on("rob.com", "/robots.txt", "User-agent: *\nDisallow: /two")
            web.on("pag.com", "/", "hello")
            c.fetcher.resolver.silent.clear()
        t = asyncio.create_task(heal())
        why = await c.go(minutes=1)
        await t
        return why
    assert asyncio.run(run()) == "queue empty"
    got = dict(h.seen)
    assert got == {"http://rob.com/": "ok", "http://rob.com/two": "refused:robots", "http://pag.com/": "ok", "http://quiet.com/": "ok", "http://dead-1.com/": "refused:dead_dns",
                   "http://hole-1.com/": "refused:robots_unreachable", "http://r403-1.com/": "refused:http_403"}
    assert len(h.seen) == 7                                                          # the handler hears the final answer only
    assert [x[3] for x in web.hits("hole-1.com")] in (["/robots.txt"] * 2, ["/robots.txt"] * 3)   # two chances (three while the line is in doubt), never a page without robots.txt
    assert len(web.hits("r403-1.com")) == 2 and c.fetcher.resolver.asked.count("dead-1.com") == 1        # a refusal and a dead name get none
    t = [x[0] for x in web.hits("rob.com")]
    assert t[1] - t[0] > 3                                                           # 2 s timeout + 1.5 s waiting


def test_healthy_sites_are_not_held_up_by_silent_ones(web, make, tmp_path):
    c, h, _ = crawl(make, tmp_path, [f"http://hole-{i}.com/" for i in range(5)] + [f"http://fast-{i}.com/" for i in range(60)], waits=(30, 30))
    t = time.time()

    async def run():
        go = asyncio.create_task(c.go())
        while c.pages < 60:
            await asyncio.sleep(0.05)
        secs = time.time() - t
        c.halt("seen enough")
        await go
        return secs
    assert asyncio.run(run()) < 10
    assert c.db.execute("SELECT count(*) FROM site WHERE state='waiting'").fetchone()[0] == 5      # and the same run can go on later
