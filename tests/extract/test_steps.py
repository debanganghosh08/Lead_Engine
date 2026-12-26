"""One small page for every step of the ladder. Nothing here touches the network."""
import io
import json

import openpyxl
import pytest

from lead_engine.extract.ladder import extract_page
from lead_engine.fetch.client import Reply

LONG = "This paragraph tells the reader what the company makes and why it matters to people who use it every day. "


def reply(body, url="https://site.example.in/list", ctype="text/html; charset=utf-8", status=200, outcome="ok"):
    return Reply(url=url, final_url=url, status=status, outcome=outcome, headers={"content-type": ctype}, body=body.encode() if isinstance(body, str) else body, at=1.0)


def html(body, title="Things", head=""):
    return f"<html><head><title>{title}</title>{head}</head><body><nav><a href='/'>Home</a><a href='/about'>About</a><a href='/contact'>Contact</a><a href='/shop'>Shop</a></nav><main>{body}</main><footer><a href='/terms'>Terms</a></footer></body></html>"


def cards(n=6, price=True):
    names = ["Copper kettle", "Oak table", "Linen shirt", "Paper lamp", "Steel spoon", "Wool rug", "Clay bowl", "Glass jar", "Cane chair", "Brass bell"]
    return "".join(f"<div class='card'><a href='/item/{i}'><h3>{names[i]}</h3></a><p class='by'>Made in {('Pune', 'Kochi', 'Delhi')[i % 3]}</p>" + (f"<span class='p'>&#8377;{(i + 2) * 150}</span>" if price else "") + "</div>" for i in range(n))


def test_a_rss():
    x = "<rss><channel><title>News</title>" + "".join(f"<item><title>Story {i}</title><link>https://site.example.in/{i}</link><pubDate>Sat, 26 Dec 2026 0{i}:00:00 +0530</pubDate></item>" for i in range(4)) + "</channel></rss>"
    r = extract_page(reply(x, ctype="application/rss+xml"))
    assert len(r.rows) == 4 and r.method == "feed" and r.rows[0]["title"] == "Story 0" and r.rows[0]["url"] == "https://site.example.in/0"


def test_a_csv_and_json():
    r = extract_page(reply("name;city\nAnna;Kochi\nBen;Pune\nCara;Delhi\n", "https://site.example.in/a.csv", "text/csv"))
    assert [x["city"] for x in r.rows] == ["Kochi", "Pune", "Delhi"]
    r = extract_page(reply(json.dumps({"meta": {"n": 3}, "items": [{"id": i, "name": f"Lab {i}", "place": {"city": c}} for i, c in enumerate(("Kochi", "Pune", "Delhi"))]}), ctype="application/json"))
    assert [x["name"] for x in r.rows] == ["Lab 0", "Lab 1", "Lab 2"] and "Pune" in r.rows[1].values()


def test_b_json_ld_list():
    ld = json.dumps({"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i, "item": {"@type": "Product", "name": f"Pump {i}", "url": f"https://site.example.in/p/{i}",
                     "offers": {"@type": "Offer", "price": 100 * i, "priceCurrency": "INR"}}} for i in range(1, 6)]})
    r = extract_page(reply(html("<div id='app'></div>", head=f'<script type="application/ld+json">{ld}</script>')))
    assert len(r.rows) == 5 and r.method.startswith("JSON-LD") and r.rows[2]["name"] == "Pump 3" and 300 in [int(v) for v in r.rows[2].values() if str(v).isdigit()]


def test_c_data_in_the_page():
    d = json.dumps({"props": {"pageProps": {"jobs": [{"id": 70 + i, "title": f"Engineer {n}", "location": c, "department": "Platform team", "url": f"/jobs/{70 + i}"} for i, (n, c) in enumerate((("backend", "Pune"), ("data", "Kochi"), ("cloud", "Delhi"), ("web", "Goa")))]}}})
    r = extract_page(reply(html("<div id='__next'></div>") + f'<script id="__NEXT_DATA__" type="application/json">{d}</script>'))
    assert len(r.rows) == 4 and r.method == "data in the page" and r.rows[1]["title"] == "Engineer data" and r.rows[1]["location"] == "Kochi"


def test_d_table_with_spans_and_layout_table():
    t = "<table><thead><tr><th rowspan=2>State</th><th colspan=2>Units</th></tr><tr><th>2024</th><th>2025</th></tr></thead><tbody>" + "".join(f"<tr><td>{s}</td><td>{i}11</td><td>{i}22</td></tr>" for i, s in enumerate(("Kerala", "Goa", "Assam", "Punjab"), 1)) + "</tbody></table>"
    r = extract_page(reply(html(f"<h1>Units per state</h1>{t}")))
    assert r.method == "table" and len(r.rows) == 4 and "Kerala" in r.rows[0].values()
    a, b = [next(c for c in r.columns if y in c) for y in ("2024", "2025")]
    assert (r.rows[0][a], r.rows[0][b]) == ("111", "122")


