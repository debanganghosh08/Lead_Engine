"""Matching rules, each from an error found by reading real links. Names and numbers here are invented."""
import csv
import json
import os
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import duckdb
import pytest

from lead_engine.bulk import alltheplaces as atp
from lead_engine.match import clean
from lead_engine.match.compare import Words, compare

COMMON = {"school": 9000, "bank": 9000, "atm": 9000, "hospital": 9000, "medical": 9000, "jewellery": 5000, "electronics": 4000, "electrical": 4000, "primary": 5000, "high": 5000, "sri": 20000, "sai": 9000,
          "mall": 900, "city": 3000, "south": 900, "college": 6000, "university": 3000, "restaurant": 9000, "hotel": 9000, "road": 300000, "pune": 90000, "library": 2000, "engineering": 5000, "store": 20000}
NW, AW = Words(COMMON, 1_000_000), Words(COMMON, 1_000_000)


@pytest.fixture(scope="module")
def con():
    return clean.connect(memory="500MB", threads=2)


def rec(con, name, address=None, lat=18.52, lon=73.85, phones=(), pc="411004", loc="Pune", cat=None, src="ov", dom=None, page=None, money=None, **more):
    nw, aw, toks = con.execute("SELECT words($1), words($2), core(words($1))", [name, address]).fetchone()
    return {"src": src, "name": name, "nw": nw, "toks": toks, "aw": aw, "bw": con.execute("SELECT words(?)", [more.pop("branch", None)]).fetchone()[0], "loc": loc.lower(), "region": "mh", "pc": pc, "lat": lat, "lon": lon,
            "phones": list(phones), "dom": dom, "page": page, "cat": cat, "money": money, "name_n": 1, "spot": None, "chain": False, "portal": False, "page_n": 1 if page else None, "busy": None, **more}


def band(a, b):
    return compare(a, b, NW, AW)[1]


# --- phones, names, sites

@pytest.mark.parametrize("s", ["098765 43210", "+91-98765-43210", "9876543210", "0091 9876543210", "+919876543210", "+9876543210"])
def test_one_phone_many_spellings(s):
    assert clean.fix_phone(s) == "+919876543210"


def test_not_a_phone():
    assert clean.fix_phone("12345") is None and clean.fix_phone("") is None and clean.fix_phone(None) is None


def test_words(con):
    w = lambda s: con.execute("SELECT core(words(?))", [s]).fetchone()[0]  # noqa: E731
    assert w("Shree Ganesh Jewellers Pvt. Ltd.") == w("Shri Ganesh Jewellery Private Limited") == ["sri", "ganesh", "jewellery"]
    assert w("Domino's") == ["dominos"]
    assert w("Pvt Ltd") == ["private", "limited"]                       # nothing but legal words: keep them
    assert w("মিষ্টি ঘর") == ["মিষ্টি", "ঘর"]


@pytest.mark.parametrize("h,kind,dom", [("www.facebook.com", "shared", "facebook.com"), ("linktr.ee", "shared", "linktr.ee"), ("www.booking.com", "shared", "booking.com"), ("hdfc.bank.in", "own", "hdfc.bank.in"),
                                        ("locate.pnb.bank.in", "own", "pnb.bank.in"), ("stores.example-shop.co.in", "own", "example-shop.co.in")])
def test_hosts(h, kind, dom):
    assert clean._kind(h) == (kind, dom)


def test_wixsite_is_never_one_company():
    a, b = clean._kind("asha.wixsite.com"), clean._kind("usha.wixsite.com")
    assert a[0] == "shared" or a[1] != b[1]


# --- pairs

def test_same_shop_two_spellings(con):
    a = rec(con, "Kavya Threadworks Pvt Ltd", "12 Moti Baug, Karve Road", phones=["+919876543210"])
    b = rec(con, "KAVYA THREADWORK", "Moti Baug, 12 Karve Rd", lat=18.5203, phones=["+919876543210"])
    assert band(a, b) == "auto"


def test_other_shop_next_door(con):
    assert band(rec(con, "Kavya Threadworks", "12 Karve Road"), rec(con, "Zenith Opticals", "14 Karve Road")) != "auto"


def test_call_centre_number_is_no_proof(con):
    a = rec(con, "Pasta Junction", "MG Road, Camp", phones=["+9118002021234"], busy=["+9118002021234"], name_n=300)
    b = rec(con, "Pasta Junction", "Baner Road, Aundh", lat=18.56, lon=73.80, phones=["+9118002021234"], busy=["+9118002021234"], name_n=300, pc="411045")
    assert band(a, b) != "auto"


