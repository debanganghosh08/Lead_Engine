"""AllThePlaces (CC0) -> local Parquet of the places in one country, without downloading the 3.6 GB run archive.

The run is one zip. Its directory (0.6 MB) and only the members ("spiders") that hold places in the wanted country are read
with paced range requests. Which spiders those are comes from the run's own `_insights.json`, plus names ending in `_<cc>`.
Every member is written as one Parquet part, so a stopped load goes on where it was.
"""
import asyncio
import json
import re
import struct
import time
import zlib
from collections import Counter
from pathlib import PurePosixPath

import pyarrow as pa
import pyarrow.parquet as pq

from ..config import DATA
from ..fetch.client import Fetcher
from .ranges import get_range

LATEST = "https://data.alltheplaces.xyz/runs/latest.json"
ROOT = DATA / "alltheplaces"
LICENCE = "CC0-1.0"
BBOX = {"IN": (68.1, 6.5, 97.4, 35.7)}
EXTRA = {"IN": ("nandos_in",)}                      # in the archive, without a brand id, so missing from the insights file
SCHEMA = pa.schema([(n, pa.string()) for n in ("id", "spider", "ref", "name", "brand", "brand_wikidata", "branch", "operator", "category", "address",
                                              "locality", "postcode", "region", "country")]
                   + [("lon", pa.float64()), ("lat", pa.float64()), ("phones", pa.list_(pa.string())), ("websites", pa.list_(pa.string())),
                      ("emails", pa.list_(pa.string())), ("source_url", pa.string()), ("licence", pa.string()), ("release", pa.string()), ("raw", pa.string())])


def directory(raw):
    """Zip central directory -> {spider: (offset, compressed size, method, name)}."""
    out, i = {}, 0
    while raw[i:i + 4] == b"PK\x01\x02":
        v = struct.unpack("<IHHHHHHIIIHHHHHII", raw[i:i + 46])
        name = raw[i + 46:i + 46 + v[10]].decode("utf-8", "replace")
        if name.endswith(".geojson") and v[8]:
            if 0xFFFFFFFF in (v[8], v[16]):
                raise ValueError(f"{name}: zip64 entry, not expected in an archive under 4 GB")
            out[PurePosixPath(name).stem] = (v[16], v[8], v[4], name)
        i += 46 + v[10] + v[11] + v[12]
    return out


def unpack(buf, comp_size, method):
    """One member out of the bytes that start at its local header."""
    if buf[:4] != b"PK\x03\x04":
        raise ValueError("not a zip member")
    n, x = struct.unpack("<HH", buf[26:30])
    data = buf[30 + n + x:30 + n + x + comp_size]
    if len(data) != comp_size:
        raise ValueError("short member")
    return zlib.decompress(data, -15) if method == 8 else data


def features(body):
    """GeoJSON features. The archive writes one per line; a normal FeatureCollection is read too."""
    try:
        d = json.loads(body)
        return d["features"] if isinstance(d, dict) else d
    except ValueError:
        out = []
        for ln in body.decode("utf-8", "replace").splitlines():
            ln = ln.strip().rstrip(",")
            if ln.startswith('{"type": "Feature"') or ln.startswith('{"type":"Feature"'):
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
        return out


def _list(v):
    return [x.strip() for x in re.split(r"[;,]", v) if x.strip()] if isinstance(v, str) else []


CATS = ("amenity", "shop", "tourism", "office", "healthcare", "leisure", "craft", "industrial", "man_made", "railway", "highway", "emergency")


def row(ft, spider, release, country):
    """One feature -> one flat row, or None when it is not in `country`."""
    p, g = ft.get("properties") or {}, ft.get("geometry") or {}
    xy = g.get("coordinates") if g.get("type") == "Point" else None
    cc = (p.get("addr:country") or "").upper()
    x0, y0, x1, y1 = BBOX[country]
    inside = bool(xy) and x0 <= xy[0] <= x1 and y0 <= xy[1] <= y1
    if cc != country and not (not cc and spider.endswith("_" + country.lower())):
        return None
    s = lambda k: str(p[k]).strip() or None if p.get(k) not in (None, "") else None  # noqa: E731
    adr = s("addr:full") or ", ".join(x for x in (s("addr:street_address") or " ".join(x for x in (s("addr:housenumber"), s("addr:street")) if x), s("addr:city"),
                                                  s("addr:state"), s("addr:postcode")) if x) or None
    cat = next((f"{k}={p[k]}" for k in CATS if p.get(k)), None)
    return {"id": f"atp:{spider}:{ft.get('id') or p.get('ref')}", "spider": spider, "ref": s("ref"), "name": s("name") or s("brand"), "brand": s("brand"),
            "brand_wikidata": s("brand:wikidata"), "branch": s("branch"), "operator": s("operator"), "category": cat, "address": adr, "locality": s("addr:city"),
            "postcode": s("addr:postcode"), "region": s("addr:state"), "country": country, "lon": xy[0] if inside else None, "lat": xy[1] if inside else None,
            "phones": _list(p.get("phone")) + _list(p.get("contact:phone")) + _list(p.get("phone:mobile")), "websites": [w for w in (s("website"),) if w],
            "emails": _list(p.get("email")), "source_url": s("@source_uri") or s("website"), "licence": LICENCE, "release": release,
            "raw": json.dumps({k: v for k, v in p.items() if not k.startswith("opening_hours")}, ensure_ascii=False)}


