import argparse
import asyncio
import re
import time

from .app.registry import register


def slug(*p):
    return re.sub(r"[^a-z0-9]+", "-", " ".join(x for x in p if x).lower()).strip("-")[:60]


def _scorer(info, city):
    from .bulk.select import ALIASES
    from .match.score import score
    names = ALIASES.get((city or "").lower(), [(city or "").lower()])
    return lambda r: score(r, info["category_rule"], info["name_rule"], city, names)


LEVELS = "L0 open data only; L1 website is live and theirs; L2 phone or business email read there; L3 also fits the request"


def cmd_find(a):
    from .app.export import write
    from .bulk.select import pick
    from .extract.enrich import leads
    from .frontier.visit import visit
    t0 = time.time()
    companies, info = pick(a.niche, a.city, a.country, a.limit)
    print(f"Understood: {info['understood']}. {info['places_matched']} places match, {info['companies']} companies among them have their own website; visiting {len(companies)}.", flush=True)
    if not companies:
        print("Nothing to visit. Try another word for the niche, or load this area first: python -m lead_engine load --help")
        return 1
    run = a.run or slug("find", a.niche, a.city) + time.strftime("-%m%d-%H%M")
    register(run, "find", a.niche, a.city, limit=a.limit)
    asyncio.run(visit(run, companies, minutes=a.minutes, per_site=a.pages, scorer=_scorer(info, a.city), say=lambda s: print(s, flush=True)))
    recs = sorted(leads(run), key=lambda r: -(r.get("score") or 0))
    files, n = write(recs, run, mobiles=not a.no_mobiles, title=f"{a.niche} in {a.city or a.country}",
                     extra=[("Made", time.strftime("%Y-%m-%d %H:%M")), ("Levels", LEVELS),
                            ("Sources", "Overture Maps places (see licence column) and each company's own website")])
    lv = {k: sum(r["level"] == k for r in recs) for k in ("L0", "L1", "L2", "L3")}
    print(f"\n{n} companies in {time.time() - t0:.0f}s. " + ", ".join(f"{k}: {v}" for k, v in lv.items()) + f"\n({LEVELS})")
    for k, p in files.items():
        print(f"  {k:8} {p}")
    return 0


def cmd_load(a):
    from .bulk import overture
    box = [float(x) for x in a.bbox.split(",")] if a.bbox else overture.INDIA
    asyncio.run(overture.load(bbox=box, only_files={12, 14} if not a.bbox else None, limit=a.blocks, minutes=a.minutes))


def _result(run, columns, rows, method, title, notes=""):
    """jobs and page runs leave one result.json; the app and the exporter read it."""
    import json

    from .app.export import write_rows
    from .config import RUNS
    d = RUNS / run
    d.mkdir(parents=True, exist_ok=True)
    (d / "result.json").write_text(json.dumps({"columns": columns, "rows": rows, "method": method, "title": title, "notes": notes}, ensure_ascii=False, default=str), encoding="utf-8")
    if not rows:
        return
    files, n = write_rows(rows, run, columns, ("csv", "xlsx", "json", "txt", "parquet"), title=title)
    print(f"{n} rows, read by: {method}")
    for k, p in files.items():
        print(f"  {k:8} {p}")


def cmd_jobs(a):
    from .jobs.api import jobs_for
    run = a.run or slug("jobs", a.url.split("//")[-1]) + time.strftime("-%m%d-%H%M")
    register(run, "jobs", url=a.url)
    r = asyncio.run(jobs_for(a.url, run=run, say=lambda s: print(s, flush=True)))
    _result(run, r["columns"], r["rows"], r["method"], r["title"], r.get("notes", ""))
    if not r["rows"]:
        print(r.get("notes") or "No open jobs were found.")


def cmd_page(a):
    from .adapters import spec as S
    if S.find(a.url):
        a.name, a.again, a.pages = None, False, 20
        return cmd_adapt(a)
    from .extract.ladder import read_url
    run = a.run or slug("page", a.url.split("//")[-1]) + time.strftime("-%m%d-%H%M")
    register(run, "page", url=a.url)
    r = asyncio.run(read_url(a.url, run=run, say=lambda s: print(s, flush=True)))
    _result(run, r["columns"], r["rows"], r["method"], r["title"], r.get("notes", ""))
    if not r["rows"]:
        print(r.get("notes") or "No rows were found on this page.")


