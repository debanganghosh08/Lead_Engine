"""Saved pages: fetch once through the one door, then replay offline as often as the rules change.

    $PY -I -X utf8 -m lead_engine.extract.lab URL [URL ...]      save under lab/pages/ (skips what is already there)
"""
import asyncio
import json
import re
import sys
import time
from pathlib import Path

from ..config import HOME
from ..fetch.client import Fetcher, Reply

LAB = HOME / "lab" / "pages"


def slug(url):
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"^https?://(www\.)?", "", url.lower())).strip("-")[:90]


def save(r, folder=LAB):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    s = slug(r.url)
    (folder / f"{s}.bin").write_bytes(r.body)
    (folder / f"{s}.json").write_text(json.dumps({"url": r.url, "final_url": r.final_url, "status": r.status, "outcome": r.outcome, "headers": r.headers,
                                                  "truncated": r.truncated, "at": r.at, "hops": r.hops}, indent=1), encoding="utf-8")
    return s


def load(s, folder=LAB):
    m = json.loads((Path(folder) / f"{s}.json").read_text(encoding="utf-8"))
    return Reply(url=m["url"], final_url=m["final_url"], status=m["status"], outcome=m["outcome"], headers=m["headers"], body=(Path(folder) / f"{s}.bin").read_bytes(),
                 truncated=m["truncated"], at=m["at"], hops=m["hops"])


class Replay:
    """Answers like Fetcher, from a dict or a folder of saved pages. For tests and offline work; never touches the network."""

    def __init__(self, pages=None, folder=None):
        self.pages, self.asked = dict(pages or {}), []
        for f in Path(folder).glob("*.json") if folder else ():
            r = load(f.stem, folder)
            self.pages[r.url] = self.pages[r.final_url] = r

    async def get(self, url, kind="page", **kw):
        self.asked.append(url)
        r = self.pages.get(url)
        if isinstance(r, Reply):
            return r
        if r is None:
            return Reply(url=url, final_url=url, status=404, outcome="http_error", at=time.time())
        ct, body = r if isinstance(r, tuple) else ("text/html; charset=utf-8", r)
        return Reply(url=url, final_url=url, status=200, outcome="ok", headers={"content-type": ct}, body=body.encode() if isinstance(body, str) else body, at=time.time())


async def _main(urls):
    from .ladder import request_kind
    async with Fetcher("lab-extract", parallel=8) as f:
        async def one(u):
            if (LAB / f"{slug(u)}.json").exists():
                return print("have   ", u)
            kind, cap = request_kind(u)
            r = await f.get(u, kind=kind, max_body=cap)
            save(r)
            print(f"{r.outcome:28} {r.status} {len(r.body):>9} {r.ctype:34} {u}", flush=True)
        await asyncio.gather(*(one(u) for u in urls))
        print(f.stats)


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1:]))
