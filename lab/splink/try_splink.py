"""Splink 5 on the same cleaned rows and the same planted copies as our own matcher (home/ was filled by make_sample.py + a run)."""
import csv, json, shutil, threading, time
from pathlib import Path
import duckdb
import splink.comparison_level_library as cll
import splink.comparison_library as cl
from splink import Linker, SettingsCreator, block_on
from splink.backends.duckdb import DuckDBAPI

H = Path(__file__).parent / "home"
t0 = time.time()
con = duckdb.connect()
con.execute(f"SET memory_limit='3GB'; SET threads=8; SET temp_directory='{(H / 'cache' / 'duckdb').as_posix()}'; ATTACH '{(H / 'cache/match/work.duckdb').as_posix()}' AS w (READ_ONLY)")
con.execute("""CREATE TABLE s AS SELECT rec.id AS unique_id, src, array_to_string(list_sort(toks), ' ') AS nm, toks, g.phones, g.phones[1] AS p1,
    CASE WHEN NOT coalesce(d.portal, false) THEN rec.dom END AS dom, CASE WHEN NOT coalesce(d.portal, false) AND NOT coalesce(d.chain, false) THEN rec.dom END AS dom1, pc, lat, lon, CASE WHEN len(aw) > 1 THEN list_distinct(aw) END AS aw, coalesce(money, '-') AS money,
    floor(lon / 0.004)::INT AS x1, floor(lat / 0.004)::INT AS y1, floor(lon / 0.004 + 0.5)::INT AS x2, floor(lat / 0.004 + 0.5)::INT AS y2, r.rw
    FROM w.rec LEFT JOIN w.dom_use d USING (dom) LEFT JOIN (SELECT rid, list(left(t, 4)) AS rw FROM w.rare GROUP BY 1) r USING (rid)
    LEFT JOIN (SELECT rid, list(p) AS phones FROM (SELECT rid, unnest(phones) AS p FROM w.rec) JOIN w.phone_use USING (p) WHERE NOT shared GROUP BY 1) g USING (rid)""")
db = DuckDBAPI(con)
share = lambda n: cll.CustomLevel(f"len(list_intersect(aw_l, aw_r)) >= {n} * least(len(aw_l), len(aw_r))", f"addresses share {n}")  # noqa: E731
words = lambda n: cll.CustomLevel(f"len(list_intersect(toks_l, toks_r)) >= {n} * greatest(len(toks_l), len(toks_r))", f"names share {n}")  # noqa: E731
st = SettingsCreator(link_type="dedupe_only", retain_matching_columns=False, blocking_rules_to_generate_predictions=[
        block_on("phones", arrays_to_explode=["phones"]), block_on("dom1"), block_on("pc", "nm"), block_on("x1", "y1", "rw", arrays_to_explode=["rw"]), block_on("x2", "y2", "rw", arrays_to_explode=["rw"])],
    comparisons=[
        cl.CustomComparison([cll.NullLevel("nm"), cll.ExactMatchLevel("nm", term_frequency_adjustments=True), cll.JaroWinklerLevel("nm", 0.95), words(0.6), cll.JaroWinklerLevel("nm", 0.85), words(0.3), cll.ElseLevel()], "name"),
        cl.ArrayIntersectAtSizes("phones", 1), cl.ExactMatch("dom").configure(term_frequency_adjustments=True), cl.DistanceInKMAtThresholds("lat", "lon", [0.05, 0.16, 0.5, 2, 10]), cl.ExactMatch("pc"),
        cl.CustomComparison([cll.NullLevel("aw"), share(0.8), share(0.5), share(0.25), cll.ElseLevel()], "address"), cl.ExactMatch("money")])
lk = Linker(db.register("s"), st)
lk.training.estimate_probability_two_random_records_match([block_on("nm", "phones", arrays_to_explode=["phones"]), block_on("nm", "dom1")], recall=0.6)
lk.training.estimate_u_using_random_sampling(max_pairs=5e6, seed=1)
lk.training.estimate_parameters_using_expectation_maximisation(block_on("nm", "pc"))
lk.training.estimate_parameters_using_expectation_maximisation(block_on("p1"))
t1 = time.time()
pr = lk.inference.predict(threshold_match_weight=-5).physical_name
con.execute(f"COPY (SELECT match_weight AS w, unique_id_l AS a, unique_id_r AS b FROM {pr}) TO '{(H / 'splink_links.parquet').as_posix()}'")
t2 = time.time()
key = {r["plant_id"]: r["real_id"] for r in csv.DictReader(open(H / "evidence/match/plant_key.csv", encoding="utf-8"))}
con.execute(f"CREATE VIEW l AS SELECT * FROM '{(H / 'splink_links.parquet').as_posix()}'; CREATE VIEW e AS SELECT id, entity FROM '{(H / 'data/match/entity.parquet').as_posix()}'")
con.execute("CREATE TABLE k (p VARCHAR, r VARCHAR)")
con.executemany("INSERT INTO k VALUES (?, ?)", list(key.items()))
con.execute("CREATE TABLE ke AS SELECT p, r, entity FROM k JOIN e ON e.id = r")
out = {"splink": "5.0.0", "rows": con.execute("SELECT count(*) FROM s").fetchone()[0], "seconds_train": round(t1 - t0, 1), "seconds_predict": round(t2 - t1, 1), "pairs_scored_above_-5": con.execute("SELECT count(*) FROM l").fetchone()[0], "by_weight": {}}
for w in (0, 4, 8, 10, 12, 14, 16, 18, 20, 22, 25):
    f, bad = con.execute(f"""WITH h AS (SELECT ke.p, bool_or(e.entity = ke.entity) AS ok, bool_or(e.entity <> ke.entity) AS wrong FROM (SELECT a, b, w FROM l UNION ALL SELECT b, a, w FROM l) z JOIN ke ON ke.p = a JOIN e ON e.id = b WHERE z.w >= {w} GROUP BY 1)
        SELECT count(*) FILTER (ok), count(*) FILTER (wrong) FROM h""").fetchone()
    n = con.execute(f"SELECT count(*) FROM l WHERE w >= {w} AND a NOT LIKE 'plant%' AND b NOT LIKE 'plant%' AND a NOT LIKE 'atp:%' AND b NOT LIKE 'atp:%'").fetchone()[0]
    aa = con.execute(f"SELECT count(*) FROM l WHERE w >= {w} AND a LIKE 'atp:%' AND split_part(a, ':', 2) = split_part(b, ':', 2)").fetchone()[0]
    out["by_weight"][w] = {"plants_found": f, "plants_also_linked_elsewhere": bad, "links_inside_overture": n, "two_branches_of_one_official_list_linked": aa}
(H.parent / "result_splink.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
lk.misc.save_model_to_json(str(H.parent / "model.json"), overwrite=True)
