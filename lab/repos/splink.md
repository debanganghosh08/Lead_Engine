# moj-analytical-services/splink (skimmed: web-fetch of 4 files, no clone, no line numbers)
- Head 0f7d6296c8d6 (`git ls-remote`, end of session). Licence: MIT (`LICENSE`, 2020 Ministry of Justice). Size 120 MB.

## What the code really does (`splink/internals/`)
- Candidate pairs come from SQL blocking rules; each rule excludes pairs already made by earlier rules (`blocking.py`: `exclude_pairs_generated_by_all_preceding_rules_sql`, `block_using_rules_sqls` keeps `min(match_key)` per pair).
- Term-frequency adjustment: agreeing on a common value counts less, `log2(u_exact) - log2(greatest(tf_l, tf_r, minimum))` (`comparison_level.py` `_tf_adjustment_sql`; `term_frequencies.py` count/total).
- Clusters: iterative SQL loop to the smallest node id until no edge crosses clusters (`connected_components.py` `solve_connected_components`).
- No fetch/robots/queue. Telemetry: not checked.

## Claimed vs code
- README not compared. Salting not seen in the files read.

## Verdict: skip (ideas already in ours)
`match/` already blocks on narrow keys (`block.py`), scores points like log-odds with call-centre numbers weak (`compare.py:157-164`) and counts word rarity (`clean.py` `profile`). Splink's term-frequency formula is the reference if those points are ever tuned.

**Changes nothing**.
