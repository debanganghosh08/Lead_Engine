"""Check 10, in process: the app object is called directly (ASGI), no socket, no request to the running app. Export files go to cache/tmp/rules.
   $PY -I -X utf8 evidence/rules/app_probe.py"""
import asyncio, urllib.parse
from pathlib import Path
from lead_engine.app import server
server.EXPORTS = Path("cache/tmp/rules/exports"); server.subprocess.Popen = None          # nothing can be started from here

async def ask(method, path, host="127.0.0.1:8799", headers=(), body=b""):
    raw, _, q = path.partition("?"); out = {"body": b""}
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http", "path": urllib.parse.unquote(raw), "raw_path": raw.encode(), "query_string": q.encode(),
             "root_path": "", "headers": [(b"host", host.encode())] + [(k.encode(), v.encode()) for k, v in headers], "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8799)}
    sent = False
    async def rx():
        nonlocal sent
        if sent: await asyncio.sleep(3600)
        sent = True; return {"type": "http.request", "body": body, "more_body": False}
    async def tx(m):
        if m["type"] == "http.response.start": out["status"], out["h"] = m["status"], {k.decode(): v.decode() for k, v in m["headers"]}
        else: out["body"] += m.get("body", b"")
    try: await asyncio.wait_for(server.app(scope, rx, tx), 20)
    except Exception as e: out.setdefault("status", type(e).__name__)
    return out

async def main():
    J = ("content-type", "application/json"); X = ("x-lead-engine", "1"); EV = ("origin", "http://evil.example")
    for name, a in {
        "home": ("GET", "/"), "other Host (DNS rebinding)": ("GET", "/api/runs", "evil.example:8799"), "Host 127.0.0.1.evil.example": ("GET", "/api/runs", "127.0.0.1.evil.example"),
        "GET from another site's page": ("GET", "/api/runs", "127.0.0.1:8799", [EV]), "POST start without the header": ("POST", "/api/runs", "127.0.0.1:8799", [EV, ("content-type", "text/plain")], b"{}"),
        "preflight from another site": ("OPTIONS", "/api/runs", "127.0.0.1:8799", [EV, ("access-control-request-method", "POST"), ("access-control-request-headers", "x-lead-engine")]),
        "POST with header AND foreign Origin": ("POST", "/api/runs", "127.0.0.1:8799", [EV, J, X], b'{"mode":"nope"}'),
        "run name ../": ("GET", "/api/runs/..%2f..%2fdata/export.csv"), "run name ..": ("GET", "/api/runs/../export.csv"), "run name ..\\": ("GET", "/api/runs/..%5C..%5Cdata/export.csv"), "run name C:": ("GET", "/api/runs/c%3A/export.csv"),
        "static ../": ("GET", "/static/..%2fserver.py"), "static ..\\": ("GET", "/static/..%5Cserver.py"), "ext trick": ("GET", "/api/runs/big-1/export.py"), "ext ../": ("GET", "/api/runs/big-1/export.csv%2f..%2fx")}.items():
        r = await ask(*a); print(f"{name:38} {r['status']} allow-origin={(r.get('h') or {}).get('access-control-allow-origin')} {r['body'][:70]!r}")
    r = await ask("GET", "/"); print("security headers:", {k: v for k, v in r["h"].items() if k not in ("etag", "last-modified", "content-length")})
asyncio.run(main())
