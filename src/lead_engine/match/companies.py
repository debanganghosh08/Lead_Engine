"""One row per company from the matched places. All of it is L0: open-data rows, nothing here was checked on a live site.

  data/companies.parquet             key, name, places, category, cities, phones, emails, website, website kind ...
  data/match/place_company.parquet   every source row with its place group (`entity`) and its company key, so each count can be repeated

Key of a company: its own domain, else its phone, else its place id. A chain is one company with many places. Portals, booking
sites, social pages and call-centre numbers never make a key. The key is chosen per place group, so one place never sits in two companies.
"""
import json
import time

from ..config import DATA, HOME
from . import clean
from .run import WORK

COMPANIES, PLACE = DATA / "companies.parquet", DATA / "match" / "place_company.parquet"

STEPS = ["""
-- the rows, with portals and call-centre numbers taken out of the keys
CREATE OR REPLACE TEMP TABLE bad_phone AS SELECT p FROM phone_use WHERE shared;
CREATE OR REPLACE TEMP TABLE r AS SELECT rec.rid, rec.src, rec.id, entity.entity, array_to_string(toks, ' ') AS nm, CASE WHEN NOT coalesce(d.portal, false) THEN rec.dom END AS dom
    FROM rec JOIN entity USING (rid) LEFT JOIN dom_use d USING (dom);
CREATE OR REPLACE TEMP TABLE ph AS SELECT DISTINCT entity, p FROM (SELECT entity, unnest(phones) AS p FROM rec JOIN entity USING (rid)) ANTI JOIN bad_phone USING (p);
""", """
-- two addresses of one company (hdfcbank.com, hdfc.bank.in): they meet in at least 5 place groups, and in 1 of 5 groups of the smaller one
CREATE OR REPLACE TEMP TABLE ed AS SELECT entity, dom, count(*) AS n FROM r WHERE dom IS NOT NULL GROUP BY ALL;
CREATE OR REPLACE TEMP TABLE du AS SELECT dom, count(*) AS n FROM ed GROUP BY 1;
CREATE OR REPLACE TEMP TABLE alias AS SELECT small AS dom, first(big ORDER BY c DESC, big) AS main FROM (
    SELECT CASE WHEN u.n < v.n THEN u.dom ELSE v.dom END AS small, CASE WHEN u.n < v.n THEN v.dom ELSE u.dom END AS big, c, least(u.n, v.n) AS s
    FROM (SELECT x.dom AS a, y.dom AS b, count(*) AS c FROM ed x JOIN ed y ON x.entity = y.entity AND x.dom < y.dom GROUP BY 1, 2 HAVING count(*) >= 5) JOIN du u ON u.dom = a JOIN du v ON v.dom = b)
    WHERE c >= 0.2 * s GROUP BY 1;
DELETE FROM alias WHERE main IN (SELECT dom FROM alias);
CREATE OR REPLACE TEMP TABLE key AS SELECT entity, first(d ORDER BY n DESC, d) AS dom FROM (SELECT entity, coalesce(main, dom) AS d, sum(n) AS n FROM ed LEFT JOIN alias USING (dom) GROUP BY ALL) GROUP BY 1;
""", """
-- a place without a site takes the site of the only company that uses its phone. A dealer's number also sits on the brand's site
-- (a computer shop on epson.co.in), so on a site with 5+ places the name must show the brand:
-- a word of it begins the site's name, or stands in 3 of 10 names on that site
CREATE OR REPLACE TEMP TABLE pd AS SELECT p, min(dom) AS dom FROM ph JOIN key USING (entity) GROUP BY 1 HAVING count(DISTINCT dom) = 1;
CREATE OR REPLACE TEMP TABLE big AS SELECT dom, count(*) AS n FROM key GROUP BY 1 HAVING count(*) >= 5;
CREATE OR REPLACE TEMP TABLE bw AS SELECT dom, w FROM (SELECT DISTINCT key.dom, entity, unnest(string_split(nm, ' ')) AS w FROM r JOIN key USING (entity) JOIN big ON big.dom = key.dom) JOIN big USING (dom) WHERE w <> '' GROUP BY dom, w, n HAVING count(*) >= 0.3 * n;
INSERT INTO key SELECT entity, dom FROM (SELECT entity, min(dom) AS dom FROM ph JOIN pd USING (p) WHERE entity NOT IN (SELECT entity FROM key) GROUP BY 1 HAVING count(DISTINCT dom) = 1) x
    WHERE dom NOT IN (SELECT dom FROM big) OR EXISTS (SELECT 1 FROM r, unnest(string_split(nm, ' ')) t(w) WHERE r.entity = x.entity AND (length(w) >= 2 AND starts_with(replace(x.dom, '-', ''), w) OR (x.dom, w) IN (SELECT dom, w FROM bw)));
""", """
-- a branch without a site takes the site of its chain: same full name, 5+ branches on that site, and hardly any other company with that name
CREATE OR REPLACE TEMP TABLE en AS SELECT DISTINCT entity, nm FROM r WHERE src <> 'lei';
CREATE OR REPLACE TEMP TABLE nd AS SELECT nm, dom FROM (SELECT nm, dom, count(*) AS c, sum(count(*)) OVER (PARTITION BY nm) AS s FROM en JOIN key USING (entity) GROUP BY nm, dom)
    JOIN (SELECT nm, count(*) AS n FROM en GROUP BY 1) USING (nm) WHERE c >= 5 AND c >= 0.8 * s AND s >= 0.3 * n;
INSERT INTO key SELECT entity, min(dom) FROM en JOIN nd USING (nm) WHERE entity NOT IN (SELECT entity FROM key) GROUP BY 1 HAVING count(DISTINCT dom) = 1;
""", """
-- the rest: the phone that most places share, else the place itself
CREATE OR REPLACE TEMP TABLE pk AS SELECT entity, first(p ORDER BY n DESC, p) AS p FROM ph JOIN (SELECT p, count(*) AS n FROM ph GROUP BY 1) USING (p) WHERE entity NOT IN (SELECT entity FROM key) GROUP BY 1;
CREATE OR REPLACE TEMP TABLE co AS SELECT entity, coalesce(key.dom, 'tel:' || pk.p, 'place:' || substr(entity, 5)) AS company
    FROM (SELECT DISTINCT entity FROM r) LEFT JOIN key USING (entity) LEFT JOIN pk USING (entity);
"""]

