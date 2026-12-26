# TeamHG-Memex/autopager
- Commit 990e480bee9f (2026-04-08). Licence: `setup.py` says MIT but there is no LICENSE file: **ideas only**. Clone 41 MB.

## What the code really does (`autopager/`)
- Finds pagination links with a CRF over up to 2,500 links of a page, labels PAGE / PREV / NEXT (`autopager.py:105-119`, `limits.py:5-8`).
- Features per link: text is a digit, `rel`, character n-grams of text and CSS classes, query parameter names, path has `page` or `/p/2`, a number in the path (`model.py:67-112`); plus previous link text being i-1 (`model.py:1-15`).
- Needs sklearn-crfsuite + parsel (`setup.py:27-30`); model loaded with pickle (`autopager.py:66`). No fetching.

## Claimed vs code
- Not benchmarked.

## Verdict: skip (rules already there)
`graph/hubread.py` now finds next pages of a list by numbers, letters and "next / show more" (`_page_links`, `next_page`). Check it against this model's extra signals if a list's page 2 is ever missed: `rel=next` and `?page=N` / `/page/N`.

**Changes nothing**.
