"""Company address -> live jobs on real companies of different kinds. Run: $PY -I -X utf8 evidence/jobs/find_test.py [names...]
Writes evidence/jobs/find_test.json (one line of result per company, kept from earlier runs)."""
import asyncio
import json
import sys
import time
import traceback
from pathlib import Path

from lead_engine.fetch.client import Fetcher
from lead_engine.jobs.api import table_of
from lead_engine.jobs.check import PacedLedger
from lead_engine.jobs.find import find_jobs

OUT = Path(__file__).with_name("find_test.json")
COMPANIES = ["https://www.postman.com", "https://cred.club", "https://www.meesho.io", "https://www.freshworks.com", "https://zerodha.com", "https://www.tcs.com", "https://www.swiggy.com",
             "https://www.10decoders.com", "https://groww.in", "https://www.browserstack.com", "https://www.notion.com", "https://mistral.ai", "https://37signals.com",
             "https://www.treebo.com", "https://tibber.com"]


async def main(urls):
    done = json.loads(OUT.read_text("utf-8")) if OUT.exists() else {}
    run = "jobs-find-test-" + time.strftime("%m%d-%H%M")
    gate = asyncio.Semaphore(3)
    async with Fetcher(run, 4, ledger=PacedLedger(run)) as f:
        async def one(u):
            async with gate:
                t, log = time.time(), []
                try:
                    res = await asyncio.wait_for(find_jobs(u, run, log.append, fetcher=f), 420)
                    tab = table_of(res, u)
                    done[u] = {"system": res["ats"], "board": res["board"], "state": res["state"], "jobs": len(tab["rows"]), "india": sum(r["in_india"] == "yes" for r in tab["rows"]),
                               "method": tab["method"], "notes": tab["notes"], "careers_url": res["careers_url"], "looked_at": res["looked_at"], "secs": round(time.time() - t),
                               "sample": tab["rows"][:2], "at": time.strftime("%Y-%m-%d %H:%M"), "log": log}
                except Exception as e:  # noqa: BLE001
                    log.append(traceback.format_exc()[-1500:])
                    done[u] = {"state": "error", "notes": repr(e)[:300], "log": log, "at": time.strftime("%Y-%m-%d %H:%M")}
                d = done[u]
                print(f"{u:32} {d.get('system') or '-':14} {d.get('board') or '-':36} {d['state']:8} jobs {d.get('jobs', 0):4} india {d.get('india', 0):4} {d.get('secs', 0):4}s  {d['notes'][:150]}", flush=True)
                OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), "utf-8")
        await asyncio.gather(*(one(u) for u in urls))

asyncio.run(main(sys.argv[1:] or COMPANIES))
