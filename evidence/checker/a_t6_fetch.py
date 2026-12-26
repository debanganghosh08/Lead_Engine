# test 6, step 2: fetch each named page once through the Fetcher (run check-a-6). Sites that refused big-1 are not asked again: saved page instead.
import asyncio,json,sqlite3,zlib,time,os
from lead_engine.fetch.client import Fetcher,decode
from lead_engine.fetch.guard import site_of,host_of
S=json.load(open('evidence/checker/a_private_t6_sample.json',encoding='utf-8'))
L=sqlite3.connect("file:data/ledger.sqlite?mode=ro",uri=True); C=sqlite3.connect("file:runs/big-1/crawl.sqlite?mode=ro",uri=True)
parked={x for x,in L.execute("select site from parked where run='big-1'")}
T={}
for d in S:
    p=(d.get('phones') or [None])[0]; e=next((x for x in d.get('emails') or [] if x['type'] in('role','brand')),None)
    for x in (p,e):
        if x: T.setdefault(x['url'],None)
print("pages to look at",len(T))
def saved(u):
    r=C.execute("select body,headers,at from page where final_url=? or url=? limit 1",(u,u)).fetchone()
    return (decode(zlib.decompress(r[0]),json.loads(r[1] or '{}').get('content-type','')),r[2]) if r and r[0] else (None,None)
async def main():
    async with Fetcher('check-a-6',parallel=12) as f:
        async def one(u):
            if site_of(host_of(u)) in parked: return u,None,'parked in big-1'
            r=await f.get(u); return u,(r.text if r.ok else None),r.outcome
        for u,t,o in await asyncio.gather(*(one(u) for u in T)): 
            s,at=saved(u); T[u]=dict(live=t,outcome=o,saved=s,saved_at=at)
asyncio.run(main())
json.dump(T,open('cache/tmp/checka/t6_pages.json','w',encoding='utf-8'),ensure_ascii=False)
import collections; print(collections.Counter(v['outcome'] for v in T.values()),"no saved copy",sum(v['saved'] is None for v in T.values()))
