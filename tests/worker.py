"""Child process for the tests that need two processes or a hard kill. First line printed: its real process id."""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
if os.environ.get("LEAD_ENGINE_STAGE"):                       # test a copy of the package before it goes live
    sys.path.insert(0, os.environ["LEAD_ENGINE_STAGE"])

from fakeweb import FakeDNS  # noqa: E402

from lead_engine.fetch.client import Fetcher  # noqa: E402
from lead_engine.fetch.ledger import Ledger  # noqa: E402
from lead_engine.frontier.crawl import Crawl  # noqa: E402


async def fine():
    return True


class Links:
    """Follows every link of the fake pages."""

    def on_page(self, r, row):
        import re
        import urllib.parse
        if r.ok and row["depth"] < 2:
            return [(urllib.parse.urljoin(r.final_url, h), "page", 1.0, row["depth"] + 1, row["url"], None) for h in re.findall(r'href="([^"]+)"', r.text)]


class Timed(Fetcher):
    """Writes down when each request really left. perf_counter is one clock for all processes of the machine, the server's too."""
    out = None

    async def _on_sent(self, session, ctx, params):
        os.write(self.out, f"{time.perf_counter()} {ctx.trace_request_ctx.site} {os.getpid()}\n".encode())
        await super()._on_sent(session, ctx, params)


def fetcher(port, folder, run, parallel=50, **kw):
    f = Timed(run, parallel, ledger=Ledger(run, path=Path(folder) / "ledger.sqlite"), resolver=FakeDNS(int(port)), **kw)
    f.line.probe = fine
    f.out = os.open(Path(folder) / "sent.txt", os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    return f


async def get(port, folder, run, urls, timeout="90"):
    async with fetcher(port, folder, run, timeout=float(timeout)) as f:
        rs = await asyncio.gather(*(f.get(u) for u in json.loads(urls)))
    print(json.dumps([r.outcome for r in rs]), flush=True)


async def crawl(port, folder, run, hosts, parallel="50"):
    c = Crawl(run, Links(), per_site=20, root=Path(folder) / "runs", fetcher=fetcher(port, folder, run, int(parallel)), step_secs=3600, waits=(2, 2))
    c.add((f"http://{h}/", "home", 10.0, 0, None, None) for h in json.loads(Path(hosts).read_text()))
    print("ready", flush=True)
    print(json.dumps([await c.go(), c.pages]), flush=True)


if __name__ == "__main__":
    print(os.getpid(), flush=True)
    asyncio.run({"get": get, "crawl": crawl}[sys.argv[1]](*sys.argv[2:]))
