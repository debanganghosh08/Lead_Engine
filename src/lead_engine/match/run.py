"""The whole matching job: clean -> block -> compare -> links -> entities. One command, cold start, measured by itself.

Results (data/match/):
  links.parquet    one row per SAME_AS link: both ids, score, band (auto | review), reason, keys that found it, run
  entity.parquet   src, id, entity: which rows are one place, following the auto links only. The source rows are never changed
  portals.csv      web hosts that many unrelated names share, found in the data (not used as a company's own site)
  never.csv        links a person has undone; honoured by every later run
"""
import csv
import json
import multiprocessing as mp
import os
import shutil
import threading
import time
from functools import partial

import psutil
import pyarrow as pa
import pyarrow.parquet as pq

from ..config import CACHE, DATA, HOME
from . import block, clean, plant
from .compare import Words, compare

OUT, WORK, EV = DATA / "match", CACHE / "match", HOME / "evidence" / "match"
STEP = 60_000                       # rows of side a per slice handed to a worker
GROUP = 8                           # slices written in one pass
WORKERS = 4
SEED = 72026                        # never used while the rules were being written; development runs used 20261226 and 5
_w = {}


class Meter(threading.Thread):
    """Peak memory of this process and its workers, sampled twice a second."""

    def __init__(self):
        super().__init__(daemon=True)
        self.me, self.peak, self.go = psutil.Process(), 0, True

    def run(self):
        while self.go:
            n = 0
            for p in [self.me, *self.me.children(recursive=True)]:
                try:
                    n += p.memory_info().rss
                except psutil.Error:
                    pass
            self.peak = max(self.peak, n)
            time.sleep(0.5)


def _init(words_file):
    t = pq.read_table(words_file).to_pydict()
    n = max(t["df"][i] for i, k in enumerate(t["kind"]) if k == "n")
    _w["nw"] = Words({w: d for k, w, d in zip(t["kind"], t["t"], t["df"]) if k == "name"}, n)
    _w["aw"] = Words({w: d for k, w, d in zip(t["kind"], t["t"], t["df"]) if k == "addr"}, n)


def _slice(i):
    """Compare all pairs of one slice; writes the links and returns how many pairs were compared."""
    rows = {r["rid"]: r for f in sorted((WORK / "rows" / f"s={i}").glob("*.parquet")) for b in pq.ParquetFile(f).iter_batches(20_000) for r in b.to_pylist()}
    out, n = {k: [] for k in ("a", "b", "how", "score", "band", "reason")}, 0
    for d in (b.to_pydict() for f in sorted((WORK / "pairs" / f"s={i}").glob("*.parquet")) for b in pq.ParquetFile(f).iter_batches(50_000)):
        for x, y, h in zip(d["a"], d["b"], d["how"]):
            n += 1
            pts, band, why, _ = compare(rows[x], rows[y], _w["nw"], _w["aw"])
            if band != "no":
                for k, v in zip(out, (x, y, h, pts, band, why)):
                    out[k].append(v)
    pq.write_table(pa.table(out, schema=pa.schema([("a", pa.int32()), ("b", pa.int32()), ("how", pa.int32()), ("score", pa.float32()), ("band", pa.string()), ("reason", pa.string())])),
                   WORK / f"links-{i}.parquet")
    for p in ("rows", "pairs"):
        shutil.rmtree(WORK / p / f"s={i}", ignore_errors=True)
    return n


ROW = """rid, src, name, cat, nw, toks, aw, bw, loc, region, pc, lon, lat, phones, dom, page, money, name_n, spot, chain, portal, page_n, busy"""


