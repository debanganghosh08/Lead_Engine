# Are the stored robots rules what the sites really publish? 60 random origins with rules, robots.txt fetched again through the Fetcher
# (run check-a-4, seed 'checka-4'), read with Python's own urllib.robotparser plus my own small reader, then every URL big-1 asked there is tested.
import asyncio,sqlite3,json,re,random,collections,urllib.parse as U,sys
from lead_engine.fetch.client import Fetcher
s=sqlite3.connect("file:data/ledger.sqlite?mode=ro",uri=True)
parked={x for x,in s.execute("select site from parked where run='big-1'")}
urls=collections.defaultdict(list)
for site,u in s.execute("select site,url from request where run='big-1' and kind<>'robots'"):
    p=U.urlsplit(u)
    if site not in parked: urls[f"{p.scheme}://{p.netloc.lower()}"].append(u)
rows=[(o,json.loads(r),d) for o,r,d in s.execute("select origin,rules,delay from robots where run='big-1' and state='ok' and status=200 order by origin") if o in urls]
rows=[r for r in rows if r[1]]; random.seed('checka-4'); pick=random.sample(rows,60)
def read(txt,token='leadenginebot'):
    """my reader: groups by user-agent lines, longest match later"""
    G=[];cur=None;last=None
    for ln in txt.lstrip('\ufeff').splitlines():
        ln=ln.split('#',1)[0].strip()
        if ':' not in ln: continue
        k,v=[x.strip() for x in ln.split(':',1)]; k=k.lower()
        if k=='user-agent':
            if last!='ua': cur=[[],[],0.0]; G.append(cur)
            cur[0].append(v.lower()); last='ua'
        elif k in('allow','disallow') and cur is not None:
            last='r'
            if v: cur[1].append((k=='allow',v))
        elif k=='crawl-delay' and cur is not None:
            last='r'
            try: cur[2]=float(v)
            except ValueError: pass
    m=[g for g in G if any(a.split('/')[0]==token for a in g[0])] or [g for g in G if '*' in g[0]]
    return [r for g in m for r in g[1]],max([g[2] for g in m] or [0])
exec(open('evidence/checker/a_t4_match.py',encoding='utf-8').read())
async def main():
    same=diff=gone=asked=dis=0
    async with Fetcher('check-a-4',parallel=12) as f:
        rs=await asyncio.gather(*(f.get(o+'/robots.txt') for o,_,_ in pick))
    for (o,rules,d),r in zip(pick,rs):
        if not r.ok: gone+=1; print('no answer now',o,r.outcome); continue
        mine,md=read(r.text)
        eq=sorted(map(tuple,mine))==sorted(map(tuple,rules)) and md==d
        same+=eq; diff+=not eq
        if not eq: print('rules differ',o,'stored',rules[:6],d,'mine',mine[:6],md)
        for u in urls[o]:
            asked+=1
            if not ok(mine,u): dis+=1; print('DISALLOWED by live file',u)
    print(f"origins {len(pick)}: same rules {same}, different {diff}, no file now {gone}; URLs big-1 asked there {asked}, disallowed by my reading {dis}")
asyncio.run(main())
