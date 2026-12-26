"""Overture Maps places -> local Parquet parts, one per remote row group. Re-running continues where it stopped.

Source: https://overturemaps.org  Licences: CDLA-Permissive-2.0 / Apache-2.0 / CC0 per record source.
Only the lead columns are read (about 0.5 MB per block of ~10,000 places instead of 1.6 MB).
"""
import asyncio
import json
import re
import time
from xml.etree import ElementTree as ET

import pyarrow as pa
import pyarrow.parquet as pq

from ..config import DATA
from ..fetch.client import Fetcher
from .ranges import footer, read_group

BUCKET = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
ROOT = DATA / "overture"
COLS = ["id", "confidence", "websites.list.element", "emails.list.element", "phones.list.element",
        "addresses.list.element.freeform", "addresses.list.element.locality", "addresses.list.element.postcode",
        "addresses.list.element.region", "addresses.list.element.country", "names.primary", "sources.list.element.dataset",
        "sources.list.element.license", "operating_status", "basic_category", "taxonomy.primary", "bbox.xmin", "bbox.ymin"]
INDIA = (68.1, 6.5, 97.4, 35.7)


async def listing(f, prefix, delim=""):
    r = await f.get(f"{BUCKET}?list-type=2&prefix={prefix}" + (f"&delimiter={delim}" if delim else ""), kind="list")
    if not r.ok:
        raise IOError(f"listing {prefix}: {r.outcome}")
    ns = "{http://s3.amazonaws.com/doc/2006-03-01/}"
    x = ET.fromstring(r.body)
    return [e.text for e in x.iter(ns + "Prefix")][1:] if delim else [e.text for e in x.iter(ns + "Key")]


async def latest_release(f):
    rel = sorted(re.search(r"release/([^/]+)/", p).group(1) for p in await listing(f, "release/", "/"))
    return rel[-1]


async def manifest(f, release=None):
    """Release name and file list, looked up at run time and kept on disk."""
    have = sorted(ROOT.glob("*/files.json"))
    if release is None and have and time.time() - have[-1].stat().st_mtime < 7 * 86400:
        return have[-1].parent.name, json.loads(have[-1].read_text())
    release = release or await latest_release(f)
    p = ROOT / release / "files.json"
    if not p.exists():
        keys = [k for k in await listing(f, f"release/{release}/theme=places/type=place/") if k.endswith(".parquet")]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(keys))
    return release, json.loads(p.read_text())


async def blocks(f, release, keys, bbox, only_files=None):
    """[(file, group, rows)] whose bounding box touches bbox, from footers (cached)."""
    out, x0, y0, x1, y1 = [], *bbox
    for i, k in enumerate(keys):
        if only_files is not None and i not in only_files:
            continue
        md, size = await footer(f, BUCKET + k, ROOT / release / "footers" / f"{i:02d}.bin")
        ix = {md.row_group(0).column(c).path_in_schema: c for c in range(md.num_columns)}
        for g in range(md.num_row_groups):
            rg = md.row_group(g)
            s = lambda n: rg.column(ix[n]).statistics  # noqa: E731
            if s("bbox.xmax").max >= x0 and s("bbox.xmin").min <= x1 and s("bbox.ymax").max >= y0 and s("bbox.ymin").min <= y1:
                out.append((i, g, rg.num_rows))
    return out


def flatten(tb, release, file, group):
    """Nested Overture row -> flat row. First address, all phones/sites/emails, licences of every contributing source."""
    first = lambda c: pa.array([(a or [None])[0] for a in c.to_pylist()])  # noqa: E731
    addr = first(tb["addresses"]).to_pylist() if tb.num_rows else []
    addr = [a or {} for a in addr]
    src = tb["sources"].to_pylist()
    bbox = tb["bbox"].to_pylist()
    lst = pa.list_(pa.string())
    return pa.table({
        "id": tb["id"], "name": pa.array([(n or {}).get("primary") for n in tb["names"].to_pylist()], pa.string()),
        "basic_category": tb["basic_category"], "category": pa.array([(t or {}).get("primary") for t in tb["taxonomy"].to_pylist()], pa.string()),
        "confidence": tb["confidence"], "websites": tb["websites"].cast(lst), "phones": tb["phones"].cast(lst), "emails": tb["emails"].cast(lst),
        "address": pa.array([a.get("freeform") for a in addr], pa.string()), "locality": pa.array([a.get("locality") for a in addr], pa.string()),
        "postcode": pa.array([a.get("postcode") for a in addr], pa.string()), "region": pa.array([a.get("region") for a in addr], pa.string()),
        "country": pa.array([a.get("country") for a in addr], pa.string()),
        "lon": pa.array([(b or {}).get("xmin") for b in bbox], pa.float32()), "lat": pa.array([(b or {}).get("ymin") for b in bbox], pa.float32()),
        "status": tb["operating_status"],
        "datasets": pa.array([sorted({s["dataset"] for s in (x or []) if s and s.get("dataset")}) for x in src], lst),
        "licences": pa.array([sorted({s["license"] for s in (x or []) if s and s.get("license")}) for x in src], lst),
        "release": pa.array([release] * tb.num_rows, pa.string()), "block": pa.array([f"{file:02d}-{group:03d}"] * tb.num_rows, pa.string()),
    })


async def load(bbox=INDIA, only_files=None, limit=None, priority=None, minutes=None, say=print):
    """Fetch every block touching bbox. `priority` is a list of bboxes to load first."""
    t0, got, n = time.time(), 0, 0
    async with Fetcher("bulk-overture", timeout=900, max_body=64 << 20) as f:
        release, keys = await manifest(f)
        todo = await blocks(f, release, keys, bbox, only_files)
        if priority:
            seen, order = set(), []
            for b in priority:
                for x in await blocks(f, release, keys, b, only_files):
                    if x not in seen:
                        seen.add(x)
                        order.append(x)
            todo = order + [x for x in todo if x not in seen]
        out = ROOT / release / "parts"
        out.mkdir(parents=True, exist_ok=True)
        rest = [x for x in todo if not (out / f"{x[0]:02d}-{x[1]:03d}.parquet").exists()]
        say(f"overture {release}: {len(todo)} blocks wanted, {len(todo) - len(rest)} already here, {sum(x[2] for x in rest):,} rows to read")
        for i, g, rows in rest[:limit]:
            if minutes and time.time() - t0 > minutes * 60:
                break
            md, size = await footer(f, BUCKET + keys[i], ROOT / release / "footers" / f"{i:02d}.bin")
            tb = flatten(await read_group(f, BUCKET + keys[i], md, size, g, COLS), release, i, g)
            p = out / f"{i:02d}-{g:03d}.parquet"
            pq.write_table(tb, p.with_suffix(".tmp"), compression="zstd")
            p.with_suffix(".tmp").replace(p)
            got, n = got + rows, n + 1
            dt = time.time() - t0
            say(f"  block {i:02d}-{g:03d} {rows:,} rows | {n}/{len(rest)} blocks {got:,} rows {f.stats['bytes'] / 1e6:.1f} MB in {dt:.0f}s ({f.stats['bytes'] / dt / 1e3:.0f} KB/s)")
    return got


if __name__ == "__main__":
    asyncio.run(load())