def hand_out(con):
    """Write slices for the workers. Pairs that cannot reach the review band are dropped here, in SQL."""
    n = con.execute("SELECT count(*) FROM rec").fetchone()[0]
    con.execute("""CREATE OR REPLACE TABLE rx AS SELECT r.*, words(branch) AS bw, u.n AS name_n, s.n AS spot, d.chain, d.portal, g.n AS page_n, z.busy
        FROM rec r LEFT JOIN name_use u ON u.nm = array_to_string(toks, ' ') LEFT JOIN spot s ON s.lon = r.lon AND s.lat = r.lat LEFT JOIN dom_use d USING (dom) LEFT JOIN page_use g USING (page)
        LEFT JOIN (SELECT rid, list(p) AS busy FROM (SELECT rid, unnest(phones) AS p FROM rec) JOIN phone_use USING (p) WHERE shared GROUP BY 1) z USING (rid)""")
    con.execute(f"""COPY (SELECT 'n' AS kind, '' AS t, {n} AS df UNION ALL SELECT 'name', t, df FROM word WHERE df >= 3
        UNION ALL SELECT 'addr', t, count(*) FROM (SELECT unnest(list_distinct(aw)) AS t FROM rec WHERE src <> 'plant') GROUP BY 2 HAVING count(*) >= 3) TO '{(WORK / 'words.parquet').as_posix()}'""")
    con.execute(f"""CREATE OR REPLACE TABLE todo AS SELECT a, b, how, (a // {STEP})::INTEGER AS s FROM pair JOIN rec x ON x.rid = a JOIN rec y ON y.rid = b
        WHERE (x.src = 'ov' OR y.src = 'ov') AND (how & 7 <> 0 OR list_has_any(x.toks, y.toks) AND jaccard(array_to_string(x.toks, ''), array_to_string(y.toks, '')) > 0.3
               OR jaro_winkler_similarity(array_to_string(list_sort(x.toks), ''), array_to_string(list_sort(y.toks), '')) >= 0.72)""")
    slices = [r[0] for r in con.execute("SELECT DISTINCT s FROM todo ORDER BY 1").fetchall()]
    return slices


def write_slices(con, part):
    """Pairs and rows of a few slices, one folder per slice, in one pass over the tables."""
    some = f"s IN ({', '.join(map(str, part))})"
    con.execute(f"COPY (SELECT a, b, how, s FROM todo WHERE {some}) TO '{(WORK / 'pairs').as_posix()}' (FORMAT parquet, PARTITION_BY (s), OVERWRITE_OR_IGNORE)")
    con.execute(f"""COPY (SELECT s, {ROW} FROM (SELECT s, a AS rid FROM todo WHERE {some} UNION SELECT s, b FROM todo WHERE {some}) JOIN rx USING (rid))
        TO '{(WORK / 'rows').as_posix()}' (FORMAT parquet, PARTITION_BY (s), OVERWRITE_OR_IGNORE)""")


def settle(con):
    """Rules that need more than one pair: undone links, one listing of a source matches one place, two equally good candidates."""
    con.execute(f"CREATE OR REPLACE TABLE link AS SELECT * FROM read_parquet('{(WORK / 'links-*.parquet').as_posix()}')")
    nv = OUT / "never.csv"
    if nv.exists():
        bad = [(r["a_id"], r["b_id"]) for r in csv.DictReader(open(nv, encoding="utf-8"))]
        for a, b in bad:
            con.execute("DELETE FROM link WHERE (a, b) IN (SELECT least(x.rid, y.rid), greatest(x.rid, y.rid) FROM rec x, rec y WHERE x.id = ? AND y.id = ?)", [a, b])
    # cross links, seen from the second source: s = its row, o = the Overture row
    con.execute("""CREATE OR REPLACE TEMP TABLE x AS SELECT link.rowid AS k, CASE WHEN p.src = 'ov' THEN b ELSE a END AS s, CASE WHEN p.src = 'ov' THEN a ELSE b END AS o, score, CASE WHEN p.src = 'ov' THEN q.src ELSE p.src END AS src,
                   p.src = 'plant' OR q.src = 'plant' AS planted FROM link JOIN rec p ON p.rid = a JOIN rec q ON q.rid = b WHERE band = 'auto' AND p.src <> q.src""")
    con.execute("""CREATE OR REPLACE TEMP TABLE weak AS
        SELECT k, 'another row of the same source fits this place better' AS why FROM x WHERE NOT planted QUALIFY row_number() OVER (PARTITION BY o, src ORDER BY score DESC, s) > 1
        UNION ALL SELECT k, 'two places fit equally well' FROM (SELECT x.*, max(score) OVER (PARTITION BY s) AS top, first(o) OVER (PARTITION BY s ORDER BY score DESC, o) AS best FROM x) y
            WHERE o <> best AND NOT EXISTS (FROM link l WHERE l.band = 'auto' AND l.a = least(y.o, y.best) AND l.b = greatest(y.o, y.best))""")
    con.execute("""INSERT INTO weak SELECT x.k, 'two places fit equally well' FROM x JOIN (SELECT s, max(score) AS lost FROM x JOIN weak USING (k) WHERE why LIKE 'two%' GROUP BY s) l USING (s)
                   WHERE x.score - lost < 1.5 AND x.k NOT IN (SELECT k FROM weak)""")
    con.execute("UPDATE link SET band = 'review', reason = reason || '; held: ' || w.why FROM (SELECT k, min(why) AS why FROM weak GROUP BY k) w WHERE link.rowid = w.k")


