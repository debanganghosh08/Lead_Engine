"""Random links with both rows side by side, for a person (or another model) to judge by reading."""
import csv

from ..config import DATA, HOME
from . import clean

FIELDS = ("name", "branch", "cat", "address", "locality", "postcode", "phones", "websites", "lat", "lon")


def sample(n=100, seed=20261226, within=False, out=None):
    con = clean.connect(memory="1500MB")
    clean.raw(con)
    links = (DATA / "match" / "links.parquet").as_posix()
    side = lambda s: ", ".join(f"{s}.{f}::VARCHAR AS {s}_{f}" for f in FIELDS)  # noqa: E731
    cond = "a_src = b_src" if within else "a_src <> b_src"
    q = f"""SELECT row_number() OVER (ORDER BY hash(a_id || b_id || '{seed}')) AS no, l.score, l.reason, CASE WHEN x.lat IS NOT NULL AND y.lat IS NOT NULL THEN
              round(111320 * sqrt(pow(x.lat - y.lat, 2) + pow((x.lon - y.lon) * cos(radians(x.lat)), 2))) END AS metres, x.src AS x_src, {side('x')}, y.src AS y_src, {side('y')}, x.id AS x_id, y.id AS y_id
            FROM (SELECT * FROM read_parquet('{links}') WHERE band = 'auto' AND {cond} ORDER BY hash(a_id || b_id || '{seed}') LIMIT {n}) l
            JOIN raw x ON x.src = l.a_src AND x.id = l.a_id JOIN raw y ON y.src = l.b_src AND y.id = l.b_id ORDER BY hash(a_id || b_id || '{seed}')"""
    cur = con.execute(q)
    cols, rows = [d[0] for d in cur.description], cur.fetchall()
    out = out or HOME / "evidence" / "match" / ("pairs_within100.csv" if within else "pairs100.csv")
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        w.writerows(rows)
    print(f"{len(rows)} links (seed {seed}) -> {out}")
    return rows
