"""Rule 1: robots.txt before anything, on every origin."""
import asyncio
import time

import pytest
from aiohttp import web as aio

from lead_engine.fetch.robots import allowed, parse_robots

TXT = {"Content-Type": "text/plain"}


def ok(rules, path):
    return allowed(rules, "http://h.example" + path)


@pytest.mark.parametrize("txt, path, want", [
    ("User-agent: *\nDisallow: /a\nAllow: /a/b", "/a/b/c", True),                 # longest match wins, whatever the order
    ("User-agent: *\nAllow: /a/b\nDisallow: /a", "/a/x", False),
    ("User-agent: *\nDisallow: /a\nAllow: /a", "/a", True),                       # a tie goes to Allow
    ("User-agent: *\nDisallow:", "/x", True),
    ("User-agent: *\nDisallow: /*.pdf$", "/x/y.pdf", False),
    ("User-agent: *\nDisallow: /*.pdf$", "/x/y.pdf?z=1", True),
    ("User-agent: *\nDisallow: /*?s=", "/shop?s=1", False),
    ("User-agent: *\nDisallow: /a%7Eb", "/a~b", False),                           # percent-encoding compares equal
    ("User-agent: *\nDisallow: /caf\u00e9", "/caf%C3%A9", False),
    ("User-agent: *\nDisallow: /a%2Ab", "/axxb", True),                           # an encoded star is a star, not a wildcard
    ("User-agent: *\nDisallow: /a%2Ab", "/a*b", False),
    ("User-agent: LeadEngineBot\nDisallow: /x\n\nUser-agent: *\nDisallow: /", "/y", True),       # our group beats *
    ("User-agent: *\nDisallow: /y\n\nuser-agent: leadenginebot/1.0\nDisallow: /x", "/x", False),
    ("User-agent: other\nUser-agent: LeadEngineBot\nDisallow: /x\n\nUser-agent: LeadEngineBot\nDisallow: /z", "/z", False),   # groups are merged
    ("User-agent: LeadEngineBotX\nDisallow: /", "/", True),                       # a longer name is somebody else
    ("\ufeffUser-agent: *\nDisallow: /x", "/x", False),
    ("User-agent: *\rDisallow: /x\r", "/x", False),
    ("Disallow: /x", "/x", False),                                                # to nobody we can read: closed
    ("Usr-agnt: *\nDisallow: /x", "/x", False),
    *[(f"User-agent: *\n{k}: /x", "/x", False) for k in ("disallow", "DISALLOW", "Dissallow", "Dissalow", "Disalow", "Diasllow", "Disallaw", " Disallow ")],
    *[(f"{k}\nDisallow: /x\n\nUser-agent: b\nDisallow: /y", "/x", False) for k in ("Useragent: *", "User agent: *", "User-agent *", "User agent *", "user_agent: *", "User-agents: *")],
    ("User-agent: b\nDisallow: /y\n\nUser agent LeadEngineBot\nDisallow: /x", "/x", False),
    ("User-agent: *\nDisallow /x", "/x", False),                                  # no colon
    ("User-agent: *\nDisallow\t/x", "/x", False),
    ("User-agent: *\nDisallow/x", "/x", False),
    ("User-agent: *\nDisallow /x:y", "/x:y", False),
    ("User-agent: *\nDisallow: /\nAllow /x", "/x", False),                        # an unclear Allow opens nothing
    ("User-agent: *\nDisallow: /\nAlow: /x", "/x", False),
    ("User-agent: *\nDisallow: /a\nUser agents are welcome to read\nDisallow: /x", "/x", False),   # a sentence does not start a group
    ("User-agent: *\nDisallowed: /x", "/x", True),                                # another word is another word
    ("User-agent: *\nDisallow", "/x", True),
    ("User-agent: *\nDisallow: /", "/robots.txt", True),
])
def test_matching(txt, path, want):
    assert ok(parse_robots(txt)[0], path) is want


