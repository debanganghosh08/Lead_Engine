# adbar/trafilatura
- Read: installed release **2.4.0** (`.venv/Lib/site-packages/trafilatura`, `courlan` 1.5.0); no clone. Upstream HEAD a127766501 (2026-12-15).
- Licence: Apache-2.0 (dist-info METADATA `License-Expression`). Size: not measured (installed package).

## What the code really does
- Fetch: urllib3 or pycurl (`trafilatura/downloads.py:358`). SSRF check on the connected IP (`downloads.py:121-134`, `is_global`).
- Retry: retries 429 and 503 (`downloads.py:95`, `:211-227`), status retries 2 (`:103`), backoff/Retry-After cap 30 s (`:100`).
- TLS: an SSL error is retried with verification OFF, on by default (`downloads.py:361-368`, `settings.cfg` INSECURE_SSL_FALLBACK=on). HEAD live check never verifies (`:389-390`).
- User-Agent can rotate at random from config (`downloads.py:192-193`).
- robots: stdlib RobotFileParser (`spider.py:216-227`); a failed robots fetch gives None = crawl everything (`spider.py:230-236`, `:110`). Fail-open.
- Queue: courlan `UrlStore`, in memory, per-host deques pickled + compressed (`courlan/urlstore.py:54-81`); per-host time gap and rotation (`urlstore.py:601-633`). Default delay 5 s (`urlstore.py:725-732`).
- Crawl order: overview pages (`/category/ /tag/ /page/ ?p=N` ...) jump the queue (`spider.py:278-292`, regex `courlan/filters.py:80-83`).
- Sitemaps: robots.txt `Sitemap:` lines first, then fixed guesses (`sitemaps.py:49`, `:319-322`); 50 MB cap (`:59`, `:308-311`); visit cap (`:324`).
- Dedup: Charikar simhash of extracted text (`deduplication.py:91-144`).
- Telemetry: none found (grep telemetry/posthog/sentry/analytics).

## Claimed vs code
- METADATA says "efficient and polite processing of download queues": pacing is real, but 429/503 are retried and robots fails open.

## Verdict: use for article text only (already done); never its downloader
`extract/detail.py` `article()` now calls `bare_extraction` on saved pages and keeps a date only when the page states one.
Ideas left: list/overview URLs first; sitemaps from robots.txt before guesses; simhash for near-duplicate pages (we hash bytes only, `frontier/crawl.py:295`).
Do not use its downloader or spider (TLS fallback, retries after refusal).

**Confirms: D1, D7** (its downloader breaks three of our rules; robots failure = closed is right).
