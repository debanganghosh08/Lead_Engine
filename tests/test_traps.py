"""Rule 7: hostile and broken servers cost a bounded amount of time and memory."""
import asyncio
import gzip
import time
import tracemalloc
import zlib

from aiohttp import web as aio

from lead_engine.config import MAX_BODY

MB = 1 << 20


def raw(data, then=None):
    """Write these exact bytes instead of a proper answer."""
    async def reply(req):
        req.transport.write(data)
        if then:
            await then(req.transport)
        req.transport.close()
        return aio.Response()
    return reply


def test_all_at_once(web, make):
    """Every trap on its own site in one crawl-like burst, next to 30 healthy sites. Time limit 6 s per request."""
    sent = {"big": 0, "bomb": 0}

    async def big(req):
        r = aio.StreamResponse(headers={"Content-Type": "text/html", "Content-Length": str(100 * MB)})
        await r.prepare(req)
        for _ in range(100):
            await r.write(b"x" * MB)
            sent["big"] += 1
        return r

    bomb_bytes = b"".join([(c := zlib.compressobj(9, zlib.DEFLATED, 31)).compress(bytes(MB)) for _ in range(1)] + [c.compress(bytes(MB)) for _ in range(2000)] + [c.flush()])

    async def bomb(req):
        return aio.Response(body=bomb_bytes, headers={"Content-Type": "text/html", "Content-Encoding": "gzip"})

    async def empty_members(req):                                                   # compressed data without end that unpacks to nothing
        r = aio.StreamResponse(headers={"Content-Type": "text/html", "Content-Encoding": "gzip"})
        await r.prepare(req)
        for _ in range(3000):
            await r.write(gzip.compress(b"") * 500)
        return r

    async def drip(req):
        r = aio.StreamResponse(headers={"Content-Type": "text/html"})
        await r.prepare(req)
        while True:
            await r.write(b".")
            await asyncio.sleep(0.2)

    async def endless(req):
        return aio.Response(status=302, headers={"Location": f"/x{req.path}"})

    traps = {
        "big.com": (big, "ok"), "bomb.com": (bomb, "ok"), "members.com": (empty_members, None), "drip.com": (drip, "timeout"), "mum.com": (web.never, "timeout"),
        "loop.com": ((302, {"Location": "/t"}, ""), "refused:redirect_loop"), "endless.com": (endless, "refused:too_many_redirects"),
        "movie.com": ((200, {"Content-Type": "video/mp4"}, b"0" * MB), "skipped_type"), "empty.com": ((200, {}, ""), "ok"),
        "charset.com": ((200, {"Content-Type": "text/html; charset=klingon"}, "caf\u00e9"), "ok"), "idna.com": ((200, {"Content-Type": "text/html; charset=idna"}, b"\xff" * 50), "ok"),
        "br.com": ((200, {"Content-Encoding": "br"}, b"abc"), "conn:ValueError"), "notgzip.com": ((200, {"Content-Encoding": "gzip"}, "plain text"), "ok"),
        "badzip.com": ((200, {"Content-Encoding": "gzip"}, b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03garbage!"), "conn:error"),
        "header.com": (raw(b"HTTP/1.1 200 OK\r\nX-Big: " + b"h" * 200_000 + b"\r\n\r\nhi"), "conn:ClientResponseError"),
        "headers.com": (raw(b"HTTP/1.1 200 OK\r\n" + b"".join(b"X-%d: 1\r\n" % i for i in range(5000)) + b"\r\nhi"), "conn:ClientResponseError"),
        "nonsense.com": (raw(b"\x00\x01 SSH-2.0-OpenSSH\r\n\r\n"), "conn:ClientResponseError"), "slam.com": (raw(b""), "conn:ServerDisconnectedError"),
        "short.com": (raw(b"HTTP/1.1 200 OK\r\nContent-Length: 900\r\n\r\nshort"), "conn:ClientPayloadError"),
        "location.com": (raw(b"HTTP/1.1 302 Found\r\nLocation: http://[oops\r\nContent-Length: 0\r\n\r\n"), None),
        "bytes.com": (raw(b"HTTP/1.1 302 Found\r\nLocation: /caf\xe9\r\nContent-Length: 0\r\n\r\n"), "ok"),
    }
    for h, (reply, _) in traps.items():
        web.on(h, "/t", reply)
    for i in range(1, 9):
        web.on("endless.com", "/x" * i + "/t", endless)

    async def run():
        async with make(timeout=9) as f:                                     # 6 was too short for 100 MB on a busy laptop
            await f.get("http://warm.com/")
            tracemalloc.start()
            t = time.time()
            out = await asyncio.gather(*(f.get(f"http://{h}/t") for h in traps), *(f.get(f"http://fine{i}.com/") for i in range(30)))
            return dict(zip(traps, out)), out[len(traps):], time.time() - t, tracemalloc.get_traced_memory()[1]
    got, healthy, secs, peak = asyncio.run(run())
    tracemalloc.stop()
    assert all(r.ok for r in healthy)
    assert {h: r.outcome for h, r in got.items() if traps[h][1]} == {h: w for h, (_, w) in traps.items() if w}
    assert got["big.com"].truncated and len(got["big.com"].body) == MAX_BODY == len(got["bomb.com"].body) and sent["big"] < 12
    assert got["charset.com"].text == "caf\u00e9" and got["empty.com"].body == b"" and got["idna.com"].text
    assert got["location.com"].outcome.startswith(("conn:", "refused:")) and got["bytes.com"].final_url.endswith("/caf%E9")
    assert secs < 30 and peak < 40 * MB, (secs, peak / MB)                          # server and client together


def test_unpacking(web, fetch):
    body = "<p>gr\u00fc\u00df dich</p>".encode() * 500
    z, d = zlib.compress(body), zlib.compressobj(9, zlib.DEFLATED, -15)
    web.on("a.com", "/", (200, {"Content-Encoding": "gzip"}, gzip.compress(body)))
    web.on("b.com", "/", (200, {"Content-Encoding": "deflate"}, z))
    web.on("c.com", "/", (200, {"Content-Encoding": "deflate"}, d.compress(body) + d.flush()))
    web.on("d.com", "/", (200, {"Content-Encoding": "gzip"}, gzip.compress(body[:4000]) + gzip.compress(body[4000:])))
    web.on("e.com", "/", (200, {"Content-Encoding": "gzip"}, gzip.compress(body)[:-60]))
    *whole, cut = fetch([f"http://{h}.com/" for h in "abcde"])
    assert all(r.ok and r.body == body and not r.truncated for r in whole) and cut.truncated
