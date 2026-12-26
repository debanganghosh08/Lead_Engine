"""What the app and the command line call: grow, records, snapshot. The last two only read, and never lock the run."""
import csv
import json
import sqlite3
from collections import Counter

from ..config import RUNS
from .store import reader

NODE_CAP = 1500


async def grow(seeds, niche="", place="", run="grow", max_companies=600, max_requests=6000, minutes=None, say=print, **kw):
    """Runs the loop. The same run name continues where it stopped. Returns the reason it stopped, in plain words."""
    from .chart import draw
    from .engine import Engine
    e = Engine(run, niche, place, max_companies, max_requests, minutes, say, **kw)
    why = await e.go(list(seeds))
    draw(run, e.root)
    return why


def path_words(path):
    return " -> ".join(p[2] if p[0] != "company" or p[2] == p[1] else f"{p[2]} ({p[1]})" for p in path)


def records(run, root=RUNS, waiting=False):
    """Companies in the shape of extract/enrich.py leads(), best first. Same-company duplicates are left out; companies
    not visited yet are included as L0 only when asked for."""
    db, out = reader(run, root), []
    try:
        for r in db.execute("SELECT * FROM company WHERE state!='hub' AND dup_of IS NULL ORDER BY done_req, rowid"):
            if r["state"] != "done" and not waiting:
                continue
            d = json.loads(r["data"]) if r["data"] else {}
            path = json.loads(r["path"])
            rec = {"key": r["key"], "name": r["name"] or r["key"], "website": r["website"], "level": r["level"] or "L0", "why_level": "not visited yet", "category": None, "address": None, "city": None,
                   "postcode": None, "region": None, "country": None, "places": 1, "phones": [], "emails": [], "social": {}, "careers_url": None, "contact_url": None, "about": "", **d}
            rec.update(level=r["level"] or "L0", found_by=path_words(path), path=path, hub=r["hub"], source=r["found_url"], source_id=None, licence="Read from the company's own public pages; no dataset licence applies", seed_list=bool(r["seed"]),
                       new=not r["seed"], found_at_request=r["found_req"], done_at_request=r["done_req"], cost_requests=r["cost"])
            out.append(rec)
    finally:
        db.close()
    return sorted(out, key=lambda x: (-int(x["level"][1]), x["seed_list"], -(x.get("score") or 0)))


