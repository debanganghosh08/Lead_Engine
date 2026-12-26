"""Is it them or is it us? A weak laptop line makes healthy sites look dead, so the first contact with each new site is
counted: when too many of them time out, the Fetcher stops sending, checks the line itself, and goes on more slowly."""
import asyncio
import time
from collections import OrderedDict

WINDOW, ENOUGH, SHARE, UNSURE = 40, 20, 0.30, 0.15     # of the last 40 first contacts; normal lists have 5-10 % dead servers
IN_A_ROW = 8
# Public DNS servers. The check opens a TCP connection and closes it: no request, no page, no data.
PROBES = (("1.1.1.1", 443), ("8.8.8.8", 443), ("9.9.9.9", 443))


async def tcp_probe(tries=6, need=4, within=1.0):
    good = 0
    for i in range(tries):
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(*PROBES[i % len(PROBES)]), within)
            w.close()
            good += 1
        except (OSError, asyncio.TimeoutError):
            pass
    return good >= need


class Line:
    def __init__(self, probe=tcp_probe):
        self.probe, self.recent, self.seen = probe, OrderedDict(), OrderedDict()
        self.up = asyncio.Event()
        self.up.set()
        self.pauses = 0

    def note(self, site, timed_out):
        """One finished request. Only the first contact with a site counts. True = the line looks broken."""
        if site in self.seen:
            return False
        self.seen[site] = None
        self.recent[site] = timed_out
        if len(self.recent) > WINDOW:
            self.recent.popitem(last=False)
        if len(self.seen) > 50_000:
            self.seen.popitem(last=False)
        last = list(self.recent.values())
        return timed_out and self.up.is_set() and ((len(last) >= ENOUGH and sum(last) >= SHARE * len(last))
                                                   or (len(last) >= IN_A_ROW and all(last[-IN_A_ROW:])))

    @property
    def share(self):
        return sum(self.recent.values()) / len(self.recent) if self.recent else 0.0

    @property
    def doubtful(self):
        """Would a timeout right now say more about our line than about the site?"""
        return not self.up.is_set() or (len(self.recent) >= 5 and self.share >= UNSURE)

    async def wait_until_good(self, longest=600.0, first=5.0):
        """Probe until the line answers. Returns (seconds waited, did it come back)."""
        t0, pause = time.monotonic(), first
        while not await self.probe():
            if time.monotonic() - t0 > longest:                     # a firewall may block the probe itself: don't wait for ever
                return time.monotonic() - t0, False
            await asyncio.sleep(pause)
            pause = min(30.0, pause * 1.5)
        return time.monotonic() - t0, True
