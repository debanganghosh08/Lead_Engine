"""Job feeds read from made-up answers. No internet."""
import json
from types import SimpleNamespace

from lead_engine.jobs import ats, india


def reply(o):
    t = json.dumps(o)
    return SimpleNamespace(text=t, body=t.encode(), status=200, url="https://api.example/x", final_url="https://api.example/x", truncated=False, ctype="application/json", headers={}, ok=True)


def job(place, city, land, **more):
    return {"id": place, "title": "Engineer", "location": place, "jobUrl": "https://jobs.example/1", "address": {"postalAddress": {"addressLocality": city, "addressCountry": land}}, **more}


def test_the_place_a_job_shows_beats_its_postal_address():
    """A board showed "Santa Clara" with Bangalore in the hidden address of the same job."""
    rows = ats.ashby(reply({"jobs": [job("Santa Clara", "Bangalore , India", "India"), job("Bangalore", "Bangalore", "India"), job("Remote", "Pune", "India"), job("Berlin", "Berlin", "Germany")]}), "acme")[0]
    says = [bool(india.india_rule(r["location"], r["countries"])) for r in rows]
    assert says == [False, True, True, False] and rows[0]["country"] is None and rows[3]["country"] == "Germany"


def test_in_is_indiana_unless_the_country_field_says_india():
    assert not india.india_rule("Indianapolis, IN") and india.india_rule("Somewhere", ["IN"]) and india.india_rule("Kochi") and not india.india_rule("Hyderabad, Pakistan")


def test_the_table_of_places_and_titles():
    n, bad = india.selftest()
    assert n > 40 and not bad
