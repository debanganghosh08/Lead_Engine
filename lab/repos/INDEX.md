# Repositories read in code (2026-12-26)

## Act on these (paths in ours are under `src/lead_engine/`, line numbers as of 2026-12-26 evening)
| # | Idea | Source file:line | Where in ours |
|---|---|---|---|
| 1 | robots: count misspelt `Disallow`/`User-agent`, lines without a colon, and `Request-rate` (ran ours: no rule, no delay) | google `robots.cc:215-252`; protego `_protego.py:18-31`, `:55-100`, `:224-239` | `fetch/robots.py` `parse_robots` `:20`, `:26`, `:33`, `:37` |
| 2 | Named people: ran ours, `no.reply@`/`no_reply@` are typed `personal_name`, `do-not-reply@` passes; `events@`, `procurement@`, `recruiter@` are `unknown`, which export leaves out (`app/export.py:33`) | mixmax `src/index.js` (one list) | `extract/contacts.py` `ROLE` `:12`, `clean_email` `:43-50` |
| 3 | Drop `utm_*`, `gclid`, `fbclid` in the queue's one spelling per URL (ran ours: kept) | courlan `clean.py:38-45` | `frontier/crawl.py` `canon()` `:48-57` (pattern at `graph/hubread.py:82`) |
| 4 | Keep a slow-down per site after 429/5xx across runs; relax it slowly (idea only, AGPL) | Zeno `ratelimiter/adjust.go:9-30`, `:38-60` | `fetch/ledger.py` `park` `:68`; new column, `site.delay` is overwritten `:135-138` |
| 5 | Take `telephone`/`email` from microdata too (ran ours: `content=` values give nothing) | extruct `w3cmicrodata.py:192-240` | `extract/contacts.py` `read()`, JSON-LD block `:113-120` |
| 6 | Pick Overture files from the STAC index; refresh from the release changelog | overturemaps `core.py:201-208`, `changelog.py:97-175` | `bulk/overture.py` `blocks(only_files=)` `:56-62` |
| 7 | List a job system's tenants from the Common Crawl index, fetched through our Fetcher | cdx_toolkit `__init__.py:158-200` | `jobs/find.py` (tenant discovery) |
| 8 | Store a page's own date with how it was found, never a guess | htmldate `core.py:790-792` (`extensive_search=False`) | `extract/enrich.py`, beside `checked_at` |
Ideas 1-3 and 5 were checked by running our code; 4 and 6-8 by reading only.

## All 23
| Repo | Licence | Verdict | One idea | file:line |
|---|---|---|---|---|
| scrapy/scrapy | BSD-3 | skip as fetcher; race it with our rules on | least-busy-slot order | `pqueues.py:412-426` |
| apify/crawlee-python | Apache-2.0 | skip | lease in the queue if runs share | `_request_queue_client.py:448-464` |
| VIDA-NYU/ache | Apache-2.0 | borrow | hub learns from its targets | `LinkClassifierBuilder.java:170-191` |
| adbar/trafilatura | Apache-2.0 | use for text (done), never its downloader | simhash near-duplicates | `deduplication.py:91-144` |
| scrapinghub/extruct | BSD-3 | use for microdata (done) | microdata contacts | `w3cmicrodata.py:192-240` |
| moj-analytical-services/splink | MIT | skip, `match/` has it (skimmed) | down-weight common values | `comparison_level.py` |
| unclecode/crawl4ai | Apache-2.0 + credit clause | borrow (skimmed) | validate a recipe before keeping it | no line numbers |
| strelov1/freehire | MIT | taken in `jobs/recognise.py` (skimmed) | board detection | `atsdetect.go:153-174` |
| google/robotstxt | Apache-2.0 | borrow | typo keys | `robots.cc:215-252` |
| scrapy/protego | BSD-3 | use or borrow | Request-rate, no colon | `_protego.py:55-100` |
| adbar/courlan | Apache-2.0 | borrow | tracker names | `clean.py:38-45` |
| adbar/htmldate | Apache-2.0 | use narrowly | page date with its method | `core.py:790-792` |
| alirezamika/autoscraper | MIT | skip | learn a list from one value | `auto_scraper.py:261-371` |
| TeamHG-Memex/autopager | setup.py MIT, no LICENSE | skip | next-page signals | `model.py:67-112` |
| internetarchive/Zeno | AGPL-3.0 | ideas only | adaptive per-site bucket | `ratelimiter/adjust.go:9-30` |
| alufers/mitmproxy2swagger | pyproject MIT, no LICENSE | skip | propose, then approve endpoints | `mitmproxy2swagger.py:384-414` |
| OvertureMaps/overturemaps-py | MIT | borrow two things | STAC index | `core.py:201-208` |
| commoncrawl/cdx_toolkit | Apache-2.0 | borrow, via our Fetcher | hosts from the CDX index | `__init__.py:158-200` |
| mixmaxhq/role-based-email-addresses | MIT | use part of the list | role words | `src/index.js` |
| abrahamperz/bytecrawl | MIT | skip | OPIC link cash | `strategies.py:24-99` |
| GateNLP/ultimate-sitemap-parser | GPL-3.0 | ideas only | size, depth, loop limits | `fetch_parse.py:64-69` |
| omarbounawarapy/CrawlViz | Apache-2.0 | skip | depth as factor, not subtraction | `priority/strategy.py:60-65` |
| moj-analytical-services/uk_address_matcher | MIT | skip, `match/` has it (skimmed) | strip trailing city words | `peeled.py` |

Skimmed only: splink, crawl4ai, freehire, uk_address_matcher. Read from installed packages, not clones: trafilatura, extruct, courlan, htmldate. No cloned code was installed or run.
For the manager: (a) clones over 1 MB, not in `STORAGE_LOG.md` (not my folder): scrapy 7, crawlee 71, ache 9, protego 21, Zeno 2.5 (twice), ByteCrawl 2, CrawlViz 66 MB; all deleted.
(b) `scripts/clone.sh:8-9` size gate never works: the API reply is one line, so all its digits are glued together.