def test_e_repeated_blocks():
    r = extract_page(reply(html(f"<h1>Things</h1><div class='grid'>{cards()}</div>")))
    assert r.method == "repeated blocks" and len(r.rows) == 6
    assert r.rows[1]["title"] == "Oak table" and r.rows[1]["url"] == "https://site.example.in/item/1"
    assert any("450" in str(v) for v in r.rows[1].values()) and any("Kochi" in str(v) for v in r.rows[1].values())


def test_e_blocks_made_of_sibling_rows():
    b = "".join(f"<tr class='a'><td>{i}.</td><td><a href='https://news{i}.example.org/x'>Title number {w}</a></td></tr><tr class='b'><td></td><td>{i * 7} points by reader</td></tr>" for i, w in enumerate(("one", "two", "three", "four", "five"), 1))
    r = extract_page(reply(html(f"<table>{b}</table>")))
    assert len(r.rows) == 5 and r.rows[2]["title"] == "Title number three" and any("21" == str(v) or "21 points" in str(v) for v in r.rows[2].values())


def test_f_labels_and_values():
    b = "<h1>Tender 44</h1><dl>" + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in (("Buyer", "Water board"), ("City", "Kochi"), ("Closing date", "12 January 2027"), ("Value", "Rs 4,50,000"))) + "</dl>"
    r = extract_page(reply(html(b, "Tender 44")))
    assert len(r.rows) == 1 and r.rows[0]["buyer"] == "Water board" and r.rows[0]["closing_date"] == "12 January 2027"


