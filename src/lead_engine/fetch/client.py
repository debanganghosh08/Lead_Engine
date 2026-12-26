"""The only door to the internet. Every byte the product downloads comes through `Fetcher.get`.

Per hop: URL rules -> site not parked -> robots.txt -> per-site pace -> one request -> verdict. A redirect starts the
list again for the next address. Refusals are recorded and final; there is no retry around one, and no option for it.
Silence is not a refusal: a timeout is marked `soft`, and the crawl may come back to that site some minutes later.
"""
import asyncio
import codecs
import errno
import re
import socket
import sqlite3
import time
import urllib.parse
import zlib
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from functools import lru_cache

import aiohttp
from yarl import URL

from ..config import MAX_BODY, MAX_PARALLEL, ROBOTS_CAP, STEPS, TIMEOUT, UA
from .guard import DNSDead, DNSTimeout, GuardedResolver, Refused, check_ip, check_url, host_of, site_of, wire_url
from .ledger import Ledger
from .line import Line
from .robots import Rules, allowed, parse_robots
from .verdict import DROP_URL, PARK_NOW, challenge

REDIRECT = {301, 302, 303, 307, 308}
SKIP_TYPES = ("image/", "video/", "audio/", "font/", "application/zip", "application/x-zip", "application/octet-stream",
              "application/vnd.android", "application/x-msdownload")
LONGEST_DELAY = 120.0        # a site that asks for more seconds than this between requests is left alone
AFTER_429 = 3.0              # seconds between requests on a site that said "too many" or "not now" to one of our runs in the last week
SOFT_WAIT = 100.0            # seconds before a robots.txt that did not arrive is asked again
# Our side of the line gave up: network down, unreachable, connect timed out, connection aborted by this computer.
LINE_ERRORS = {121, 1231, 1232, 1236, 10050, 10051, 10052, 10053, 10060, 10065, errno.ETIMEDOUT, errno.ENETUNREACH, errno.ENETDOWN,
               errno.EHOSTUNREACH, errno.ECONNABORTED}
# We say who we are and nothing else: a caller can't dress a request up as something it is not.
BANNED_HEADERS = re.compile(r"(user-agent|cookie|referr?er|origin|host|via|forwarded|from|x-forwarded.*|x-real-ip|proxy-.*|sec-.*)$", re.I)
_AGAIN = object()


@dataclass
class Reply:
    url: str
    final_url: str = ""
    status: int | None = None
    outcome: str = "error"          # ok | http_error | refused:<why> | dead_dns | dns_timeout | timeout | tls | conn:<what> | ...
    headers: dict = field(default_factory=dict)
    body: bytes = b""
    truncated: bool = False
    at: float = 0.0
    hops: list = field(default_factory=list)
    soft: bool = False              # nobody refused us, the answer did not arrive: worth another try some minutes later

    @property
    def ok(self):
        return self.outcome == "ok"

    @property
    def ctype(self):
        return self.headers.get("content-type", "").split(";")[0].strip().lower()

    @property
    def text(self):
        return decode(self.body, self.headers.get("content-type", ""))


@lru_cache(maxsize=512)
def _codec(name):
    """A codec that is really a page encoding, or utf-8. Python also knows "idna", "undefined" or "unicode_escape"."""
    try:
        c = codecs.lookup(name)
        if c._is_text_encoding and c.name not in ("idna", "punycode", "undefined", "unicode_escape", "raw_unicode_escape", "mbcs", "oem", "utf-7"):
            return "cp1252" if c.name in ("iso8859-1", "ascii") else c.name      # what browsers do
    except (LookupError, ValueError):
        pass
    return "utf-8"


def decode(body, content_type=""):
    if body[:3] == b"\xef\xbb\xbf":
        return body[3:].decode("utf-8", "replace")
    m = re.search(r"charset=[\"']?([\w-]+)", content_type, re.I)
    if m:
        return body.decode(_codec(m[1].lower()), "replace")
    m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:4096], re.I)
    enc = _codec(m[1].decode("ascii", "ignore").lower()) if m else "utf-8"
    return body.decode("utf-8" if enc.startswith("utf-") else enc, "replace")     # a readable <meta> is never utf-16


