"""Fetches each of the ten pages once through the engine's Fetcher and saves the bytes, for my own reading."""
import asyncio, json, re, pathlib
from lead_engine.fetch.client import Fetcher
out = pathlib.Path("cache/tmp/checkb/truth"); out.mkdir(parents=True, exist_ok=True)
urls = [u for u in re.findall(r"^\| \d+ \|[^|]*\| (\S+) \|", open("evidence/checker/ten_urls.md", encoding="utf-8").read(), re.M)]
async def one(f, i, u):
    r = await f.get(u, max_body=8*1024*1024)
    (out / f"{i:02}.bin").write_bytes(r.body)
    print(i, r.outcome, r.status, len(r.body), r.ctype, r.final_url, flush=True)
async def main():
    async with Fetcher("checkb-truth", parallel=4) as f:
        await asyncio.gather(*(one(f, i, u) for i, u in enumerate(urls, 1)))
asyncio.run(main())