def test_branches_of_one_site_are_not_one_place(con):
    a = rec(con, "Pasta Junction", "12 Camp Street", dom="pastajunction.in", chain=True, name_n=300)
    b = rec(con, "Pasta Junction", "77 Lake View Lane", lat=18.54, dom="pastajunction.in", chain=True, name_n=300)
    assert band(a, b) != "auto"


def test_same_portal_is_no_proof(con):
    a, b = rec(con, "Kavya Threadworks", dom="listing.in", portal=True), rec(con, "Zenith Opticals", dom="listing.in", portal=True)
    assert band(a, b) == "no"


def test_bank_is_not_its_cash_machine(con):
    a, b = rec(con, "Zeta Bank", "3 Karve Road", money="bank"), rec(con, "Zeta Bank ATM", "3 Karve Road", money="atm")
    assert band(a, b) == "no"


@pytest.mark.parametrize("x,y", [("Saraswati Primary School", "Saraswati High School"), ("Navdeep Electricals", "Navdeep Electronics"), ("M M Jewellers", "C M Jewellers"), ("Stay 942 Lotus", "Stay 945 Lotus"),
                                 ("Orchid University", "Orchid University Library"), ("Orchid College of Engineering", "Orchid Medical College"), ("Thai Spa - South City Mall", "Watchworld - South City Mall"),
                                 ("South City Mall", "Watchworld South City Mall"), ("Dr Anil Vora - Lotus Hospital", "Dr Meena Shetty - Lotus Hospital")])
def test_alike_names_that_differ(con, x, y):
    assert band(rec(con, x, "3 Lotus Marg, South City Mall"), rec(con, y, "3 Lotus Marg, South City Mall")) != "auto"


@pytest.mark.parametrize("place,entity,ok", [("Kavya Threadworks", "KAVYA THREADWORKS PRIVATE LIMITED", True), ("Kavya Threadworks Pvt Ltd", "KAVYA THREADWORKS (INDIA) LIMITED", True),
                                             ("Kavya Threadworks Pvt Ltd", "KAVYA THREADWORKS FINANCE PRIVATE LIMITED", False), ("Kavya Threadworks", "KAVYA THREADWORKS FOUNDATION", False),
                                             ("Debating Union Orchid University", "ORCHID UNIVERSITY", False)])
def test_place_and_legal_entity(con, place, entity, ok):
    a, b = rec(con, place, "12 Moti Baug, Karve Road"), rec(con, entity, "12 Moti Baug, Karve Road", src="lei", lat=None, lon=None)
    assert (band(a, b) == "auto") is ok


def test_two_cash_machines_in_one_area(con):
    a = rec(con, "Zeta Bank ATM", "Ground Floor, Lotus Infopark, Phase 1", money="atm", name_n=900)
    near, same = (rec(con, "Zeta Bank ATM", x, src="atp", lat=None, lon=None, money="atm", name_n=900) for x in ("Trade Center, Infopark Phase 1", "Lotus Infopark, Grd Floor, Phase 1"))
    assert band(a, near) != "auto" and band(a, same) == "auto" and band(a, dict(a, money="cdm")) != "auto"


def test_services_and_tutors_of_one_company(con):
    hot = dict(phones=["+9118602021234"], busy=["+9118602021234"], dom="lotuscare.in", chain=True)
    a = rec(con, "Lotus Care Health Check", "Lotus Hospital, Mathura Road", page="lotuscare.in/a", **hot)
    assert band(a, rec(con, "Horiba Lotus Care Health Check", "Lotus Hospital, Mathura Road", page="lotuscare.in/b", **hot)) != "auto"
    t = rec(con, "Lotus Maths Tuition", "Moti Baug, Karve Road", page="lotuscare.in/tutor-a", name_n=400, **hot)
    assert band(t, rec(con, "Lotus Maths Tuition", "Moti Baug", page="lotuscare.in/tutor-b", name_n=400, **hot)) != "auto"


def test_far_apart(con):
    assert band(rec(con, "Kavya Threadworks", phones=["+919876543210"]), rec(con, "Kavya Threadworks", lat=19.5, phones=["+919876543210"])) == "no"


def test_reason_is_written(con):
    a = rec(con, "Kavya Threadworks", phones=["+919876543210"])
    _, b, why, _ = compare(a, a, NW, AW)
    assert b == "auto" and "same phone +919876543210" in why and "same name" in why


# --- AllThePlaces files

