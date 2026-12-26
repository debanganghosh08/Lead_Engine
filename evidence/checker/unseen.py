"""Is a site already known to lead_engine? Counts it in the request ledger and in every text/binary file name of lab, tests, evidence, src, docs."""
import sqlite3, sys, os, re
c = sqlite3.connect("file:data/ledger.sqlite?mode=ro", uri=True, timeout=60)
files = []
for d in ("lab", "tests", "evidence", "src", "docs", "exports"):
    for r, _, fs in os.walk(d):
        if "checker" in r.replace("\\", "/").split("/") or "__pycache__" in r: continue
        files += [os.path.join(r, f) for f in fs if os.path.getsize(os.path.join(r, f)) < 30_000_000]
blobs = [(f, open(f, "rb").read()) for f in files]
print("files read", len(files))
for dom in sys.argv[1:]:
    n = c.execute("select count(*) from request where site=? or url like ?", (dom, f"%{dom}%")).fetchone()[0]
    s = c.execute("select count(*) from site where site=?", (dom,)).fetchone()[0]
    hits = [f for f, b in blobs if dom.encode() in b or dom.replace(".", "-") in f]
    print(f"{dom:40} ledger_requests={n} site_row={s} files={hits[:4]}")
