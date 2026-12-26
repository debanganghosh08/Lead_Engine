"""Saves pages once, through the one door, under lab/pages/<folder>/:  $PY -I -X utf8 evidence/extract/save_pages.py <folder> <file with one URL per line>"""
import asyncio
import sys

from lead_engine.extract.lab import LAB, save, slug
from lead_engine.extract.ladder import request_kind
from lead_engine.fetch.client import Fetcher


async def main(folder, urls):
    async with Fetcher("lab-extract", parallel=8) as f:
        async def one(u):
            if (LAB / folder / f"{slug(u)}.json").exists():
                return print("have", u)
            kind, cap = request_kind(u)
            r = await f.get(u, kind=kind, max_body=cap)
            save(r, LAB / folder)
            print(f"{r.outcome:26} {r.status} {len(r.body):>9} {r.ctype:30} {u}", flush=True)
        await asyncio.gather(*(one(u) for u in urls))
        print(f.stats)

asyncio.run(main(sys.argv[1], [x.split()[0] for x in open(sys.argv[2], encoding="utf-8") if x.strip() and x[0] != "#"]))
