"""Counts a finished run again straight from its database, without using the engine's own counters.
Run: $PY -I -X utf8 evidence/graph/proof.py <run>   ->  prints, and writes companies.csv + paths.txt next to the run's evidence."""
import csv
import json
import pathlib
import random
import sqlite3
import sys
from collections import Counter

run, out = sys.argv[1], pathlib.Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
c = sqlite3.connect(f"file:runs/{run}/graph.sqlite?mode=ro", uri=True)
meta = {k: v for k, v in c.execute("SELECT k, v FROM meta")}
rows = c.execute("SELECT key,name,hub,src_kind,level,seed,dup_of,score,path,found_url,found_req,done_req,data FROM company WHERE state='done'").fetchall()
print("run", run, "| seeds", meta.get("seeds"), "| niche", meta.get("niche"), "| place", meta.get("place"), "| stop:", meta.get("stop_reason"))
print("all finished companies by level:", dict(Counter(r[4] for r in rows)), "| of them on the seed's own list:", sum(1 for r in rows if r[5]), "| same company twice:", sum(1 for r in rows if r[6]))
new = [r for r in rows if not r[5] and not r[6]]
print("NEW companies by level:", dict(Counter(r[4] for r in new)))
l3 = [r for r in new if r[4] == "L3"]
hubs = Counter(r[2] for r in l3)
listing = {s for s, in c.execute("SELECT site FROM hub WHERE companies>0")}
print(f"NEW L3 {len(l3)} through {len(hubs)} sources; {len([h for h in hubs if h in listing])} of them hub sites that list companies")
for h, n in hubs.most_common(30):
    print(f"  {n:4} {h}{'' if h in listing else '   (partner page of a company)'}")
bad = Counter()
seeds = [s.split("//")[-1].split("/")[0].removeprefix("www.") for s in json.loads(meta["seeds"])]
with open(out / "companies.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["company", "website", "phone", "phone read on", "role email", "email read on", "address", "score", "why", "found on", "path", "requests so far"])
    for r in sorted(l3, key=lambda r: -(r[7] or 0)):
        d, path = json.loads(r[12]), json.loads(r[8])
        ph = d["phones"][0] if d["phones"] else {}
        em = next((e for e in d["emails"] if e["type"] in ("role", "brand")), {})
        bad["no phone and no role email"] += not ph and not em
        bad["contact without its page address"] += bool((ph and not ph.get("url")) or (em and not em.get("url")))
        bad["contact without a date"] += bool((ph and not ph.get("at")) or (em and not em.get("at")))
        bad["path does not start at the seed"] += path[0][1] not in seeds
        bad["path does not end at the company"] += path[-1][1] != r[0]
        bad["found on the seed itself"] += r[2] in seeds
        w.writerow([d["name"], d.get("final_url") or d.get("website"), ph.get("value"), ph.get("url"), em.get("value"), em.get("url"), d.get("address"), r[7], d["why"], r[9], " > ".join(p[2] or p[1] for p in path), r[11]])
print("rule breaks among the new L3:", {k: v for k, v in bad.items() if v} or "none")
print("path length (steps from the seed):", dict(sorted(Counter(len(json.loads(r[8])) - 1 for r in l3).items())))
random.seed(26)
with open(out / "paths.txt", "w", encoding="utf-8") as f:
    for r in random.sample(l3, min(25, len(l3))):
        f.write(" > ".join(p[2] or p[1] for p in json.loads(r[8])) + f"   [{r[9]}]\n")
print("requests by outcome:", c.execute("SELECT outcome, sum(cost) FROM task WHERE state='done' GROUP BY 1 ORDER BY 2 DESC LIMIT 8").fetchall())
