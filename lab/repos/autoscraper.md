# alirezamika/autoscraper
- Commit 68a818158c67 (2026-07-29). Licence: MIT (`LICENSE`, 2020 Alireza Mika). 197 KB, one main file.

## What the code really does (`autoscraper/auto_scraper.py`)
- Rule learning from one example value, no model: find the node holding it, record the path to the root as (tag, {class, style}, sibling index) (`:261-297`, `_get_valid_attrs` `:124-133`).
- Applying: walk down with `findAll(tag, attrs, recursive=False)` at every level, so **all sibling rows matching the path come back**; the stored index is used only at the last step (`:330-371`).
- Optional fuzzy attribute match; rules saved as JSON (`:53-93`).
- Fetch: `requests.get` with a **hard-coded Mac browser User-Agent** (`:45-48`, `:104`); no robots, retry, pacing or queue.
- Telemetry: none seen.

## Claimed vs code
- Not compared. Note: utility-class sites (changing `class`/`style`) will break exact paths.

## Verdict: skip
Our `extract/rows.py` and `graph/hubread.py` already find repeating blocks without needing an example. Its "one known value -> its tag path" trick remains a fallback for a list they miss. Never use its fetcher.

**Changes nothing**.
