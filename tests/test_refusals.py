"""Rule 3: a refusal is final, also after a restart. Silence is not a refusal, but never opens a door either."""
import asyncio

import pytest
from aiohttp import web as aio
from fakeweb import CHALLENGE

from lead_engine.fetch.ledger import Ledger
from lead_engine.fetch.verdict import challenge


@pytest.mark.parametrize("name, reply", [
    ("h429", (429, {}, "")), ("h503", (503, {"Retry-After": "1"}, "")), ("chal", CHALLENGE), ("chal403", (403, {}, CHALLENGE)),
    ("cf", (403, {"cf-mitigated": "challenge"}, "x")), ("aws", (202, {"x-amzn-waf-action": "challenge"}, "")),
])
def test_first_refusal_parks_the_site(web, make, name, reply):
    host = f"www.{name}.com"
    web.on(host, "/no", reply)

    async def run(urls):
        async with make("same-run") as f:
            return [(await f.get(u)).outcome for u in urls]
    out = asyncio.run(run([f"http://{host}/ok", f"http://{host}/no", f"http://{host}/ok", f"http://other.{name}.com/ok"]))
    assert out[0] == "ok" and out[1].startswith("refused:") and out[2:] == ["refused:parked"] * 2
    n = len(web.log)
    assert asyncio.run(run([f"http://{host}/ok"])) == ["refused:parked"]            # restarted with the same run name
    assert len(web.log) == n == 3


def test_forbidden_twice_in_a_row(web, make):
    async def run():
        async with make() as f:
            return [(await f.get(f"http://{u}")).outcome for u in ("a.com/no", "a.com/ok", "a.com/no2", "a.com/no3", "a.com/ok")]
    for p, s in (("/no", 403), ("/no2", 401), ("/no3", 403)):
        web.on("a.com", p, (s, {}, ""))
    assert asyncio.run(run()) == ["refused:http_403", "ok", "refused:http_401", "refused:http_403", "refused:parked"]
    assert len(web.hits("a.com")) == 5


def test_strikes_survive_a_restart(web, make):
    web.on("b.com", "/no", (403, {}, ""))
    web.on("b.com", "/no2", (403, {}, ""))

    async def run(u):
        async with make("r") as f:
            return (await f.get(u)).outcome
    asyncio.run(run("http://b.com/no")), asyncio.run(run("http://b.com/no2"))
    assert asyncio.run(run("http://b.com/ok")) == "refused:parked"


@pytest.mark.parametrize("status, second", [(429, "refused:parked"), (503, "refused:parked"), (403, "ok")])
@pytest.mark.parametrize("breaks", [True, False])
def test_a_refusal_whose_page_never_arrives_is_a_refusal(web, make, status, second, breaks):
    """The status line says no, then the line breaks or falls silent. That is no timeout to be asked again."""
    async def cut(req):
        resp = aio.StreamResponse(status=status, headers={"Content-Length": "5000", "Content-Type": "text/html"})
        await resp.prepare(req)
        await resp.write(b"<html>slow d")
        if not breaks:
            await asyncio.sleep(30)
        req.transport.close()
        return resp
    web.on("cut.com", "/no", cut)

    async def run():
        async with make(timeout=1.5) as f:
            return [(r.outcome, r.soft) for r in [await f.get("http://cut.com/no"), await f.get("http://cut.com/ok")]]
    assert asyncio.run(run()) == [(f"refused:http_{status}", False), (second, False)]


def test_a_refusal_is_on_disk_before_the_site_is_free(web, make, tmp_path):
    """Killed the moment the request is closed in the ledger: the site is parked already."""
    class Look(Ledger):
        def end(self, rid, site, *a):
            seen.append(self.db.execute("SELECT reason FROM parked WHERE site=?", (site,)).fetchall())
            super().end(rid, site, *a)
    seen = []
    web.on("z.com", "/no", (429, {}, "x"))
    web.on("y.com", "/no", CHALLENGE)

    async def run():
        async with make(ledger=Look("t", path=tmp_path / "look.sqlite")) as f:
            for u in ("http://z.com/no", "http://y.com/no"):
                await f.get(u)
    asyncio.run(run())
    assert seen[0] == seen[2] == [] and seen[1] == [("http_429",)] and seen[3][0][0].startswith("challenge:")