PLACES = """COPY (SELECT rec.src, rec.id, entity, company, r.dom AS own_domain, len(rec.phones) > 0 AS has_phone, rec.kind <> 'none' AS has_website, CASE WHEN r.dom IS NOT NULL THEN 'own' WHEN rec.kind = 'none' THEN 'none' ELSE 'shared' END AS website_kind
    FROM rec JOIN r USING (rid) JOIN co USING (entity) ORDER BY company) TO '{place}' (COMPRESSION zstd)"""

# One small table per question, joined at the end by a number: the rows themselves (long lists of words) are never copied around.
ROWS = ["""CREATE OR REPLACE TEMP TABLE ci AS SELECT company, row_number() OVER ()::INTEGER AS cid FROM (SELECT DISTINCT company FROM co)""",
        """CREATE OR REPLACE TEMP TABLE f AS SELECT cid, rec.rid, rec.src, rec.name, r.nm, rec.cat, rec.conf, rec.kind, r.dom AS own, hash(r.entity) AS ent FROM rec JOIN r USING (rid) JOIN co USING (entity) JOIN ci USING (company)""",
        # The name of a company: the name most of its places have. "Angel One" and not "Angel One - <an agent's name>": with 5+ rows, the longest name that at least half of the rows begin with
        """CREATE OR REPLACE TEMP TABLE nq AS SELECT cid, nm, count(*) AS c, min_by(name, (-conf, rid)) AS name, max(conf) AS conf, sum(count(*)) OVER (PARTITION BY cid) AS total FROM f GROUP BY 1, 2""",
        """CREATE OR REPLACE TEMP TABLE pre AS SELECT cid, array_to_string(w[:k], ' ') AS nm, sum(c) AS n FROM (SELECT cid, c, total, string_split(nm, ' ') AS w FROM nq WHERE total >= 5 AND nm <> ''), unnest(range(1, least(len(w), 5) + 1)) t(k)
            GROUP BY 1, 2 HAVING sum(c) >= 0.5 * any_value(total)""",
        """CREATE OR REPLACE TEMP TABLE n AS SELECT cid, first(name ORDER BY nm IN ('na', 'null', 'none', ''), pre.n IS NULL, CASE WHEN pre.n >= 0.9 * top THEN length(nm) END DESC NULLS LAST, c DESC, conf DESC, length(name), name) AS name
            FROM nq LEFT JOIN pre USING (cid, nm) LEFT JOIN (SELECT cid, max(pre.n) AS top FROM pre JOIN nq USING (cid, nm) GROUP BY 1) USING (cid) GROUP BY 1""",
        """CREATE OR REPLACE TEMP TABLE c AS SELECT cid, max_by(cat, (c, cat)) AS category FROM (SELECT cid, cat, sum(conf) AS c FROM f WHERE src = 'ov' AND cat IS NOT NULL GROUP BY 1, 2) GROUP BY 1""",
        """CREATE OR REPLACE TEMP TABLE t AS SELECT cid, list(city ORDER BY c DESC, city)[:50] AS cities, count(*) AS city_count
            FROM (SELECT cid, trim(locality) AS city, count(*) AS c FROM f JOIN raw ON raw.rowid = f.rid WHERE trim(coalesce(locality, '')) <> '' GROUP BY 1, 2) GROUP BY 1""",
        """CREATE OR REPLACE TEMP TABLE p AS SELECT cid, list(p ORDER BY c DESC, p)[:20] AS phones FROM (SELECT cid, p, count(*) AS c FROM (SELECT cid, unnest(phones) AS p FROM f JOIN rec USING (rid)) GROUP BY 1, 2) GROUP BY 1""",
        """CREATE OR REPLACE TEMP TABLE m AS SELECT cid, list(m ORDER BY m)[:20] AS emails FROM (SELECT DISTINCT cid, lower(trim(m)) AS m FROM (SELECT cid, unnest(emails) AS m FROM f JOIN rec USING (rid) WHERE len(emails) > 0)) WHERE m <> '' GROUP BY 1""",
        """CREATE OR REPLACE TEMP TABLE w AS SELECT cid, first(w ORDER BY contains(lower(w), company) DESC, length(w), w) AS website
            FROM (SELECT DISTINCT cid, own, unnest(websites) AS w FROM f JOIN raw ON raw.rowid = f.rid WHERE own IS NOT NULL) JOIN ci USING (cid) WHERE contains(lower(w), own) GROUP BY 1""",
        """CREATE OR REPLACE TEMP TABLE g AS SELECT cid, count(DISTINCT ent) AS places, count(*) AS source_rows, mode(region) AS state, count(own) > 0 AS own, bool_or(kind <> 'none') AS web,
            list_sort(list(DISTINCT src)) AS sources, list(raw.id) FILTER (src = 'lei') AS legal_entity_ids FROM (SELECT f.*, raw.region, raw.id FROM f JOIN raw ON raw.rowid = f.rid) raw GROUP BY 1""",
        """COPY (SELECT company AS key, n.name, places, source_rows, c.category, t.cities, coalesce(t.city_count, 0) AS city_count, state, coalesce(p.phones, []) AS phones, coalesce(m.emails, []) AS emails, w.website,
            CASE WHEN g.own OR company NOT LIKE 'tel:%' AND company NOT LIKE 'place:%' THEN 'own' WHEN g.web THEN 'shared' ELSE 'none' END AS website_kind, sources, legal_entity_ids, 'L0' AS level
            FROM g JOIN ci USING (cid) JOIN n USING (cid) LEFT JOIN c USING (cid) LEFT JOIN t USING (cid) LEFT JOIN p USING (cid) LEFT JOIN m USING (cid) LEFT JOIN w USING (cid)) TO '{companies}' (COMPRESSION zstd)"""]