def cmd_adapt(a):
    """First time: learn with the installed Chrome. Every later time: plain requests from the saved adapter."""
    from .adapters import spec as S
    from .adapters.learn import learn
    from .fetch.client import Fetcher
    run = a.run or slug("adapt", a.url.split("//")[-1]) + time.strftime("-%m%d-%H%M")
    register(run, "page", url=a.url)

    async def go():
        async with Fetcher(run, parallel=6) as f:
            sp, t0 = None if a.again else S.find(a.url), time.time()
            if sp:
                print(f"Adapter '{sp['name']}' (made {sp['made']}) knows this page. No browser needed.", flush=True)
            else:
                sp, note = await learn(a.url, a.name, run, say=lambda s: print(s, flush=True), fetcher=f)
                if not sp:
                    print(note)
                    return None, [], note
            rows, _, why = await S.run(sp, f, a.pages, say=lambda s: print(s, flush=True))
            note = f"{len(rows)} rows in {time.time() - t0:.0f}s, stopped: {why}"
            print(note, flush=True)
            return sp, rows, note
    sp, rows, note = asyncio.run(go())
    _result(run, ([*sp["fields"], "source_url", "read_at"] if sp else []), rows, "site adapter, no browser", (sp or {}).get("name") or a.url, note)
    return 0 if rows else 1


def cmd_grow(a):
    from .app.export import write
    from .graph.api import grow, records
    run = a.run or slug("grow", a.niche, a.place) + time.strftime("-%m%d-%H%M")
    register(run, "grow", a.niche, a.place, a.url, a.max_companies)
    asyncio.run(grow([a.url], niche=a.niche, place=a.place, run=run, max_companies=a.max_companies, max_requests=a.max_requests, minutes=a.minutes, say=lambda s: print(s, flush=True)))
    files, n = write(records(run), run, mobiles=not a.no_mobiles, title=f"{a.niche or 'companies'} grown from {a.url}", extra=[("Levels", LEVELS), ("Seed", a.url)])
    print(f"{n} companies")
    for k, p in files.items():
        print(f"  {k:8} {p}")


def cmd_match(a):
    """The same place in two open datasets -> one row, with the proof kept. Then one row per company."""
    from .match.run import run
    from .match.companies import companies
    run(a.plants, a.seed)
    companies()


def cmd_app(a):
    from .app.server import serve
    serve(a.port, not a.no_browser)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lead_engine", description="Public web sources -> clean, dated, sourced records.")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("find", help="niche + city -> companies with website, phone and role email")
    p.add_argument("niche"); p.add_argument("city", nargs="?")
    p.add_argument("--limit", type=int, default=100, help="most companies to visit (default 100)")
    p.add_argument("--country", default="IN"); p.add_argument("--pages", type=int, default=5, help="pages per site")
    p.add_argument("--minutes", type=float); p.add_argument("--run", help="name of the run; use the same name to resume")
    p.add_argument("--no-mobiles", action="store_true", help="leave mobile numbers out of the files")
    p.set_defaults(fn=cmd_find)
    p = sub.add_parser("grow", help="one page that lists companies -> a growing graph of companies")
    p.add_argument("url"); p.add_argument("--niche", default=""); p.add_argument("--place", default="")
    p.add_argument("--max-companies", type=int, default=600); p.add_argument("--max-requests", type=int, default=6000)
    p.add_argument("--minutes", type=float); p.add_argument("--run")
    p.add_argument("--no-mobiles", action="store_true", help="leave mobile numbers out of the files")
    p.set_defaults(fn=cmd_grow)
    p = sub.add_parser("jobs", help="company website -> its live jobs, from the board it uses")
    p.add_argument("url"); p.add_argument("--run")
    p.set_defaults(fn=cmd_jobs)
    p = sub.add_parser("page", help="any page, feed, sheet or PDF -> the rows on it")
    p.add_argument("url"); p.add_argument("--run")
    p.set_defaults(fn=cmd_page)
    p = sub.add_parser("adapt", help="JavaScript page -> a small adapter that needs no browser next time")
    p.add_argument("url"); p.add_argument("--name"); p.add_argument("--run"); p.add_argument("--pages", type=int, default=20)
    p.add_argument("--again", action="store_true", help="learn the page again")
    p.set_defaults(fn=cmd_adapt)
    p = sub.add_parser("match", help="a million places from two open datasets -> the same place found, one row per company")
    p.add_argument("--plants", type=int, default=1000, help="copies with typing mistakes we hide in the data to test ourselves")
    p.add_argument("--seed", type=int, default=72026)
    p.set_defaults(fn=cmd_match)
    p = sub.add_parser("app", help="open the local app on 127.0.0.1")
    p.add_argument("--port", type=int, default=8799); p.add_argument("--no-browser", action="store_true")
    p.set_defaults(fn=cmd_app)
    p = sub.add_parser("load", help="read open place data for an area (default: India), resumable")
    p.add_argument("--bbox", help="west,south,east,north"); p.add_argument("--blocks", type=int); p.add_argument("--minutes", type=float)
    p.set_defaults(fn=cmd_load)
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 0
    return a.fn(a) or 0
