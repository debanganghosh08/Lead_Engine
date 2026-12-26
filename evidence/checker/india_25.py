"""Test 7: 25 random open India jobs. Opens each job link once; shows status, page title, and whether the job title and an Indian place are in the page."""
import asyncio, html, json, random, re, sqlite3
from lead_engine.fetch.client import Fetcher
SEED = 2525
c = sqlite3.connect("file:data/jobs.sqlite?mode=ro", uri=True, timeout=60); c.row_factory = sqlite3.Row
rows = c.execute("select ats,slug,job_id,title,location,city,country,url,india_rule from job where closed_at is null and is_india=1 and ats not in ('workable','recruitee','keka','workday','darwinbox') order by ats,slug,job_id").fetchall()
pick = [dict(r) for r in random.Random(SEED).sample(rows, 25)]
IN = r"India|Bengaluru|Bangalore|Mumbai|Pune|Delhi|Gurugram|Gurgaon|Noida|Hyderabad|Chennai|\"IN\""
def flat(s): return re.sub(r"\W+", " ", html.unescape(s)).lower()
async def one(f, j):
    r = await f.get(j["url"], max_body=8 * 1024 * 1024); t = r.text or ""
    m = re.search(r"(?is)<title[^>]*>(.*?)</title>", t); j.update(outcome=r.outcome, http=r.status, final=r.final_url, size=len(t), page_title=html.unescape(m.group(1)).strip()[:90] if m else None,
        title_on_page=flat(j["title"]) in flat(t), india_on_page=sorted(set(re.findall(IN, t)))[:5])
    ld = re.findall(r'(?is)"addressCountry"\s*:\s*("[^"]*"|\{[^}]*\})', t); j["ld_country"] = sorted(set(ld))[:4]
async def main():
    async with Fetcher("checkb-rest", parallel=4) as f: await asyncio.gather(*(one(f, j) for j in pick))
    json.dump(pick, open("evidence/checker/india_25.json", "w", encoding="utf-8"), indent=1)
    for i, j in enumerate(pick, 1): print(i, j["outcome"], j["http"], "| title on page", j["title_on_page"], "|", j["india_on_page"], j["ld_country"], "|", j["title"][:50], "|", j["location"][:40], "| page:", j["page_title"], "|", j["final"][:110])
asyncio.run(main())
