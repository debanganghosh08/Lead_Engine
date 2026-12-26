# adbar/courlan
- Read: installed **1.5.0** (`.venv/Lib/site-packages/courlan`); no clone. Licence: Apache-2.0 (METADATA; before v1 it was GPLv3+). GitHub last push 2026-12-10.

## What the code really does
- URL clean/normalise/filter library; no fetching.
- Tracking parameters removed by one regex: `utm_`, `fbclid/gclid/...`, `ref`, `session`, `source`, `uid` ... (`clean.py:38-45`); strict mode keeps only an allow-list (`settings.py:87`).
- Overview-page detector (`filters.py:80-83`, `:282-285`); non-crawlable and file-type filters (`filters.py:231`, `:288`).
- `UrlStore`: see `trafilatura.md`.

## Claimed vs code
- Nothing material.

## Verdict: borrow the list of tracker names
`frontier/crawl.py` `canon()` (line 48) already removes the fragment and visitor session ids, but keeps `utm_*`, `fbclid`, `gclid`, so the same page is fetched again at 1 paced request each. `graph/hubread.py:82` already strips them for member lists: do the same in `canon()`.
Caution: courlan's regex also drops `source`/`ref`, which a few sites need; strip trackers only, keep the path and other parameters.

**Changes decision: D5 -> the queue's one spelling per page also drops tracking parameters.**
