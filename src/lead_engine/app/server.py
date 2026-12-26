"""The local app. Listens on 127.0.0.1 only. Runs are separate processes, so closing the page never stops a crawl."""
import json
import re
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import psutil
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from ..config import EXPORTS, HOME, RUNS
from .export import COLUMNS, flat, suppressed, tidy, write_rows
from .registry import alive, read as info, register
from .understand import understand

STATIC = Path(__file__).parent / "static"
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
MODES = {"find": "find", "grow": "grow", "jobs": "jobs", "page": "page"}


@app.middleware("http")
async def local_only(req: Request, call_next):
    """Another website open in the browser must not be able to drive this app."""
    host = (req.headers.get("host") or "").rsplit(":", 1)[0]
    if host not in ("127.0.0.1", "localhost"):
        return JSONResponse({"detail": "This app answers only on 127.0.0.1"}, 403)
    if req.method == "POST" and req.headers.get("x-lead-engine") != "1":
        return JSONResponse({"detail": "Request did not come from the app"}, 403)
    r = await call_next(req)
    r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    r.headers["X-Content-Type-Options"], r.headers["Referrer-Policy"], r.headers["Cache-Control"] = "nosniff", "no-referrer", "no-store"
    return r


def run_dir(rid):
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,79}", rid):
        raise HTTPException(404, "No such run")
    d = RUNS / rid
    if not d.is_dir():
        raise HTTPException(404, "No such run")
    return d


def db(path):
    c = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=5)
    c.row_factory = sqlite3.Row
    return c


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html", media_type="text/html")


@app.get("/static/{name}")
def static(name: str):
    if name not in {f.name for f in STATIC.iterdir()}:
        raise HTTPException(404)
    return FileResponse(STATIC / name)


@app.post("/api/understand")
async def api_understand(req: Request):
    from ..bulk.select import niche_rules
    u = understand((await req.json()).get("text", ""))
    if u["mode"] == "find" and u["niche"]:
        u["how"] = niche_rules(u["niche"])[2]
    return u


