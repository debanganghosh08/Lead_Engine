# adbar/htmldate
- Read: installed **1.11.0** (`.venv/Lib/site-packages/htmldate`); no clone. Licence: Apache-2.0 (METADATA; before v1.8.0 GPLv3+). GitHub last push 2026-12-22.

## What the code really does (`core.py`)
- Offline page dating: meta tags (`article:published_time`, `datePublished`-style lists, `:83-200`), http-equiv `last-modified` (`:385-397`), then `<abbr>`/`<time>` (`:493`, `:540`), then text patterns and copyright year (`:659`, `find_date` `:790`).
- `original_date` picks first-published vs updated; `extensive_search` (default on, `:792`) guesses from free text.
- No network in the date search itself; no telemetry seen.

## Claimed vs code
- Not benchmarked here.

## Verdict: use, narrowly
"Every field carries its source": store `page_date` with method, using `extensive_search=False` so a copyright year is never sold as a fact date. `extract/detail.py` `stated_date` already covers article pages; company records (`extract/enrich.py`, `checked_at`) still hold only fetch time.

**Changes nothing** (no page-date field decided; recommend adding it beside `checked_at`).