def moved(to):
    return 301, {"Location": to}, ""


@pytest.mark.parametrize("status", [403, 404, 200])
def test_a_robots_file_reached_by_redirect_is_asked_once(web, make, status):
    """http://www.x sends robots.txt and page on to another origin. Its robots.txt is one file, asked for once, whatever it answers."""
    for h in ("www.one.com", "www.two.com"):
        web.on(h, "/robots.txt", moved("http://shop.one.com/robots.txt"))
        web.on(h, "/", moved("http://shop.one.com/"))
    web.on("shop.one.com", "/robots.txt", (status, {"Content-Type": "text/plain"}, "User-agent: *\nDisallow: /shut"))

    async def run():
        async with make() as f:
            return [(await f.get(u)).outcome for u in ("http://www.one.com/", "http://www.two.com/", "http://shop.one.com/shut", "http://www.one.com/shut")]
    out = asyncio.run(run())
    assert out == ["ok", "ok"] + ["refused:robots" if status == 200 else "ok"] * 2
    assert len(web.hits("shop.one.com", "/robots.txt")) == 1 and len(web.hits("www.two.com", "/robots.txt")) == 1


@pytest.mark.parametrize("status", [401, 403, 451])
def test_a_refused_address_is_never_asked_again(web, make, status):
    """Straight, by another spelling, through a redirect, by POST, as somebody's robots.txt, after a restart: the door stays shut."""
    web.on("shy.com", "/a~b", (status, {}, ""))
    web.on("way.com", "/go", moved("http://shy.com/a%7eb"))
    web.on("way.com", "/robots.txt", moved("http://shy.com/a~b"))

    async def run(urls, name="r"):
        async with make(name) as f:
            return [(await f.get(u, **kw)).outcome for u, kw in urls]
    no = f"refused:http_{status}"
    first = [("http://shy.com/a~b", {}), ("http://shy.com/fine", {}), ("http://shy.com/a%7Eb", {}), ("http://SHY.com:80/a~b#x", {}), ("http://way.com/go", {}), ("http://shy.com/a~b", {"method": "POST", "data": "x"}), ("http://shy.com/fine2", {})]
    assert asyncio.run(run(first)) == [no, "ok", no, no, no, no, "ok"]
    assert asyncio.run(run(first[:2])) == [no, "ok"]                                 # a new process with the same run name
    assert len(web.hits("shy.com", "/a~b")) == 1 and not web.hits("shy.com", "/a%7eb") and len(web.hits("way.com", "/robots.txt")) == 1
    assert asyncio.run(run(first[:1], "other-run")) == [no] and len(web.hits("shy.com", "/a~b")) == 2      # another run may ask once


def test_a_refusal_seen_by_another_process_counts(web, make):
    """Two Fetchers of one run with one ledger file; the second was open before the first one was refused."""
    web.on("shy.com", "/x", (403, {}, ""))

    async def run():
        async with make("r") as f, make("r") as g:
            assert (await g.get("http://shy.com/ok")).ok
            return [(await f.get("http://shy.com/x")).outcome, (await g.get("http://shy.com/x")).outcome, (await g.get("http://shy.com/ok2")).outcome]
    assert asyncio.run(run()) == ["refused:http_403", "refused:http_403", "ok"] and len(web.hits("shy.com", "/x")) == 1


def test_a_run_begun_by_older_code_keeps_its_refusals(web, make, tmp_path):
    """Older code wrote 401/403 only into the request log."""
    led = Ledger("old", path=tmp_path / "ledger.sqlite")
    led.db.execute("INSERT INTO request(run,site,url,kind,t0,t1,status) VALUES('old','shy.com','http://shy.com/x','page',1,2,403)")
    led.close()

    async def run():
        async with make("old") as f:
            return (await f.get("http://shy.com/x")).outcome
    assert asyncio.run(run()) == "refused:http_403" and not web.hits("shy.com", "/x")


