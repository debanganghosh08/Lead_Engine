"""Phones and emails: what is published, what is not, and why. Snippets are shortened from real pages; names and numbers are changed."""
import pytest

from lead_engine.extract.contacts import clean_email, email_type, guess_region, ownership, read


def page(body, head="", lang=""):
    return f"<html{lang}><head><title>Acme Pumps</title>{head}</head><body><h1>Acme Pumps</h1>{body}</body></html>"


def phones(body, url="https://acmepumps.in/", region=None, **k):
    return {p["value"]: p for p in read(page(body, **k), url, region)["phones"]}


def emails(body, url="https://acmepumps.in/", **k):
    return {e["value"]: e for e in read(page(body, **k), url)["emails"]}


def dropped(body, url="https://acmepumps.in/", region=None, **k):
    return {d["value"]: d["why"] for d in read(page(body, **k), url, region)["dropped"]}


# --- role addresses ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("e", ["no.reply", "no_reply", "no-reply", "noreply", "noreply2", "noreply-orders", "jobs-noreply", "do-not-reply", "do_not_reply", "donotreply", "dont.reply", "no-response",
                               "postmaster", "mailer-daemon", "mailerdaemon", "bounces", "bounce+123", "unsubscribe", "notifications", "devnull", "nome.cognome", "your.name"])
def test_nobody_reads_these(e):
    assert clean_email(f"{e}@acmepumps.in") is None


@pytest.mark.parametrize("e", ["info", "events", "procurement", "recruiter", "sales", "sales.uk", "uksales", "salesindia", "salesoffice.hamburg", "referralsupport", "webenquiries", "hr", "customer.care", "spares",
                               "accountspayable", "investorrelations", "ventas", "buchhaltung", "info.kochi", "asia.pacific", "accounts2"])
def test_role(e):
    assert email_type(f"{e}@acmepumps.in", "acmepumps.in") == "role"


@pytest.mark.parametrize("e", ["priya.nair", "john.sales", "hr.priya", "md.imran", "storey.james", "r.menon"])
def test_named_people_stay_off(e):
    assert email_type(f"{e}@acmepumps.in", "acmepumps.in") == "personal_name"


@pytest.mark.parametrize("e", ["helen", "peter", "marketa", "itanagar", "postma"])
def test_no_role_inside_a_name(e):
    assert email_type(f"{e}@acmepumps.in", "acmepumps.in") == "unknown"


def test_brand():
    assert email_type("acmepumps.kochi@gmail.com", "acmepumps.in") == "brand"
    assert email_type("roseclinickochi@gmail.com", "drsunny.com") == "brand"
    assert email_type("kavithasuresh@gmail.com", "drsunny.com") == "personal_name"


# --- microdata -------------------------------------------------------------------------------------------------------------
def test_microdata_text_content_and_href():
    b = """<div itemscope itemtype="https://schema.org/LocalBusiness"><span itemprop="name">Acme Pumps</span>
           <meta itemprop="telephone" content="+91 484 257 5611"><span itemprop="telephone">0484 257 5622</span>
           <a itemprop="email" href="mailto:sales@acmepumps.in?subject=Hi">write</a><meta itemprop="email" content="info@acmepumps.in"></div>"""
    p, e = phones(b), emails(b)
    assert p["+914842575611"]["how"] == "microdata" and "LocalBusiness: Acme Pumps" in p["+914842575611"]["why"]
    assert "+914842575622" in p
    assert e["info@acmepumps.in"]["how"] == "microdata" and "sales@acmepumps.in" in e


def test_microdata_of_a_person_or_another_company_is_not_taken():
    b = """<div itemscope itemtype="http://schema.org/Person"><meta itemprop="telephone" content="+91 484 257 5633"></div>
           <div itemscope itemtype="http://schema.org/Organization"><meta itemprop="name" content="Theme Demo Co"><meta itemprop="url" content="https://themedemo.example.org/">
           <meta itemprop="telephone" content="+91 484 257 5644"></div>"""
    assert phones(b) == {}
    assert "another company" in dropped(b)["+914842575644"]


# --- not a phone, not theirs ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("t", ["GSTIN 9876501234", "GST No: 9876501234", "Order No. 9876501234", "Rs. 9876501234", "&#8377;9876501234/-", "Reg. No 9876501234", "VAT: NL 822 576 466 B01", "P.IVA e C.F. 02410140244",
                               "ISBN 9876501234", "Latitude 9.98765012 34", "2019-2024 1234 5678", "SKU: 9876501234"])