def counts_sql():
    """Every number we quote, with the query that gives it. Run from lead_engine/ in any DuckDB."""
    pl, co, ov = "'data/match/place_company.parquet'", "'data/companies.parquet'", "'data/overture/*/parts/*.parquet'"
    return {
        "Overture rows on disk, India": f"SELECT count(*) FROM {ov} WHERE country = 'IN'",
        "Overture rows left out: closed, no name, or taken from AllThePlaces": f"SELECT CASE WHEN coalesce(status, '') LIKE '%closed%' THEN 'closed' WHEN trim(coalesce(name, '')) = '' THEN 'no name' ELSE 'from AllThePlaces' END AS why, count(*) FROM {ov} WHERE country = 'IN' AND (coalesce(status, '') LIKE '%closed%' OR trim(coalesce(name, '')) = '' OR list_contains(datasets, 'AllThePlaces')) GROUP BY 1",
        "rows cleaned and matched": f"SELECT count(*) FROM {pl}",
        "rows by source": f"SELECT src, count(*) FROM {pl} GROUP BY 1 ORDER BY 2 DESC",
        "rows with a phone or a website": f"SELECT count(*) FROM {pl} WHERE has_phone OR has_website",
        "rows with a phone or an own website": f"SELECT count(*) FROM {pl} WHERE has_phone OR own_domain IS NOT NULL",
        "distinct places after SAME_AS links": f"SELECT count(DISTINCT entity) FROM {pl}",
        "distinct companies": f"SELECT count(*) FROM {co}",
        "distinct companies with an Overture or AllThePlaces row": f"SELECT count(*) FROM {co} WHERE sources <> ['lei']",
        "distinct companies with an own website": f"SELECT count(*) FROM {co} WHERE website_kind = 'own'",
        "distinct own websites (domains)": f"SELECT count(DISTINCT own_domain) FROM {pl}",
        "companies by kind of key": f"SELECT CASE WHEN key LIKE 'tel:%' THEN 'phone' WHEN key LIKE 'place:%' THEN 'place id' ELSE 'own domain' END AS k, count(*) FROM {co} GROUP BY 1 ORDER BY 2 DESC",
        "companies with 2 or more places": f"SELECT count(*) FROM {co} WHERE places > 1",
    }


def companies(say=print):
    t0, db = time.time(), WORK / "work.duckdb"
    if not db.exists():
        raise SystemExit("No matched places yet. First run: python -m lead_engine.match run")
    con = clean.connect(db, memory="2500MB")
    for q in STEPS:
        con.execute(q)
    con.execute(PLACES.format(place=PLACE.as_posix()))
    for q in ROWS:
        con.execute(q.replace("{companies}", COMPANIES.as_posix()))
    con.close()
    out = count()
    ev = HOME / "evidence" / "match" / "companies.json"
    ev.write_text(json.dumps({"when": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.time() - t0, 1), "counts": out}, indent=1), "utf-8")
    for k, v in out.items():
        say(f"{k}: {v['value']}\n    {v['sql']}")
    say(f"{time.time() - t0:.0f} s -> {COMPANIES}")
    return out


def count():
    con, out = clean.connect(memory="2GB"), {}
    for k, q in counts_sql().items():
        r = con.execute(q.replace("'data/", f"'{DATA.as_posix()}/")).fetchall()
        out[k] = {"value": r[0][0] if len(r) == 1 and len(r[0]) == 1 else dict(r), "sql": q}
    return out
