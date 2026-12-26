"""Runs the present code from the seed again on pages earlier runs saved. No request leaves the computer: there is no network client in here.
python evidence/graph/replay.py <seed url> <niche> <place> <out dir> <max requests> <old run> [<old run> ...]
A page no earlier run opened answers "conn:not saved" and is counted, so the result shows how much of the way was covered.
Requests are the ones the earlier run paid for that page. This is a check of the code, not a live run."""
import asyncio
import shutil
import sqlite3
import sys
import time
import types
import zlib
from collections import Counter
from pathlib import Path


from lead_engine.config import RUNS
from lead_engine.fetch.client import Reply
from lead_engine.fetch.guard import host_of, site_of
from lead_engine.graph.engine import Engine

GAP = 0.03            # stands in for the one second between two requests to a site


class Saved:
    def __init__(self, runs, parallel=12):
        self.pages, self.tasks, self.missing = {}, {}, Counter()
        self.dbs = [sqlite3.connect(f"file:{(RUNS / r / 'graph.sqlite').as_posix()}?mode=ro", uri=True) for r in runs]
        for n, db in enumerate(self.dbs):                            # a later run's copy wins
            for i, u, fu in db.execute("SELECT id,url,final_url FROM page WHERE body IS NOT NULL"):
                self.pages[u] = (n, i)
                self.pages.setdefault(fu, (n, i))
            for u, o, st, c in db.execute("SELECT url,outcome,status,cost FROM task WHERE state='done' AND outcome IS NOT NULL"):
                self.tasks[u] = (o, st, c or 1)
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.execute("CREATE TABLE request(run TEXT, site TEXT)")
        self.db.execute("CREATE INDEX s ON request(site)")
        self.last, self.shut = {}, {}
        self.ledger = types.SimpleNamespace(db=self.db, parked=lambda s: self.shut.get(s, ""), ready_in=lambda s: 0.06 if time.time() < self.last.get(s, 0) else 0)
        self.permits = types.SimpleNamespace(limit=parallel)
        self.stats, self.soft_wait, self.run, self.stopped = Counter(), 1, "replay", False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return None

    def stop(self):
        self.stopped = True

    async def get(self, url, kind="page"):
        if self.stopped:
            return Reply(url=url, outcome="refused:stopped")
        site = site_of(host_of(url))
        self.last[site] = time.time() + GAP
        await asyncio.sleep(0.02)
        if site in self.shut:
            return Reply(url=url, outcome="refused:parked", at=time.time())
        at = self.pages.get(url)
        out, status, cost = self.tasks.get(url, ("ok", 200, 1) if at else ("conn:not saved", None, 1))
        self.stats["requests"] += cost
        self.db.executemany("INSERT INTO request VALUES(?,?)", [(self.run, site)] * cost)
        if out == "ok" and at:
            u, fu, t, ct, body = self.dbs[at[0]].execute("SELECT url,final_url,at,ctype,body FROM page WHERE id=?", (at[1],)).fetchone()
            body = zlib.decompress(body)
            self.stats["bytes"] += len(body)
            self.stats["from saved pages"] += 1
            return Reply(url=url, final_url=fu, status=200, outcome="ok", headers={"content-type": ct or "text/html"}, body=body, at=t)
        if out == "ok":
            out = "conn:not saved"
        if out == "conn:not saved":
            self.missing[kind] += 1
        if out.startswith("refused:challenge"):
            self.shut[site] = out[8:]
        return Reply(url=url, status=status, outcome=out, at=time.time())


async def main(seed, niche, place, out, limit, *runs):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(out / "replay", ignore_errors=True)                # only this script's own earlier replay
    f = Saved(runs)
    t0 = time.time()
    e = Engine("replay", niche, place, max_requests=int(limit), fetcher=f, root=out, parallel=12, max_parallel=12, workers=2, say=lambda s: print(s, flush=True))
    await e.go([seed])
    print(f"{time.time() - t0:.0f} s | answered from saved pages {f.stats['from saved pages']}, asked for but never saved {sum(f.missing.values())}")


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