async def manifest(f):
    """Run id, archive address and size, its directory and the per-country counts; each read once and kept."""
    have = sorted(ROOT.glob("*/run.json"))
    if have and time.time() - have[-1].stat().st_mtime < 7 * 86400:
        run = json.loads(have[-1].read_text("utf-8"))
    else:
        r = await f.get(LATEST, kind="file")
        if not r.ok:
            raise IOError(f"{LATEST}: {r.outcome}")
        run = json.loads(r.body)
        (ROOT / run["run_id"]).mkdir(parents=True, exist_ok=True)
        (ROOT / run["run_id"] / "run.json").write_text(json.dumps(run), "utf-8")
    d = ROOT / run["run_id"]
    if not (d / "central.bin").exists():
        n = run["size_bytes"]
        tail, _ = await get_range(f, run["output_url"], n - 65536, n)
        e = tail.rfind(b"PK\x05\x06")
        size, off = struct.unpack("<II", tail[e + 12:e + 20])
        (d / "central.bin").write_bytes((await get_range(f, run["output_url"], off, off + size))[0])
    if not (d / "_insights.json").exists():
        r = await f.get(run["insights_url"], kind="file", max_body=40 << 20)
        if not r.ok or r.truncated:
            raise IOError(f"insights: {r.outcome}")
        (d / "_insights.json").write_bytes(r.body)
    return run, directory((d / "central.bin").read_bytes()), json.loads((d / "_insights.json").read_text("utf-8"))


def spiders(members, insights, country="IN"):
    """[(spider, expected rows in the country, rows in all, compressed bytes)] with the most rows per byte first."""
    here, total = Counter(), Counter()
    for b in insights["data"]:
        for cc, sp in (b.get("atp_splits") or {}).items():
            for s, n in sp.items():
                total[s] += n
                here[s] += n if cc == country else 0
    want = {s for s, n in here.items() if n} | {s for s in members if s.endswith("_" + country.lower())} | set(EXTRA.get(country, ()))
    out = [(s, here[s], total[s], members[s][1]) for s in want if s in members]
    return sorted(out, key=lambda x: (not x[0].endswith("_" + country.lower()), -(x[1] + 1) / x[3]))


async def load(country="IN", min_rows_per_mb=5, max_mb=60, say=print):
    """Read the spiders of one country. Global chains with fewer than `min_rows_per_mb` wanted rows per MB are left out and named."""
    t0, got, skipped = time.time(), 0, []
    async with Fetcher("bulk-atp", timeout=900, max_body=32 << 20) as f:
        run, members, insights = await manifest(f)
        out = ROOT / run["run_id"] / "parts"
        out.mkdir(parents=True, exist_ok=True)
        todo = spiders(members, insights, country)
        say(f"alltheplaces {run['run_id']}: {len(todo)} spiders hold {country} places, {sum(x[1] for x in todo):,} rows expected, {sum(x[3] for x in todo) / 1e6:.1f} MB compressed")
        for i, (s, here, _, comp) in enumerate(todo):
            p = out / f"{country}-{s}.parquet"
            if p.exists():
                got += pq.read_metadata(p).num_rows
                continue
            if not s.endswith("_" + country.lower()) and here / (comp / 1e6) < min_rows_per_mb or f.stats["bytes"] / 1e6 + comp / 1e6 > max_mb:
                skipped.append((s, here))
                continue
            off, _, method, name = members[s]
            buf, _ = await get_range(f, run["output_url"], off, off + 30 + len(name) + 64 + comp)
            rows = [r for r in (row(x, s, run["run_id"], country) for x in features(unpack(buf, comp, method))) if r]
            pq.write_table(pa.Table.from_pylist(rows, SCHEMA), p.with_suffix(".tmp"), compression="zstd")
            p.with_suffix(".tmp").replace(p)
            got += len(rows)
            say(f"  {i + 1}/{len(todo)} {s}: {len(rows):,} rows (expected {here:,}) | {got:,} rows, {f.stats['bytes'] / 1e6:.1f} MB in {time.time() - t0:.0f}s")
    say(f"done: {got:,} rows. Left out: {len(skipped)} spiders with {sum(x[1] for x in skipped)} rows")
    return got, skipped


if __name__ == "__main__":
    asyncio.run(load())
