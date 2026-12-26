import asyncio, json, re, html
from lead_engine.fetch.client import Fetcher
U={"lever levelai feed":"https://api.lever.co/v0/postings/levelai?mode=json","stripe":"https://boards-api.greenhouse.io/v1/boards/stripe/jobs/8076652","okta":"https://boards-api.greenhouse.io/v1/boards/okta/jobs/8130056",
"ensono a":"https://boards-api.greenhouse.io/v1/boards/ensono/jobs/4759829005","ensono b":"https://boards-api.greenhouse.io/v1/boards/ensono/jobs/4729485005","d-matrix":"https://jobs.ashbyhq.com/d-Matrix/526d15cb-2b1c-470d-ab8c-f1bb277298bd"}
async def main():
    async with Fetcher("checkb-rest", parallel=3) as f:
        for k,u in U.items():
            r=await f.get(u,max_body=20*1024*1024); print("==",k,r.outcome,r.status)
            if k.startswith("lever"):
                d=json.loads(r.text); print(len(d),"jobs; contains job:",[ (x["text"],x["country"],x["categories"].get("location")) for x in d if x["id"].startswith("0e0cd345")])
            elif k=="d-matrix":
                t=r.text; print(re.findall(r'"(?:locationName|secondaryLocationNames|addressLocality|addressCountry|locationIds)":[^,}]*',t)[:12]); print([t[max(0,m.start()-120):m.end()+120] for m in re.finditer("Bangalore|Santa Clara",t)][:6])
            elif r.status==200:
                d=json.loads(r.text); print(d["title"],"|",d["location"],"|",[o.get("name")+"/"+str(o.get("location")) for o in d.get("offices",[])],"|",d["absolute_url"],"|",d.get("updated_at"))
asyncio.run(main())
