"""Writes the 20 sample rows per source at the end of places.md (fixed order by hash; phones shown as yes/no, people and doctors left out)."""
from pathlib import Path
import duckdb
c, md = duckdb.connect(), Path(__file__).with_name("places.md")
person = "NOT regexp_matches(name, '(?i)\\b(dr|adv|ca|prof|mr|mrs|smt)\\b\\.?')"
site = "coalesce(regexp_extract(websites[1], '://(?:www\\.)?([^/?]+)', 1), '-')"
SQL = {
    "Overture Maps, India": f"SELECT name, coalesce(category, '-') AS category, coalesce(address, '-') AS address, coalesce(locality, '-') AS town, coalesce(postcode, '-') AS pin, CASE WHEN len(phones) > 0 THEN 'yes' ELSE '-' END AS phone, {site} AS site, array_to_string(datasets, ', ') AS came_from FROM read_parquet('data/overture/*/parts/*.parquet') WHERE country = 'IN' AND name IS NOT NULL AND category IS NOT NULL AND {person} ORDER BY hash(id || '7') LIMIT 20",
    "AllThePlaces, India (one row each from 20 of the 144 lists)": f"SELECT name, coalesce(branch, '-') AS branch, coalesce(category, '-') AS category, coalesce(address, '-') AS address, coalesce(postcode, '-') AS pin, CASE WHEN len(phones) > 0 THEN 'yes' ELSE '-' END AS phone, {site} AS site, spider FROM read_parquet('data/alltheplaces/*/parts/IN-*.parquet', union_by_name=true) QUALIFY row_number() OVER (PARTITION BY spider ORDER BY hash(id)) = 1 ORDER BY hash(spider) LIMIT 20",
    "GLEIF, India (funds and one-person firms left out)": "SELECT name, coalesce(address, '-') AS address, coalesce(postcode, '-') AS pin, category, status, coalesce(registry_id, '-') AS registry_number, substr(id, 5) AS lei FROM read_parquet('data/gleif/IN/part-*.parquet') WHERE category NOT IN ('FUND', 'SOLE_PROPRIETOR') ORDER BY hash(id) LIMIT 20"}
out = []
for title, q in SQL.items():
    cur = c.execute(q)
    cols = [d[0] for d in cur.description]
    out += [f"### {title}", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(v).replace("|", "/").replace("\n", " ")[:90] for v in r) + " |" for r in cur.fetchall()] + [""]
t = md.read_text("utf-8").split("<!-- samples -->")[0]
md.write_text(t + "<!-- samples -->\n" + "\n".join(out), "utf-8")
