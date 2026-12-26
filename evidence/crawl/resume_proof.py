"""Test 5. Kill a crawl halfway, start it again, compare. Reads the two databases only; uses none of the crawler's code.
python evidence/crawl/resume_proof.py before <run>   right after the kill
python evidence/crawl/resume_proof.py after <run>    any time after the restart"""
import json
import sqlite3
import sys
import time
from pathlib import Path

HOME = Path(__file__).resolve().parents[2]
mode, run = sys.argv[1:3]
snap = HOME / "evidence" / "crawl" / f"{run}.before.json"
db = sqlite3.connect(f"file:{(HOME / 'runs' / run / 'crawl.sqlite').as_posix()}?mode=ro", uri=True)
led = sqlite3.connect(f"file:{(HOME / 'data' / 'ledger.sqlite').as_posix()}?mode=ro", uri=True)
pages = dict(db.execute("SELECT url, sha1 FROM page"))
states = {u: (s, o) for u, s, o in db.execute("SELECT url, state, outcome FROM url")}
parked = {s: (at, why) for s, why, at in led.execute("SELECT site, reason, at FROM parked WHERE run=?", (run,))}
if mode == "before":
    last = led.execute("SELECT max(t0) FROM request WHERE run=?", (run,)).fetchone()[0]
    snap.write_text(json.dumps({"at": time.time(), "last_request": last, "pages": pages, "states": states, "parked": parked}), "utf-8")
    print(time.strftime("%H:%M:%S"), f"{len(pages):,} pages saved, {len(states):,} addresses known, {sum(s[0] == 'queued' for s in states.values()):,} still to ask, {len(parked)} sites parked")
    sys.exit()
b = json.loads(snap.read_text("utf-8"))
t = b["at"]
lost = [u for u in b["pages"] if u not in pages]
changed = [u for u, h in b["pages"].items() if u in pages and pages[u] != h]
gone = [u for u in b["states"] if u not in states]
undone = [u for u, s in b["states"].items() if s[0] == "done" and states.get(u, ("",))[0] != "done"]
again = led.execute("""SELECT a.url, a.t0, b.t0 FROM request a JOIN request b ON b.run=a.run AND b.site=a.site AND b.url=a.url
    WHERE a.run=? AND a.kind<>'robots' AND b.kind<>'robots' AND a.t0<=? AND b.t0>? AND a.status=200""", (run, t, t)).fetchall()
unparked = [s for s in b["parked"] if s not in parked]
asked = led.execute("SELECT r.site, count(*) FROM request r JOIN parked p ON p.run=r.run AND p.site=r.site WHERE r.run=? AND r.t0>p.at AND r.t0>? GROUP BY 1", (run, t)).fetchall()
new = led.execute("SELECT count(*), min(t0) FROM request WHERE run=? AND t0>?", (run, t)).fetchone()
print(f"killed: {time.strftime('%H:%M:%S', time.localtime(t))}; first request after the restart: {time.strftime('%H:%M:%S', time.localtime(new[1] or 0))}; {new[0]:,} requests since")
print(f"pages before the kill: {len(b['pages']):,}; now: {len(pages):,}")
print(f"pages lost: {len(lost)}; pages whose content changed: {len(changed)}; addresses lost: {len(gone)}; finished addresses that are open again: {len(undone)}")
print(f"addresses answered with 200 before the kill and asked again after it: {len({x[0] for x in again})} (pass: 50 or fewer)")
print(f"parked before: {len(b['parked'])}; no longer parked: {len(unparked)}; requests to a parked site after the restart: {sum(x[1] for x in asked)}")
ok = not lost and not gone and not undone and len({x[0] for x in again}) <= 50 and not unparked and not asked
print("PASS" if ok else "FAIL", *(lost + gone + undone)[:5], *[x[0] for x in again][:5])
