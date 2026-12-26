"""python -m lead_engine.graph grow <seed url> --niche "..." --place "..."   |   show <run>   |   regrade <run>"""
import argparse
import asyncio
import re
import time

from .api import grow, summary


def show(run):
    s = summary(run)
    print(f"Run {run}\n  seed {', '.join(s['seeds'] or [])} | niche: {s['niche']} | place: {s['place']}")
    print(f"  {s['requests']} requests, {s['minutes']} minutes, {s['megabytes']} MB in the last session | stopped: {s['stop_reason']}")
    print(f"  new companies {s['levels_new']} | on the seed's own list (not counted) {s['levels_on_seed_list']} | same company under two addresses {s['duplicates']}")
    print("  hubs:")
    for h in s["hubs"]:
        if h["companies"] or h["state"] in ("open", "lists companies", "closed"):
            print(f"    {h['new_l3'] or 0:4} new L3, {h['visited'] or 0:4} read, {h['companies']:4} first found here | {h['site']:28} {(h['name'] or '')[:50]:50} | {h['state']}")
    print(f"    ({sum(h['state'] == 'not a hub' for h in s['hubs'])} more sites were tried and are not hubs)")
    print("  ways of searching:")
    for a in s["arms"][:40]:
        print(f"    {a['found']:5} new in {a['n']:6.0f} requests | {a['name']:45} | {a['state']} {a['why'] or ''}")
    print(f"  graph: {s['nodes']} {s['edges']}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lead_engine.graph")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("grow", help="one seed page or company -> a growing graph of companies")
    p.add_argument("seed", nargs="*", help="a page that lists companies, or a company's own address; leave out to start from niche + place")
    p.add_argument("--niche", default=""); p.add_argument("--place", default=""); p.add_argument("--run")
    p.add_argument("--max-companies", type=int); p.add_argument("--max-requests", type=int); p.add_argument("--minutes", type=float)
    p.add_argument("--parallel", type=int, default=12); p.add_argument("--max-parallel", type=int, default=25)
    p = sub.add_parser("show", help="what a run found, per hub"); p.add_argument("run")
    p = sub.add_parser("regrade", help="judge saved pages again with today's rules, without asking any site"); p.add_argument("run")
    a = ap.parse_args(argv)
    if a.cmd == "show":
        return show(a.run)
    if a.cmd == "regrade":
        from .regrade import regrade
        regrade(a.run)
        return show(a.run)
    run = a.run or re.sub(r"[^a-z0-9]+", "-", f"grow {a.niche} {a.place}".lower()).strip("-")[:50] + time.strftime("-%m%d-%H%M")
    print("Run", run, flush=True)
    asyncio.run(grow(a.seed, a.niche, a.place, run, a.max_companies, a.max_requests, a.minutes, say=lambda s: print(s, flush=True), parallel=a.parallel, max_parallel=a.max_parallel))
    show(run)


if __name__ == "__main__":
    main()
