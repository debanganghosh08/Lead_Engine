"""Judge the saved pages of a run again with today's rules. No request is made. The request count at which a company was
read stays as it was, so the yield curve stays honest."""
import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

from ..bulk.select import website_kind
from ..config import RUNS
from ..extract.contacts import name_tokens
from .fit import grade, place_of
from .store import Store


def regrade(run, root=RUNS, workers=6, say=print):
    s = Store(run, root)
    db, niche, place = s.db, s.meta("niche"), place_of(s.meta("place"))
    topic = dict(db.execute("SELECT site, topic FROM hub"))

    known = {r[0] for r in db.execute("SELECT key FROM company UNION SELECT site FROM hub")}
    moved = {x: y for x, y in db.execute("SELECT a.key, b.key FROM edge e JOIN node a ON a.id=e.src JOIN node b ON b.id=e.dst WHERE e.kind='SAME_AS' AND e.step='redirect' AND e.active=1") if y in known}

    def closed(key, pages):
        """What the run itself had closed stays closed: an address that leads to a company we already have, or to a shared host."""
        home = next((p[1] for p in pages if p[2] == "home"), None)
        if key in moved:
            return "redirects to " + moved[key]
        return "address now belongs to a shared host" if home and website_kind(home)[0] != "own" else None

    def jobs():
        for key, name, web, hub, data in db.execute("SELECT key,name,website,hub,data FROM company WHERE state='done' ORDER BY done_req").fetchall():
            old = json.loads(data) if data else {}
            pages = db.execute("SELECT url,final_url,kind,at,ctype,body FROM page WHERE ref=? AND kind IN ('home','contact','about')", (key,)).fetchall()
            why = closed(key, pages)
            if why:
                db.execute("UPDATE company SET level='L0', score=NULL, dup_of=?, data=? WHERE key=?", (moved.get(key), json.dumps({"why_level": "site did not answer: " + why, "site_status": old.get("site_status") or {}}), key))
            elif pages:
                yield {"key": key, "name": old.get("hub_name", name), "website": web}, [tuple(p) for p in pages], old.get("site_status") or {}, niche, place, topic.get(hub) or ""

    before = Counter(r[0] for r in db.execute("SELECT level FROM company WHERE state='done'"))
    by_reg, by_phone, n = {}, defaultdict(set), Counter()
    with ProcessPoolExecutor(workers) as ex:
        for rec in ex.map(grade, jobs(), chunksize=8):
            key, dup, toks = rec["key"], None, set(name_tokens(rec["name"]))
            if rec.get("registry_no") and by_reg.setdefault(rec["registry_no"], key) != key:
                dup = by_reg[rec["registry_no"]]
            for p in [p["value"] for p in rec["phones"] if p["type"] not in ("toll_free", "shared_cost")][:4]:
                for o, ot in by_phone[p]:
                    if not dup and o != key and toks and ot and len(toks & set(ot)) / min(len(toks), len(ot)) >= 0.6:
                        dup = o
                by_phone[p].add((key, tuple(sorted(toks))))
            n[rec["level"]] += 1
            old = db.execute("SELECT dup_of FROM company WHERE key=?", (key,)).fetchone()[0]
            db.execute("UPDATE company SET level=?, score=?, data=?, dup_of=? WHERE key=?", (rec["level"], rec["score"], json.dumps(rec, ensure_ascii=False), dup if rec["level"] in ("L2", "L3") else old, key))
    s.close()
    say(f"regraded {sum(n.values())} companies: before {dict(before)}, now {dict(n)}")
    return n
