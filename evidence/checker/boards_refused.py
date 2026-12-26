"""Test 7: the clear answers on systems I could not ask again (workable, recruitee, keka, zoho), checked against the request ledger. No request."""
import sqlite3, collections, statistics as S, time
b = sqlite3.connect("file:data/jobs.sqlite?mode=ro", uri=True, timeout=60); l = sqlite3.connect("file:data/ledger.sqlite?mode=ro", uri=True, timeout=60)
T = lambda x: time.strftime("%H:%M:%S", time.localtime(x)) if x else None
print("refusal table", [x[1] for x in l.execute("pragma table_info(refusal)")])
for h in ("workable.com", "recruitee.com", "keka.com", "zohorecruit.com"):
    print(h, "refusals:", [(T(x[0]), x[1:]) for x in l.execute("select t0,status,error,url from request where (site=? or site like ?) and (status in (401,403,429,503) ) order by t0 limit 3", (h, "%." + h))])
for ats in ("workable", "recruitee", "keka", "zoho", "greenhouse", "ashby", "lever", "personio", "teamtailor"):
    rows = b.execute("select slug,feed_url,state,http_status,checked_at,jobs_open from board where ats=? and state in ('open','empty','gone')", (ats,)).fetchall()
    n = collections.Counter(); size = collections.defaultdict(list); odd = []; last = 0
    for slug, feed, st, http, at, jobs in rows:
        q = l.execute("select status,bytes,t0,t1,run from request where url=? and kind<>'robots' order by abs(coalesce(t1,t0)-?) limit 1", (feed, at)).fetchone()
        if not q: n["no request row"] += 1; odd.append((slug, feed, st)); continue
        n["status equal"] += q[0] == http; n["within 60 s"] += abs((q[3] or q[2]) - at) < 60; size[st].append(q[1] or 0); last = max(last, q[2])
        if q[0] != http: odd.append((slug, feed, st, http, q[0]))
    print(f"\n{ats}: {len(rows)} clear |", dict(n), "| last asked", T(last)); [print("   ", k, len(v), "bytes min/median/max", min(v), int(S.median(v)), max(v)) for k, v in size.items()]; print("    odd:", odd[:3])
# does workable say "empty" more often towards its refusal? (that would smell of throttling)
w = b.execute("select state,lead,checked_at from board where ats='workable' and state in ('open','empty','gone') order by checked_at").fetchall()
print("\nworkable, from first to last answer, in eighths: share empty", [round(sum(x[0] == "empty" for x in w[i:i+100]) / len(w[i:i+100]), 2) for i in range(0, 800, 100)], T(w[0][2]), T(w[-1][2]))
print("by source of the name", collections.Counter((x[1][:30], x[0]) for x in w)); print("sum of clear answers with own request", b.execute("select count(*) from board where state in ('open','empty','gone')").fetchone())
