"""Run the ladder over every saved page and print what it gives.  $PY -I -X utf8 evidence/extract/replay.py [-v] [part of a name ...]"""
import sys
import time

from lead_engine.extract.lab import LAB, load
from lead_engine.extract.ladder import extract_page

args = [a for a in sys.argv[1:] if a != "-v"]
for f in sorted(LAB.glob("*.json")):
    if args and not any(a in f.stem for a in args):
        continue
    r = load(f.stem)
    t = time.time()
    x = extract_page(r)
    print(f"\n== {f.stem[:70]}\n   {len(x.rows)} rows | {x.method} | {time.time() - t:.2f}s | {x.title[:80]}\n   columns: {x.columns}\n   next: {x.next_url} notes: {x.notes}")
    n = 400 if "-v" in sys.argv else 3
    for q in x.rows[:n]:
        print("    ", {a: str(b)[:70] for a, b in q.items() if b not in (None, "")})
    if "-v" in sys.argv:
        print("   tried:", *x.tried, sep="\n     ")
