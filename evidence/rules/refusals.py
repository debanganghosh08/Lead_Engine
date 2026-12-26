"""Checks 3, 5, 6: parking, refusals, the 20-hour rule for job boards, the never-list. Own SQL and Python, read-only.
   $PY -I -X utf8 evidence/rules/refusals.py"""
import collections, re, sqlite3, time, urllib.parse
db = sqlite3.connect("file:data/ledger.sqlite?mode=ro", uri=True); db.execute("BEGIN")
hm = lambda t: time.strftime("%H:%M:%S", time.localtime(t)) + f".{int(t % 1 * 1000):03d}" if t else "open"
R = db.execute("SELECT id,run,site,url,kind,t0,t1,status,error,pid FROM request ORDER BY t0,id").fetchall()
P = {(r, s): (at, why, u) for r, s, why, at, u in db.execute("SELECT run,site,reason,at,url FROM parked")}
by, bysite = collections.defaultdict(list), collections.defaultdict(list)
for r in R: by[r[1], r[2]].append(r); bysite[r[2]].append(r)
print(f"snapshot {hm(time.time())}: {len(R):,} requests, {len(P)} parked (run, site) pairs")
# 3. after parking, same run
late = [(b[5] - at, run, site, why, b) for (run, site), (at, why, _) in P.items() for b in by[run, site] if b[5] > at]
print("requests to a site after it was parked, same run:", len(late))
for x in late[:20]: print("  ", round(x[0], 3), x[1], x[2], x[3], x[4][3:9])
# parked in one run, asked again by a later run
again = collections.defaultdict(list)
for (run, site), (at, why, _) in P.items():
    for b in bysite[site]:
        if b[1] != run and b[5] > at: again[site, run, why, at].append(b)
print("parked in one run and asked by ANOTHER run later the same day:", len({k[0] for k in again}), "sites,", len({b[0] for v in again.values() for b in v}), "requests")
for k, v in sorted(again.items(), key=lambda x: -len(x[1]))[:25]:
    print("  ", k[0], "| parked", hm(k[3]), k[1], k[2], "| then", len(v), "requests by", dict(collections.Counter(b[1] for b in v)), "from", hm(v[0][5]), "statuses", dict(collections.Counter(b[7] for b in v)))
# 5. first 429/503
bad = []
for (run, site), rs in by.items():
    f = next((r for r in rs if r[7] in (429, 503)), None)
    if f:
        aft = [r for r in rs if r[5] > (f[6] or f[5])]
        if aft: bad.append((run, site, f, aft))
print("runs+sites with a 429/503:", sum(any(r[7] in (429, 503) for r in rs) for rs in by.values()), "| with requests after it:", len(bad), "| of these not in the parked table:",
      sum((run, site) not in P for (run, site), rs in by.items() if any(r[7] in (429, 503) for r in rs)))
for run, site, f, aft in bad: print("  ", run, site, hm(f[5]), f[7], f[3][:90], "->", len(aft), "after:", [(hm(r[5]), r[7], r[4], r[3][:70]) for r in aft[:4]])
# 401/403: same URL again in the run
DROP = {401, 403, 407, 444, 451, 999}
rep = []
for (run, site), rs in by.items():
    seen = {}
    for r in rs:
        if r[3] in seen: rep.append((run, site, r, seen[r[3]]))
        if r[7] in DROP: seen.setdefault(r[3], r)
print("URL asked again after its 401/403 in the same run:", len(rep))
for run, site, r, f in rep[:20]: print("  ", run, site, hm(f[5]), f[7], f[4], "->", hm(r[5]), r[7], r[4], r[3][:90])
# two in a row park
two = []; npairs = 0
for (run, site), rs in by.items():
    streak = 0
    for i, r in enumerate(rs):
        if r[7] in DROP:
            streak += 1
            if streak == 2:
                npairs += 1
                if rs[i + 1:] or (run, site) not in P: two.append((run, site, r, rs[i + 1:], (run, site) in P))
        elif r[7] is not None and r[7] < 500: streak = 0
print("runs+sites with two refusals in a row:", npairs, "| not parked or asked after:", len(two))
for x in two[:15]: print("  ", x[0], x[1], hm(x[2][5]), x[2][3][:80], "parked:", x[4], "| after:", [(hm(r[5]), r[7], r[4], r[3][:60]) for r in x[3][:3]])
# 20 hours for job boards
ATS = "greenhouse.io lever.co ashbyhq.com workable.com personio.de personio.com teamtailor.com recruitee.com zohorecruit.com zohorecruit.in keka.com darwinbox.in freshteam.com myworkdayjobs.com".split()
print("job-board hosts parked:", [(s, r, why, hm(at)) for (r, s), (at, why, _) in P.items() if s in ATS])
for s in ATS:
    ps = [(at, r, why) for (r, x), (at, why, _) in P.items() if x == s]
    for at, r, why in ps:
        a = [b for b in bysite[s] if b[5] > at]
        if a: print("  asked after:", s, "parked", hm(at), r, why, "->", dict(collections.Counter(b[1] for b in a)), "first", hm(a[0][5]), a[0][3][:80], "last", hm(a[-1][5]), dict(collections.Counter(b[7] for b in a)))
print("workday/darwinbox/freshteam requests:", [(r[1], hm(r[5]), r[7], r[3][:70]) for s in ("myworkdayjobs.com", "darwinbox.in", "freshteam.com") for r in bysite[s]][:12])
# 6. never-list
NEV = re.compile(r"(^|\.)(linkedin\.\w+|lnkd\.in|licdn\.com|x\.com|twitter\.com|t\.co|twimg\.com|instagram\.com|cdninstagram\.com|instagr\.am|facebook\.\w+|fb\.com|fb\.me|fb\.watch|fbcdn\.net|messenger\.com|threads\.net|threads\.com|m\.me|maps\.app\.goo\.gl|g\.page|maps\.google\.[a-z.]+|maps\.googleapis\.com|maps\.gstatic\.com)$", re.I)
hit = []
for r in R:
    u = urllib.parse.urlsplit(r[3]); h = (u.hostname or "").rstrip(".")
    if NEV.search(h) or re.search(r"(^|\.)google\.[a-z.]+$|^goo\.gl$", h) and u.path.lower().startswith("/maps"): hit.append(r)
print("never-list requests:", len(hit)); [print("  ", r[1], hm(r[5]), r[7], r[3][:120]) for r in hit[:20]]
goog = [r for r in R if re.search(r"google|gstatic|youtube|goo\.gl", urllib.parse.urlsplit(r[3]).hostname or "")]
print("other Google hosts asked:", collections.Counter(urllib.parse.urlsplit(r[3]).hostname for r in goog).most_common(12))
print("search engines asked:", collections.Counter(r[2] for r in R if r[2] in ("google.com", "bing.com", "duckduckgo.com", "yahoo.com", "yandex.com", "brave.com")))
print("refused because never-list (nothing sent):", db.execute("SELECT count(*) FROM refusal WHERE why='never_list'").fetchone()[0])
