"""Fetch pages through Fetcher and keep them in data/graph/scout/ so the hub reader can be developed offline."""
import asyncio, re, sys, json
from pathlib import Path
from lead_engine.config import DATA
from lead_engine.fetch.client import Fetcher
D = DATA / "graph" / "scout"; D.mkdir(parents=True, exist_ok=True)
async def main(urls):
    idx = json.loads((D / "index.json").read_text()) if (D / "index.json").exists() else {}
    async with Fetcher("scout-hubs", parallel=8) as f:
        async def one(u):
            if u in idx: return
            r = await f.get(u)
            print(r.outcome, r.status, len(r.body), r.ctype, u, "" if r.final_url == u else "-> " + r.final_url)
            if r.ok:
                n = re.sub(r"[^a-z0-9]+", "_", u.lower())[:90] + ".html"
                (D / n).write_text(r.text, encoding="utf-8"); idx[u] = [n, r.final_url, r.ctype]
        await asyncio.gather(*(one(u) for u in urls))
    (D / "index.json").write_text(json.dumps(idx, indent=1))
asyncio.run(main(sys.argv[1:]))
