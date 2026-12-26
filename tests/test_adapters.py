"""Every saved adapter still reads its saved answer. No internet."""
import json

import pytest

from lead_engine.adapters import spec as S

FILES = [f for f in S.SITES.glob("*.json") if not f.name.endswith(".fixture.json")]


@pytest.mark.parametrize("f", FILES, ids=lambda f: f.stem)
def test_reads_its_fixture(f):
    sp = json.loads(f.read_text(encoding="utf-8"))
    a = json.loads(f.with_name(f.stem + ".fixture.json").read_text(encoding="utf-8"))
    got = S.rows(sp, a)
    assert len(got) == sp["fixture_rows"] >= 1
    assert json.loads(json.dumps(got[0])) == sp["fixture_first"]
    assert S.find(sp["page"])["name"] == sp["name"]


def test_paging_in_query_and_body():
    q = {"request": {"url": "https://x.example/a?page=1&q=z", "method": "GET"}, "paging": {"where": "query", "name": "page", "start": 1, "step": 1}}
    assert "page=3" in S.request(q, 2)[0] and "q=z" in S.request(q, 2)[0]
    b = {"request": {"url": "https://x.example/a", "method": "POST", "json": {"f": {"offset": 0}}}, "paging": {"where": "json", "name": "f.offset", "start": 0, "step": 20}}
    assert S.request(b, 2)[2] == {"f": {"offset": 40}} and b["request"]["json"] == {"f": {"offset": 0}}


def test_dig():
    o = {"a": {"b": [{"n": 1}, {"n": 2}, {"n": 1}]}, "t": ["x", "y"]}
    assert S.dig(o, "a.b[].n") == "1, 2" and S.dig(o, "t[]") == "x, y" and S.dig(o, "a.zz.n") is None and S.dig(o, "") is o


def test_paging_by_marker():
    from lead_engine.adapters.learn import marker
    sp = {"request": {"url": "https://x.example/a?limit=6", "method": "GET"}, "paging": {"where": "query", "name": "after", "kind": "marker", "from": "info.end"}}
    assert S.request(sp, 0)[0] == "https://x.example/a?limit=6"
    assert "after=abcdefg" in S.request(sp, 1, {"info": {"end": "abcdefg"}})[0]
    calls = [{"url": "https://x.example/a?limit=6", "answer": {"info": {"end": "abcdefg"}, "rows": []}}, {"url": "https://x.example/a?limit=6&after=abcdefg", "answer": {}}]
    assert marker(calls, {"url": calls[0]["url"], "rows": "rows"})["from"] == "info.end"


def test_bot_checks_are_never_answered():
    from lead_engine.adapters.learn import CHECKS, SECRET
    for u in ("https://luma.com/cdn-cgi/challenge-platform/h/g/precursor/1", "https://challenges.cloudflare.com/turnstile/v0/api.js", "https://www.google.com/recaptcha/api.js", "https://js.hcaptcha.com/1/api.js"):
        assert CHECKS.search(u)
    assert SECRET.search("https://a.typesense.net/multi_search?x-typesense-api-key=y") and not SECRET.search("https://x.example/a?after=abc&page=2")


def test_lists_of_people_are_no_adapter():
    from lead_engine.adapters import learn as L
    shown = " ".join(f"Asha Nair {i} Speaker number {i}" for i in range(9))
    people = [{"name": f"Asha Nair {i}", "designation": f"Speaker number {i}", "first_name": "Asha", "username": f"a{i}"} for i in range(9)]
    call = lambda url, a: {"url": url, "method": "GET", "post": None, "answer": a, "bytes": 1}  # noqa: E731
    assert not L.ranked([call("https://x.example/api/list", {"data": people})], shown)
    assert not L.ranked([call("https://x.example/api/speakers", {"data": [{"name": p["name"], "n": 1} for p in people]})], shown)
    assert L.ranked([call("https://x.example/api/groups", {"data": [{"name": p["name"], "n": i} for i, p in enumerate(people)]})], shown)


@pytest.mark.parametrize("url,body,sent", [("https://api.example/list?page=1", None, True), ("https://api.example/list?api_key=abc", None, False),
                                           ("https://api.example/list?x-typesense-api-key=abc", None, False), ("https://api.example/q", '{"token":"abc","q":1}', False),
                                           ("https://api.example/tokens-of-love?page=2", None, True)])
def test_calls_with_a_key_are_never_sent(url, body, sent):
    import asyncio
    from types import SimpleNamespace as N

    from lead_engine.adapters.learn import Watch
    asked, blocked = [], []

    class Tab:
        async def call(self, m, **k):
            blocked.append(m) if m == "Fetch.failRequest" else None

    class Fetch:
        async def get(self, u, **k):
            asked.append(u)
            return N(ok=True, outcome="ok", status=200, body=b"{}", text="{}", headers={})

    w = Watch(Tab(), Fetch(), N(final_url="https://x.example/", body=b"", headers={}), print)
    asyncio.run(w.answer({"requestId": "1", "resourceType": "XHR", "request": {"url": url, "method": "POST" if body else "GET", "headers": {}, "postData": body}}))
    assert bool(asked) == sent and bool(blocked) != sent


def test_a_parents_date_is_named_after_the_parent():
    """unstop.com: the festival's end date stood under `end_regn_dt`, the hackathon's own under a longer name."""
    from lead_engine.adapters.learn import named
    got = named(["title", "festival.name", "festival.start_date", "festival.regn.end_dt", "end_date", "festival.end_date", "regn.end_dt", "regn.min_team"])
    assert got == {"title": "title", "festival_name": "festival.name", "festival_start_date": "festival.start_date", "festival_regn_end_dt": "festival.regn.end_dt",
                   "end_date": "end_date", "festival_end_date": "festival.end_date", "regn_end_dt": "regn.end_dt", "min_team": "regn.min_team"}
