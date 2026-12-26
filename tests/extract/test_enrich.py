"""The sentences the app shows, word for word, and the checked record of a company."""
import zlib

import pytest

from lead_engine.extract.enrich import build, silent

LONG = "We make pumps for farms and homes in Kerala. " * 100
C = {"key": "acmepumps.in", "name": "Acme Pumps", "country": "IN", "website": "https://acmepumps.in/", "l0_phones": ["0484 257 5611"]}


def rec(body, title="Acme Pumps", c=C, more=()):
    pages = [("https://acmepumps.in/", "https://acmepumps.in/", "home", 1.0, "text/html", zlib.compress(f"<title>{title}</title><body>{body}</body>".encode()))]
    pages += [(u, u, k, 1.0, "text/html", zlib.compress(b.encode())) for u, k, b in more]
    return build((c, pages, {"ok": 1}))


@pytest.mark.parametrize("outcomes, words", [
    ({"timeout": 2}, "We could not reach the site (timed out twice)"), ({"timeout": 1}, "We could not reach the site (timed out)"), ({"timeout": 3}, "We could not reach the site (timed out 3 times)"),
    ({"dead_dns": 1, "timeout": 1}, "The web address no longer exists"), ({"refused:dead_dns": 1}, "The web address no longer exists"),
    ({"refused:robots": 1}, "The website asks programs not to read it (robots.txt), so we did not"), ({"refused:challenge": 1}, "The website shows an anti-robot check, and we do not go around those"),
    ({"conn:ClientConnectorError": 2}, "We could not reach the site (the connection failed twice)"), ({"http_error": 1}, "The website answers with an error page"), ({}, "The website was not read yet")])
def test_why_a_site_is_silent(outcomes, words):
    assert silent(outcomes) == words
    r = build((C, [], outcomes))
    assert r["level"] == "L0" and r["why_level"] == words


def test_a_match_is_explained():
    r = rec(f"<p>Call 0484 257 5611</p>{LONG}")
    assert r["level"] == "L2" and r["why_level"] == "Name found in the page title; web address matches the name; the listed phone is on the site"


def test_no_match_parked_and_taken_over():
    assert rec(LONG, "Zenith Dental", {**C, "name": "Bluebird Travels"})["why_level"] == "The website opened, but the company's name is not on it, so it may belong to somebody else"
    assert rec("This domain is for sale. Buy this domain.")["why_level"].startswith("The website is only a placeholder")
    assert "gambling" in rec(LONG + " slot gacor togel situs judi", "Acme slot gacor")["why_level"]


def test_no_programmer_words():
    for r in (rec(LONG), rec(LONG, "Other"), build((C, [], {"conn:X": 1})), build((C, [], {"refused:http_503": 1})), build((C, [], {"strange_thing": 4}))):
        assert not any(x in r["why_level"] for x in ("{", "_", "score", "domain", "None")), r["why_level"]


def test_order_and_left_out():
    r = rec(f"<p>Call 0484 257 5622 or +44 1767 316422</p><p>Fax: 0484 257 5633</p>{LONG}", more=[("https://acmepumps.in/contact", "contact", "<title>Contact</title><p>0484 257 5611 sales@acmepumps.in priya.nair@acmepumps.in</p>")])
    assert [p["value"] for p in r["phones"]][0] == "+914842575611" and [p["value"] for p in r["phones"]][-1] == "+441767316422"
    assert r["emails"][0]["value"] == "sales@acmepumps.in" and r["emails"][1]["type"] == "personal_name"
    assert {"value": "+914842575633", "why": "a fax number", "url": "https://acmepumps.in/"} in r["left_out"]


def test_an_address_that_belongs_to_somebody_else():
    r = rec("فروشگاه لباس زنانه تهران " * 60 + "info@acmepumps.in", "مزون", {**C, "l0_phones": []})        # an expired address that another shop bought
    assert r["level"] == "L0" and "Persian or Arabic" in r["why_level"] and not r["phones"] + r["emails"]
    assert rec("पानी के पंप बनाते हैं " * 60 + "0484 257 5611", "Acme Pumps")["level"] == "L2"                              # Hindi in India is normal
    r = rec("WEBSITE NOTICE. The website is currently unavailable. The domain and hosting services have reached their renewal stage. <a href='tel:+919916400001'>Call Us</a>", "Website Temporarily Unavailable")
    assert r["level"] == "L0" and not r["phones"]


def test_a_page_about_the_company_on_another_website():
    c = {"key": "designweek.in", "name": "Nitin Kohli Home", "country": "IN", "website": "https://designweek.in/content/nitin-kohli-home-delhi/", "l0_phones": ["9811098110"]}
    def on(url, body, name="Design Week"):
        head = f'<title>Nitin Kohli Home opens in Delhi</title><meta property="og:site_name" content="{name}">'
        return build((c, [(url, url, "home", 1.0, "text/html", zlib.compress(f"{head}<body>{body}</body>".encode()))], {"ok": 1}))
    r = on(c["website"], LONG + "subscriptions@designweek.in")
    assert r["level"] == "L0" and "somebody else's website (designweek.in)" in r["why_level"] and not r["emails"]
    assert on(c["website"], LONG + "Call 98110 98110")["level"] == "L2"                                       # its own listed phone is there
    assert on("https://designweek.in/", LONG + "info@designweek.in")["level"] == "L2"                         # its front page, not one article
    assert on(c["website"], LONG + "info@designweek.in", "Nitin Kohli Home")["level"] == "L2"                 # the site carries its name
