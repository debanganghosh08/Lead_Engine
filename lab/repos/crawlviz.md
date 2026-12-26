# omarbounawarapy/CrawlViz
- Commit cc18a6fd26df (2026-12-26). Licence: Apache-2.0 (`LICENSE`). Clone 48 MB, Python.

## What the code really does (`src/crawlviz/`)
- Pacing per host:port, not per registrable domain: a worker reserves the next slot before sleeping, so two never fire together; jitter counts on top of the gap (`fetch/host_pacer.py:5-33`).
- Retry-After holds the host (`fetch/fetch_stage.py:390-392`, `host_pacer.py:35-38`), cut at 300 s (`fetch/http_failure.py:23`, `:61`). Shared growing backoff on 429/503 (`fetch_stage.py:379-384`).
- Retry: up to 3 (`fetch/settings.py:252-253`); permanent 4xx and robots refusals are not retried (`fetch/retry_stage.py:150-169`), others requeued with demotion and exponential sleep (`:170-207`).
- robots: Protego, BOM removed (`fetch/robots.py:75`); 4xx **including 429** = allow all (`:199-201`); 5xx/unreachable = closed, re-asked after 60 s (`:24`, `:202-211`); Crawl-delay capped at 60 s (`:27`).
- Priority: weighted text features + LLM score, times `1/(1 + penalty*depth)` so deep links never all become 0 (`priority/strategy.py:60-74`, `:117-122`).
- LLM providers: many translators under `llm/` (not read). Queue/storage: not read.
- Telemetry: a local websocket UI, default host `localhost` (`telemetry/ui_websocket_gateway.py:69`, `:96-106`); grep found no analytics library.

## Claimed vs code
- README not compared.

## Verdict: skip (crawls on after refusals; needs an LLM)
One useful note: subtracting a depth penalty drives priorities to 0; multiplying does not. Ours already keeps order by `url.prio`.

**Confirms: D7** (a 429 on robots.txt must not open the site, as it does here).
