"""Draws a sample of companies from a stored run and writes every phone and email the pipeline would publish for them, with the words
around it, ready to be judged by reading:  $PY -I -X utf8 evidence/extract/contacts_sample.py <run> <seed> <companies> <country|-> <out.tsv> [skip=lo-hi,lo-hi [site,site...]]
Published = phones and role/brand emails of companies that reached L1 or higher. Offline and read-only."""
import csv
import json
import random
import re
import sqlite3
import sys
import zlib

from lead_engine.config import RUNS
from lead_engine.extract.contacts import read
from lead_engine.extract.enrich import build
from lead_engine.fetch.client import decode
from lead_engine.fetch.guard import host_of, owner_domain

run, seed, size, country, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
skip = [tuple(map(int, x.split("-"))) for x in sys.argv[6][5:].split(",")] if len(sys.argv) > 6 and sys.argv[6] != "-" else []
f = "graph.sqlite" if (RUNS / run / "graph.sqlite").exists() else "crawl.sqlite"
db = sqlite3.connect(f"file:{(RUNS / run / f).as_posix()}?mode=ro", uri=True)
names = dict(db.execute("select key, name from company")) if f[0] == "g" else {}
known = {k: json.loads(x) for k, x in db.execute("select key, l0 from company")} if f[0] == "c" else {}      # what the map list says about the company
order = "id" if f[0] == "g" else "rowid"
refs = list(dict.fromkeys(r for (r,) in db.execute(f"select ref from page where kind='home' and body is not null order by {order}") if r in names or f[0] == "c"))
pool = [r for i, r in enumerate(refs) if not any(a <= i < b for a, b in skip)]
only = sys.argv[7].split(",") if len(sys.argv) > 7 else None                     # exactly these companies: a stored run that is still growing gives another draw
rows, asked = [], only or random.Random(seed).sample(pool, min(size, len(pool)))
for r in asked:
    pages = db.execute("select url, final_url, kind, at, ctype, body from page where ref=? and body is not null and kind in ('home','contact','about','services','careers','partners')", (r,)).fetchall()
    c = known.get(r)
    rec = build((c, pages, {})) if c else build(({"key": owner_domain(host_of(pages[0][1])), "name": names.get(r) or r, "country": None if country == "-" else country, "website": pages[0][0]}, pages, {}))
    if rec["level"] == "L0":
        continue
    texts = [read(decode(zlib.decompress(p[5]), p[4]), p[1], None if country == "-" else country)["text"].replace("\n", " / ") for p in pages]
    for x in rec["phones"][:6] + [e for e in rec["emails"] if e["type"] in ("role", "brand")][:6]:
        raw, near = x.get("raw") or x["value"], ""
        for t in texts:
            i = t.lower().find(raw.lower())
            if i < 0 and x["value"][0] == "+":
                m = re.search(r"\D{0,3}".join(re.sub(r"\D", "", raw)[-7:]), t)
                i = max(0, m.start() - 6) if m else -1
            if i >= 0:
                near = re.sub(r"\s+", " ", t[max(0, i - 80):i + 45])
                break
        rows.append([len(rows) + 1, r, rec["name"], rec["level"], x["value"], x["type"], x["how"], x["url"], near or x["why"], ""])
with open(out, "w", encoding="utf-8", newline="") as h:
    w = csv.writer(h, delimiter="\t")
    w.writerow("n site company level value type how page words_around judged".split())
    w.writerows(rows)
print(len(asked), "companies drawn,", len({r[1] for r in rows}), "with something to publish,", len(rows), "values ->", out)
