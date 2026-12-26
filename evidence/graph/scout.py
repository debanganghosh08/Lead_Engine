"""Small probe used while scouting hubs. Everything goes through Fetcher (robots, pacing, refusals).
   $PY -I -X utf8 evidence/graph/scout.py URL [URL ...] [--show N] [--grep REGEX]"""
import asyncio, re, sys, urllib.parse
from collections import Counter, OrderedDict
from lead_engine.fetch.client import Fetcher
from lead_engine.fetch.guard import host_of, owner_domain, on_never_list
from lead_engine.frontier.visit import quick_links
from lead_engine.bulk.select import website_kind

args = sys.argv[1:]
show = int(args[args.index("--show") + 1]) if "--show" in args else 12
grep = re.compile(args[args.index("--grep") + 1], re.I) if "--grep" in args else None
urls = [a for i, a in enumerate(args) if a.startswith("http") and (i == 0 or args[i - 1] != "--grep")]
WORD = re.compile(r"member|compan|director|exhibit|partner|tenant|associat|park|chamber|a-z|sector|categor|page", re.I)

async def main():
    async with Fetcher("scout-hubs", parallel=6) as f:
        async def one(u):
            r = await f.get(u)
            print(f"\n=== {u}\n    {r.outcome} status={r.status} {len(r.body)}B {r.ctype} final={r.final_url}")
            if not r.ok or not r.body: return
            links = quick_links(r.text, r.final_url)
            own = owner_domain(host_of(r.final_url))
            ext = OrderedDict()
            inner = Counter()
            for h, t in links:
                d = owner_domain(host_of(h))
                if d != own:
                    if website_kind(h)[0] == "own": ext.setdefault(d, t)
                else:
                    p = urllib.parse.urlsplit(h).path.strip("/").split("/")
                    inner["/".join(p[:-1]) or "/"] += 1
            print(f"    links {len(links)}; outside company domains {len(ext)}: {[f'{d} <{t[:30]}>' for d, t in list(ext.items())[:show]]}")
            print(f"    inner path groups: {inner.most_common(8)}")
            seen = set()
            for h, t in links:
                if owner_domain(host_of(h)) == own and (grep or WORD).search(h + " " + t) and h not in seen:
                    seen.add(h)
                    if len(seen) <= show: print("      ", t[:50], "->", h[:140])
        await asyncio.gather(*(one(u) for u in urls))
        print("\n", f.stats, "parked:", f.ledger.parked_sites)
asyncio.run(main())