def test_numbers_that_are_no_phones(t):
    assert phones(f"<p>{t}</p>") == {}


@pytest.mark.parametrize("t", ["+91 98765 43210", "1234567890", "+91 99999 99999", "+1 555 555 0123", "020 7946 0123"])
def test_template_numbers(t):
    assert phones(f'<p>Call us: <a href="tel:{t}">{t}</a></p>', region="GB" if t[0] == "0" else None, url="https://acmepumps.com/") == {}


@pytest.mark.parametrize("t", ["Fax: {}", "F: {}", "Telefax: {}", "Fax (secure line): {}", "Fax: Consumables and Tools {}", '<i class="fa fa-fax"></i> {}', "&#xf1ac; {}", 'Fax: <a href="tel:04842575622">{}</a>',
                               "<div>t</div><div>0484 257 5611</div><div>f</div><div>{}</div>"])
def test_fax(t):
    assert "+914842575622" not in phones("<p>" + t.format("0484 257 5622") + "</p>")


def test_phone_and_fax_in_one_line_stays():
    assert "+914842575622" in phones("<p>Tel/Fax: 0484 257 5622</p>")


def test_maker_of_the_website():
    b = """<p>Call 0484 257 5611</p><footer><p>&copy; 2026 Acme Pumps</p><p>Designed by <a href="https://pixelshop.in">Pixel Shop</a> <a href="tel:+919847012377">+91 98470 12377</a> hello@pixelshop.in</p></footer>"""
    assert set(phones(b)) == {"+914842575611"} and emails(b) == {}
    assert "maker of the website" in dropped(b)["+919847012377"]


def test_neighbour_of_a_foreign_address():
    b = """<p>info@acmepumps.in 0484 257 5611</p><p>Insurance: Ravi Everard, 0484 242 7788, ravi.k@everardcover.in</p>"""
    assert set(phones(b)) == {"+914842575611"} and set(emails(b)) == {"info@acmepumps.in"}


def test_page_that_lists_its_agents():
    agents = "".join(f"<p>{n} Tel: +31 342 455 6{i}5 Email: sales@{n.lower()}.net</p>" for i, n in enumerate(("Mobaline", "Serpacor", "Dartronix")))
    b = f"<p>sales@acmepumps.co.uk 01767 316422</p><h2>Agents</h2>{agents}"
    p = read(page(b), "https://acmepumps.co.uk/")
    assert [e["value"] for e in p["emails"]] == ["sales@acmepumps.co.uk"] and [x["value"] for x in p["phones"]] == ["+441767316422"]


def test_sister_company_is_kept_and_marked():
    e = emails("<p>info@acmepumps.in or info@acmepumpsservice.in</p>")
    assert e["info@acmepumpsservice.in"]["other_domain"] and "other_domain" not in e["info@acmepumps.in"]


def test_public_helpline():
    assert phones("<p>Complain to the ICO, helpline 0303 123 1113. Childline: 0800 1111</p>", url="https://acmepumps.co.uk/") == {}


def test_agents_in_structured_data():
    ld = '<script type="application/ld+json">[{"@type":"LocalBusiness","name":"Acme Pumps Ltd","telephone":"+91 484 257 5611"},{"@type":"LocalBusiness","name":"Capack Pty Ltd","telephone":"+27 11 476 3210"}]</script>'
    b = "<p>Our partner Capack Pty Ltd</p>"
    assert set(phones(b, head=ld)) == {"+914842575611"}


def test_list_of_dealers_is_marked():
    b = "".join(f"<div>Dealer {i}, Main Road, New Delhi 1100{i}5<br><a href='tel:+91803763{i}085'>+91 80376 3{i}085</a></div>" for i in range(1, 6))
    p = phones(b)
    assert len(p) == 5 and all(x["listed"] == 5 for x in p.values())


def test_gambling_spam():
    p = read(page("<p>slot gacor, togel, situs judi, rtp slot. Call 0484 257 5611</p>"), "https://acmepumps.in/")
    assert p["spam"] and p["phones"] == []


