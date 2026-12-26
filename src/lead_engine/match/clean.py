"""Step 1: rows of every source -> one table `rec` with comparable names, addresses, phones, domains and page addresses.

Everything heavy runs inside DuckDB. Python is only used where a real library is needed (odd phone numbers, public-suffix
domains), and then on distinct values. Nothing is changed in the source files.
"""
import glob
import re

import duckdb
import phonenumbers as pn

from ..bulk.select import website_kind
from ..config import CACHE, DATA

OVERTURE = (DATA / "overture" / "*" / "parts" / "*.parquet").as_posix()
ATP = (DATA / "alltheplaces" / "*" / "parts" / "IN-*.parquet").as_posix()
LEI = (DATA / "gleif" / "IN" / "part-*.parquet").as_posix()

# One spelling per word. Only plain spelling variants: nothing here changes what kind of business a name describes.
SAME_WORD = {"pvt": "private", "pte": "private", "ltd": "limited", "ltds": "limited", "co": "company", "corp": "corporation", "engg": "engineering", "engrs": "engineers",
             "govt": "government", "hosp": "hospital", "intl": "international", "dept": "department", "univ": "university", "assn": "association", "assoc": "associates",
             "bros": "brothers", "mfg": "manufacturing", "tech": "technology", "technologies": "technology", "services": "service", "solutions": "solution", "shri": "sri",
             "shree": "sri", "sree": "sri", "shre": "sri", "centre": "center", "jewellers": "jewellery", "jewelers": "jewellery", "jeweller": "jewellery", "jewellary": "jewellery",
             "medicals": "medical", "electricals": "electrical", "traders": "trader", "enterprise": "enterprises", "school": "school", "schl": "school", "sch": "school",
             "opp": "opposite", "nr": "near", "rd": "road", "st": "street", "flr": "floor", "bldg": "building", "blk": "block", "sec": "sector", "ngr": "nagar", "clg": "college",
             "apts": "apartment", "apartments": "apartment", "mkt": "market", "stn": "station", "ind": "industrial", "indl": "industrial", "gr": "ground", "grd": "ground",
             "marg": "road", "jewelry": "jewellery", "restaurent": "restaurant", "resturant": "restaurant", "saloon": "salon", "parlor": "parlour", "colour": "color", "photostudio": "photography"}
LEGAL = "private limited llp company inc opc plc the and of a an".split()

# strip_accents would also take the vowel signs out of Hindi or Bengali names, so it is only used on text without them
SETUP = """
CREATE OR REPLACE MACRO plain(s) AS trim(regexp_replace(regexp_replace(regexp_replace(replace(lower(CASE WHEN regexp_matches(s, '\\pM') THEN s ELSE strip_accents(s) END), '&', ' and '),
    '\\b(\\pL)\\.', '\\1', 'g'), '[''’`]', '', 'g'), '[^\\pL\\pM\\pN]+', ' ', 'g'));
CREATE OR REPLACE MACRO words(s) AS list_transform(list_filter(string_split(plain(s), ' '), lambda t: t <> ''), lambda t: coalesce(getvariable('same')[t], t));
CREATE OR REPLACE MACRO core(l) AS CASE WHEN len(list_filter(l, lambda t: NOT list_contains(getvariable('legal'), t))) = 0 THEN l
    ELSE list_filter(l, lambda t: NOT list_contains(getvariable('legal'), t)) END;
CREATE OR REPLACE MACRO page_of(u) AS regexp_replace(regexp_replace(regexp_replace(lower(u), '^https?://(www\\.)?', ''), '[?#].*$', ''), '/+$', '');
CREATE OR REPLACE MACRO pin(pc, adr) AS coalesce(nullif(regexp_extract(replace(replace(coalesce(pc, ''), ' ', ''), '-', ''), '^([1-9]\\d{5})$', 1), ''),
    nullif(regexp_extract(coalesce(adr, ''), '(?:^|[^\\d])([1-9]\\d{2} ?\\d{3})(?:[^\\d]|$)', 1), ''));
"""


def connect(path=None, memory="3GB", threads=8):
    con = duckdb.connect(str(path or ":memory:"))
    (CACHE / "duckdb").mkdir(parents=True, exist_ok=True)
    con.execute(f"SET memory_limit='{memory}'; SET temp_directory='{(CACHE / 'duckdb').as_posix()}'; SET max_temp_directory_size='6GB'; "
                f"SET threads={threads}; SET preserve_insertion_order=false")
    con.execute("SET VARIABLE same = map(?::VARCHAR[], ?::VARCHAR[])", [list(SAME_WORD), list(SAME_WORD.values())])
    con.execute("SET VARIABLE legal = ?", [LEGAL])
    con.execute(SETUP)
    return con


