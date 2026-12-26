# moj-analytical-services/uk_address_matcher (skimmed: web-fetch of a few files, no clone, no line numbers)
- Head b15829003d81 (`git ls-remote`, end of session). Licence: MIT (`LICENSE.md`, 2025 Robin Linacre). Size 70,588 KB.

## What the code really does (`uk_address_matcher/`)
- Cheap stages run before the model: exact match, then "peeled", then trigram, then splink (`linking_model/matching/stages/`).
- `peeled.py` `PeeledAddressStage`: strips trailing locality words from a list (`common_uk_end_tokens.json`), then requires same postcode + identical rest; fallback removes punctuation but demands the **same sequence of numbers** (`regexp_extract_all(.., '[0-9]+')`); one candidate kept per row (`ROW_NUMBER`).
- SQL pipeline on DuckDB with checkpoints (`sql_pipeline/runner.py`). No fetching. Telemetry: not checked.

## Claimed vs code
- README not compared (README URL gave 404).

## Verdict: skip (main idea already in ours; UK word lists are useless for India)
`match/compare.py` already demands equal numbers in names (`:63`) and compares addresses by rare words, numbers and door/plot numbers (`:114-135`). Not seen in ours: stripping trailing city words before comparing.

**Changes nothing**.
