"""GLEIF (CC0): every Indian legal entity with an LEI -> local Parquet, through the public API, 200 rows a request.

The full golden copy is one 495 MB zip member that cannot be sliced, so the API's own cursor is followed instead. Only the
`entity` block is asked for. GLEIF allows 60 requests a minute; this asks at most 46. A stopped load goes on from its cursor.
Fields: legal name, registered address, pin code, registration number (CIN or GSTIN), legal form, status. No phone, no website.

People: the registration number of a one-person firm holds the owner's personal tax number (PAN). Such numbers are never stored.
"""
import asyncio
import json
import re
import time
import urllib.parse

import pyarrow as pa
import pyarrow.parquet as pq

from ..config import DATA
from ..fetch.client import Fetcher

API = "https://api.gleif.org/api/v1/lei-records?"
ROOT = DATA / "gleif"
GAP = 1.3
BATCH = 25                                                                   # pages per Parquet part
COLS = ("id", "name", "other_names", "address", "locality", "postcode", "region", "country", "registry", "registry_id", "legal_form", "category", "status", "created",
        "source_url", "licence", "release")

PERSON = re.compile(r"[A-Z]{3}P[A-Z]\d{4}[A-Z]")                            # PAN whose 4th letter is P: a person, not a company


def registry_id(v):
    return None if v and PERSON.search(v.upper()) else v


def tidy(country="IN"):
    """Take personal tax numbers out of parts written before this rule."""
    n = 0
    for p in sorted((ROOT / country).glob("part-*.parquet")):
        t = pq.read_table(p)
        old = t["registry_id"].to_pylist()
        new = [registry_id(v) for v in old]
        if new != old:
            n += sum(a != b for a, b in zip(old, new))
            tmp = p.with_suffix(".new")
            pq.write_table(t.set_column(t.schema.get_field_index("registry_id"), "registry_id", pa.array(new, pa.string())), tmp, compression="zstd")
            tmp.replace(p)
    return n


def row(x, release):
    e = x["attributes"]["entity"]
    a = e["legalAddress"]
    return {"id": "lei:" + x["id"], "name": e["legalName"]["name"], "other_names": "; ".join(o["name"] for o in e.get("otherNames") or [] if o.get("name")) or None,
            "address": ", ".join(s for s in [*(a.get("addressLines") or []), a.get("city"), a.get("postalCode")] if s) or None, "locality": a.get("city"), "postcode": a.get("postalCode"),
            "region": a.get("region"), "country": a.get("country"), "registry": (e.get("registeredAt") or {}).get("id"), "registry_id": registry_id(e.get("registeredAs")),
            "legal_form": (e.get("legalForm") or {}).get("id"), "category": e.get("category"), "status": e.get("status"), "created": e.get("creationDate"),
            "source_url": "https://search.gleif.org/#/record/" + x["id"], "licence": "CC0-1.0", "release": release}


async def load(country="IN", minutes=None, say=print):
    t0, out = time.time(), ROOT / country
    out.mkdir(parents=True, exist_ok=True)
    state = out / "state.json"
    st = json.loads(state.read_text()) if state.exists() else {"cursor": "*", "part": 0, "rows": 0, "total": None}
    async with Fetcher("bulk-gleif", timeout=180, max_body=8 << 20) as f:
        rows, pages, fails = [], 0, 0
        cur = st["cursor"]
        while cur and not (minutes and time.time() - t0 > minutes * 60):
            t1 = time.time()
            q = urllib.parse.urlencode({"filter[entity.legalAddress.country]": country, "fields[lei-records]": "lei,entity", "page[size]": 200, "page[cursor]": cur})
            r = await f.get(API + q, kind="file")
            if not r.ok or r.truncated:
                if r.outcome.startswith("refused"):
                    say(f"stopped by the source: {r.outcome}")
                    break
                fails += 1
                if fails > 6:
                    say(f"gave up after {fails} failures in a row: {r.outcome}")
                    break
                await asyncio.sleep(5 * fails)
                continue
            fails = 0
            d = json.loads(r.body)
            rel = d["meta"]["goldenCopy"]["publishDate"][:10]
            rows += [row(x, rel) for x in d["data"]]
            nxt = d["links"].get("next")
            cur = urllib.parse.parse_qs(urllib.parse.urlsplit(nxt).query)["page[cursor]"][0] if nxt and d["data"] else None
            pages += 1
            if pages % BATCH == 0 or not cur:
                pq.write_table(pa.Table.from_pylist(rows, pa.schema([(c, pa.string()) for c in COLS])), out / f"part-{st['part']:04d}.parquet", compression="zstd")
                st = {"cursor": cur, "part": st["part"] + 1, "rows": st["rows"] + len(rows), "total": d["meta"]["pagination"]["total"], "at": time.strftime("%Y-%m-%d %H:%M:%S")}
                state.write_text(json.dumps(st))
                rows = []
                say(f"{time.strftime('%H:%M:%S')} {st['rows']:,}/{st['total']:,} rows, {pages} pages in {time.time() - t0:.0f}s, {f.stats['bytes'] / 1e6:.0f} MB unpacked")
            await asyncio.sleep(max(0, GAP - (time.time() - t1)))
    return st


if __name__ == "__main__":
    asyncio.run(load())
