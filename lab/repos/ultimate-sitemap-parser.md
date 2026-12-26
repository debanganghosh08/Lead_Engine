# GateNLP/ultimate-sitemap-parser
- Commit 6f532e9daed4 (2026-11-26). Licence: **GPL-3.0** (`LICENSE`): ideas only, no code. Clone 860 KB.

## What the code really does (`usp/`)
- robots.txt sitemaps first (`tree.py:85-105`), then **all 14 guessed paths** even when robots already listed some (`tree.py:23-38`, `:108-117`): up to 14 extra requests per site.
- Retry: 5 tries, 1 s apart (`helpers.py:151-190`); retryable includes 400, 408, **429**, 500, 502, 503, 504 (`web_client/abstract_client.py:8`). Retry-After: not found in `helpers.py` or `web_client/`.
- Wait between requests is optional, random 0.5-1.5x (`abstract_client.py:236-256`).
- Limits: 100 MB per sitemap, also after unzip (`fetch_parse.py:64`, `:178`), depth 11 (`:69`, `:109`), loop detection over parent and redirect URLs (`:121`, `:166`).
- XML hardening: DOCTYPE/ENTITY refused, no parameter entities (`fetch_parse.py:460-462`).
- robots rules are not applied (file used only for `Sitemap:` lines, as far as read). Telemetry: none seen.

## Claimed vs code
- README not compared.

## Verdict: skip (GPL, retries after 429)
If we add sitemap reading (`fetch/client.py` `sitemaps()` returns the addresses; nothing reads them yet): robots-listed first and guess only when none, depth and size limits, loop set, refuse DOCTYPE, check the unzipped size.

**Changes nothing**.
