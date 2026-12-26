"""Check 4: every page request against the stored robots.txt answer, with a matcher written here from RFC 9309 (longest match wins,
allow wins a tie, * and $ are special). Nothing imported from lead_engine. Read-only.
   $PY -I -X utf8 evidence/rules/robots_check.py"""
import collections, json, re, sqlite3, time, urllib.parse
db = sqlite3.connect("file:data/ledger.sqlite?mode=ro", uri=True); db.execute("BEGIN")
hm = lambda t: time.strftime("%H:%M:%S", time.localtime(t)) if t else "-"
UNRES = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")

def octets(s):
    """RFC 9309 2.2.2: percent-encode what is not ASCII, decode what never needed encoding, upper-case hex."""
    s = "".join(c if ord(c) < 128 else "".join(f"%{b:02X}" for b in c.encode("utf-8", "surrogateescape")) for c in s)
    return re.sub("%([0-9a-fA-F]{2})", lambda m: chr(int(m[1], 16)) if chr(int(m[1], 16)) in UNRES else m[0].upper(), s)

cache = {}
def rx(p):
    if p not in cache:
        q = octets(p); end = q.endswith("$"); q = q[:-1] if end else q
        cache[p] = re.compile("".join(".*" if c == "*" else re.escape(c) for c in re.sub(r"\*+", "*", q)) + ("$" if end else ""), re.S), len(octets(p))
    return cache[p]

def verdict(rules, url):
    u = urllib.parse.urlsplit(url); path = octets((u.path or "/") + ("?" + u.query if u.query else ""))
    best = (-1, True)
    for allow, p in rules:
        r, n = rx(p)
        if r.match(path): best = max(best, (n, bool(allow)))
    return best[1], best[0]

org = lambda u: "://".join(urllib.parse.urlsplit(u)[:2]).lower()
rob = {(r, o): (s, st, json.loads(ru or "[]"), at) for r, o, s, st, ru, at in db.execute("SELECT run,origin,state,status,rules,at FROM robots")}
asked = {}                                                      # first robots.txt request per run and origin, and when its answer was in
for run, url, t0, t1 in db.execute("SELECT run,url,t0,t1 FROM request WHERE kind='robots' ORDER BY t0"):
    if url.endswith("/robots.txt"): asked.setdefault((run, org(url)), (t0, t1))
n = collections.Counter(); perrun = collections.defaultdict(collections.Counter); bad = []
for run, url, kind, t0, status in db.execute("SELECT run,url,kind,t0,status FROM request WHERE kind<>'robots' ORDER BY t0"):
    k = (run, org(url)); c = perrun[run]; c["requests"] += 1
    if k not in rob: c["no robots answer stored"] += 1; bad.append(("no answer stored", run, hm(t0), url)); continue
    s, st, rules, at = rob[k]
    if s != "ok": c["origin closed"] += 1; bad.append((f"origin is {s} ({st})", run, hm(t0), url)); continue
    if at > t0: c["robots stored after the request"] += 1; bad.append(("robots stored later " + hm(at), run, hm(t0), url))
    if k not in asked: c["robots never asked in this run"] += 1; bad.append(("robots.txt not in the request log", run, hm(t0), url))
    elif not asked[k][1] or asked[k][1] > t0: c["robots answer came after"] += 1; bad.append(("robots answered later", run, hm(t0), url))
    ok, _ = verdict(rules, url)
    c["rules present"] += bool(rules)
    if not ok: c["DISALLOWED"] += 1; bad.append(("disallowed", run, hm(t0), url))
tot = collections.Counter()
for run, c in perrun.items(): tot += c
print("all runs:", dict(tot))
for run, c in sorted(perrun.items(), key=lambda x: -x[1]["requests"])[:12]: print("  ", run, dict(c))
print("problems by kind:", collections.Counter(b[0].split(" (")[0][:34] for b in bad))
for b in bad[:25]: print("  ", *b)
print("states and robots status:", db.execute("SELECT state,status,count(*) FROM robots GROUP BY 1,2 ORDER BY 3 DESC LIMIT 25").fetchall())
print("robots answers 401/403 treated as 'no rules' with pages asked after:",
      sum(1 for (r, o), v in rob.items() if v[0] == "ok" and v[1] in (401, 403)), "origins;",
      db.execute("SELECT count(*) FROM robots WHERE state='ok' AND status BETWEEN 300 AND 399").fetchone()[0], "origins ok with a 3xx status")