def test_zip_member_and_rows():
    ft = [{"id": "x1", "properties": {"@spider": "shop_in", "name": "Kavya", "addr:country": "IN", "addr:full": "1 Karve Road", "phone": "+91 98765 43210;+91 20 1234 5678", "shop": "clothes"}, "geometry": {"type": "Point", "coordinates": [73.8, 18.5]}},
          {"id": "x2", "properties": {"name": "Kavya", "addr:country": "US"}, "geometry": None}]
    body = ('{"type":"FeatureCollection","features":[\n' + ",\n".join(map(json.dumps, ft)) + "\n]}").encode()
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    z = c.compress(body) + c.flush()
    member = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, 8, 0, 0, 0, len(z), len(body), 3, 0) + b"a.g" + z
    rows = [atp.row(f, "shop_in", "r", "IN") for f in atp.features(atp.unpack(member, len(z), 8))]
    assert rows[1] is None and rows[0]["phones"] == ["+91 98765 43210", "+91 20 1234 5678"] and rows[0]["category"] == "shop=clothes" and rows[0]["licence"] == atp.LICENCE


# --- the whole job, twice, in its own folder

def small_world(home):
    ov, at = home / "data/overture/t/parts", home / "data/alltheplaces/t/parts"
    ov.mkdir(parents=True)
    at.mkdir(parents=True)
    duckdb.sql(f"""COPY (
      WITH n AS (SELECT i, ['Kavya','Zenith','Orchid','Nilgiri','Pratham','Suvarna','Tarang','Udayan','Vismay','Yugant','Chaitra','Devika'][1 + i % 12] || ' ' ||
                 ['Threadworks','Opticals','Bakery','Plywood','Tyres','Printers','Dairy','Books','Tailors','Studio'][1 + (i // 12) % 10] || ' ' || chr(65 + (i * 7 % 26)::INTEGER) || chr(97 + (i * 11 % 26)::INTEGER) || 'mol' AS name FROM range(1200) t(i))
      SELECT 'ov-' || i AS id, name, 'shop' AS basic_category, 'shopping' AS category, 0.9::DOUBLE AS confidence,
             CASE WHEN i % 4 = 0 THEN ['https://site' || i || '.in/'] WHEN i % 4 = 1 THEN ['https://www.facebook.com/p' || i] END AS websites,
             CASE WHEN i % 3 < 2 THEN ['+9198' || lpad((10000000 + i * 7919)::VARCHAR, 8, '0')] END AS phones, NULL::VARCHAR[] AS emails, (i % 300 + 10) || ' ' || chr(65 + (i % 26)::INTEGER) || 'nand Road' AS address, 'Pune' AS locality,
             (411001 + i % 40)::VARCHAR AS postcode, 'MH' AS region, 'IN' AS country, (73.7 + (i % 40) * 0.006)::FLOAT AS lon, (18.4 + (i // 40) * 0.006)::FLOAT AS lat, 'open' AS status,
             CASE WHEN i = 7 THEN ['AllThePlaces'] ELSE ['meta'] END AS datasets, ['CDLA-Permissive-2.0'] AS licences, 't' AS release, 'b' AS block FROM n) TO '{(ov / 'a.parquet').as_posix()}'""")
    duckdb.sql(f"""COPY (SELECT 'atp:x:' || id AS id, 'x' AS spider, id AS ref, upper(name) AS name, NULL::VARCHAR AS brand, NULL::VARCHAR AS brand_wikidata, NULL::VARCHAR AS branch, NULL::VARCHAR AS operator, 'shop=yes' AS category,
             address, locality, postcode, region, country, lon::DOUBLE + 0.0002 AS lon, lat::DOUBLE AS lat, coalesce(phones, []) AS phones, []::VARCHAR[] AS websites, []::VARCHAR[] AS emails, 's' AS source_url, 'CC0-1.0' AS licence, 't' AS release, '' AS raw
      FROM read_parquet('{(ov / 'a.parquet').as_posix()}') WHERE id LIKE '%5') TO '{(at / 'IN-x.parquet').as_posix()}'""")


def lead(home, *args):
    env = {**os.environ, "LEAD_ENGINE_HOME": str(home)}
    return subprocess.run([sys.executable, "-I", "-X", "utf8", "-m", "lead_engine.match", *args], env=env, cwd=home, capture_output=True, text=True, encoding="utf-8", timeout=300)


