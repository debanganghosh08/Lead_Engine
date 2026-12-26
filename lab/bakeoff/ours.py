"""Our engine on the local fake web. ours.py <port> <hosts> <parallel> <minutes> <pages per site> [profile]
Prints one JSON line: requests, pages, seconds, processor seconds, peak memory."""
import asyncio
import json
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))

import psutil  # noqa: E402
from fakeweb import FakeDNS  # noqa: E402
from selectolax.lexbor import LexborHTMLParser  # noqa: E402

from lead_engine.fetch.client import Fetcher  # noqa: E402
from lead_engine.fetch.ledger import Ledger  # noqa: E402
from lead_engine.frontier.crawl import Crawl  # noqa: E402


class Links:
    def on_page(self, r, row):
        if not r.ok or row["depth"]:
            return ()
        return [(urllib.parse.urljoin(r.final_url, a.attributes.get("href") or ""), "page", 1.0, 1, None, None) for a in LexborHTMLParser(r.text).css("a[href]")]


async def fine():
    return True


def main(port, hosts, parallel, minutes, per_site, profile=None):
    with tempfile.TemporaryDirectory(dir=HERE.parents[1] / "cache" / "tmp", ignore_cleanup_errors=True) as d:
        d = Path(d)
        f = Fetcher("race", int(parallel), ledger=Ledger("race", path=d / "ledger.sqlite"), resolver=FakeDNS(int(port)))
        f.line.probe = fine
        c = Crawl("race", Links(), per_site=int(per_site), parallel=int(parallel), root=d, fetcher=f, step_secs=5, say=lambda *_: None)
        c.add((f"http://fast-{i}.com/", "home", 10.0, 0, None, None) for i in range(int(hosts)))
        me, t, cpu = psutil.Process(), time.perf_counter(), time.process_time()
        why = asyncio.run(c.go(minutes=float(minutes)))
        secs = time.perf_counter() - t
        steps = [n / s for n, s in c.db.execute("SELECT requests, secs FROM step ORDER BY at")]
        print(json.dumps({"engine": "ours", "parallel": int(parallel), "why": why, "requests": f.stats["requests"], "pages": c.pages, "secs": round(secs, 1), "req_s": round(f.stats["requests"] / secs, 1),
                          "steady_req_s": round(sorted(steps)[len(steps) // 2], 1) if steps else None, "pages_min": round(c.pages / secs * 60), "cpu_pct": round(100 * (time.process_time() - cpu) / secs),
                          "rss_mb": round(max(me.memory_info().peak_wset, 0) / 2**20)}), flush=True)
        c.db.close()
        f.ledger.close()


if __name__ == "__main__":
    if sys.argv[-1] == "profile":
        import cProfile
        import pstats
        p = cProfile.Profile()
        p.runcall(main, *sys.argv[1:-1])
        pstats.Stats(p).sort_stats("tottime").print_stats(32)
    else:
        main(*sys.argv[1:])