def test_delay_sitemaps_and_size():
    rules, delay, maps = parse_robots("Sitemap: http://a/s.xml\nUser-agent: *\nCrawl-delay: 2.5\nDisallow: /x\nUser-agent: b\nCrawl-delay: 9\nSitemap: http://a/t.xml")
    assert delay == 2.5 and maps == ["http://a/s.xml", "http://a/t.xml"] and rules == [(False, "/x")]
    big = "User-agent: *\n" + "Disallow: /q\n" * 60_000
    assert len(parse_robots(big)[0]) > 30_000
    assert parse_robots("User-agent: *\nCrawl-delay: nan\nCrawl-delay: x\nCrawl-delay: -4")[1] == 0.0
    assert parse_robots("Sitemap https://a/s.xml\nSite-map: https://a/t.xml")[2] == ["https://a/s.xml", "https://a/t.xml"]


@pytest.mark.parametrize("line, secs", [
    ("Crawl-delay 7", 7), ("Crawl delay: 7", 7), ("crawldelay: 7", 7), ("Crawl-delay: 0,5", 0.5), ("Crawl-delay: 10s", 10), ("Crawl-delay: 2 min", 120), ("Crawl-delay: 99999999999", 1e6),
    ("Request-rate: 1/5", 5), ("Request-rate 1/10m", 600), ("Request-rate: 100/24h", 864), ("Request-rate: 30/1m 0600-0845", 2), ("Request rate: 10/s", 0.1), ("Request-rate: 0/5", 5),
    ("Request-rate: 5", 0), ("Request-rate: fast", 0), ("Crawl-delay: 3\nRequest-rate: 1/9\nCrawl-delay: 1", 9)])
def test_every_way_to_ask_for_slowness(line, secs):
    assert parse_robots("User-agent: *\n" + line + "\nDisallow: /x")[:2] == ([(False, "/x")], secs)


async def half(req):
    r = aio.StreamResponse(headers={"Content-Length": "5000", **TXT})
    await r.prepare(req)
    await r.write(b"User-agent: *\nDisallow: /secr")
    req.transport.close()
    return r


async def closes(req):
    req.transport.close()
    return aio.Response()


def to(url, status=301):
    return status, {"Location": url}, ""


def test_answers_of_the_file(web, fetch):
    """One request to robots.txt first, and the page only when the file allows it."""
    yes, no = "User-agent: *\nAllow: /", "User-agent: *\nDisallow: /"
    cases = {
        "a200.test": (yes, "ok"), "b404.test": ((404, {}, ""), "ok"), "c403.test": ((403, {}, ""), "ok"), "d410.test": ((410, {}, ""), "ok"),
        "e500.test": ((500, {}, ""), "refused:robots_closed"), "f503.test": ((503, {}, ""), "refused:robots_closed"),
        "g429.test": ((429, {}, ""), "refused:robots_closed"), "h.test": (half, "refused:robots_unreachable"),
        "i.test": (closes, "refused:robots_unreachable"), "j.test": (no, "refused:robots"), "k.test": (to("http://k2.test/r.txt"), "refused:robots"),
        "l.test": (to("/robots.txt"), "ok"), "m.test": ("<title>Just a moment...</title>", "refused:robots_closed"),
        "n.test": ((200, {**TXT, "Content-Encoding": "gzip"}, b"\x1f\x8b\x08\x00broken"), "refused:robots_unreachable"),
    }
    for h, (reply, _) in cases.items():
        web.on(h, "/robots.txt", reply)
    web.on("k2.test", "/r.txt", no)
    got = {h: r.outcome for h, r in zip(cases, fetch([f"http://{h}/page" for h in cases]))}
    assert got == {h: want for h, (_, want) in cases.items()}
    for h, (_, want) in cases.items():
        paths = [x[3] for x in web.hits(h)]
        assert paths[0] == "/robots.txt" and paths.count("/page") == (want == "ok"), (h, paths)


def test_redirect_chain_length(web, fetch):
    for host, n in (("five.test", 5), ("six.test", 6)):
        web.on(host, "/robots.txt", to("/r1"))
        for i in range(1, n):
            web.on(host, f"/r{i}", to(f"/r{i + 1}"))
        web.on(host, f"/r{n}", "User-agent: *\nDisallow: /")
    five, six = fetch(["http://five.test/x", "http://six.test/x"])
    assert five.outcome == "refused:robots"                                       # five redirects are followed
    assert six.outcome == "ok" and not web.hits("six.test", "/r6")                # the sixth is not: "unavailable" (RFC 9309 2.3.1.2)


def test_every_origin_has_its_own_file(web, fetch):
    web.on("shop.two.com", "/robots.txt", "User-agent: *\nDisallow: /")
    a, b = fetch(["http://two.com/x", "http://shop.two.com/x"])
    assert (a.outcome, b.outcome) == ("ok", "refused:robots")


