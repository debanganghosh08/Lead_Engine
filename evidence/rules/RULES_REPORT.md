# Rules audit of the lead engine, 26 December 2026

Checked against Part B of `Content_System/71_LEAD_ENGINE_BUILD_PROMPT_DEC26.md`, `docs/AGENT_RULES.md` and `DECISIONS.md` (D1 to D10).
Auditor did not write the code and changed none of it. No web request was made. Databases were opened read-only.
Runs were still live, so the counts below carry the clock time they were taken at. Code was read at commit `a62adc6` plus the uncommitted changes on disk at 19:32.

**How to repeat any number.** Start each command with
`cd /c/Projects/AIOS/Content_creation_starting/lead_engine && source ./env.sh && $PY -I -X utf8 evidence/rules/<script>.py`

| Script | Checks |
|---|---|
| `pace.py` | 2, 7 |
| `refusals.py` | 3, 5, 6 |
| `robots_check.py` | 4 (own RFC 9309 matcher, longest match wins) |
| `data_check.py` | 9 |
| `export_probe.py` | 8, 9 (offline, imports the engine's exporter and URL guard) |
| `app_probe.py` | 10 (calls the app object in process, no socket) |

## 1. Table

| # | Rule | How checked | Number | Verdict | Where |
|---|---|---|---|---|---|
| 1a | One door to the internet (B2) | grep of `src`, `scripts` | All site traffic uses the Fetcher. 2 exceptions reach the net and are not in DECISIONS.md | **break, small** | `fetch/line.py:10-22`, `scripts/clone.sh:8` |
| 1b | Chrome cut off (D8) | read code | `--host-resolver-rules=MAP * ~NOTFOUND`, every request answered by the Fetcher | pass by reading; WebSocket to 127.0.0.1 **unsure** | `adapters/learn.py:250` |
| 1c | Libraries that fetch by themselves | grep | tldextract has no list URL, XML parser has `no_network`, no DuckDB httpfs or s3 | pass | `fetch/guard.py:65`, `extract/data.py:45` |
| 2a | 1.0 s between requests, booking times | `pace.py`, 19:31:53, 72,374 requests, 59 runs | before 19:04: 0 of 35,283 pairs; after: 0 of 26,967. Smallest gap 1.05 s | pass on booking times | |
| 2b | 1.0 s between real sends | same | Real sends are not in the log. Pairs booked under 1.0 s after the previous answer: 23,466 before, 6,318 after | **unsure** before 19:04 | `request` stores only the booking time |
| 2c | Crawl-delay (B2.2) | same, 404 origins with a delay | 9 before, 1 after | **break** | `fetch/client.py:502` |
| 2d | One in flight per site | same | 0 before, 0 after; 18 pairs can't be judged, first request has no end time | pass | |
| 3a | Nothing after parking, same run (B2.4) | `refusals.py`, 19:32:13, 702 parked pairs | 0 | pass | |
| 3b | Parked in one run, asked by another the same day | same | 90 sites, 1,362 requests, 1,153 of them Overture files on amazonaws.com | **unsure** (letter allows it) | parking is per run name |
| 3c | 20 h rule for job boards | same | after the code went in (commit 18:14:11): 0. Before: keka.com 3, darwinbox.in 1, myworkdayjobs.com 3 | pass since 18:14 | `jobs/check.py:30, 42-44` |
| 4 | robots before every page (B2.1) | `robots_check.py`, 47,015 non-robots requests, big-1 15,155 | disallowed 0; closed origins 0; no stored answer 0 | pass, with the limit in section 3 | |
| 5a | Stop after 429, 503 | `refusals.py` | 41 run+site pairs, 0 requests after, all parked | pass | |
| 5b | Two refusals in a row park the site | same | 0 not parked, 0 asked after (97 pairs at 19:27) | pass | |
| 5c | 401/403 drops the URL (B2.4) | same, 19:32:53 | **21** asked again in the same run, big-1 14 and growing; 836 refused URLs in all | **break, live** | `fetch/client.py:454-456, 495-529` |
| 5d | Bot-check scripts never answered (D9) | SQL on `url` | 4 requests to luma.com, 18:18:15 to 18:19:16, none since | pass since 18:25 (D9 says 2 calls, the log has 4) | `adapters/learn.py:67` |
| 5e | Calls with a key are left alone (D10) | SQL on `url`, read code | 4 sent: 3 to typesense.net (techstars), 1 to posthog.com (hackerearth) | **break, small** | sent at `learn.py:98`, tested at `:278` |
| 6a | Never-list | `refusals.py` | 0 requests | pass | |
| 6b | Generic User-Agent, no cookies, proxy or referer | read code; headers are not logged | `LeadEngineBot/0.1`, DummyCookieJar, `trust_env=False` | pass by reading | `fetch/client.py:39, 249-250, 383` |
| 7 | 50 in flight at most | sweep over t0/t1 | 50 at 19:11:36.619 | pass, at the limit | |
| 8a | SSRF guard, spellings | `export_probe.py` | 24 private or odd spellings, all refused | pass | `fetch/guard.py` |
| 8b | SSRF guard, DNS answers and redirects | 342 of the engine's own tests run by me (`test_guard`, `test_rules`, `test_app`); SQL | all pass; 22 logged requests refused as `private_address`, 0 got a status | pass | `fetch/client.py:262-265` |
| 8c | Resolver switch only in tests | grep `resolver=` | only in `tests/` | pass | |
| 9a | Each phone and email has link, date, **method** (B3.1) | `data_check.py`, `export_probe.py` | link and date: 0 missing on the main phone and email. Method: no column. Second numbers and WhatsApp: none of the three | **break** | `app/export.py:16-18, 38-40` |
| 9b | Mobiles marked, switch to leave them out (B3.2) | same | main phone marked. `more_phones` and `whatsapp` unmarked. `grow` on the command line has no switch | **break** | `cli.py:128, 157-161` |
| 9c | Suppression list that **every** export respects (B3.2) | `export_probe.py` with made-up rows | page, job and adapter exports ignore it. `data/suppression.txt` does not exist yet | **break** | `app/export.py:63`, `cli.py:65`, `app/server.py:247`, `extract/__main__.py:49` |
| 9d | Named people off by default (B3.2) | read exports | one adapter export is a list of people | **break, small** | `adapt-www-commudle-com-communities-1226-1827` |
| 9e | Personal emails out by default | big-1 `lead` table, by eye | 367 `personal_name` and 393 `unknown` held back. Of 55 exported first.last shapes without a role word I read 45: none is clearly a person | pass on this sample | |
| 9f | Formula guard, CSV and XLSX (B2.9) | hostile page through the real extractor and exporter | data cells safe. A page heading `=1+1` became a live formula in the About sheet | **break** | `app/export.py:110`; headers `:72, :94` |
| 9g | No OpenStreetMap mixed in (B3.3) | exports, big-1, `companies.parquet` (1,673,451 rows) | 0; sources are only Overture, GLEIF and All The Places | pass | |
| 9h | Licence travels with the rows (B3.3) | `data_check.py` | grow exports: empty in 100 of 100 and 528 of 528. big-1: all filled | **break** | `graph/api.py:39` |
| 10a | App on 127.0.0.1 only, no cross-site use | `app_probe.py` | foreign Host 403; POST without the app header 403; preflight 405; no CORS header | pass | `app/server.py:27-38, 256` |
| 10b | Path traversal | same, 8 tries | all 404 | pass | `app/server.py:41-47, 61-65, 241` |
| 11a | Private sources stay out (B3.5) | grep | only named in the rules, `ATTRIBUTION.md` and one comment | pass | `fetch/verdict.py:3` |
| 11b | Owner's keys, name, email | `git log -p --all`, logs, runs, exports | 0 | pass | |
| 11c | AI credit lines | commit messages, authors | 0 | pass | |

## 2. Breaks, worst first

### 1. The suppression list does not cover every export (9c)
Someone who asks to be removed can still go out in a file.
- `write()` reads the list; `write_rows()` does not. Page, job and adapter exports call `write_rows()` directly. A made-up suppressed row came out in the test.
- In company exports a suppressed mobile is removed from `phone` but still shows in `whatsapp`.
- A number typed as `98123 45678` in the list does not match.
- Suppressing a whole domain works.
- **How bad:** high for a product, no harm yet, because no list exists.

### 2. Company exports lose source, method, type and licence (9a, 9b, 9h)
In `grow-kerala-software-2` (528 rows): `more_phones` filled in 162, `more_emails` in 105, `whatsapp` in 73, none with link, date or type, so mobiles there are unmarked. `licence` is empty in all 528. big-1's records do hold url, date, method and type for each value; the exporter drops them.
- **How bad:** high for a product. The stored records keep source, date and method, so files can be written again after a fix. The licence of grow rows is set to nothing in the code (`graph/api.py:39`) and has to be filled there.

### 3. A refused URL is asked again in the same run, live (5c)
21 at 19:32:53: big-1 14, grow-uk-eng-2 3, grow-uk-eng-3 3, one adapter run 1. By kind: 17 robots.txt, 3 redirects, 1 API call.
- Cause: a 401/403 only counts a strike, the URL is not remembered (`client.py:454-456`). `http://` and `https://` of one site redirect to the same robots.txt, and the answer is stored only under the first (`client.py:495-529`).
- Worst single case: agindustries.org.uk, 401, asked three times in grow-uk-eng-3, 18:30:32 to 18:30:47.
- **How bad:** low per site (one extra request, paced), but it is the letter of B2.4 and it still happens. Reported to the lead during the audit.

### 4. A page can put a live formula into the Excel file (9f)
A page with `<h1>=1+1</h1>` went through the real extractor and exporter; cell B1 of the About sheet has type formula. The loop that forces text covers only the Leads sheet from row 2. The CSV header and XLSX header are also unguarded, but scraped column names are cleaned (`=cmd()` became `cmd`), so that path looks closed for tables.
- **How bad:** medium. The text comes from strangers' pages; the user must open the file.

### 5. Crawl-delay ignored for a second robots.txt (2c)
robots.txt is fetched with delay 0 even when the site's delay is known (`client.py:502`). B2.2 counts robots.txt.
- After the fix: ala-mn.org 1.249 s of 10, grow-kerala-software-2, 19:08:24.
- Before: dahuatech.com 1.304 and 1.968 of 100, ycombinator.com 12.63 of 30, fossunited.org 2.412 of 5, ala-mn.org 1.283 of 10.
- Four more before the fix were the first page right after its own robots.txt: openaire.eu 2.058 of 60, smyledentalcare.com 2.467 and 5.667 of 20, ycombinator.com 12.058 of 30.
- These 10 are all there are, so there is no "worst 20".
- **How bad:** low, 10 pairs in 72,374 requests, never under 1 s.

### 6. An export of named people (9d)
`exports/adapt-www-commudle-com-communities-1226-1827`: 4 rows with name, username, job line and follower count of event speakers. The people filter of `extract/ladder.py` is not applied to adapters. The unstop exports also hold organisers' addresses inside free text (20 of 274 rows).
- **How bad:** low in size, clear in kind.

### 7. Calls that carry a site's key are sent while learning (5e)
`answer()` forwards the page's own calls through the Fetcher at `learn.py:98`; the key test at `:278` only stops an adapter from being built. The test was already committed (18:14:11) when the calls went out (18:15:08 to 18:15:35). D10 says "left alone".
- **How bad:** low, 4 calls with keys the sites hand to every visitor. Either the code or D10 should change.

### 8. Two doors that DECISIONS.md does not name (1a)
- `fetch/line.py` opens TCP to 1.1.1.1, 8.8.8.8 and 9.9.9.9 port 443 and sends no data.
- `scripts/clone.sh:8` calls api.github.com with curl.
- **How bad:** very low. Write them down or route them.

### Points that are open, not breaks
- **Real send times (2b).** Before 19:04 the log can't show whether two sends were under 1 s apart. After the fix the next slot counts from the real send. Two older processes kept the old code after 19:04: boards (to 19:12:02) and Overture (to 19:08:57).
- **Refusals across runs (3b).** A site that showed a challenge in grow-uk-eng-1 was asked again by grow-uk-eng-2 and -3 within the hour (citizenmachinery.co.uk, 10 requests). "For the run" allows it. The owner should decide.
- **robots 401/403 read as "no rules"** at 163 origins, pages asked after. RFC 9309 allows it; Part B does not name the case.
- **Third-party keys in git.** Saved lab pages hold the sites' own public keys (`lab/pages/ycombinator-com-companies-industry-fintech.bin`, bluetokaicoffee, adafruit). No remote exists. Clean them before any push.

## 3. What I did not check
- **robots parsing.** The raw robots.txt is not stored. I re-checked the stored rules, not whether the engine read the file or picked the user-agent group correctly.
- **Headers on the wire.** Read in code only; the log has no headers.
- **Chrome.** No browser was allowed. Whether a page being learned can open `ws://127.0.0.1` is reasoning, not a test: the block excludes 127.0.0.1 and `Fetch` does not intercept WebSockets.
- **The running app.** The app object was called in process; the live server on port 8799 was not.
- **Live DNS rebinding.** Covered only by the engine's own tests.
- **Challenge pages** that the engine failed to recognise would not show in the log.
- **Emails.** 45 of 55 name-shaped ones and 30 of 420 free-mail ones read by eye, big-1 only, half-way through the run. The Gmail addresses in `evidence/extract/contacts_india_tuned.tsv` (25) were not read one by one.
- **`token` lines in git history.** 117, sorted by file and pattern, not read one by one.
- **Uncommitted work.** `extract/`, `match/` and `jobs/` files were changing during the audit; I did not re-read them.
- `extract/ladder.py`, `graph/engine.py`, `jobs/find.py` and `match/` were read in part.

## 4. My own slips
- I made an empty file `cache/tmp/rules_probe.py` outside my folder and removed it at once, although the brief says to delete nothing.
- `robots_check.py` prints 2 "answered later" cases on the boards run. They are false alarms: the first robots request belonged to a killed process, the next process had its answer before the page.
