# abrahamperz/ByteCrawl
- Commit c65552d6e7f8 (2026-12-07). Licence: MIT (`LICENSE`, 2026). 1.1 MB.

## What the code really does (`src/bytecrawl/crawl/`)
- One loop: pop best URL, fetch, extract links, score, push (`base.py:58-134`); in-memory heapq frontier (`frontier.py`).
- Scoring options: BFS; SharkSearch (child inherits parent relevance with decay, `strategies.py:24-59`); **OPIC**: each page holds "cash", split among its out-links on visit; next URL = most cash (`:61-99`).
- A blocked or 429 page is counted and the crawl goes on with other pages of the same site (`base.py:85-99`). No parking.
- No robots or pacing seen in the loop (fetcher not audited).

## Claimed vs code
- Not compared.

## Verdict: skip the code, borrow OPIC
OPIC needs no model and no second pass: a column of cash per queued URL, updated as pages arrive. `graph/engine.py` already promotes sites by in-link count, so use it only if hub ordering proves weak.

**Changes nothing**.
