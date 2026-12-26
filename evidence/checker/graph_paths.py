"""Test 8: every step of the path of all 852 new L3 companies: does a saved page of site A contain the domain of site B? Own code, no request."""
import sqlite3, json, zlib, collections, pathlib, re
from urllib.parse import urlsplit
c = sqlite3.connect("file:runs/grow-uk-eng-3/graph.sqlite?mode=ro", uri=True, timeout=60); c.row_factory = sqlite3.Row
def body(b):
    for f in (lambda x: zlib.decompress(x), lambda x: zlib.decompress(x, 31), lambda x: x):
        try: return f(b).decode("utf-8", "replace")
        except Exception: pass
    return ""
host = lambda u: (urlsplit(u or "").hostname or "").removeprefix("www.")
steps, starts, hubs = collections.Counter(), collections.Counter(), set()
for r in c.execute("select path,hub from company where level='L3' and seed=0 and dup_of is null"):
    s = [x[1] for x in json.loads(r["path"])]; starts[s[0]] += 1; hubs.add(r["hub"])
    for a, b in zip(s, s[1:]): steps[(a, b)] += 1
by = collections.defaultdict(list)
for a, b in steps: by[a].append(b)
ok, sites = set(), collections.defaultdict(set)
for p in c.execute("select url,final_url,ref,body from page"):
    hs = {host(p["url"]), host(p["final_url"]), p["ref"] or ""}
    for a in by:
        if any(h == a or h.endswith("." + a) for h in hs):
            t = body(p["body"]).lower()
            ok |= {(a, b) for b in by[a] if b.lower() in t}
bad = [x for x in steps if x not in ok]
print("paths", sum(starts.values()), "start at", dict(starts)); print("different steps", len(steps), "proven", len(ok), "not proven", len(bad), "companies behind them", sum(steps[x] for x in bad), bad[:10])
src = {str(p): p.read_text(encoding="utf-8", errors="replace") for p in pathlib.Path("src").rglob("*") if p.suffix in (".py", ".json", ".txt", ".csv", ".md")}
for h in sorted(x for x in hubs if x):
    for f, t in src.items():
        for i, l in enumerate(t.splitlines(), 1):
            if h in l: print("hub name in source:", h, f, i, l.strip()[:140])
