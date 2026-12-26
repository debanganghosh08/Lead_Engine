"""The graph loop on a made-up web, the arms, and the hub reader. No internet."""
import asyncio
import sqlite3
import time

import pytest

from lead_engine.graph import api
from lead_engine.graph.bandit import Arm
from lead_engine.graph.fit import address_near, GB_PC, judge, place_of
from lead_engine.graph.hubread import next_page, read_hub, read_profile
from lead_engine.graph.store import undo_same_as

from smallweb import fetcher, serve


async def _grow(tmp, run="t", first_limit=None, seeds=None, **kw):
    runner, port, log = await serve()
    try:
        whys = []
        for lim in ([first_limit] if first_limit else []) + [None]:
            whys.append(await api.grow([s.replace("PORT", str(port)) for s in (seeds or ["http://turnedparts.org.uk:PORT/"])], "engineering and manufacturing", "United Kingdom", run, None, lim, None,
                                       say=kw.pop("say", lambda s: None), fetcher=fetcher(run, tmp), root=tmp, workers=0, **kw))
        return whys, log
    finally:
        await runner.cleanup()


@pytest.fixture(scope="module")
def grown(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("runs")
    whys, log = asyncio.run(_grow(tmp))
    return tmp, whys, log


def test_finds_hubs_by_itself_and_stops(grown):
    tmp, whys, _ = grown
    s = api.summary("t", tmp)
    hubs = {h["site"]: h for h in s["hubs"]}
    assert whys[-1].startswith("it dried up")
    assert hubs["valvemakers.org.uk"]["new_l3"] == 11                       # 12 members, one redirects to another
    assert hubs["gearguild.co.uk"]["new_l3"] == 9                           # only linked from one member's own site
    assert hubs["pumpfederation.org.uk"]["state"] == "closed"
    assert "pixelshop-studio.co.uk" not in hubs or hubs["pixelshop-studio.co.uk"]["companies"] == 0


def test_seed_list_is_never_counted_and_paths_are_kept(grown):
    tmp = grown[0]
    r = {x["key"]: x for x in api.records("t", tmp)}
    assert r["abel-turning.co.uk"]["seed_list"] and r["abel-turning.co.uk"]["level"] == "L3"
    assert api.snapshot("t", tmp)["new_l3"] == 20 == sum(x["level"] == "L3" and x["new"] for x in r.values())
    assert [p[1] for p in r["gearm-gears.co.uk"]["path"]] == ["turnedparts.org.uk", "metal-alliance.org.uk", "valvemakers.org.uk", "valveaworks.co.uk", "gearguild.co.uk", "gearm-gears.co.uk"]
    assert r["stuttgart-ventile.de"]["level"] == "L2" and "no United Kingdom" in r["stuttgart-ventile.de"]["why"]
    x = r["valvebworks.co.uk"]
    assert x["name"] == "Valveb Works Ltd" and x["phones"][0]["value"].startswith("+44113") and x["phones"][0]["url"] and x["postcode"] and x["emails"][0]["value"] == "sales@valvebworks.co.uk"


def test_a_hub_of_another_trade_spreads_nothing(grown):
    tmp, _, log = grown
    s = api.summary("t", tmp)
    assert {h["site"] for h in s["hubs"]} & {"longhorns.org.uk", "sheepsociety.org.uk"} == {"longhorns.org.uk"}
    assert not [x for x in log if x[0] == "sheepsociety.org.uk"]
    assert "visit @ hubs of other trades" in {a["name"] for a in s["arms"]} and "visit @ longhorns.org.uk" not in {a["name"] for a in s["arms"]}


def test_refusals_and_robots_hold(grown):
    log = grown[2]
    assert ("quietguild.org.uk", "/members") not in log
    assert log.count(("pumpfederation.org.uk", "/members")) == 1
    assert not any("facebook" in h for h, _ in log)


def test_snapshot_shape_and_speed(grown):
    tmp = grown[0]
    t = time.time()
    s = api.snapshot("t", tmp)
    assert time.time() - t < 0.2
    assert s["nodes"][0]["k"] == "seed" and {n["k"] for n in s["nodes"]} == {"seed", "hub", "company"}
    ids = set()
    for n in s["nodes"]:
        assert n["p"] is None or n["p"] in ids                              # a parent always comes first
        ids.add(n["id"])
    assert s["curve_x"] == "requests" and sum(c[1] for c in s["curve"]) == 20 and s["waiting"] == 0
    assert set(s["counts"]) == {"L0", "L1", "L2", "L3"} and s["hubs"] >= 3
    assert (tmp / "t" / "yield.svg").exists()


def test_exports_accept_the_records(grown, tmp_path):
    from lead_engine.app.export import write
    files, n = write(api.records("t", grown[0]), "g", out=tmp_path)
    assert n == len(api.records("t", grown[0])) and "turnedparts" in files["csv"].read_text(encoding="utf-8-sig")


def test_same_as_is_a_link_and_can_be_undone(grown):
    tmp = grown[0]
    assert "valvelworks.co.uk" not in {r["key"] for r in api.records("t", tmp)} or "valvekworks.co.uk" not in {r["key"] for r in api.records("t", tmp)}
    db = sqlite3.connect(tmp / "t" / "graph.sqlite")
    a, b = db.execute("SELECT x.key, y.key FROM edge e JOIN node x ON x.id=e.src JOIN node y ON y.id=e.dst WHERE e.kind='SAME_AS'").fetchone()
    n = len(api.records("t", tmp))
    assert undo_same_as("t", a, b, tmp) == 1
    assert len(api.records("t", tmp)) >= n and db.execute("SELECT count(*) FROM edge WHERE kind='SAME_AS' AND active=1").fetchone()[0] == 0


def test_stop_and_resume_asks_nothing_twice(tmp_path):
    whys, log = asyncio.run(_grow(tmp_path, first_limit=25))
    assert "25 requests" in whys[0] and whys[1].startswith("it dried up")
    pages = [x for x in log if x[1] != "/robots.txt"]
    twice = {x for x in pages if pages.count(x) > 1}
    assert twice <= {("valvekworks.co.uk", "/")}                           # its old address valvelworks redirects there, so it is served once more
    assert api.snapshot("t", tmp_path)["new_l3"] == 20


def test_a_long_seed_list_is_read_to_the_end(tmp_path):
    """120 good companies on the seed page, no other hub: all are read, none counts as new, then it stops by itself."""
    import smallweb
    old = smallweb.build

    def build(port):
        w, names = old(port), [(f"firm{i}-works.co.uk", f"Firm{i} Works Ltd") for i in range(120)]
        w["longlist.org.uk"] = {"/": smallweb.page("Factory list", "<ul>" + "".join(f"<li><a href='http://{d}:PORT/'>{n}</a></li>" for d, n in names) + "</ul>")}
        w.update({d: {"/": smallweb.company(n, i)} for i, (d, n) in enumerate(names)})
        return w
    smallweb.build = build
    try:
        whys, _ = asyncio.run(_grow(tmp_path, seeds=["http://longlist.org.uk:PORT/"]))
    finally:
        smallweb.build = old
    s = api.snapshot("t", tmp_path)
    assert whys[-1].startswith("it dried up") and s["new_l3"] == 0 and s["waiting"] == 0 and s["counts"]["L3"] == 120


def test_a_company_can_be_the_seed(tmp_path):
    asyncio.run(_grow(tmp_path, seeds=["http://valveaworks.co.uk:PORT/"]))
    s = api.summary("t", tmp_path)
    assert {h["site"]: h["new_l3"] for h in s["hubs"]}["gearguild.co.uk"] == 9


def test_arm_sleeps_after_150_dry_requests_and_wakes_on_late_credit():
    a = Arm("x")
    for _ in range(149):
        a.pay(1, 0, 0)
    assert a.state == "awake"
    a.pay(1, 0, 0)
    assert a.state == "asleep"
    a.credit(1, 5)
    assert a.state == "awake"
    a.close("the site refused")
    assert a.state == "closed" and Arm("new").value(100) > a.value(100)


def test_read_hub_logo_wall_and_showmore():
    cards = "".join(f"<div class=card><img alt='Acme {c} Ltd logo'><a href='https://acme{c}.co.uk'>Visit Website</a></div>" for c in "abcdef")
    h = f"<html><body><h1>Member directory</h1>{cards}<a href='/ajax/?q=&page='>Show more</a><footer><a href='https://maker.io'>Site by Maker</a></footer></body></html>"
    p = read_hub(h, "https://hub.org.uk/members")
    assert [c[2] for c in p.companies][:2] == ["Acme a Ltd", "Acme b Ltd"] and len(p.companies) == 6
    assert p.pages == ["https://hub.org.uk/ajax/?q=&page=2"] and next_page(p.pages[0]).endswith("page=3") and "maker.io" in p.frame_domains


def test_profile_prefers_the_site_that_matches_the_name():
    h = "<body><h1>Faulkner Moulds</h1><p><a href='https://cadsoft.com'>CAD</a> <a href='https://faulknermoulds.net/x'>design</a></p></body>"
    assert read_profile(h, "https://hub.co.uk/suppliers/faulkner")[0] == "faulknermoulds.net"


def test_fit_needs_the_place_on_its_own_site():
    assert address_near("Works\nUnit 2, Mill Lane\nLeeds LS1 4AP\nTel", GB_PC)[1] == "LS1 4AP"
    head = [{"title": "Acme Insurance brokers for manufacturers", "h1": "", "site_name": "", "desc": ""}]
    rec = {"key": "a.co.uk", "name": "Acme", "level": "L2", "final_url": "https://a.co.uk/", "phones": [{"value": "+441134960000", "type": "fixed", "how": "tel_link"}], "emails": []}
    out = judge(dict(rec), head, "manufacturing engineering valves pumps cnc LS1 4AP", "engineering and manufacturing", place_of("United Kingdom"), "")
    assert out["level"] == "L2" and "insurance" in out["why"]


def test_low_memory_pauses_and_goes_on(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from lead_engine.graph import engine
    calls, said = [0], []

    def memory():
        calls[0] += 1
        return SimpleNamespace(available=(1.0 if 20 < calls[0] < 40 else 8.0) * 2**30)
    monkeypatch.setattr(engine, "psutil", SimpleNamespace(virtual_memory=memory))
    whys, _ = asyncio.run(_grow(tmp_path, say=said.append))
    assert whys[-1].startswith("it dried up") and any("paused" in x for x in said)
    assert api.snapshot("t", tmp_path)["new_l3"] == 20


def test_what_counts_as_a_british_address_and_number():
    from lead_engine.graph.fit import GB_PC, address_near, printed_local
    from lead_engine.graph.hubread import nice_name
    assert [m.group(1) for m in GB_PC.finditer("SW1A 1AA, EX151AJ, M1 1AE, W1T 3PP, CH6 5UY")] == ["SW1A 1AA", "EX151AJ", "M1 1AE", "W1T 3PP", "CH6 5UY"]
    assert not GB_PC.search("New BP802AR and P160PE printers")
    assert address_near("Grades\nEN 10025 S690QL\nOur Works, Mill Road\nBilston\nWV14 7DR", GB_PC)[1] == "WV14 7DR"
    assert address_near("54 Higher Street\nCullompton\nEX151AJ", GB_PC)[1] == "EX151AJ"
    assert address_near("Quality\nHEAD OFFICE\nUnit 11\nForest Row Business Park\nRH18 5DW", GB_PC)[0] == "Unit 11, Forest Row Business Park, RH18 5DW"
    assert not printed_local({"value": "+448006529755", "raw": "8006529755"}, "GB") and printed_local({"value": "+441325728577", "raw": "44 (0) 132.572.8577"}, "GB")
    assert nice_name("JACOB UK banner 970x250") == "JACOB UK" and nice_name("United States") is None and nice_name("WW_logo_IFS") is None


def test_names_prefer_the_site_over_a_product_heading():
    import zlib

    from lead_engine.graph.fit import grade, own_name, place_of
    h = lambda t, s="": {"title": t, "h1": "", "site_name": s, "desc": ""}  # noqa: E731
    assert own_name([h("Home", "Discover the market leader in portable dewpoint hygrometers")], "", "dew-point.com") is None
    assert own_name([h("Contact ez-Wheel")], "", "ez-wheel.com") == "ez-Wheel"
    assert own_name([h("Tantec UK | Plasma and Corona Surface Treatment Solutions")], "", "tantec-uk.com") == "Tantec UK"
    html = "<title>Extrusion machinery</title><body>We manufacture steel moulds, pumps, valves, gears by CNC machining.<p>Technical Welding Services Ltd<br>Mill Road<br>Rochdale<br>OL11 4HJ</p><p>01706 655402</p></body>"
    pages = [("https://tws-ltd.com/", "https://tws-ltd.com/", "home", 0.0, "text/html", zlib.compress(html.encode()))]
    r = grade(({"key": "tws-ltd.com", "name": "End caps", "website": "https://tws-ltd.com/"}, pages, {"ok": 1}, "engineering and manufacturing", place_of("United Kingdom"), ""))
    assert r["name"] == "Technical Welding Services Ltd" and r["level"] == "L3"


def test_judging_again_changes_nothing(tmp_path):
    from lead_engine.graph.regrade import regrade
    asyncio.run(_grow(tmp_path))
    look = lambda: {r["key"]: (r["level"], r["name"], r["score"]) for r in api.records("t", tmp_path)}  # noqa: E731
    first = look()
    for _ in range(2):
        regrade("t", tmp_path, workers=1, say=lambda s: None)
        assert look() == first