def entities(con, cap=30):
    """Follow the auto links (best first) into groups. A link that would join two listings of AllThePlaces, or two legal entities,
    or make a group larger than `cap`, is held back: that is how chains of near-matches drift from one shop to the next."""
    up, size, tag = {}, {}, {}

    def root(x):
        while up.get(x, x) != x:
            up[x] = up.get(up[x], up[x])
            x = up[x]
        return x
    bit = dict(con.execute("SELECT rid, CASE src WHEN 'atp' THEN 1 ELSE 2 END FROM rec WHERE src IN ('atp', 'lei') AND rid IN (SELECT a FROM link UNION SELECT b FROM link)").fetchall())
    held = []
    for k, a, b in con.execute("SELECT link.rowid, a, b FROM link JOIN rec p ON p.rid = a JOIN rec q ON q.rid = b WHERE band = 'auto' AND p.src <> 'plant' AND q.src <> 'plant' ORDER BY score DESC, a, b").fetchall():
        x, y = root(a), root(b)
        if x == y:
            continue
        tx, ty = tag.get(x, bit.get(x, 0)), tag.get(y, bit.get(y, 0))
        if tx & ty or size.get(x, 1) + size.get(y, 1) > cap:
            held.append(k)
            continue
        x, y = min(x, y), max(x, y)
        up[y], size[x], tag[x] = x, size.get(x, 1) + size.get(y, 1), tx | ty
    if held:
        con.execute("UPDATE link SET band = 'review', reason = reason || '; held: would join two groups that are different places' WHERE rowid IN (SELECT unnest(?))", [held])
    g = [(x, root(x)) for x in list(up)]
    con.execute("CREATE OR REPLACE TABLE grp (rid INTEGER, root INTEGER)")
    if g:
        t = pa.table({"rid": pa.array([x for x, _ in g], pa.int32()), "root": pa.array([y for _, y in g], pa.int32())})
        con.register("gt", t)
        con.execute("INSERT INTO grp SELECT * FROM gt")
        con.unregister("gt")
    con.execute("""CREATE OR REPLACE TABLE entity AS SELECT rec.rid, rec.src, rec.id, 'ent:' || coalesce(r.id, rec.id) AS entity FROM rec LEFT JOIN grp USING (rid) LEFT JOIN rec r ON r.rid = grp.root
                   WHERE rec.src <> 'plant'""")
    return len(held)