def _join(base, loc):
    try:
        return urllib.parse.urljoin(base, loc)
    except ValueError:
        return loc                                                  # hopeless, and check_url will say so


class Unpack:
    """gzip/deflate piece by piece, never more output than asked for: a gzip bomb costs `room` bytes, not gigabytes."""

    def __init__(self, encoding):
        self.enc, self.d, self.started = encoding.strip().lower(), None, False
        if self.enc in ("br", "zstd", "compress") or "," in self.enc:
            raise ValueError(f"encoding we did not ask for: {self.enc}")

    def feed(self, data, room):
        if not self.started and data:
            self.started = True
            if self.enc in ("gzip", "x-gzip") and data[:2] in (b"\x1f\x8b", b"\x1f"):   # else: only labelled gzip
                self.d = zlib.decompressobj(31)
            elif self.enc == "deflate":
                self.d = zlib.decompressobj(15 if data[0] & 15 == 8 and (len(data) < 2 or (data[0] << 8 | data[1]) % 31 == 0) else -15)
        if self.d is None:
            return data[:room]
        out = []
        while data and room > 0:
            if self.d.eof:                                          # a gzip file may be several in a row
                if data[:2] != b"\x1f\x8b":
                    break
                self.d = zlib.decompressobj(31)
            piece = self.d.decompress(data, room)
            out.append(piece)
            room -= len(piece)
            data = self.d.unused_data if self.d.eof else b""
        return b"".join(out)

    @property
    def cut(self):
        return self.d is not None and not self.d.eof


class Permits:
    """A semaphore whose size can change while it is in use, first come first served. It can never be larger than MAX_PARALLEL."""

    def __init__(self, n):
        self.used, self._queue = 0, deque()
        self.limit = n

    @property
    def limit(self):
        return self._limit

    @limit.setter
    def limit(self, n):
        self._limit = max(1, min(int(n), MAX_PARALLEL))
        self._hand_out()

    def _hand_out(self):
        while self._queue and self.used < self._limit:
            w = self._queue.popleft()
            if not w.done():
                self.used += 1
                w.set_result(None)

    async def __aenter__(self):
        if self.used < self._limit and not self._queue:
            self.used += 1
            return
        w = asyncio.get_running_loop().create_future()
        self._queue.append(w)
        try:
            await w
        except asyncio.CancelledError:
            if w.done() and not w.cancelled() and not w.exception():    # handed out in the same moment: give it back
                self.used -= 1
                self._hand_out()
            raise

    async def __aexit__(self, *exc):
        self.used -= 1
        self._hand_out()

    async def resize(self, n):
        self.limit = n

    def turn_away(self, why):
        while self._queue:
            w = self._queue.popleft()
            if not w.done():
                w.set_exception(Refused(why))


class Locks:
    """One lock per key, forgotten as soon as nobody holds or awaits it (100,000 sites must not leave 100,000 locks)."""

    def __init__(self):
        self.live = {}

    def __call__(self, key):
        return _Held(self.live, key)

    def __len__(self):
        return len(self.live)


class _Held:
    def __init__(self, live, key):
        self.live, self.key = live, key

    async def __aenter__(self):
        e = self.live.setdefault(self.key, [asyncio.Lock(), 0])
        e[1] += 1
        try:
            await e[0].acquire()
        except BaseException:
            self._leave(e)
            raise

    async def __aexit__(self, *exc):
        e = self.live[self.key]
        e[0].release()
        self._leave(e)

    def _leave(self, e):
        e[1] -= 1
        if not e[1]:
            self.live.pop(self.key, None)


class _Trip:
    """What aiohttp tells us about one request while it is on its way."""
    __slots__ = ("site", "left", "reused")

    def __init__(self, site):
        self.site, self.left, self.reused = site, None, False


