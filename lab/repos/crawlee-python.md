# apify/crawlee-python
- Commit ad088b73263e (2026-12-23). Licence: Apache-2.0 (`LICENSE`). Shallow clone 58-71 MB (over the 40 MB guide: note for next time).

## What the code really does (paths under `src/crawlee/`)
- SQL queue: table of JSON requests with `sequence_number`, `is_handled`, `time_blocked_until`, `client_key` (`storage_clients/_sql/_db_models.py:202-241`); index `(queue, is_handled, sequence_number)` (`:207-213`).
- Take work: oldest unhandled, unleased rows, then lease 300 s (`_request_queue_client.py:99`, `:448-464`); `skip_locked` on Postgres/MySQL (`:471-473`), conditional UPDATE..RETURNING on SQLite (`:502-515`). No numeric priority, only front/back (negative numbers).
- SQLite: WAL, synchronous=NORMAL (`_storage_client.py:308-309`).
- Retry: 3 per request + 10 session rotations (`crawlers/_basic/_basic_crawler.py:296-298`). `retry_on_blocked=True` by default, "attempts to bypass bot protections" (`:301`, `:348`). Session "blocked" codes 401/403/429 cause rotation, not a stop (`sessions/_session.py:33`).
- 429: backoff / Retry-After only if you use `ThrottlingRequestManager` with a listed domain (`_basic_crawler.py:1747-1757`; `request_loaders/_throttling_request_manager.py:405-440`).
- robots: **off by default** (`_basic_crawler.py:311`); 5xx = disallow all, any 4xx **including 429** = allow all (`_utils/robots.py:60-66`); Protego.
- Browser path generates fingerprints (`browsers/_browser_pool.py:131-175`, browserforge).
- Sent home: nothing found (OpenTelemetry instrumentor is opt-in, `otel/`).

## Claimed vs code
- Not checked against README.

## Verdict: skip the crawler; queue design confirms ours
Block-evasion defaults and fingerprinting break our rules 4. Our per-run SQLite (`frontier/crawl.py:29-37`) already has priority and per-site order, and one process per run (`run.pid`) makes leases unnecessary.
If a run is ever shared by several processes, copy the lease idea: `lease_until` on `site`, claim with `UPDATE ... RETURNING`.

**Confirms: D5** (and D2: cross-process state belongs in SQLite with a lease).
