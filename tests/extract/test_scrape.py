"""scrape(): sources on every row, next pages, the memory of a site and its self-repair. Answers come from a dict, never from the network."""
import asyncio
import sqlite3

import pytest

from lead_engine.extract.ladder import Memory, next_page, scrape
from lead_engine.extract.dom import Page
from lead_engine.extract.lab import Replay

from test_steps import cards, html

U = "https://site.example.in/list"


def go(url, pages, **k):
    f = Replay(pages)
    return asyncio.run(scrape(url, f, **{"memory": None, **k})), f


def listing(names, nxt="", cls="card", tag="h3"):
    c = "".join(f"<div class='{cls}'><a href='/item/{n.lower().replace(' ', '-')}'><{tag}>{n}</{tag}></a><p class='by'>Made in {('Pune', 'Kochi', 'Delhi')[i % 3]}</p><span class='p'>&#8377;{(len(n) + i) * 15}</span></div>" for i, n in enumerate(names))
    return html(f"<h1>Things</h1><div class='grid'>{c}</div>{nxt}")


A = ["Copper kettle", "Oak table", "Linen shirt", "Paper lamp", "Steel spoon", "Wool rug"]
B = ["Clay bowl", "Glass jar", "Cane chair", "Brass bell", "Jute mat", "Teak stool"]
C = ["Bamboo tray", "Silk scarf", "Iron pan", "Marble tile"]


def test_every_row_has_its_source():
    r, _ = go(U, {U: listing(A)})
    assert len(r.rows) == 6 and all(x["_source_url"] == U and x["_seen_at"].endswith("Z") and x["_method"] == r.method for x in r.rows)


def test_next_pages_up_to_the_limit_and_same_site_only():
    pages = {U: listing(A, "<a rel='next' href='/list?page=2'>2</a>"), U + "?page=2": listing(B, "<a href='/list?page=3'>Next</a>"), U + "?page=3": listing(C, "<a rel=next href='https://other.example.org/list?page=4'>Next</a>")}
    r, f = go(U, pages, max_pages=9)
    assert [x["title"] for x in r.rows] == A + B + C and len(r.pages) == 3 and f.asked == [U, U + "?page=2", U + "?page=3"]
    assert {x["_source_url"] for x in r.rows} == set(pages)
    r, f = go(U, pages, max_pages=2)
    assert len(r.rows) == 12 and len(f.asked) == 2
    r, f = go(U, pages)
    assert len(r.rows) == 6 and any("more pages" in n for n in r.notes)


def test_a_repeating_last_page_ends_it():
    r, f = go(U, {U: listing(A, "<a rel=next href='?page=2'>Next</a>"), U + "?page=2": listing(A, "<a rel=next href='?page=3'>Next</a>")}, max_pages=9)
    assert len(r.rows) == 6 and len(f.asked) == 2


def test_numbered_pages_without_a_next_word():
    nav = "<div class='pager'>" + "".join(f"<a href='/list?page={i}'>{i}</a>" for i in range(1, 5)) + "</div>"
    assert next_page(Page(listing(A, nav), U)) == U + "?page=2"
    assert next_page(Page(listing(A, nav), U + "?page=4")) is None


def test_second_page_refused():
    r, _ = go(U, {U: listing(A, "<a rel=next href='?page=2'>Next</a>")}, max_pages=3)
    assert len(r.rows) == 6 and any(n.startswith("stopped at") and "404" in n for n in r.notes)


def test_empty_page_that_names_its_feed():
    feed = "<rss><channel>" + "".join(f"<item><title>Story {i}</title><link>https://site.example.in/{i}</link></item>" for i in range(5)) + "</channel></rss>"
    p = "<html><head><link rel=alternate type='application/rss+xml' href='/feed.xml'></head><body><div id=root></div><script src=/a.js></script></body></html>"
    r, f = go(U, {U: p, "https://site.example.in/feed.xml": ("application/rss+xml", feed)})
    assert len(r.rows) == 5 and r.rows[0]["_source_url"] == "https://site.example.in/feed.xml" and any("feed this page names" in n for n in r.notes)


def test_sitemap_index_opens_its_parts():
    S = "https://site.example.in/sitemap.xml"
    idx = "<sitemapindex>" + "".join(f"<sitemap><loc>https://site.example.in/s{i}.xml</loc></sitemap>" for i in (1, 2, 3)) + "</sitemapindex>"
    part = lambda i: ("application/xml", "<urlset>" + "".join(f"<url><loc>https://site.example.in/p{i}{j}</loc></url>" for j in range(4)) + "</urlset>")  # noqa: E731
    r, f = go(S, {S: ("application/xml", idx), **{f"https://site.example.in/s{i}.xml": part(i) for i in (1, 2, 3)}}, max_pages=3)
    assert len(r.rows) == 8 and r.rows[0]["url"] == "https://site.example.in/p10"


def test_refusals_are_reported_not_raised():
    r, _ = go(U, {})
    assert r.rows == [] and "404" in r.notes[0]


# --- memory -------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def mem(tmp_path):
    m = Memory(tmp_path / "recipes.sqlite")
    yield m
    m.close()


def versions(mem):
    return mem.db.execute("SELECT version, method, columns, used FROM recipe ORDER BY version").fetchall()


def test_a_recipe_is_saved_and_used_again(mem):
    r, _ = go(U, {U: listing(A)}, memory=mem)
    k = mem.get(U)
    assert k["version"] == 1 and k["recipe"]["css"] and "title" in k["columns"]
    r2, _ = go(U, {U: listing(B)}, memory=mem)
    assert [x["title"] for x in r2.rows] == B and r2.columns == r.columns and len(versions(mem)) == 1 and versions(mem)[0][3] == 1
    assert any("site memory" in str(t) and "worked again" in str(t) for t in r2.tried)


def test_self_repair_keeps_the_old_version(mem):
    go(U, {U: listing(A)}, memory=mem)
    new = html("<h1>Things</h1><ul class='v2'>" + "".join(f"<li class='tile'><div><a href='/item/{i}'>{n}</a></div><em>{('Pune', 'Kochi', 'Delhi')[i % 3]}</em><b>&#8377;{(i + 3) * 40}</b></li>" for i, n in enumerate(B)) + "</ul>")
    r, _ = go(U, {U: new}, memory=mem)
    assert [x["title"] for x in r.rows] == B
    v = versions(mem)
    assert [x[0] for x in v] == [1, 2] and mem.get(U)["version"] == 2
    r, _ = go(U, {U: new}, memory=mem)
    assert len(r.rows) == 6 and len(versions(mem)) == 2 and versions(mem)[1][3] == 1


def test_pages_of_one_kind_share_a_recipe(mem):
    go("https://site.example.in/shop/chairs-10023", {"https://site.example.in/shop/chairs-10023": listing(A)}, memory=mem)
    assert mem.get("https://site.example.in/shop/tables-10077")["version"] == 1
    assert mem.get("https://site.example.in/about") is None


def test_memory_file_is_where_it_was_asked_for(mem, tmp_path):
    go(U, {U: listing(A)}, memory=mem)
    assert sqlite3.connect(tmp_path / "recipes.sqlite").execute("SELECT count(*) FROM recipe").fetchone()[0] == 1


def test_cards_helper():
    assert cards(3).count("class='card'") == 3
