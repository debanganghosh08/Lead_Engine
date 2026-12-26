# scrapy/protego
- Commit 637906185b2a (2026-12-02). Licence: BSD 3-clause (`LICENSE`, Protego developers). Clone 21 MB (mostly test data).

## What the code really does (`src/protego/`)
- Parser + matcher only; no network, storage or telemetry.
- Accepts misspelt Disallow (`_protego.py:18-25`), `useragent` / `user agent` (`:27`), and lines with **no colon** (`Disallow /x`) (`:55-100`).
- Reads `Crawl-delay` and also `Request-rate` and `Visit-time` (`:29-31`, `:224-239`).
- Groups with the same agent merge; a `*` inside an agent name is also tried without it (`:197-216`); best match by score (`:244-260`).

## Claimed vs code
- Nothing material found.

## Verdict: use, or borrow three rules
Ours (`fetch/robots.py`): a line without `:` is dropped (`if ":" not in line`), misspellings are ignored, `Request-rate` is never read, so a site asking for 1 request per 10 s gets 1 per second. `parse_robots` returns `delay` already: fold `request-rate n/s` into it (`delay = max(delay, s/n)`), accept typos and colon-less lines.
Alternative: take protego as a dependency (BSD, small) and keep our fetch-state rules around it.

**Changes decision: D7 -> besides half files, the parser must also read typos, colon-less lines and Request-rate (same point as `robotstxt.md`).**
