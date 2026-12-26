# what is behind the 409 answers? 4 random addresses of big-1 that answered 409 with 83 bytes, asked once more through the Fetcher (run check-a-4, seed checka-409)
import asyncio,sqlite3,random
from lead_engine.fetch.client import Fetcher
L=sqlite3.connect("file:data/ledger.sqlite?mode=ro",uri=True)
u=[x for x,in L.execute("select url from request where run='big-1' and status=409 and bytes=83 and kind='contact' order by url")]; random.seed('checka-409'); u=random.sample(u,4)
async def main():
    async with Fetcher('check-a-4',parallel=4) as f:
        for r in await asyncio.gather(*(f.get(x) for x in u)): print(r.url,r.status,r.outcome,r.body[:200],{k:v for k,v in r.headers.items() if k in('server','content-type')})
asyncio.run(main())