class Fetcher:
    """`resolver` exists for the test suite, which sends made-up hosts to 127.0.0.1. No command, file or environment
    variable reaches it (tests/test_rules.py checks that)."""

    def __init__(self, run, parallel=STEPS[0], ledger=None, resolver=None, timeout=TIMEOUT, max_body=MAX_BODY, skip_types=SKIP_TYPES):
        self.run, self.ledger = run, ledger or Ledger(run)
        self.permits = Permits(parallel)
        self.resolver = resolver or GuardedResolver()
        self.timeout, self.max_body, self.skip_types, self.soft_wait = timeout, max_body, skip_types, SOFT_WAIT
        self._locks, self._robots, self._robots_locks, self._session = Locks(), OrderedDict(), Locks(), None
        self._naps, self.stopping = set(), False
        self.line, self.on_line, self._mending = Line(), None, None          # on_line(text): the crawl writes it into its log
        self.stats = {"requests": 0, "bytes": 0, "timeouts": 0}

    async def __aenter__(self):
        trace = aiohttp.TraceConfig()
        trace.on_request_headers_sent.append(self._on_sent)
        trace.on_connection_reuseconn.append(self._on_reuse)
        self._session = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(resolver=self.resolver, limit=0, ttl_dns_cache=900, keepalive_timeout=8, socket_factory=self._socket),
            cookie_jar=aiohttp.DummyCookieJar(), trust_env=False, auto_decompress=False, trace_configs=[trace],
            headers={"User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "gzip, deflate"},
            timeout=aiohttp.ClientTimeout(total=self.timeout, sock_connect=20, sock_read=25),
            max_line_size=32768, max_field_size=32768)
        self._session._retry_connection = False          # aiohttp would silently send a request twice in the same second
        return self

    async def __aexit__(self, *exc):
        if self._mending:
            self._mending.cancel()
        await self._session.close()
        await self.resolver.close()

    def _socket(self, info):
        """Last look at the address, on the socket itself: no spelling of a host name gets around this one."""
        getattr(self.resolver, "check", check_ip)(info[4][0].split("%")[0])
        return socket.socket(info[0], info[1], info[2])

    async def _on_sent(self, _session, ctx, _params):
        ctx.trace_request_ctx.left = time.perf_counter()                     # aiohttp writes the bytes right after this: no slow work here

    async def _on_reuse(self, _session, ctx, _params):
        ctx.trace_request_ctx.reused = True

    # --- waiting and stopping ------------------------------------------------------------------------------------
    def stop(self):
        """Requests on their way may finish; nothing new is sent. Waiting calls return outcome "refused:stopped"."""
        self.stopping = True
        for w in self._naps:
            if not w.done():
                w.set_result(None)
        self.permits.turn_away("stopped")
        self.line.up.set()

    def _go_on(self, site, url=None):
        if self.stopping:
            raise Refused("stopped")
        if self.ledger.parked(site):
            raise Refused("parked", site)
        why = url and self.ledger.refused_before(url)
        if why:
            raise Refused(why, "refused earlier in this run")

    async def _nap(self, secs):
        if secs <= 0 or self.stopping:
            return
        loop = asyncio.get_running_loop()
        w = loop.create_future()
        timer = loop.call_later(secs, lambda: w.done() or w.set_result(None))
        self._naps.add(w)
        try:
            await w
        finally:
            timer.cancel()
            self._naps.discard(w)

    async def _mend(self):
        """Too many first contacts timed out. Hold everything, wait for our own line, go on with half the parallel."""
        n, bad = len(self.line.recent), sum(self.line.recent.values())
        self.line.up.clear()
        self.line.pauses += 1
        try:
            if self.on_line:
                self.on_line(f"line check: {bad} of the last {n} first contacts timed out, sending paused")
            secs, back = await self.line.wait_until_good()
            self.permits.limit = max(3, self.permits.limit // 2)
            if self.on_line:
                self.on_line(f"line {'good' if back else 'still bad, trying anyway'} after {secs:.0f}s, on with parallel {self.permits.limit}")
        finally:
            self.line.recent.clear()
            self.line.up.set()

    # ------------------------------------------------------------------------------------------------------------
    async def get(self, url, kind="page", method="GET", json=None, data=None, headers=None, max_body=None):
        bad = [h for h in headers or () if BANNED_HEADERS.match(h)]
        if bad:
            raise ValueError(f"headers the engine never sends: {bad}")
        r = Reply(url=url, at=time.time())
        cur = url
        try:
            cur = wire_url(url)
            for hop in range(8):
                if hop == 7:
                    raise Refused("too_many_redirects")
                check_url(cur)
                rules, delay = await self._robots_for(cur)
                if not allowed(rules, cur):
                    raise Refused("robots")
                nxt = await self._one(cur, kind if hop == 0 else "redirect", delay, method, json, data, headers, r,
                                      max_body or self.max_body)
                if nxt is None:
                    return r
                r.hops.append(cur)
                nxt, before = wire_url(nxt), method
                method = "GET" if r.status in (301, 302, 303) else method
                if nxt in r.hops and method == before:                      # we carry no cookies: a circle stays a circle
                    raise Refused("redirect_loop")
                if site_of(host_of(nxt)) != site_of(host_of(cur)):
                    headers = None
                cur, json, data = nxt, None, None
        except Refused as e:
            r.outcome, r.soft, r.final_url = "refused:" + e.why, e.soft, cur
            if e.why != "stopped":
                self.ledger.refuse(site_of(host_of(cur)), ascii(cur)[1:-1], e.why)
        return r

    # ------------------------------------------------------------------------------------------------------------
    async def _one(self, url, kind, delay, method, json, data, headers, r, max_body):
        """Exactly one request. Fills `r`; returns the redirect target or None."""
        site = site_of(check_url(url))
        repeat = method in ("GET", "HEAD")
        async with self._locks(site):                                       # one in flight per site
            while True:
                self._go_on(site, url)
                pause = self.ledger.ready_in(site, delay)
                if pause > LONGEST_DELAY + 1:                                # Crawl-delay read on another origin of this site, or in another run
                    raise Refused("crawl_delay", f"{pause:.0f} s to wait")
                await self._nap(pause)
                await self.line.up.wait()
                wait = 0.0
                async with self.permits:
                    self._go_on(site, url)
                    if self.line.up.is_set():
                        rid, wait = self.ledger.start(site, url, kind, delay, self.timeout, self.permits.limit)
                        if rid is not None:
                            target = await self._send(rid, site, url, kind, delay, method, json, data, headers, r, max_body, repeat)
                            if target is not _AGAIN:
                                return target
                            repeat, wait = False, 0.0
                await self._nap(wait)

    async def _send(self, rid, site, url, kind, delay, method, json, data, headers, r, max_body, repeat):
        status, body, err, target, trunc, hdr, wire = None, b"", None, None, False, {}, 0
        trip, skipped = _Trip(site), False
        try:
            async with self._session.request(method, URL(url, encoded=True), json=json, data=data, headers=headers, allow_redirects=False,
                                             trace_request_ctx=trip) as resp:
                status = resp.status
                if status in PARK_NOW:                                        # the status is the refusal, whatever becomes of the page behind it
                    self.ledger.park(site, f"http_{status}", url)
                hdr = {k.lower(): v for k, v in resp.headers.items() if k.lower() != "set-cookie"}
                loc = hdr.get("location")
                if status in REDIRECT and loc:
                    target = _join(url, loc.strip())
                elif status == 200 and self.skip_types and hdr.get("content-type", "").lower().startswith(self.skip_types) and kind not in ("file", "range", "robots"):
                    skipped = True
                    resp.close()                                              # a video or a zip: read the label, not the parcel
                else:
                    chunks, n, unpack = [], 0, Unpack(hdr.get("content-encoding", ""))
                    async for c in resp.content.iter_chunked(65536):
                        wire += len(c)
                        chunks.append(unpack.feed(c, max_body + 1 - n))
                        n += len(chunks[-1])
                        if n > max_body or wire > max_body + 65536:
                            trunc = True
                            break
                    body = b"".join(chunks)[:max_body]
                    trunc = trunc or unpack.cut
            if not skipped:                                                   # written down before the site is given free: a kill in between forgets nothing
                self._judge(site, url, status, hdr, body, r)
        except Refused as e:
            err = "refused:" + e.why
            raise
        except aiohttp.ClientConnectorDNSError as e:
            err = "dead_dns" if isinstance(e.os_error, DNSDead) else "dns_timeout"
        except (DNSDead, DNSTimeout) as e:
            err = "dead_dns" if isinstance(e, DNSDead) else "dns_timeout"
        except (aiohttp.ClientSSLError, aiohttp.ClientConnectorCertificateError):
            err = "tls"
        except (asyncio.TimeoutError, aiohttp.ServerTimeoutError):
            err = "timeout"
        except asyncio.CancelledError:
            err = "cancelled"
            raise
        except sqlite3.Error:                                                 # our own disk or ledger, not the site
            err = "ledger"
            raise
        except Exception as e:                                                # noqa: BLE001  whatever a broken server makes the parser say
            o = getattr(e, "os_error", None) or e
            err = "timeout" if {getattr(o, "errno", None), getattr(o, "winerror", None)} & LINE_ERRORS else "conn:" + type(e).__name__
            if repeat and trip.reused and status is None and isinstance(e, (aiohttp.ServerDisconnectedError, aiohttp.ClientOSError)):
                err = "stale_connection"                                      # closed while it was idle: ask once more, at the normal pace
        finally:
            self.stats["requests"] += 1
            self.stats["bytes"] += wire
            self.stats["timeouts"] += err == "timeout"
            self.ledger.end(rid, site, status, len(body), err, None if trip.left is None else time.perf_counter() - trip.left)
        if err == "stale_connection":
            return _AGAIN
        no = err is not None and (status in PARK_NOW or status in DROP_URL)     # refused, then the line broke: refused
        soft = err in ("timeout", "dns_timeout") and not no
        if self.line.note(site, soft) and not self.stopping:
            self._mending = asyncio.create_task(self._mend())
            self.line.up.clear()
        r.status, r.headers, r.body, r.truncated, r.final_url, r.at, r.soft = status, hdr, body, trunc, url, time.time(), soft
        if no:
            self._judge(site, url, status, hdr, body, r)
        elif err or skipped:
            r.outcome = err or "skipped_type"
            return None
        return None if r.outcome.startswith("refused") else target

    def _judge(self, site, url, status, hdr, body, r):
        """Refusal rules. 429, 503 or a challenge page parks the site now; 401/403 drops the URL, twice parks it."""
        ch = challenge(body, status, hdr)
        if status in PARK_NOW:
            self.ledger.park(site, f"http_{status}", url)
            r.outcome = f"refused:http_{status}"
        elif ch:
            self.ledger.park(site, "challenge:" + ch, url)
            r.outcome = "refused:challenge"
        elif status in DROP_URL:
            self.ledger.drop(site, url, status)
            self.ledger.strike(site, url)
            r.outcome = f"refused:http_{status}"
        else:
            if status < 500:
                self.ledger.clear_strikes(site)
            r.outcome = "ok" if status == 200 or (status == 206 and "content-range" in hdr) else ("redirect" if status in REDIRECT else "http_error")

    # ------------------------------------------------------------------------------------------------------------
    @staticmethod
    def _origin(url):
        u = urllib.parse.urlsplit(wire_url(url))
        return f"{u.scheme}://{u.netloc.lower()}"

    async def _robots_for(self, url):
        """(rules, crawl delay) for this URL's origin, or Refused. Follows up to 5 robots.txt redirects (RFC 9309)."""
        origin = self._origin(url)
        self._go_on(site_of(host_of(url)))
        got = self._robots.get(origin)
        if got is None:
            async with self._robots_locks(origin):
                got = self._robots.get(origin)
                if got is None:
                    got = self.ledger.robots_get(origin)
                    if got is None:
                        n, ago, why = self.ledger.robots_silent(origin)
                        if n and ago < self.soft_wait:
                            raise Refused(why, "its robots.txt did not arrive a moment ago", soft=True)
                        got = await self._load_robots(origin, n)
                    site = site_of(host_of(url))
                    slow = max(got[2], AFTER_429 if self.ledger.was_too_fast(site) else 0)
                    if slow:
                        self.ledger.slower(site, slow)
                    got = self._robots[origin] = (got[0], Rules(got[1]), got[2], got[3])
                    while len(self._robots) > 2_000:                        # the ledger keeps them all
                        self._robots.popitem(last=False)
        else:
            self._robots.move_to_end(origin)
        state, rules, delay, _ = got
        if state != "ok":
            raise Refused(state)
        if delay > LONGEST_DELAY:
            raise Refused("crawl_delay", f"{delay:.0f} s between requests")
        return rules, delay

    async def _load_robots(self, origin, silent=0):
        cur, r, seen, gave = origin + "/robots.txt", Reply(url=origin), set(), []
        rules, delay, maps, state = [], 0.0, [], "robots_unreachable"
        try:
            for _ in range(6):
                check_url(cur)
                seen.add(cur)
                here = self._origin(cur)
                if here != origin and cur == here + "/robots.txt":           # the file of another origin, maybe known already
                    if self.ledger.robots_get(here):
                        self.ledger.robots_copy(here, origin)
                        return self.ledger.robots_get(origin)
                    gave.append(here)
                nxt = await self._one(cur, "robots", 0.0, "GET", None, None, None, r, 600 * 1024)
                cur = wire_url(nxt) if nxt else None
                if cur is None or cur in seen:
                    break
            if cur:
                r.status, r.outcome = 404, "http_error"                      # endless redirects = "unavailable" = allow (RFC 9309 2.3.1.2)
                gave = []
        except Refused as e:
            if e.why == "stopped":
                raise
            if self.ledger.refused_before(cur) == e.why:                     # this file answered 401/403 before: the same answer, not asked again
                r.status, r.outcome, r.soft, r.truncated = int(e.why[5:]), "refused:" + e.why, False, False
            else:
                state, r.status, r.outcome, r.soft = e.why if e.why in ("private_address", "crawl_delay") else "robots_closed", None, "refused", False
                gave = []
        s = r.status
        if r.soft:                                                           # silence: closed until it answers, asked again later
            state, n = ("dns_timeout" if r.outcome == "dns_timeout" else state), silent + 1
            last = n >= (3 if self.line.doubtful else 2)                     # one second chance; two when our own line is bad
            self.ledger.robots_put(origin, state if last else f"silent:{n}:{state}", s, [], 0.0, [])
            if not last:
                raise Refused(state, "its robots.txt did not arrive", soft=True)
            return state, [], 0.0, []
        if s is None or r.outcome in ("tls", "dead_dns") or r.outcome.startswith("conn:") or (r.truncated and len(r.body) < ROBOTS_CAP):
            state = "dead_dns" if r.outcome == "dead_dns" else state         # half a robots.txt is no robots.txt
        elif r.outcome == "refused:challenge" or s == 429 or s >= 500:
            state = "robots_closed"
        else:
            state = "ok"                                                     # any other 4xx: no rules published
            if s == 200:
                rules, delay, maps = parse_robots(decode(r.body, "charset=utf-8"))
        self.ledger.robots_put(origin, state, s, rules, delay, maps)
        for other in gave:                                                   # whoever sent us on or answered: nobody is asked twice for one file
            self.ledger.robots_copy(origin, other)
        return state, rules, delay, maps

    async def sitemaps(self, url):
        """Sitemap addresses named in this origin's robots.txt."""
        await self._robots_for(url)
        return self._robots[self._origin(url)][3]
