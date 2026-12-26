"""The volume run (tests 3 to 6): thousands of Indian companies' own sites in one resumable run.
python scripts/big_run.py select 10000        -> data/big_sites.json
python scripts/big_run.py go <run> [minutes]  -> crawl (same name = carry on where it stopped)"""
import asyncio
import json
import re
import sys
import time

SKIP = r"worship|temple|church|mosque|government|embassy|police|courthouse|post_office|atm|public_|cemetery|landmark|park$|school|college|university|bus_|train_|railway"


def select(n):
    from lead_engine.bulk.select import store, website_kind
    con = store()
    rows = con.execute(f"""SELECT id,name,category,confidence,websites,phones,emails,address,locality,postcode,region,country,lon,lat,datasets,licences,release FROM place
        WHERE country='IN' AND confidence>=0.77 AND len(websites)>0 AND len(phones)>0 AND name IS NOT NULL AND coalesce(status,'open') NOT LIKE '%closed%'
        AND NOT regexp_matches(coalesce(category,''), '{SKIP}') ORDER BY hash(id)""").fetchall()
    by = {}
    for r in rows:
        site = next((w for w in r[4] if website_kind(w)[0] == "own"), None)
        if site:
            by.setdefault(website_kind(site)[1], []).append((r, site))
    out = []
    for k, ps in by.items():
        if len(ps) > 10:
            continue
        r, site = max(ps, key=lambda x: x[0][3])
        out.append({"key": k, "name": r[1], "website": site, "category": r[2], "places": len(ps), "address": r[7], "city": r[8], "postcode": r[9], "region": r[10], "country": r[11], "lat": r[13], "lon": r[12],
                    "confidence": r[3], "l0_phones": sorted({x for p, _ in ps for x in p[5] or []}), "l0_emails": sorted({x.lower() for p, _ in ps for x in p[6] or []}),
                    "source": f"Overture Maps places {r[16]}", "source_id": r[0], "licence": "; ".join(sorted({x for p, _ in ps for x in p[15] or []})),
                    "datasets": "; ".join(sorted({x for p, _ in ps for x in p[14] or []})), "names": sorted({p[1] for p, _ in ps})[:20]})
        if len(out) >= n:
            break
    json.dump(out, open("data/big_sites.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(f"{len(rows):,} places fit, {len(by):,} own websites, {len(out):,} chosen; cities:", sorted({}.items()) or "")
    from collections import Counter
    print(Counter(x["city"] for x in out).most_common(12))


async def go(run, minutes):
    from lead_engine.app.registry import register
    from lead_engine.frontier.visit import visit
    cs = json.load(open("data/big_sites.json", encoding="utf-8"))
    register(run, "find", "companies", "India", limit=len(cs))
    t0 = time.time()
    await visit(run, cs, minutes=minutes, per_site=5, workers=3, say=lambda s: print(time.strftime("%H:%M:%S "), s, flush=True))
    print(f"{time.time() - t0:.0f} s")


if __name__ == "__main__":
    if sys.argv[1] == "select":
        select(int(sys.argv[2]))
    else:
        asyncio.run(go(sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else None))