def test_g_excel():
    wb = openpyxl.Workbook()
    ws = wb.active
    for x in (["Report 2026"], [], ["Name", "City"], ["Anna", "Kochi"], ["Ben", "Pune"], ["Cara", "Delhi"]):
        ws.append(x)
    f = io.BytesIO()
    wb.save(f)
    r = extract_page(reply(f.getvalue(), "https://site.example.in/a.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
    assert [(x["name"], x["city"]) for x in r.rows] == [("Anna", "Kochi"), ("Ben", "Pune"), ("Cara", "Delhi")] and r.method == "excel file"


def test_h_article():
    r = extract_page(reply(html(f"<article><h1>Why pumps matter</h1>{'<p>' + LONG * 3 + '</p>'}{'<p>' + LONG * 4 + '</p>'}{'<p>' + LONG * 2 + '</p>'}</article>", "Why pumps matter"), "https://site.example.in/blog/why"))
    assert len(r.rows) == 1 and r.rows[0]["title"] == "Why pumps matter" and "what the company makes" in r.rows[0]["text"]


def test_business_page():
    b = f"<h1>Contact us</h1><p>{LONG}</p><p>Acme Pumps, MG Road, Kochi 682001</p><p>Tel: <a href='tel:+914842575611'>0484 257 5611</a></p><p>info@acmepumps.in</p>"
    r = extract_page(reply(html(b, "Contact - Acme Pumps"), "https://acmepumps.in/contact"))
    assert len(r.rows) == 1 and "+914842575611" in r.rows[0]["phone"] and "info@acmepumps.in" in r.rows[0]["email"]


@pytest.mark.parametrize("r, words", [
    (reply("", outcome="refused:robots", status=0), "robots.txt"), (reply("", outcome="http_error", status=404), "does not exist (404)"), (reply("", outcome="refused:challenge", status=403), "anti-bot check"),
    (reply("", outcome="refused:http_403", status=403), "refused"), (reply("", outcome="timeout", status=0), "did not answer in time"), (reply("", outcome="dead_dns", status=0), "does not exist"),
    (reply(""), "empty"), (reply("<html><body><div id='root'></div><script src='/a.js'></script></body></html>"), "without JavaScript"),
    (reply(html("<form><input name=u><input type=password></form>"), "https://site.example.in/login"), "login")])
def test_i_says_why_not(r, words):
    x = extract_page(r)
    assert x.rows == [] and x.notes and words in " ".join(x.notes)


def test_menus_are_not_the_answer():
    r = extract_page(reply(html("<h1>Hello</h1><p>Short.</p>")))
    assert not any("Terms" in str(v) or "About" == v for x in r.rows for v in x.values())


def test_broken_pages_do_not_crash():
    for b in (b"\xff\xfe\x00", b"<table><tr><td>", b"<html><body><ul><li><li><li></ul>", b"{" * 5000, b"<div>" * 20000 + b"x", "<p>\x00\x01</p>".encode()):
        for ct in ("text/html", "application/json", "text/csv", "application/xml", "application/pdf", ""):
            extract_page(reply(b, ctype=ct))


# --- rules that came from reading real pages ------------------------------------------------------------------------------
FIRMS = ["Abel Castings", "Bright Forge", "Corby Tools", "Dale Welding", "Eden Alloys", "Fenton Gears", "Grove Pumps", "Hale Valves", "Irwin Steel", "Jarrow Pipes", "Kelso Motors", "Lomax Wire"]


def firms(n=12, extra=lambda i, x: ""):
    return "".join(f"<div class='firm'><h3><a href='/m/{i}'>{x}</a></h3><p class='town'>{('Leeds', 'Derby', 'Hull', 'York')[i % 4]} works, open to visitors</p>{extra(i, x)}</div>" for i, x in enumerate(FIRMS[:n]))


def test_a_menu_without_a_name_is_no_list():
    menu = "<div class='x1'>" + "".join(f"<div class='x2'><a href='/{w.lower().replace(' ', '-')}'>{w}</a></div>" for w in ("Home", "About us", "News", "Contact us", "Our story", "Our plants", "Careers", "Gallery")) + "</div>"
    r = extract_page(reply(f"<html><body>{menu}<div class='y'><h1>Members</h1>{firms(5)}</div></body></html>"))
    assert [x["title"] for x in r.rows] == FIRMS[:5]


def test_a_big_drop_down_menu_with_texts_is_no_list():
    menu = "<ul class='mega-sub-menu'>" + "".join(f"<li class='mega-col'><h4>Topic {w}</h4><p>{LONG}</p><a class='btn' href='/{w}'>Read on</a></li>" for w in "abcdefgh") + "</ul>"
    r = extract_page(reply(f"<html><body><div class='top'>{menu}</div><h1>Members</h1><p>{LONG}{LONG}</p></body></html>"))
    assert len(r.rows) == 1 and r.method == "page text" and "Topic" not in r.rows[0]["text"]


def test_people_are_left_out_unless_asked_for():
    who = ["Ann Abel", "Ben Bose", "Cara Cole", "Dev Dutt", "Eva Eden", "Finn Ford"]
    b = html("<h1>Our team</h1>" + "".join(f"<div class='person'><h3>{n}</h3><p>{j}</p></div>" for n, j in zip(who, ("Director", "Treasurer", "Manager", "Secretary", "Chair", "Trustee"))) + f"<p>{LONG * 3}</p>")
    r = extract_page(reply(b, "https://site.example.in/our-team"))
    assert not any("Ann Abel" == x.get("title") for x in r.rows) and any("left out: a list of 6 people" in n for n in r.notes)
    r = extract_page(reply(b, "https://site.example.in/our-team"), want=["name"])
    assert [x["title"] for x in r.rows] == who


def test_a_directory_plugin_is_not_a_board_of_directors():
    r = extract_page(reply(html("<h1>Members</h1><div class='directorist-row'>" + firms().replace("class='firm'", "class='directorist-card'") + "</div>")))
    assert len(r.rows) == 12 and not r.notes


def test_the_address_that_is_shown_wins():
    b = html("<h1>Members</h1>" + firms(6, lambda i, x: f"<p class='w'><a href='https://{'other-firm.de/en' if i == 0 else 'firm%d.co.uk' % i}/'>https://www.firm{i}.co.uk</a></p>"))
    assert any("https://www.firm0.co.uk" == v for v in extract_page(reply(b)).rows[0].values())
    assert not any("other-firm" in str(v) for v in extract_page(reply(b)).rows[0].values())


def test_headings_between_records_become_the_section():
    b = html("<h1>Members</h1><div class='g'>" + "<div class='firm'><h3>North</h3></div>" + firms(4) + "<div class='firm'><h3>South</h3></div>" + firms(8)[len(firms(4)):] + "</div>")
    r = extract_page(reply(b))
    assert [x["title"] for x in r.rows] == FIRMS[:8] and [x["section"] for x in r.rows] == ["North"] * 4 + ["South"] * 4


def test_a_member_of_three_sectors_is_one_row():
    tab = lambda s, a, b: f"<div class='tab'><h2>{s}</h2>" + "".join(f"<div class='firm'><h3><a href='/m/{x[:3]}'>{x}</a></h3><p class='tel'><a href='tel:0113496{i:04d}'>0113 496 {i:04d}</a></p><p class='c'>Member company of the trade body</p></div>" for i, x in list(enumerate(FIRMS))[a:b]) + "</div>"
    r = extract_page(reply(html("<h1>Members</h1><div class='tabs'>" + tab("All", 0, 12) + tab("Metal", 0, 12) + tab("Tools", 0, 12) + "</div>")))
    assert sorted(x["title"] for x in r.rows) == FIRMS and any("several headings" in n for n in r.notes)


def test_a_grid_of_links_is_one_list():
    cells = [f"<td><a href='/t/{x[:3]}'>{x}</a></td>" for x in FIRMS]
    r = extract_page(reply(html("<h1>Members</h1><table>" + "".join("<tr>" + "".join(cells[i:i + 3]) + "</tr>" for i in range(0, 12, 3)) + "</table>")))
    assert sorted(x["title"] for x in r.rows) == FIRMS and r.rows[0]["url"].startswith("https://site.example.in/t/")


def test_paragraphs_and_bullets_are_text():
    r = extract_page(reply(html("<h1>The offer</h1>" + "".join(f"<p>{i}. {LONG}{LONG}<a href='/x{i}'>more</a></p>" for i in range(6)))))
    assert len(r.rows) == 1 and r.method == "page text"
    r = extract_page(reply(html("<h1>The offer</h1><p>" + LONG + "</p><ul>" + "".join(f"<li>Point {i}: {LONG}</li>" for i in range(8)) + "</ul>")))
    assert len(r.rows) == 1 and r.method == "page text"


def test_a_profile_keeps_its_facts_beside_the_text():
    b = html(f"<h1>Abel Castings</h1><dl><div><dt>Website:</dt><dd>https://abel.example.com/</dd></div><div><dt>Email:</dt><dd><a href='mailto:office@abel.example.com'>office@abel.example.com</a></dd></div><div><dt>Phone:</dt><dd>+41 22 362 39 04</dd></div></dl>" + "".join(f"<p>{LONG}{LONG}</p>" for _ in range(6)))
    r = extract_page(reply(b, "https://site.example.in/directory/abel"))
    assert len(r.rows) == 1 and r.rows[0]["email"] == "office@abel.example.com" and r.rows[0]["phone"].startswith("+41") and "matters to people" in r.rows[0]["text"]


def test_hidden_mail_address_in_a_list():
    def cf(s, k=0x57):
        return f"{k:02x}" + "".join(f"{ord(c) ^ k:02x}" for c in s)
    b = html("<h1>Members</h1>" + firms(6, lambda i, x: f"<p class='m'><a href='/cdn-cgi/l/email-protection' class='__cf_email__' data-cfemail='{cf(f'info@firm{i}.co.uk')}'>[email&#160;protected]</a></p>"))
    assert [next((v for v in x.values() if "@" in str(v)), "") for x in extract_page(reply(b)).rows] == [f"info@firm{i}.co.uk" for i in range(6)]


def test_cookie_notice_is_never_the_text():
    c = "To provide the best experiences, we use technologies like cookies to store and access device information. Not consenting may adversely affect certain features. "
    r = extract_page(reply(f"<html><head><title>Members</title></head><body><h1>Members</h1><div class='cmplz-cookiebanner'><p>{c * 3}</p></div><div class='logos'></div></body></html>"))
    assert not any("cookies" in str(v) for x in r.rows for v in x.values())


def test_one_step_that_fails_does_not_cost_the_page(monkeypatch):
    from lead_engine.extract import ladder
    monkeypatch.setattr(ladder, "tables", lambda p: 1 / 0)
    r = extract_page(reply(html("<h1>Members</h1>" + firms(6))))
    assert len(r.rows) == 6 and any("failed (ZeroDivisionError" in t for t in r.tried)


def test_foot_note_across_a_sheet():
    wb = openpyxl.Workbook(); ws = wb.active
    for x in (["Area", "Census", "Estimate"], ["Kerala", 1, 2], ["Goa", 3, 4], ["Assam", 5, 6], ["Punjab", 7, 8], ["Release Date: December 2024"]):
        ws.append(x)
    ws.merge_cells("A6:C6")
    f = io.BytesIO(); wb.save(f)
    r = extract_page(reply(f.getvalue(), "https://site.example.in/a.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
    assert [x["area"] for x in r.rows] == ["Kerala", "Goa", "Assam", "Punjab"]


def test_zero_dates_and_double_escapes():
    from lead_engine.extract.rows import cell
    assert cell("1970-01-01T01:33:46+01:00") is None and cell("Merck &amp; Co&nbsp;Ltd") == "Merck & Co Ltd"


def test_a_list_below_about_us_is_not_the_contact_page():
    b = html("<h1>Our members</h1>" + firms() + "<p>Call us: <a href='tel:+442073233770'>020 7323 3770</a></p>")
    assert len(extract_page(reply(b, "https://trade.example.co.uk/about-us/our-members/")).rows) == 12


def test_login_page():
    r = extract_page(reply(html("<h1>Login</h1><p>Enter your email address and we'll send you a link to reset your password.</p>"), "https://site.example.in/login.php"))
    assert not r.rows and "login" in r.notes[0]


def test_column_names_do_not_depend_on_the_order_of_a_set():
    from lead_engine.extract.rows import class_name
    assert class_name(["bubble", "code", "status-row"]) == class_name(["status-row", "code", "bubble"])