@app.post("/api/runs")
async def start(req: Request):
    b = await req.json()
    mode, niche, city, url = b.get("mode"), (b.get("niche") or "").strip()[:80], (b.get("city") or "").strip()[:60], (b.get("url") or "").strip()[:1000]
    limit = max(1, min(int(b.get("limit") or 100), 5000))
    if mode not in MODES:
        raise HTTPException(400, "Unknown kind of run")
    if mode == "find" and not niche:
        raise HTTPException(400, "Which kind of company? For example: dentist")
    if mode != "find" and not re.match(r"https?://[^\s/]+\.[^\s/]+", url):
        raise HTTPException(400, "This needs a web address that starts with https://")
    if any(x.startswith("-") for x in (niche, city, url)):
        raise HTTPException(400, "Start with a letter or a number")
    rid = re.sub(r"[^a-z0-9]+", "-", f"{mode} {niche} {city} {url.split('//')[-1] if url else ''}".lower()).strip("-")[:50] + time.strftime("-%m%d-%H%M%S")
    d = RUNS / rid
    d.mkdir(parents=True)
    exe = [sys.executable, "-I", "-X", "utf8", "-m", "lead_engine", MODES[mode]]
    if mode == "find":
        args = [niche] + ([city] if city else []) + ["--limit", str(limit), "--run", rid]
    elif mode == "grow":
        args = [url, "--niche", niche, "--place", city, "--max-companies", str(limit), "--run", rid]
    else:
        args = [url, "--run", rid]
    log = open(d / "log.txt", "w", encoding="utf-8")
    p = subprocess.Popen(exe + args, stdout=log, stderr=subprocess.STDOUT, cwd=str(HOME), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    register(rid, mode, niche, city, url, limit, p.pid)
    return {"id": rid}


@app.post("/api/runs/{rid}/stop")
def stop(rid: str):
    i = info(run_dir(rid))
    if i and alive(i):
        me = psutil.Process(i["pid"])
        for c in me.children(recursive=True) + [me]:
            try:
                c.terminate()
            except psutil.Error:
                pass
    return {"ok": True}


@app.get("/api/runs")
def runs():
    out = []
    for d in RUNS.iterdir():
        i = info(d)
        if i:
            out.append({k: i.get(k) for k in ("id", "mode", "niche", "city", "url", "at")} | {"running": alive(i)})
    return sorted(out, key=lambda x: -x["at"])[:40]


def lead_rows(d):
    if not (d / "crawl.sqlite").exists():
        return []
    c = db(d / "crawl.sqlite")
    try:
        return [json.loads(r[0]) for r in c.execute("SELECT data FROM lead ORDER BY rowid")]
    except sqlite3.Error:
        return []
    finally:
        c.close()


def recs(rid):
    d = run_dir(rid)
    i = info(d) or {"mode": "find"}
    if i["mode"] == "grow":
        from ..graph import api as g
        return g.records(rid)
    return lead_rows(d)


@app.get("/api/runs/{rid}")
def state(rid: str):
    d = run_dir(rid)
    i = info(d) or {"id": rid, "mode": "find", "at": d.stat().st_mtime}
    on = alive(i)
    out = {**{k: i.get(k) for k in ("id", "mode", "niche", "city", "url", "limit", "at")}, "running": on, "counts": {}, "pages": 0, "requests": 0, "sites": 0, "waiting": 0,
           "curve": [], "nodes": [], "steps": [], "stop_reason": None, "log": ""}
    if (d / "log.txt").exists():
        out["log"] = (d / "log.txt").read_text(encoding="utf-8", errors="replace")[-3000:]
    if i["mode"] in ("jobs", "page"):
        f = d / "result.json"
        if f.exists():
            r = json.loads(f.read_text(encoding="utf-8"))
            out |= {k: r.get(k) for k in ("columns", "method", "title", "notes")} | {"rows_total": len(r.get("rows") or [])}
        return out
    if i["mode"] == "grow":
        from ..graph import api as g
        try:
            return out | g.snapshot(rid)
        except (sqlite3.Error, FileNotFoundError):
            return out
    if not (d / "crawl.sqlite").exists():
        return out
    c = db(d / "crawl.sqlite")
    try:
        out["pages"], out["requests"] = c.execute("SELECT count(*) FROM page").fetchone()[0], c.execute("SELECT count(*) FROM url WHERE state='done'").fetchone()[0]
        out["sites"], out["waiting"] = c.execute("SELECT count(*) FROM company").fetchone()[0], c.execute("SELECT count(*) FROM url WHERE state='queued'").fetchone()[0]
        out["steps"] = [dict(r) for r in c.execute("SELECT at, parallel, pages, requests, cpu, rss_gb, kbps FROM step ORDER BY rowid DESC LIMIT 40")][::-1]
        done = {}
        for r in c.execute("SELECT key, level, at, json_extract(data,'$.name') n, json_extract(data,'$.city') city, json_extract(data,'$.score') s, rowid FROM lead"):
            done[r["key"]] = r
        out["counts"] = {k: sum(r["level"] == k for r in done.values()) for k in ("L0", "L1", "L2", "L3")}
        nodes, areas = [{"id": "@", "p": None, "l": " in ".join(x for x in (i.get("niche"), i.get("city")) if x) or rid, "k": "seed"}], {}
        for r in c.execute("SELECT key, json_extract(l0,'$.name') n, json_extract(l0,'$.city') city, json_extract(l0,'$.postcode') pc FROM company LIMIT 1500"):
            a = (r["city"] or "elsewhere").strip().title()
            a = f"{a} {r['pc']}" if r["pc"] and i.get("city") else a
            if a not in areas:
                areas[a] = f"a:{a}"
                nodes.append({"id": f"a:{a}", "p": "@", "l": a, "k": "area"})
            q = done.get(r["key"])
            nodes.append({"id": r["key"], "p": areas[a], "l": r["n"], "k": "company", "v": q["level"] if q else None})
        out["nodes"] = nodes
        got = sorted((r["at"], r["level"]) for r in done.values())
        n = 0
        for j, (at, lv) in enumerate(got):
            n += lv in ("L2", "L3")
            if j % max(1, len(got) // 60) == 0 or j == len(got) - 1:
                out["curve"].append([round(at - i["at"]), j + 1, n])
        m = c.execute("SELECT v FROM meta WHERE k='last_stop'").fetchone()
        out["stop_reason"] = json.loads(m[0])[1] if m else None
    except sqlite3.Error:
        pass
    finally:
        c.close()
    return out


def chosen(rid, q="", level="", phone=False, email=False, mobiles=True, city="", people=False):
    block, need, out = suppressed(), {"": 0, "L0": 0, "L1": 1, "L2": 2, "L3": 3}.get(level, 0), []
    q, city = q.lower().strip(), city.lower().strip()
    for r in recs(rid):
        if int(r["level"][1]) < need:
            continue
        x = flat(r, mobiles, people, block)
        if not x or (phone and not x["phone"]) or (email and not x["email"]) or (city and city not in f"{x['city']} {x['address']}".lower()):
            continue
        if q and q not in " ".join(str(x.get(k) or "") for k in ("name", "website", "category", "address", "city", "email", "phone", "about")).lower():
            continue
        out.append(x)
    out.sort(key=lambda x: (-int(x["level"][1]), -(x["score"] or 0), x["name"] or ""))
    return out


def plain_rows(rid):
    f = run_dir(rid) / "result.json"
    r = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"rows": [], "columns": []}
    return tidy(r["rows"]), r.get("columns") or (list(r["rows"][0]) if r["rows"] else [])


@app.get("/api/runs/{rid}/rows")
def rows(rid: str, q: str = "", level: str = "", phone: bool = False, email: bool = False, mobiles: bool = True, city: str = "", offset: int = 0, n: int = 100):
    if (info(run_dir(rid)) or {}).get("mode") in ("jobs", "page"):
        rs, cols = plain_rows(rid)
        rs = [r for r in rs if not q or q.lower() in json.dumps(r, ensure_ascii=False).lower()]
        return {"total": len(rs), "columns": cols, "rows": rs[offset:offset + min(n, 500)]}
    rs = chosen(rid, q, level, phone, email, mobiles, city)
    return {"total": len(rs), "columns": COLUMNS, "rows": rs[offset:offset + min(n, 500)]}


@app.get("/api/runs/{rid}/export.{ext}")
def export(rid: str, ext: str, q: str = "", level: str = "", phone: bool = False, email: bool = False, mobiles: bool = True, city: str = ""):
    if ext not in ("csv", "xlsx", "json", "txt", "parquet"):
        raise HTTPException(404)
    if (info(run_dir(rid)) or {}).get("mode") in ("jobs", "page"):
        rs, cols = plain_rows(rid)
    else:
        rs, cols = chosen(rid, q, level, phone, email, mobiles, city), COLUMNS
    files, _ = write_rows(rs, rid, cols, (ext,), out=EXPORTS / "app", title=rid)
    return FileResponse(files[ext], filename=files[ext].name)


def serve(port=8799, browser=True):
    url = f"http://127.0.0.1:{port}/"
    print(f"Lead engine is open at {url}   (Ctrl+C closes it; runs already started go on)", flush=True)
    if browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
