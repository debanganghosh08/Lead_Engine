"""Test 8: mechanical check of all 852 from the saved pages, own code, no request: found page names the company, phone and email on the page they name."""
import sqlite3, json, re, zlib, html, collections, urllib.parse as U
c = sqlite3.connect("file:runs/grow-uk-eng-3/graph.sqlite?mode=ro", uri=True, timeout=60); c.row_factory = sqlite3.Row
def body(b):
    for f in (lambda x: zlib.decompress(x), lambda x: zlib.decompress(x, 31), lambda x: x):
        try: return f(b).decode("utf-8", "replace")
        except Exception: pass
    return ""
norm = lambda u: (u or "").split("#")[0].rstrip("/")
ids = {}
for p in c.execute("select id,url,final_url from page"):
    for u in {p["url"], p["final_url"]}: ids[norm(u)] = p["id"]
def page(u):
    i = ids.get(norm(u)); return body(c.execute("select body from page where id=?", (i,)).fetchone()[0]) if i else None
def cf(h): k = int(h[:2], 16); return "".join(chr(int(h[i:i+2], 16) ^ k) for i in range(2, len(h), 2)).lower()
n = collections.Counter(); bad = collections.defaultdict(list)
for r in c.execute("select * from company where level='L3' and seed=0 and dup_of is null order by key"):
    d = json.loads(r["data"]); n["companies"] += 1; f = page(r["found_url"])
    if f is None: n["found page not saved"] += 1; bad["nopage"].append((r["key"], r["found_url"]))
    else:
        low = html.unescape(f).lower(); dom = r["key"] in low; nm = (r["name"] or "").lower() in re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", low))
        n["found page has the domain"] += dom; n["found page has domain or name"] += dom or nm
        if not (dom or nm): bad["notnamed"].append((r["key"], r["name"], r["found_url"]))
    for x in d["phones"][:1]:
        n["phones"] += 1; p = page(x["url"]); g = re.sub(r"\D", "", x["value"]); g = g[2:] if g.startswith("44") else g
        ok = p is not None and g in re.sub(r"\D", "", html.unescape(U.unquote(p)).replace("(0)", "")); n["phone on its page"] += ok
        if not ok: bad["phone"].append((r["key"], x["value"], x["url"], p is not None))
    for x in d["emails"][:1]:
        n["emails"] += 1; p = page(x["url"]); v = x["value"].lower()
        ok = p is not None and (v in html.unescape(U.unquote(p)).lower() or v in [cf(h) for h in re.findall(r'(?:data-cfemail="|email-protection#)([0-9a-f]{6,})', p)]); n["email on its page"] += ok
        if not ok: bad["email"].append((r["key"], x["value"], x["url"], p is not None))
    n["score<70"] += r["score"] < 70
    a = d.get("address") or ""; n["address missing"] += not a; n["address over 160 letters"] += len(a) > 160
    if len(a) > 160: bad["address"].append((r["key"], a[:200]))
print(dict(n)); [print(k, len(v), v[:8]) for k, v in bad.items()]
