"""A made-up web on 127.0.0.1: one aiohttp server that answers for thousands of host names and keeps its own log.

What a host does is written in its name, so 5,000 sites need no table:  site00001.example-a.test, r429-00001.example-a.test
  site  normal, 50-800 ms            fast  normal, no delay            r429 / r503 / chal  refuses from the 2nd page on
  dead  the name does not exist      mute  DNS never answers           hole  takes the connection and never answers
  r403  every page 403               r5xx  robots.txt answers 500      shut  robots.txt says no
Tests can put anything else on a host with `web.on(host, path, reply)`; reply is a body, a (status, headers, body), or an
async function(request) that may write raw bytes.
The log is the server's own view of our manners: (start, end, host, path, status) with time.perf_counter().
"""
import asyncio
import json
import random
import re
import socket
import sys
import threading
import time
from pathlib import Path

from aiohttp import web

from lead_engine.fetch.guard import DNSDead, DNSTimeout, GuardedResolver, check_ip

KIND = re.compile(r"(r\d\d\d|r5xx|[a-z]+?)-?(\d*)\.")
CHALLENGE = "<html><head><title>Just a moment...</title></head><body>checking</body></html>"


class FakeDNS(GuardedResolver):
    """Test only: made-up names -> the local server. `answers` can give a name any other address, which then meets the real guard."""

    def __init__(self, port, answers=None, silent=()):
        super().__init__(threads=8)
        self.port, self.answers, self.silent, self.asked = port, answers or {}, set(silent), []

    def lookup(self, host, port):
        self.asked.append(host)
        kind = KIND.match(host)
        if host in self.silent or (kind and kind[1] == "mute"):
            raise DNSTimeout(11002, "no DNS answer")
        if (kind and kind[1] == "dead") or host.endswith(".dead"):
            raise DNSDead(11001, "name does not exist")
        ip = self.answers.get(host, "127.0.0.1")
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, 6, "", (ip, self.port if ip == "127.0.0.1" else port))]

    def check(self, ip, host=""):
        if ip != "127.0.0.1" or host in self.answers:
            check_ip(ip, host)


