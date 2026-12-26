"""Checks 2, 3 (parking), 5, 7 of the rule audit. Own SQL and Python, nothing imported from lead_engine. Read-only.
   $PY -I -X utf8 evidence/rules/pace.py"""
import collections, json, sqlite3, time, urllib.parse
FIX = time.mktime((2026, 12, 26, 19, 4, 27, 0, 0, -1))          # client.py and ledger.py were written 19:04:26
db = sqlite3.connect("file:data/ledger.sqlite?mode=ro", uri=True)
db.execute("BEGIN")                                             # one moment in time for all tables
now = time.time()
R = db.execute("SELECT id,run,site,url,kind,t0,t1,status,error,pid,gap FROM request ORDER BY site,t0,id").fetchall()
hm = lambda t: time.strftime("%H:%M:%S", time.localtime(t)) + f".{int(t % 1 * 1000):03d}" if t else "open"
print(f"snapshot {hm(now)}, {len(R):,} requests, {len({r[2] for r in R}):,} sites, {len({r[1] for r in R})} runs; before the fix {sum(r[5] < FIX for r in R):,}, after {sum(r[5] >= FIX for r in R):,}")
org = lambda u: "://".join(urllib.parse.urlsplit(u)[:2]).lower()
delay = {}                                                      # (run, origin) -> (delay, at)
for run, o, d, at in db.execute("SELECT run,origin,delay,at FROM robots WHERE delay>0"):
    delay[run, o] = (d, at)
print("origins with a Crawl-delay:", len(delay), "| delay values:", collections.Counter(d for d, _ in delay.values()).most_common(8))
by = collections.defaultdict(list)
for r in R: by[r[2]].append(r)
short, slow, over, hidden, nullt1 = [], [], [], [], 0
npairs = {0: 0, 1: 0}
for site, rs in by.items():
    for a, b in zip(rs, rs[1:]):
        g, after = b[5] - a[5], b[5] >= FIX
        npairs[after] += 1
        if g < 1.0: short.append((g, site, a, b))
        d = max([delay[k][0] for k in ((b[1], org(b[3])), (a[1], org(a[3]))) if k in delay and delay[k][1] <= b[5]] or [0])
        if d and g < d: slow.append((g - d, d, g, site, a, b))
        if a[6] is None: nullt1 += 1
        elif b[5] < a[6]: over.append((a[6] - b[5], site, a, b))
        elif a[6] - a[5] > 0.05 and b[5] - a[6] < 1.0 and a[8] not in ("dead_dns", "dns_timeout"): hidden.append((b[5] - a[6], a[6] - a[5], site, a, b))
split = lambda xs: f"before the fix {sum(x[-1][5] < FIX for x in xs)}, after {sum(x[-1][5] >= FIX for x in xs)}"
print(f"pairs of neighbours on one site: before {npairs[0]:,}, after {npairs[1]:,}")
print("A. starts less than 1.0 s apart:", split(short))
print("B. closer than the site's Crawl-delay:", split(slow))
print("C. two in flight on one site (next t0 < this t1):", split(over))
print("   neighbours whose first request has no end time (killed or still open):", nullt1)
def show(xs, n=20):
    for x in sorted(xs, key=lambda x: x[0])[:n]:
        a, b = x[-2], x[-1]
        print("  ", *[round(v, 3) if isinstance(v, float) else v for v in x[:-2]], "|", a[1], hm(a[5]), "->", hm(a[6]), a[4], a[8] or a[7], "|", b[1], hm(b[5]), b[4], b[3][:80])
print("worst A:"); show(short)
print("worst B (missing seconds, delay, gap):"); show(slow)
print("worst C:"); show([(-x[0], *x[1:]) for x in over])
gaps = sorted(b[5] - a[5] for rs in by.values() for a, b in zip(rs, rs[1:]))
print("smallest gaps between booking times:", [round(g, 4) for g in gaps[:8]])
print("D. booked under 1.0 s after the answer before it came in (the real send of the first may be later than its booking):", split(hidden))
for lim in (.05, .25, .5, 1.0): print(f"     answer-to-next-booking under {lim}s:", split([h for h in hidden if h[0] < lim]))
# in flight over everything
ev = []
for r in R:
    end = r[6] if r[6] else None
    if end is None:                                             # killed or still open: count it for at most its own second
        end = min(now, r[5] + 1)
    ev += [(r[5], 1), (end, -1)]
ev.sort(key=lambda e: (e[0], e[1])); n = best = 0; at = None; hist = collections.Counter()
for t, d in ev:
    n += d
    if n > best: best, at = n, t
print(f"E. most requests in flight at one moment, all runs: {best} at {hm(at)}")
hi = db.execute("SELECT run,count(*),max(parallel) FROM request GROUP BY run HAVING max(parallel)>=25").fetchall(); print("   runs with a parallel setting of 25 or more:", hi)
json.dump({"now": now, "short": len(short), "slow": len(slow), "over": len(over)}, open("cache/tmp/rules/pace.json", "w"))
