"""Test 9: the ten sampled rows against the sites' own data answers, read with my own code."""
import asyncio, json, random
from lead_engine.fetch.client import Fetcher
def rows(n): 
    d = json.load(open(f"exports/{n}.json", encoding="utf-8")); return d if isinstance(d, list) else d["rows"]
async def main():
    async with Fetcher("checkb-rest", parallel=3) as f:
        un = rows("adapt-unstop-com-hackathons-1226-1953"); pick = sorted(random.Random(909).sample(range(len(un)), 10)); live = {}
        for p in (1, 2, 3, 5):
            r = await f.get(f"https://unstop.com/api/public/opportunity/search-result?opportunity=hackathons&page={p}&per_page=18&oppstatus=open")
            d = json.loads(r.text)["data"]; print("unstop page", p, r.status, len(d["data"]), "total on site", d.get("total"))
            live |= {x["public_url"]: x for x in d["data"]}
        ok = 0
        for i in pick:
            a, b = un[i], live.get(un[i]["public_url"])
            if not b: print("  not in the live answer now:", i, a["title"]); continue
            same = [a["title"] == b["title"], a["organisation_name"] == b["organisation"]["name"], a["regn_requirements_end_regn_dt"] == b["regnRequirements"]["end_regn_dt"], a["register_count"] == b["registerCount"]]
            ok += all(same[:3]); print("  ", i, same, a["title"][:40], "| registration ends", b["regnRequirements"]["end_regn_dt"], "| my row's column end_regn_dt:", a["end_regn_dt"])
        print("unstop", ok, "of", len(pick))
        cm = rows("adapt-www-commudle-com-communities-1226-1953"); pick = sorted(random.Random(909).sample(range(len(cm)), 10))
        r = await f.get("https://json.commudle.com/api/v2/communities/public?limit=30"); d = json.loads(r.text); live = {x["data"]["slug"]: x["data"] for x in d["data"]["page"]}
        print("commudle", r.status, len(live)); after = d["data"]["page_info"]
        k = 0
        while len(live) < 32 and after.get("end_cursor") and k < 5:
            r = await f.get("https://json.commudle.com/api/v2/communities/public?limit=6&after=" + after["end_cursor"]); d = json.loads(r.text); live |= {x["data"]["slug"]: x["data"] for x in d["data"]["page"]}; after = d["data"]["page_info"]; k += 1
        ok = 0
        for i in pick:
            a, b = cm[i], live.get(cm[i]["slug"]); same = b and [a["data_name"] == b["name"], a["members_count"] == b["members_count"], a["location"] == b["location"], a["completed_events_count"] == b["completed_events_count"]]
            ok += bool(same and all(same)); print("  ", i, same, a["data_name"])
        print("commudle", ok, "of", len(pick)); print("first six rows:", [(x["data_name"], x["members_count"]) for x in cm[:6]])
asyncio.run(main())