def test_the_next_run_is_slower_on_a_site_that_said_too_many(web, make):
    web.on("tired.com", "/no", (429, {}, ""))

    async def run(name, *paths):
        async with make(name) as f:
            return [(await f.get("http://tired.com" + p)).outcome for p in paths]
    assert asyncio.run(run("monday", "/a", "/no")) == ["ok", "refused:http_429"]
    n = len(web.log)
    assert asyncio.run(run("tuesday", "/a", "/b")) == ["ok", "ok"]
    t = [x[0] for x in web.log[n:]]
    assert len(t) == 3 and all(b - a >= 3.0 for a, b in zip(t, t[1:])), t


def test_waiting_requests_are_not_sent_after_the_refusal(web, make):
    """Ten URLs of one site are already waiting for their second when the first one is refused."""
    web.on("q.com", "*", (429, {}, ""))

    async def run():
        async with make() as f:
            return [r.outcome for r in await asyncio.gather(*(f.get(f"http://q.com/{i}") for i in range(10)))]
    out = asyncio.run(run())
    assert out.count("refused:http_429") == 1 and out.count("refused:parked") == 9 and len(web.hits("q.com")) == 2


def test_refusal_on_a_redirect_target(web, fetch):
    web.on("one.com", "/go", (302, {"Location": "http://two.com/x"}, ""))
    web.on("two.com", "/x", (429, {}, ""))
    r, = fetch(["http://one.com/go"])
    assert r.outcome == "refused:http_429" and not r.ok


def test_silence(web, make):
    """robots.txt that does not arrive: closed for now, asked again later, closed for good after the second silence."""
    web.on("m.com", "/robots.txt", web.never)

    async def run():
        async with make(timeout=1) as f:
            f.soft_wait = 1.5
            a = await f.get("http://m.com/x")
            b = await f.get("http://m.com/x")                                       # at once: not even asked
            await asyncio.sleep(1.6)
            c = await f.get("http://m.com/x")
            await asyncio.sleep(1.6)
            return a, b, c, await f.get("http://m.com/x")
    a, b, c, d = asyncio.run(run())
    assert [x.outcome for x in (a, b, c, d)] == ["refused:robots_unreachable"] * 4 and [x.soft for x in (a, b, c, d)] == [True, True, False, False]
    assert [x[3] for x in web.log] == ["/robots.txt"] * 2                           # never a page without an answer


def test_silence_then_an_answer(web, make):
    web.on("n.com", "/robots.txt", web.never)

    async def run():
        async with make(timeout=1) as f:
            f.soft_wait = 0
            a = await f.get("http://n.com/x")
            web.on("n.com", "/robots.txt", "User-agent: *\nDisallow: /y")
            return a, await f.get("http://n.com/x"), await f.get("http://n.com/y")
    a, b, c = asyncio.run(run())
    assert a.soft and b.ok and c.outcome == "refused:robots"


def test_dead_name_and_silent_dns(web, make):
    async def run():
        async with make(dns={"silent": ["quiet.com"]}) as f:
            f.soft_wait = 0
            r = [await f.get(u) for u in ("http://dead-1.com/", "http://dead-1.com/", "http://quiet.com/")]
            f.resolver.silent.clear()
            return r + [await f.get("http://quiet.com/")], f.resolver.asked
    (a, b, c, d), asked = asyncio.run(run())
    assert (a.outcome, a.soft, b.outcome) == ("refused:dead_dns", False, "refused:dead_dns") and asked.count("dead-1.com") == 1
    assert (c.outcome, c.soft) == ("refused:dns_timeout", True) and d.ok


def test_challenge_pages_are_not_seen_in_normal_pages():
    assert challenge(b"<html><title>How we test Cloudflare Turnstile</title>" + b"x" * 7000 + b"</html>") is None
    assert challenge(b"<html><title>Contact</title><script src='https://challenges.cloudflare.com/turnstile/v0/api.js'></script>" + b"y" * 9000) is None