def recall(con):
    """How many planted copies the matcher linked to the place they were copied from (needs the hidden key, read only here)."""
    key = list(csv.DictReader(open(EV / "plant_key.csv", encoding="utf-8")))
    got = {}
    for pid, oid, band, score, why in con.execute("""SELECT p.id, q.id, band, score, reason FROM (SELECT a AS s, b AS o, band, score, reason FROM link UNION ALL SELECT b, a, band, score, reason FROM link)
        JOIN rec p ON p.rid = s AND p.src = 'plant' JOIN rec q ON q.rid = o AND q.src <> 'plant' ORDER BY score DESC""").fetchall():
        got.setdefault(pid, []).append((band, oid, round(score, 1), why))
    ids = {o for v in got.values() for _, o, _, _ in v} | {k["real_id"] for k in key}
    con.execute("CREATE OR REPLACE TEMP TABLE ids AS SELECT unnest(?) AS id", [list(ids)])
    ent = dict(con.execute("SELECT id, entity FROM entity JOIN ids USING (id)").fetchall())
    res, wrong, by = {"found": 0, "review_only": 0, "missed": 0}, 0, {}
    with open(EV / "plant_result.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow([*key[0], "result", "linked_to", "score", "reason"])
        for k in key:
            true = ent.get(k["real_id"])
            hit = [x for x in got.get(k["plant_id"], []) if x[1] == k["real_id"] or ent.get(x[1]) == true]
            auto = next((x for x in hit if x[0] == "auto"), None)
            r = "found" if auto else "review_only" if hit else "missed"
            res[r] += 1
            wrong += any(x[0] == "auto" and x not in hit for x in got.get(k["plant_id"], []))
            for c in k["changes"].split("+"):
                by.setdefault(c, [0, 0])[0] += r == "found"
                by[c][1] += 1
            x = auto or (hit[0] if hit else ("", "", "", ""))
            w.writerow([*k.values(), r, x[1], x[2], x[3]])
    return {**res, "planted": len(key), "also_linked_to_another_place": wrong, "found_by_change": {c: f"{a}/{b}" for c, (a, b) in sorted(by.items())}}


def run(plants=1000, seed=SEED, overture=clean.OVERTURE, say=partial(print, flush=True), tag=""):
    t0, m = time.time(), Meter()
    m.start()
    for d in (OUT, EV):
        d.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(WORK, ignore_errors=True)                                   # cold start: nothing is kept from an earlier run
    WORK.mkdir(parents=True)
    marks, last = {}, [t0]

    def mark(name, extra=""):
        marks[name] = round(time.time() - last[0], 1)
        last[0] = time.time()
        say(f"{time.time() - t0:7.1f}s  {name}  {extra}")
    free = psutil.virtual_memory().available / 1e6                            # other jobs share this laptop: take less when little is free
    memory, workers = (3400, WORKERS) if free > 8000 else (2800, WORKERS) if free > 6000 else (1800, 3) if free > 4000 else (1200, 2)
    say(f"{free:,.0f} MB of RAM free: DuckDB may use {memory} MB, then {min(memory, 1500)} MB next to {workers} workers")
    con = clean.connect(WORK / "work.duckdb", memory=f"{memory}MB")
    one = lambda q: con.execute(q).fetchone()[0]  # noqa: E731  (follows `con` when it is opened again)
    clean.raw(con, overture)
    counts = dict(con.execute("SELECT src, count(*) FROM raw GROUP BY 1").fetchall())
    mark("read", f"{counts}")
    if plants:
        plant.make(con, plants, seed, WORK / "plant.parquet", EV / "plant_key.csv")
        con.execute(f"INSERT INTO raw BY NAME SELECT * FROM read_parquet('{(WORK / 'plant.parquet').as_posix()}')")
    clean.clean(con)
    mark("clean")
    clean.profile(con)
    mark("profile")
    pairs = block.pairs(con)
    mark("block", f"{pairs:,} pairs")
    slices = hand_out(con)
    todo = one("SELECT count(*) FROM todo")
    mark("filter", f"{todo:,} pairs left in {len(slices)} slices")
    con.execute("DROP TABLE pair; CHECKPOINT")
    con.close()                                                               # give the memory back before the workers start
    con = clean.connect(WORK / "work.duckdb", memory=f"{min(memory, 1500)}MB", threads=4)
    with mp.get_context("spawn").Pool(workers, _init, (WORK / "words.parquet",)) as pool:
        jobs = []
        for i in range(0, len(slices), GROUP):
            write_slices(con, slices[i:i + GROUP])
            jobs += [pool.apply_async(_slice, (s,)) for s in slices[i:i + GROUP]]
            while sum(not j.ready() for j in jobs) > workers + 2:              # keep only a few slices on disk
                time.sleep(0.05)
        done = sum(j.get() for j in jobs)
    mark("compare", f"{done:,} compared")
    settle(con)
    held = entities(con)
    mark("link", f"{held} links held at grouping")
    names = " || ', ' || ".join(f"CASE WHEN how & {k} <> 0 THEN '{v}, ' ELSE '' END" for k, v in block.HOW.items()).replace(" || ', ' || ", " || ")
    con.execute(f"""COPY (SELECT x.src AS a_src, x.id AS a_id, y.src AS b_src, y.id AS b_id, 'SAME_AS' AS rel, score, band, reason, rtrim({names}, ', ') AS found_by, '{seed}-{int(t0)}' AS run
        FROM link JOIN rec x ON x.rid = a JOIN rec y ON y.rid = b WHERE x.src <> 'plant' AND y.src <> 'plant' ORDER BY band, score DESC) TO '{(OUT / 'links.parquet').as_posix()}' (COMPRESSION zstd)""")
    con.execute(f"COPY (SELECT src, id, entity FROM entity) TO '{(OUT / 'entity.parquet').as_posix()}' (COMPRESSION zstd)")
    con.execute(f"COPY (SELECT dom, n AS places, names, round(agree, 2) AS name_agreement FROM dom_use WHERE portal ORDER BY n DESC) TO '{(OUT / 'portals.csv').as_posix()}' (HEADER)")
    mark("write")
    link = {f"{b}/{k}": n for b, k, n in con.execute("""SELECT band, CASE WHEN x.src = y.src THEN 'overture-overture' ELSE 'overture-' || CASE WHEN 'atp' IN (x.src, y.src) THEN 'alltheplaces' ELSE 'gleif' END END, count(*) FROM link JOIN rec x ON x.rid = a JOIN rec y ON y.rid = b
        WHERE x.src <> 'plant' AND y.src <> 'plant' GROUP BY ALL ORDER BY ALL""").fetchall()}
    sizes = dict(con.execute("SELECT least(n, 11), count(*) FROM (SELECT count(*) AS n FROM entity GROUP BY entity) GROUP BY 1 ORDER BY 1").fetchall())
    stats = {"when": time.strftime("%Y-%m-%d %H:%M"), "rows": counts, "rows_total": sum(counts.values()), "pairs_blocked": pairs, "pairs_compared": done, "links": link,
             "entities": one("SELECT count(DISTINCT entity) FROM entity"), "group_sizes (11 = 11 or more)": sizes, "links_held_at_grouping": held}
    if plants:
        stats["planted_copies"] = recall(con)
        mark("score the plants")
    con.close()
    m.go = False
    m.join()
    stats.update(seconds=round(time.time() - t0, 1), seconds_by_step=marks, peak_memory_mb=round(m.peak / 1e6), peak_main_process_mb=round(psutil.Process().memory_info().peak_wset / 1e6)
                 if os.name == "nt" else None, workers=workers, duckdb_memory_mb=memory, ram_free_at_start_mb=round(free), python=os.sys.version.split()[0])
    (EV / f"run{tag}.json").write_text(json.dumps(stats, indent=1), "utf-8")
    say(json.dumps(stats, indent=1))
    return stats


def undo(a_id, b_id, why=""):
    """Take one link back for good. Later runs honour it; the entity file is rebuilt by the next run."""
    OUT.mkdir(parents=True, exist_ok=True)
    p, new = OUT / "never.csv", not (OUT / "never.csv").exists()
    with open(p, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["a_id", "b_id", "why", "when"])
        w.writerow([a_id, b_id, why, time.strftime("%Y-%m-%d %H:%M")])
