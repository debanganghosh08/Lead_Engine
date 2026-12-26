import asyncio
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
if os.environ.get("LEAD_ENGINE_STAGE"):                       # test a copy of the package before it goes live
    sys.path.insert(0, os.environ["LEAD_ENGINE_STAGE"])

from fakeweb import FakeWeb  # noqa: E402

from lead_engine.fetch.client import Fetcher  # noqa: E402
from lead_engine.fetch.ledger import Ledger  # noqa: E402


async def line_is_fine():
    return True


@pytest.fixture
def web():
    with FakeWeb() as w:
        yield w


@pytest.fixture
def make(web, tmp_path):
    """make(run, ...) -> a Fetcher on the fake web with its own ledger file. Never the real ledger, never the real line check."""
    def one(run="t", ledger=None, dns=None, **kw):
        f = Fetcher(run, kw.pop("parallel", 50), ledger=ledger or Ledger(run, path=tmp_path / "ledger.sqlite"), resolver=web.dns(**(dns or {})), **kw)
        f.line.probe = line_is_fine
        return f
    return one


@pytest.fixture
def fetch(make):
    """fetch([urls]) -> replies, all asked at once by one Fetcher."""
    def go(urls, **kw):
        async def run():
            async with make(**kw) as f:
                return await asyncio.gather(*(f.get(u) for u in urls))
        return asyncio.run(run())
    return go
