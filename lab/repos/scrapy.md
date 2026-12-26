# scrapy/scrapy
- Commit 5a327c210739 (2026-12-22). Licence: BSD 3-clause (`LICENSE`, Scrapy developers). Shallow clone 7 MB.

## What the code really does
- Fetch: Twisted downloader; one "slot" per **hostname**, not registrable domain (`scrapy/core/downloader/__init__.py:445-455`); delay enforced per slot (`:511-525`). Defaults 16 total, 8 per domain, delay 0 (`settings/default_settings.py:291-292,321`).
- Retry: 408, **429**, 500, 502, **503**, 504, 522, 524, twice, lower priority (`default_settings.py:608-610`, `downloadermiddlewares/retry.py:165-176`). No Retry-After or backoff anywhere (grep).
- AutoThrottle (off by default): delay = mean(old, latency/target), never lowered by a non-200 (`extensions/throttle.py`, `_adjust_delay`).
- robots: **off by default** (`default_settings.py:612`); Protego parser (`:613`); download error → parser None → allowed (`downloadermiddlewares/robotstxt.py` `_robots_error`, `process_request_2`: `if rp is None: return`). Status is not checked in `_parse_robots`, so a 5xx body is parsed as rules.
- Queue: priority queue per slot, least-busy slot first, round-robin on ties (`pqueues.py:329-465`, `_next_slot` `:412-426`). `JOBDIR` = pickled disk queues + `requests.seen` file (`core/scheduler.py:424-451`, `dupefilters.py:72-90`).
- Storage/extraction: your spider's job; feed exports.
- Sent home: nothing found. A telnet console listens on 127.0.0.1:6023 by default (`default_settings.py:666-668`).

## Claimed vs code
- Nothing material; docs state robots and AutoThrottle are opt-in.

## Verdict: skip as our fetcher; borrow one idea
To meet our rules it needs: registrable-domain `download_slot`, own retry codes, own robots failure rule, cross-process ledger, SSRF check. That is most of `fetch/`.
The D1 race should therefore run Scrapy **with those overrides** on the fake web and measure pages/s, RSS and refusals honoured at 6/25/50 parallel. Speed alone on stock settings would compare different behaviour.
Idea (only if one site ever holds several hosts): least-busy-slot selection.

**Confirms: D3, D7** (D1 stays open until raced; reading favours ours).