def test_cloudflare_address_is_read_and_placed():
    code = "5b" + "".join(f"{ord(c) ^ 0x5b:02x}" for c in "info@acmepumps.in")
    p = read(page(f'<p>Mail <a href="/cdn-cgi/l/email-protection" class="__cf_email__" data-cfemail="{code}">[email&#160;protected]</a></p>'), "https://acmepumps.in/")
    assert [e["value"] for e in p["emails"]] == ["info@acmepumps.in"] and "info@acmepumps.in" in p["text"]


def test_cut_and_demo_addresses():
    assert emails("<p>write to enquiries@acmepumps.co... or sales@demo.acmepumps.in or info@www.acmepumps.in</p>") == {}


# --- which country ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("body, listed, want", [
    ("<p>Tel 01283 704700, Burton DE14 2WD</p>", None, "GB"), ("<p>5202 Presidents Ct, Frederick, MD 21703. 571.612.3189</p>", "GB", "US"), ("<p>220 900th Street, Portsmouth, Iowa 51565. 712-579-1322</p>", "GB", "US"),
    ("<p>Call 020 25442311, Pune</p>", None, "IN"), ("<p>+49 89 379100 1000</p>", None, "DE"), ("<p>nothing</p>", "GB", "GB"), ("<p>nothing</p>", None, "IN")])
def test_guess_region(body, listed, want):
    assert guess_region("https://acmepumps.com/", page(body), listed) == want
    assert guess_region("https://acmepumps.co.nz/", page(body), listed) == "NZ"


def test_american_site_on_a_british_list():
    assert set(phones("<p>Call Us Today! 214-638-3300 | Dallas, TX 75247</p>", url="https://acmepumps.com/", region="GB")) == {"+12146383300"}


# --- is it their site --------------------------------------------------------------------------------------------------------
def test_ownership_speaks_plainly():
    p = read(page("<p>0484 257 5611</p>" + "Pumps for farms and homes. " * 200), "https://acmepumps.in/")
    s, why = ownership("Acme Pumps", {"+914842575611"}, p, "https://acmepumps.in/")
    assert s == 1.0 and why == ["name found in the page title", "web address matches the name", "the listed phone is on the site"]
    assert ownership("Zenith Dental", set(), p, "https://acmepumps.in/") == (0.0, [])


def test_own_profiles_not_the_partners():
    foot = "<footer><a href='https://www.linkedin.com/company/acme-pumps/'>in</a><a href='https://twitter.com/'>x</a><a href='https://wa.me/?text=look'>share</a></footer>"
    h = "<html><body><a href='https://www.facebook.com/sharer.php?u=1'>share</a><div class='modal'><dl><dd><a href='https://linkedin.com/company/dun-bradstreet/'>D&B</a></dd></dl></div>" + foot + "</body></html>"
    assert read(h, "https://www.acmepumps.com/")["social"] == {"linkedin": "https://www.linkedin.com/company/acme-pumps/"}


def test_north_american_brackets_and_mail_country():
    h = "<html><body><p>PO Box 98961 | Vancouver, BC V5Y 0J9</p><p>Tel: (613) 728-6946</p></body></html>"
    assert [p["value"] for p in read(h, "https://cari.example.org/")["phones"]] == ["+16137286946"]
    h = "<html><body><p>Call 0161 348 7498 or write to <a href='mailto:admin@pensions.co.uk'>admin@pensions.co.uk</a></p></body></html>"
    assert [p["value"] for p in read(h, "https://scheme.example.online/")["phones"]] == ["+441613487498"]


def test_the_number_shown_wins_over_the_number_behind_the_link():
    r = read(page('<p>Call</p><a href="tel:9876012345">+91-99222 00001</a> <a href="tel:9811098110">Call us now</a> <a href="tel:+919822012345">098220 12345</a>'), "https://pousada.com/", "IN")
    assert {p["value"] for p in r["phones"]} == {"+919922200001", "+919811098110", "+919822012345"}
    assert [d["why"] for d in r["dropped"] if d["value"] == "+919876012345"] == ["the link rings another number than the one it shows"]
    r = read(page('<a href="tel:7615812345"><i></i><span>APD : 7374000022</span></a>'), "https://dhaba.com/", "IN")
    assert [p["value"] for p in r["phones"]] == ["+917374000022"]


def test_template_numbers_read_with_another_country():
    r = read(page('<a href="tel:6035550123">Call</a> <a href="tel:+41223456677">Phone</a> <p>Call 98110 98110</p>'), "https://pousada.com/", "IN")
    assert [p["value"] for p in r["phones"]] == ["+919811098110"]