def fix_phone(s, region="IN"):
    """Any written form -> E.164, or None. '+6238600001' (country code lost) is read as an Indian number when it is one."""
    d = re.sub(r"\D", "", s or "")
    for t in (s, "+91" + d if len(d) == 10 else None):
        try:
            n = pn.parse(t, region) if t else None
        except pn.NumberParseException:
            continue
        if n and pn.is_valid_number(n):
            return pn.format_number(n, pn.PhoneNumberFormat.E164)
        if n and n.country_code == 91 and re.match(r"18[06]0", str(n.national_number)):
            return "+91" + str(n.national_number)
    return None


def raw(con, overture=OVERTURE, atp=ATP, lei=LEI, country="IN"):
    """Union of the sources: ov = Overture, atp = AllThePlaces, lei = GLEIF legal entities. Overture rows that came from
    AllThePlaces are left out, or that source would be matched with itself. GLEIF rows that are a fund or one person are left out."""
    con.execute(f"""CREATE OR REPLACE TABLE raw AS
      SELECT 'ov' AS src, id, name, coalesce(category, basic_category) AS cat, NULL AS branch, lon::DOUBLE AS lon, lat::DOUBLE AS lat, address, locality, region, postcode,
             phones, websites, emails, list_filter(datasets, lambda x: x <> 'Overture') AS datasets, confidence
        FROM read_parquet('{overture}') WHERE country = '{country}' AND trim(coalesce(name, '')) <> '' AND NOT list_contains(datasets, 'AllThePlaces')
             AND coalesce(status, '') NOT LIKE '%closed%'
      UNION ALL SELECT 'atp', id, name, category, branch, lon, lat, address, locality, region, postcode, phones, websites, emails, ['AllThePlaces'], NULL
        FROM read_parquet('{atp}') WHERE trim(coalesce(name, '')) <> ''""")
    if lei and glob.glob(lei):
        con.execute(f"""INSERT INTO raw BY NAME SELECT 'lei' AS src, id, name, NULL AS cat, NULL AS branch, NULL AS lon, NULL AS lat, address, locality, region, postcode, [] AS phones, [] AS websites,
            [] AS emails, ['GLEIF'] AS datasets, NULL AS confidence FROM read_parquet('{lei}') WHERE category NOT IN ('FUND', 'SOLE_PROPRIETOR') AND status = 'ACTIVE' AND trim(coalesce(name, '')) <> ''""")
    # one row per id: a feature that a source lists twice under one id is one row
    con.execute("DELETE FROM raw WHERE rowid NOT IN (SELECT min(rowid) FROM raw GROUP BY src, id)")


def clean(con):
    """raw -> phone, host, rec."""
    con.execute("CREATE OR REPLACE TABLE phone AS SELECT DISTINCT x AS raw, CASE WHEN regexp_full_match(x, '\\+91[2-9]\\d{9}') THEN x END AS e164 FROM (SELECT unnest(phones) AS x FROM raw)")
    odd = [r[0] for r in con.execute("SELECT raw FROM phone WHERE e164 IS NULL").fetchall()]
    for i in range(0, len(odd), 20000):
        con.execute("UPDATE phone SET e164 = t.v FROM (SELECT unnest(?) AS k, unnest(?) AS v) t WHERE raw = t.k", [odd[i:i + 20000], [fix_phone(x) for x in odd[i:i + 20000]]])
    con.execute("CREATE OR REPLACE TABLE host AS SELECT DISTINCT split_part(page_of(x), '/', 1) AS host FROM (SELECT unnest(websites) AS x FROM raw)")
    con.execute("ALTER TABLE host ADD COLUMN kind VARCHAR; ALTER TABLE host ADD COLUMN dom VARCHAR")
    hs = [r[0] for r in con.execute("SELECT host FROM host").fetchall()]
    con.execute("CREATE OR REPLACE TEMP TABLE hk (host VARCHAR, kind VARCHAR, dom VARCHAR)")
    for i in range(0, len(hs), 50000):
        part = hs[i:i + 50000]
        kd = [_kind(h) for h in part]
        con.execute("INSERT INTO hk SELECT unnest(?), unnest(?), unnest(?)", [part, [k for k, _ in kd], [d for _, d in kd]])
    con.execute("CREATE OR REPLACE TABLE host AS SELECT * FROM hk; DROP TABLE hk")
    con.execute("""CREATE OR REPLACE TABLE rec AS
      WITH ph AS (SELECT r.rowid AS k, list_distinct(list(p.e164) FILTER (p.e164 IS NOT NULL)) AS phones FROM (SELECT rowid, unnest(phones) AS x FROM raw) r JOIN phone p ON p.raw = r.x GROUP BY 1),
           wb AS (SELECT r.rowid AS k, min(h.dom) FILTER (h.kind = 'own') AS dom, min(h.host) FILTER (h.kind = 'own') AS site, min(h.kind) AS kind, min(page_of(x)) FILTER (contains(page_of(x), '/')) AS page
                  FROM (SELECT rowid, unnest(websites) AS x FROM raw) r JOIN host h ON h.host = split_part(page_of(r.x), '/', 1) GROUP BY 1)
      SELECT raw.rowid::INTEGER AS rid, src, id, name, branch, cat, words(name) AS nw, core(words(name)) AS toks, lon, lat, address, words(address) AS aw,
             lower(locality) AS loc, lower(region) AS region, replace(pin(postcode, address), ' ', '') AS pc, coalesce(ph.phones, []) AS phones, wb.dom, wb.site, coalesce(wb.kind, 'none') AS kind, wb.page,
             emails, datasets, coalesce(confidence, 0.9) AS conf,
             CASE WHEN regexp_matches(lower(name), '\\b(cdms?|bna|cash (deposit|recycler))\\b') THEN 'cdm'
                  WHEN src = 'atp' AND regexp_matches(coalesce(wb.page, ''), '/(home-loan|rlsc)/') THEN 'unclear'      -- a loan desk listed apart from the branch
                  WHEN regexp_matches(lower(name), '\\b(atms?|cash point)\\b') OR src = 'atp' AND regexp_matches(coalesce(cat, ''), '=atm$') THEN 'atm'
                  WHEN coalesce(cat, '') = 'atm' THEN 'unclear'
                  WHEN regexp_matches(coalesce(cat, ''), 'bank') OR regexp_matches(lower(name), '\\bbank\\b') THEN 'bank' END AS money
        FROM raw LEFT JOIN ph ON ph.k = raw.rowid LEFT JOIN wb ON wb.k = raw.rowid""")