def _curve(rows, total, step=100):
    """[[requests so far, new fitting companies in these 100 requests, 0], ...]"""
    n = Counter(min(int(q or 0), max(total, 0)) // step for q in rows)
    return [[min((b + 1) * step, total), n[b], 0] for b in range(0, total // step + (1 if total % step else 0))]


def snapshot(run, root=RUNS):
    """Live state for the app, read-only and quick."""
    db = reader(run, root)
    try:
        m = {k: json.loads(v) for k, v in db.execute("SELECT k, v FROM meta")}
        comp = db.execute("SELECT key, name, hub, src_kind, state, level, dup_of, seed, done_req, path FROM company WHERE state!='hub' ORDER BY (state='done') DESC, level DESC, rowid").fetchall()
        hubs = db.execute("SELECT site, name, parent, state, companies FROM hub ORDER BY rowid").fetchall()
        total = int(m.get("requests") or 0)
        out = {"counts": {k: 0 for k in ("L0", "L1", "L2", "L3")}, "pages": db.execute("SELECT coalesce(max(id),0) FROM page").fetchone()[0], "requests": total, "sites": len(comp),
               "waiting": sum(c["state"] != "done" for c in comp), "hubs": sum(h["state"] == "lists companies" for h in hubs), "stop_reason": m.get("stop_reason") or None, "curve_x": "requests"}
    finally:
        db.close()
    for c in comp:
        if not c["dup_of"]:
            out["counts"][c["level"] or "L0"] += 1
    out["new_l3"] = sum(c["level"] == "L3" and not c["seed"] and not c["dup_of"] for c in comp)
    out["curve"] = _curve([c["done_req"] for c in comp if c["level"] == "L3" and not c["seed"] and not c["dup_of"]], total)
    out["nodes"] = _nodes(m, comp, hubs)
    return out


def _nodes(m, comp, hubs):
    label = " in ".join(x for x in (m.get("niche"), m.get("place")) if x) or "seed"
    nodes, ids = [{"id": "@", "p": None, "l": label, "k": "seed", "v": None}], {"@"}
    by_key = {c["key"]: c for c in comp}

    def put_company(c):
        if c["key"] in ids or len(nodes) >= NODE_CAP:
            return
        ids.add(c["key"])
        p = f"h:{c['hub']}" if c["src_kind"] == "hub" else c["hub"] if c["src_kind"] == "company" else "@"
        nodes.append({"id": c["key"], "p": p if p in ids else "@", "l": c["name"] or c["key"], "k": "company", "v": c["level"]})

    keep = [h for h in hubs if h["parent"] is None or h["companies"] or h["state"] in ("open", "lists companies")]
    for _ in range(12):                                                      # parents first: a hub hangs on a hub or on the company that led to it
        left = []
        for h in keep:
            p = json.loads(h["parent"]) if h["parent"] else None
            pid = "@" if not p else f"h:{p[1]}" if p[0] == "hub" else p[1]
            if pid not in ids and p and p[0] == "company" and p[1] in by_key:
                c = by_key[p[1]]
                if c["src_kind"] != "hub" or f"h:{c['hub']}" in ids:
                    put_company(c)
            if pid in ids:
                ids.add(f"h:{h['site']}")
                nodes.append({"id": f"h:{h['site']}", "p": pid, "l": h["name"] or h["site"], "k": "hub", "v": None})
            else:
                left.append(h)
        if not left or len(left) == len(keep):
            keep = left
            break
        keep = left
    for h in keep:
        ids.add(f"h:{h['site']}")
        nodes.append({"id": f"h:{h['site']}", "p": "@", "l": h["name"] or h["site"], "k": "hub", "v": None})
    for c in comp:
        put_company(c)
    return nodes[:NODE_CAP]


def summary(run, root=RUNS):
    """Counts for people and for the test: new L3 per hub, arms, reasons."""
    db = reader(run, root)
    try:
        q = lambda s: [dict(r) for r in db.execute(s)]  # noqa: E731
        m = {k: json.loads(v) for k, v in db.execute("SELECT k, v FROM meta")}
        return {"seeds": m.get("seeds"), "niche": m.get("niche"), "place": m.get("place"), "requests": m.get("requests"), "minutes": round((m.get("seconds") or 0) / 60, 1),
                "megabytes": round((m.get("bytes") or 0) / 2**20, 1), "stop_reason": m.get("stop_reason"),
                "levels_new": {r["level"] or "waiting": r["n"] for r in db.execute("SELECT level, count(*) n FROM company WHERE state!='hub' AND seed=0 AND dup_of IS NULL GROUP BY level")},
                "levels_on_seed_list": {r["level"] or "waiting": r["n"] for r in db.execute("SELECT level, count(*) n FROM company WHERE state!='hub' AND seed=1 AND dup_of IS NULL GROUP BY level")},
                "duplicates": db.execute("SELECT count(*) FROM company WHERE dup_of IS NOT NULL").fetchone()[0],
                "hubs": q("""SELECT h.site, h.name, h.state, h.why, h.path, count(c.key) companies, sum(c.state='done') visited, sum(c.level='L3' AND c.seed=0 AND c.dup_of IS NULL) new_l3
                             FROM hub h LEFT JOIN company c ON c.hub=h.site AND c.state!='hub' GROUP BY h.site ORDER BY new_l3 DESC, companies DESC"""),
                "arms": q("SELECT name, n, found, round(reward,1) reward, state, why FROM arm ORDER BY found DESC"),
                "nodes": {r["kind"]: r["n"] for r in db.execute("SELECT kind, count(*) n FROM node GROUP BY kind")},
                "edges": {r["kind"]: r["n"] for r in db.execute("SELECT kind, count(*) n FROM edge WHERE active=1 GROUP BY kind")}}
    finally:
        db.close()


def curve_csv(run, path, root=RUNS):
    c = snapshot(run, root)["curve"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["requests_so_far", "new_L3_companies_in_these_100_requests", "total_new_L3"])
        t = 0
        for a, b, _ in c:
            t += b
            w.writerow([a, b, t])
    return c


__all__ = ["grow", "records", "snapshot", "summary", "curve_csv", "sqlite3"]
