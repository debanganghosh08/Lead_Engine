"""Test 7: 40 random boards, own reading of each public feed, compared with data/jobs.sqlite."""
import asyncio, json, random, re, sqlite3, time
from lead_engine.fetch.client import Fetcher
SEED = 7126; ATS = ("greenhouse", "ashby", "lever", "personio", "teamtailor"); WANT = {"open": 18, "empty": 11, "gone": 11}
c = sqlite3.connect("file:data/jobs.sqlite?mode=ro", uri=True, timeout=60); c.row_factory = sqlite3.Row
rnd = random.Random(SEED); pick = []
for st, n in WANT.items():
    rows = c.execute(f"select ats,slug,feed_url,state,jobs_open,checked_at,complete from board where state=? and ats in ({','.join('?'*len(ATS))}) order by ats,slug", (st, *ATS)).fetchall()
    pick += [dict(r) for r in rnd.sample(rows, n)]
def count(ats, status, text):
    """what a person would say from the raw answer: (state, number of jobs, ids)"""
    if status in (404, 410): return "gone", 0, []
    if status != 200: return f"no answer ({status})", None, []
    d = json.loads(text)
    if ats in ("greenhouse", "ashby"): xs = [x for x in d["jobs"] if x.get("isListed") is not False]
    elif ats == "teamtailor": xs = d["items"]
    else: xs = d if isinstance(d, list) else d.get("jobs") or d.get("positions")
    return ("open" if xs else "empty"), len(xs), [str(x.get("id")) for x in xs]
async def one(f, b):
    url = b["feed_url"].replace("&limit=100", "")          # lever: the whole list in one answer
    r = await f.get(url, max_body=60 * 1024 * 1024)
    b["asked"] = url; b["outcome"] = r.outcome; b["http"] = r.status
    try: b["now"], b["n"], ids = count(b["ats"], r.status, r.text)
    except Exception as e: b["now"], b["n"], ids = f"unreadable {type(e).__name__} {r.text[:80]!r}", None, []
    if b["ats"] == "teamtailor" and b["now"] == "open":
        nxt = json.loads(r.text).get("next_url"); k = 0
        while nxt and k < 5:
            q = await f.get(nxt); k += 1; d = json.loads(q.text); b["n"] += len(d["items"]); ids += [str(x.get("id")) for x in d["items"]]; nxt = d.get("next_url")
    have = {x[0] for x in c.execute("select job_id from job where ats=? and slug=? and closed_at is null", (b["ats"], b["slug"]))}
    b["same_ids"] = len(have & set(ids)); b["at"] = time.time()
async def main():
    async with Fetcher("checkb-rest", parallel=4) as f: await asyncio.gather(*(one(f, b) for b in pick))
    json.dump(pick, open("evidence/checker/boards_40.json", "w", encoding="utf-8"), indent=1)
    ok = 0
    for b in pick:
        s = b["now"] == b["state"]; n = s and (b["state"] != "open" or abs(b["n"] - b["jobs_open"]) <= max(0.1 * b["jobs_open"], 0)); ok += n
        print(f"{'ok  ' if n else 'STATE' if not s else 'COUNT'} {b['ats']:11}{b['slug']:34.34} db {b['state']:6}{b['jobs_open'] or 0:5} | now {b['now']:6} {b['n']} | same ids {b['same_ids']} | {b['outcome']} {b['http']} {b['asked']}")
    print("agree", ok, "of", len(pick))
asyncio.run(main())