def test_full_job_undo_and_companies(tmp_path):
    small_world(tmp_path)
    r = lead(tmp_path, "run", "--plants", "100", "--seed", "20261226")
    assert r.returncode == 0, r.stderr[-2000:]
    s = json.loads((tmp_path / "evidence/match/run.json").read_text("utf-8"))
    assert s["rows"] == {"ov": 1199, "atp": 120}                        # the Overture row that came from AllThePlaces is left out
    p = s["planted_copies"]
    assert p["planted"] == 100 and p["found"] >= 85 and p["also_linked_to_another_place"] == 0
    assert s["seconds"] > 0 and s["peak_memory_mb"] > 50
    q = lambda x: duckdb.sql(x.replace("data/", f"{(tmp_path / 'data').as_posix()}/")).fetchall()  # noqa: E731
    links = "read_parquet('data/match/links.parquet')"
    assert q(f"SELECT count(*) FROM {links} WHERE band = 'auto' AND a_src <> b_src AND replace(a_id, 'atp:x:', '') <> replace(b_id, 'atp:x:', '')") == [(0,)]
    assert q(f"SELECT count(*) FROM {links} WHERE band = 'auto' AND a_src <> b_src")[0][0] >= 110
    assert q(f"SELECT count(*) FROM {links} WHERE a_src = 'plant' OR b_src = 'plant' OR reason = '' OR rel <> 'SAME_AS'") == [(0,)]
    assert q("SELECT count(*), count(DISTINCT id) FROM read_parquet('data/match/entity.parquet')") == [(1319, 1319)]  # nothing is merged away
    key = (tmp_path / "evidence/match/plant_key.csv").read_text("utf-8")

    assert lead(tmp_path, "companies").returncode == 0
    rows, own, fb = q("SELECT sum(source_rows), count(*) FILTER (website_kind = 'own'), count(*) FILTER (key LIKE '%facebook%') FROM read_parquet('data/companies.parquet')")[0]
    assert (rows, own, fb) == (1319, 300, 0)

    a, b = q(f"SELECT a_id, b_id FROM {links} WHERE band = 'auto' AND a_src <> b_src ORDER BY a_id LIMIT 1")[0]
    assert lead(tmp_path, "undo", a, b, "test").returncode == 0
    assert lead(tmp_path, "run", "--plants", "100", "--seed", "20261226").returncode == 0
    assert q(f"SELECT count(*) FROM {links} WHERE a_id = '{a}' AND b_id = '{b}'") == [(0,)]
    assert (tmp_path / "evidence/match/plant_key.csv").read_text("utf-8") == key                                      # same seed, same copies
    assert lead(tmp_path, "sample", "--n", "20").returncode == 0
    got = list(csv.DictReader(open(tmp_path / "evidence/match/pairs100.csv", encoding="utf-8")))
    assert len(got) == 20 and all(g["x_src"] != g["y_src"] for g in got)


def test_company_of_a_dealer_and_name_of_a_chain():
    """The company step on six places of one brand: a dealer who shares a branch's phone stays apart, a person's name never labels the chain."""
    from lead_engine.match.companies import ROWS, STEPS
    con = duckdb.connect()
    con.execute("CREATE TABLE phone_use (p VARCHAR, shared BOOLEAN); CREATE TABLE dom_use (dom VARCHAR, portal BOOLEAN)")
    con.execute("CREATE TABLE rec (rid INTEGER, src VARCHAR, id VARCHAR, name VARCHAR, toks VARCHAR[], cat VARCHAR, conf DOUBLE, kind VARCHAR, dom VARCHAR, phones VARCHAR[], emails VARCHAR[])")
    con.execute("CREATE TABLE raw (id VARCHAR, locality VARCHAR, region VARCHAR, websites VARCHAR[]); CREATE TABLE entity (rid INTEGER, entity VARCHAR)")
    who = ["Asha Rao", "Asha Rao", "Vikram Das", "Neha Jain", "Ravi Shah"]
    rows = [(f"Epsol Care - {w}", ["epsol", "care", *w.lower().split()], "epsol.in", f"+9198000000{i:02}") for i, w in enumerate(who)] + [("Epsol Care", ["epsol", "care"], "epsol.in", "+919800000010")]
    rows += [("Microstar Computers", ["microstar", "computers"], None, "+919800000000"), ("Epsol Service Point", ["epsol", "service", "point"], None, "+919800000001")]
    for i, (name, toks, dom, ph) in enumerate(rows):
        con.execute("INSERT INTO rec VALUES (?, 'ov', ?, ?, ?, 'shopping', 0.9, ?, ?, ?, [])", [i, f"p{i}", name, toks, "own" if dom else "none", dom, [ph]])
        con.execute("INSERT INTO raw VALUES (?, 'Pune', 'MH', ?)", [f"p{i}", [f"http://{dom}/"] if dom else []])
        con.execute("INSERT INTO entity VALUES (?, ?)", [i, f"grp:p{i}"])
    for q in STEPS + ROWS[:-1]:
        con.execute(q)
    key = dict(con.execute("SELECT entity, company FROM co").fetchall())
    assert key["grp:p6"] == "tel:+919800000000" and key["grp:p7"] == "epsol.in"
    assert con.execute("SELECT name FROM n JOIN ci USING (cid) WHERE company = 'epsol.in'").fetchall() == [("Epsol Care",)]