def test_the_rule_is_read_for_what_is_really_sent(web, fetch):
    web.on("dots.test", "/robots.txt", "User-agent: *\nDisallow: /private")
    rs = fetch(["http://dots.test/a/../private/x", "http://dots.test/a/%2e%2e/private/x", "http://dots.test/%70rivate/x", "http://dots.test/private#x"])
    assert {r.outcome for r in rs} == {"refused:robots"} and len(web.hits("dots.test")) == 1


def test_a_page_that_redirects_into_a_closed_place(web, fetch):
    web.on("from.test", "/go", to("http://closed.test/x"))
    web.on("closed.test", "/robots.txt", "User-agent: *\nDisallow: /x")
    r, = fetch(["http://from.test/go"])
    assert r.outcome == "refused:robots" and not web.hits("closed.test", "/x")


def test_crawl_delay(web, make):
    web.on("slow.test", "/robots.txt", "User-agent: *\nCrawl-delay: 2")
    web.on("never.test", "/robots.txt", "User-agent: *\nCrawl-delay: 86400")

    async def run():
        async with make() as f:
            return await asyncio.gather(*(f.get(f"http://slow.test/{i}") for i in range(2)), f.get("http://never.test/x"))
    rs = asyncio.run(run())
    t = [x[0] for x in web.hits("slow.test")]
    assert len(t) == 3 and all(b - a >= 2.0 for a, b in zip(t, t[1:])), t         # also between robots.txt and the first page
    assert rs[2].outcome == "refused:crawl_delay" and len(web.hits("never.test")) == 1


def test_a_delay_learned_a_moment_ago_counts_from_the_send_time(web, make, tmp_path):
    """robots.txt left 0.4 s after it was booked (slow DNS). Its Crawl-delay holds from the moment it left."""
    web.on("late.test", "/robots.txt", "User-agent: *\nCrawl-delay: 2")
    dns = web.dns()
    real = dns.lookup
    dns.lookup = lambda host, port: (time.sleep(0.4), real(host, port))[1]

    async def run():
        f = make()
        f.resolver = dns
        async with f:
            return await f.get("http://late.test/x")
    assert asyncio.run(run()).ok
    t = [x[0] for x in web.hits("late.test")]
    assert len(t) == 2 and t[1] - t[0] >= 2.0, t


def test_a_known_delay_holds_for_the_whole_site(web, make):
    """Read on one origin: it counts for the robots.txt and pages of the site's other origins, and for the next run's robots.txt."""
    web.on("a.calm.com", "/robots.txt", "User-agent: *\nCrawl-delay: 2.5")
    web.on("a.calm.com", "/go", (302, {"Location": "http://b.calm.com/x"}, ""))

    async def run(name, *urls):
        async with make(name) as f:
            return [(await f.get(u)).outcome for u in urls]
    assert asyncio.run(run("one", "http://a.calm.com/go", "http://c.calm.com/y")) == ["ok", "ok"]
    assert asyncio.run(run("two", "http://b.calm.com/x")) == ["ok"]
    t = [x[0] for x in web.hits("calm.com")]
    assert len(t) == 8 and all(b - a >= 2.5 for a, b in zip(t, t[1:])), [round(b - a, 2) for a, b in zip(t, t[1:])]


def test_a_delay_too_long_to_wait_for_closes_the_whole_site(web, make):
    web.on("a.hermit.com", "/robots.txt", "User-agent: *\nRequest-rate: 100/24h")

    async def run(name, *urls):
        async with make(name) as f:
            return [(await f.get(u)).outcome for u in urls]
    t = time.time()
    assert asyncio.run(run("one", "http://a.hermit.com/", "http://b.hermit.com/")) == ["refused:crawl_delay"] * 2
    assert asyncio.run(run("two", "http://a.hermit.com/")) == ["refused:crawl_delay"]
    assert time.time() - t < 10 and len(web.hits("hermit.com")) == 1


def test_file_is_asked_once_per_run(web, make, tmp_path):
    async def run(name):
        async with make(name) as f:
            await asyncio.gather(*(f.get(f"http://once.test/{i}") for i in range(2)))
    asyncio.run(run("a")), asyncio.run(run("a"))
    assert len(web.hits("once.test", "/robots.txt")) == 1
