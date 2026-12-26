"""`jobs <url>` when a company has no job system: the list on its own careers page is read, and the answer says so. The network is a dict."""
import asyncio

import pytest

from lead_engine.extract.lab import Replay
from lead_engine.jobs import api

from test_steps import LONG, html

SITE = "https://pumpworks.example.in"
JOBS = ["Backend Developer", "Kernel Engineer", "Office Manager", "Sales Executive", "Graphics Designer"]


class Net(Replay):
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return None


def run(monkeypatch, url, pages):
    net = Net(pages)
    monkeypatch.setattr(api, "Fetcher", lambda *a, **k: net)
    monkeypatch.setattr(api, "PacedLedger", lambda run: None)
    return asyncio.run(api.jobs_for(url, "test", say=lambda *a: None)), net


def listing(names, path="/jobs/", place=True):
    towns = ("Pune", "Kochi", "Delhi")
    return html("<h1>Open positions</h1><div class='list'>" + "".join(f"<div class='row'><h3><a href='{path}{n.lower().replace(' ', '-')}'>{n}</a></h3>" + (f"<p class='location'>{towns[i % 3]}</p>" if place else "") + "</div>" for i, n in enumerate(names)) + "</div>", "Open positions")


def test_the_careers_page_itself_is_read_and_it_says_so(monkeypatch):
    t, net = run(monkeypatch, SITE + "/jobs", {SITE: html(f"<h1>Pumpworks</h1><p>{LONG}</p>"), SITE + "/": html(f"<h1>Pumpworks</h1><p>{LONG}</p>"), SITE + "/jobs": listing(JOBS)})
    assert sorted(r["title"] for r in t["rows"]) == sorted(JOBS)
    assert all(r["method"].startswith("read from the careers page itself") and r["source_url"] == SITE + "/jobs" and "/jobs/" in r["job_url"] for r in t["rows"])
    assert "No machine-readable job list was found" in t["notes"]
    assert net.asked.count(SITE + "/jobs") == 1                                                       # both ways of reading share one visit


@pytest.mark.parametrize("names, path", [
    (["Anna Abel", "Ben Bose", "Cara Cole", "Dev Dutt", "Eva Eden"], "/team/"), (["Health insurance", "Paid holidays", "Free lunch", "Yoga room", "Flexible hours"], "/benefits/"),
    (["How we work", "Our new plant", "Ten years of pumps", "A day in Kochi", "Water for schools"], "/blog/")])
def test_other_lists_on_a_careers_page_are_no_jobs(monkeypatch, names, path):
    t, _ = run(monkeypatch, SITE + "/careers", {SITE + "/careers": listing(names, path, place=False)})
    assert t["rows"] == []


def test_a_page_is_kept_but_not_a_cut_one_or_a_form():
    class F:
        n = 0

        async def get(self, url, **k):
            F.n += 1
            r = await Replay({url: "x"}).get(url)
            r.truncated = "cut" in url
            return r

    async def go():
        k = api.Kept(F())
        for u, kw in (("https://a.example/1", {}), ("https://a.example/1", {"max_body": 9}), ("https://a.example/cut", {}), ("https://a.example/cut", {}), ("https://a.example/1", {"json": {"q": 1}})):
            await k.get(u, **kw)
    asyncio.run(go())
    assert F.n == 4
