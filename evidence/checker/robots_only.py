"""Asks only robots.txt of each candidate (through the engine's Fetcher) and says whether the URL may be asked. No page is fetched."""
import asyncio, sys
from lead_engine.fetch.client import Fetcher, Refused
from lead_engine.fetch.robots import allowed
async def one(f, u):
    try:
        rules, delay = await f._robots_for(u)
        print("allowed" if allowed(rules, u) else "DISALLOWED", "delay", delay, u, flush=True)
    except Refused as e:
        print("closed:", e.why, u, flush=True)
async def main():
    async with Fetcher(sys.argv[1], parallel=4) as f:
        await asyncio.gather(*(one(f, u) for u in sys.argv[2:]))
asyncio.run(main())