REGISTRY = re.compile(r"(?:^|\.)([a-z0-9-]+\.(?:bank|fin)\.in)$")     # hdfc.bank.in and sbi.bank.in are two banks; the public suffix list of tldextract does not know these two yet


def _kind(h):
    m = REGISTRY.search(h)
    if m:
        return "own", m.group(1)
    try:
        return website_kind("http://" + h)
    except Exception:
        return "none", None


DOM_USE = """CREATE OR REPLACE TABLE dom_use AS
      WITH d AS (SELECT dom, rid, toks, lat, lon FROM rec WHERE dom IS NOT NULL AND src <> 'plant'),
           n AS (SELECT dom, count(*) AS n, count(DISTINCT array_to_string(toks, ' ')) AS names, max(lat) - min(lat) + max(lon) - min(lon) AS spread FROM d GROUP BY 1),
           w AS (SELECT dom, max(c) AS top FROM (SELECT dom, t, count(*) AS c FROM (SELECT dom, unnest(list_distinct(toks)) AS t FROM d) JOIN word USING (t)
                 WHERE df < (SELECT count(*) FROM rec) * 0.004 OR contains(replace(dom, '-', ''), t) AND length(t) > 2 GROUP BY 1, 2) GROUP BY 1)
      SELECT n.*, coalesce(top, 0) / n AS agree, n > 10 OR spread > 1.0 AND n > 2 AS chain,
             names > 0.3 * n AND (n >= 8 AND coalesce(top, 0) / n < 0.4 OR n >= 4 AND names = n AND coalesce(top, 0) / n < 0.4) AS portal FROM n LEFT JOIN w USING (dom)"""


def profile(con):
    """What the data says about keys: call-centre numbers, chain domains, portals nobody listed, how rare each word is."""
    con.execute("""CREATE OR REPLACE TABLE phone_use AS SELECT p, count(*) AS n, count(DISTINCT array_to_string(toks, ' ')) AS names, max(lat) - min(lat) + max(lon) - min(lon) AS spread,
        (n > 5 OR regexp_matches(p, '^\\+9118[06]0') OR spread > 1.0 AND n > 2) AS shared FROM (SELECT unnest(phones) AS p, toks, lat, lon FROM rec WHERE src <> 'plant') GROUP BY 1""")
    con.execute("""CREATE OR REPLACE TABLE word AS SELECT t, count(*) AS df FROM (SELECT unnest(list_distinct(toks)) AS t FROM rec WHERE src <> 'plant') GROUP BY 1""")
    con.execute(DOM_USE)
    # a site builder nobody listed (ueniweb.com, getmy.clinic): unrelated names, each on its own sub-address. There the sub-address is the owner
    con.execute("""UPDATE rec SET dom = regexp_replace(site, '^www\\.', '') WHERE dom IN (SELECT dom FROM dom_use JOIN (SELECT dom, count(DISTINCT site) AS hosts FROM rec GROUP BY 1) USING (dom)
                   WHERE portal AND hosts >= 8 AND hosts >= 0.5 * n) AND site IS NOT NULL""")
    con.execute(DOM_USE)
    con.execute("CREATE OR REPLACE TABLE page_use AS SELECT page, count(*) AS n FROM rec WHERE page IS NOT NULL AND src <> 'plant' GROUP BY 1")
    con.execute("CREATE OR REPLACE TABLE name_use AS SELECT array_to_string(toks, ' ') AS nm, count(*) AS n FROM rec WHERE src <> 'plant' GROUP BY 1")
    con.execute("CREATE OR REPLACE TABLE spot AS SELECT lon, lat, count(*) AS n FROM rec WHERE lon IS NOT NULL AND src <> 'plant' GROUP BY 1, 2 HAVING n >= 6")
