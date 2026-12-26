# internetarchive/Zeno
- Commit 1560946c3b17 (2026-12-04). Licence: **AGPL-3.0** (`LICENSE`): ideas only, no code. Clone 2.5 MB, Go.

## What the code really does (`internal/pkg/`)
- Per-host token bucket that adapts: 429/403/408/425 -> exponential penalty window; 5xx -> refill rate halves each time; success restores it gradually and forgets failures (`archiver/ratelimiter/adjust.go`, `adjustOnFailure`, `onSuccess`).
- Idle host buckets are evicted (LFU cap, cleanup loop) (`ratelimiter/manager.go:55-130`).
- Retry: 5xx/408/425/429 retried in the same worker after `retry*2` s; the bucket is **not** consulted inside that loop (`archiver/general/archiver.go:56-61`, `:97-127`).
- robots: no reference found in Go sources. Queue: local SQLite (`source/lq/`). Sentry logging only if a DSN is set (`log/config.go:204`).

## Claimed vs code
- Not compared.

## Verdict: skip the code; borrow one idea
We park a site for one run on 429/503 (`fetch/ledger.py:68` `park`), and the next run asks again at full pace. Remember it: on park, write a per-site slow-down that later runs honour and relax slowly. It needs its own column: `site.delay` is overwritten on every request (`ledger.py:135-138`).

**Changes decision: D2 -> the ledger also keeps a slow-down per site across runs.**
