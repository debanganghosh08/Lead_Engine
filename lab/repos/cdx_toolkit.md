# commoncrawl/cdx_toolkit
- Commit e87b1204993b (2026-09-07). Licence: Apache-2.0 (`LICENSE`). Clone 654 KB.

## What the code really does (`cdx_toolkit/`)
- Queries the Common Crawl / Wayback CDX indexes; pages through results (`__init__.py:158-200`).
- One captured page is fetched with a `Range: bytes=offset-…` request on the WARC file (`warc.py:155-175`).
- Pacing per host inside one process: index 1.0 s, data 0.55 s, Wayback 6 s (`settings.py:8-11`, `myrequests.py:85-93`).
- Retries 429/500/502/503/504/509, doubling up to 60 s (`myrequests.py:126-139`); gives up after 100 errors (`settings.py:5`).
- User-Agent `pypi_cdx_toolkit/x` (`myrequests.py:107`). No robots, storage or telemetry.

## Claimed vs code
- Not compared.

## Verdict: borrow the idea, fetch through our Fetcher
Useful for discovery: list every host under an ATS or directory domain from the CDX index, and read a saved page by byte range (`kind="range"` already exists in `fetch/client.py`). Its 0.55 s interval and 429 retries break our rules.

**Changes nothing** (Common Crawl not yet decided as a source).