class FakeWeb:
    """with FakeWeb() as w: ...   runs in its own thread; `w.port`, `w.log`, `w.on(...)`."""

    def __init__(self, latency=(0.0, 0.0), pages=5, size=6000, links_out=0, hosts=0, seed=1):
        self.latency, self.pages, self.size, self.links_out, self.hosts = latency, pages, size, links_out, hosts
        self.routes, self.log, self.sent = {}, [], {}
        self.filler = " ".join(random.Random(seed).choices("steel kitchen repair dental clinic wood glass office paint cargo".split(), k=size // 6))

    # --- what the sites say ---------------------------------------------------------------------------------------
    def on(self, host, path, reply):
        self.routes[host, path] = reply

    def hits(self, host=None, path=None):
        return [x for x in self.log if (host is None or x[2] == host or x[2].endswith("." + host)) and (path is None or x[3] == path)]

    def page(self, host, path):
        n = int(m[1]) if (m := re.fullmatch(r"/p(\d+)", path)) else 0
        links = "".join(f'<li><a href="/p{i}">Page {i}</a></li>' for i in range(1, self.pages) if i != n)
        if self.links_out and self.hosts:
            r = random.Random(host + path)
            links += "".join(f'<a href="http://site{r.randrange(self.hosts):05d}.example-a.test/">x</a>' for _ in range(self.links_out))
        return f"<html><head><title>{host}{path}</title></head><body><ul>{links}</ul><p>{self.filler}</p></body></html>"

    async def answer(self, req):
        host, path = (req.headers.get("Host") or "").split(":")[0], req.path_qs
        t0 = time.perf_counter()
        row = [t0, None, host, path, None, req.headers.get("User-Agent"), id(req.transport)]
        self.log.append(row)
        try:
            resp = await self._answer(req, host, path)
            row[4] = resp.status
            return resp
        finally:
            row[1] = time.perf_counter()

    async def _answer(self, req, host, path):
        reply = self.routes.get((host, path), self.routes.get((host, "*") if path != "/robots.txt" else None))
        if reply is None:
            reply = self.usual(host, path)
        lo, hi = self.latency
        if hi:
            await asyncio.sleep(random.Random(host).uniform(lo, hi))
        if callable(reply):
            reply = reply(req)
        if asyncio.iscoroutine(reply):
            reply = await reply
        if isinstance(reply, web.StreamResponse):
            return reply
        if isinstance(reply, (str, bytes)):
            reply = (200, {}, reply)
        status, headers, body = reply
        body = body.encode() if isinstance(body, str) else body
        return web.Response(status=status, headers={"Content-Type": "text/html; charset=utf-8", **headers}, body=body)

    def usual(self, host, path):
        m = KIND.match(host)
        kind = m[1] if m else "site"
        n = int(p[1]) if (p := re.fullmatch(r"/p(\d+)", path)) else 0
        if path == "/robots.txt":
            if kind == "r5xx":
                return 500, {}, "broken"
            if kind == "hole":
                return self.never
            if kind == "shut":
                return 200, {"Content-Type": "text/plain"}, "User-agent: *\nDisallow: /\n"
            return (404, {}, "no") if kind != "site" or int(m[2] or 0) % 3 else (200, {"Content-Type": "text/plain"}, "User-agent: *\nDisallow: /private\n")
        if kind == "hole":
            return self.never
        if kind == "r403":
            return 403, {}, "no"
        if n and kind in ("r429", "r503"):
            return int(kind[1:]), {}, "slow down"
        if n and kind == "chal":
            return CHALLENGE
        return self.page(host, path) if n < self.pages else (404, {}, "no such page")

    @staticmethod
    async def never(_req):
        await asyncio.sleep(3600)

    # --- running --------------------------------------------------------------------------------------------------
    async def _serve(self, port=0):
        self._runner = web.ServerRunner(web.Server(self.answer, access_log=None, keepalive_timeout=30, handler_cancellation=True), shutdown_timeout=0.1)
        await self._runner.setup()
        self._loop = asyncio.get_running_loop()
        self._loop.set_exception_handler(self._listen_again)
        await self._listen(port)

    async def _listen(self, port):
        self._site = web.TCPSite(self._runner, "127.0.0.1", port, backlog=2048)
        await self._site.start()
        self.port = self._site._server.sockets[0].getsockname()[1]

    def _listen_again(self, loop, context):
        """A client that is killed while it connects makes asyncio on Windows close the listening socket for good (WinError 64)."""
        if "Accept failed" in context.get("message", ""):
            async def again():
                await self._site.stop()
                await self._listen(self.port)
            loop.create_task(again())
        elif not (isinstance(e := context.get("exception"), OSError) and getattr(e, "winerror", 0) == 64):
            loop.default_exception_handler(context)

    def __enter__(self):
        self._loop, up = asyncio.new_event_loop(), threading.Event()

        def run():
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(self._serve())
            up.set()
            self._loop.run_forever()
        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        assert up.wait(10)
        return self

    def __exit__(self, *_):
        asyncio.run_coroutine_threadsafe(self._runner.cleanup(), self._loop).result(10)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)

    def dns(self, **kw):
        return FakeDNS(self.port, **kw)


def manners(log, site_of, gap=1.0):
    """The server's judgement: (smallest gap between two request starts on one site, most requests open at once on one site)."""
    by = {}
    for x in log:
        by.setdefault(site_of(x[2]), []).append((x[0], x[1] if x[1] else float("inf")))
    smallest, most = float("inf"), 0
    for rows in by.values():
        rows.sort()
        for (a0, a1), (b0, _) in zip(rows, rows[1:]):
            smallest = min(smallest, b0 - a0)
            most = max(most, 2 if a1 > b0 + 1e-4 else 1)
        most = max(most, 1)
    return smallest, most


async def _standalone(a):
    """Own process, for speed and kill tests. Extra addresses on any host: /__log gives the log, /__clear empties it."""
    w = FakeWeb((a.lo, a.hi), a.pages, a.size, a.links_out, a.hosts)
    usual = w.answer

    async def answer(req):
        if req.path == "/__log":
            return web.Response(text=json.dumps(w.log))
        if req.path == "/__clear":
            w.log.clear()
            return web.Response(text="ok")
        return await usual(req)
    w.answer = answer
    await w._serve(a.port)
    Path(a.ready).write_text(str(w.port))
    await asyncio.sleep(a.life)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    for name, default in (("lo", 0.05), ("hi", 0.8), ("pages", 5), ("size", 20000), ("links_out", 0), ("hosts", 0), ("port", 0), ("life", 1800.0)):
        ap.add_argument("--" + name.replace("_", "-"), type=type(default), default=default)
    ap.add_argument("--ready", required=True)
    sys.exit(asyncio.run(_standalone(ap.parse_args())))
