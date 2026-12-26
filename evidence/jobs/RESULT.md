# Job boards: result of the check of 26 December 2026

Written 2026-12-26 19:29 by `evidence/jobs/make_result.py`. Every table is followed by its SQL (`data/jobs.sqlite`; request counts from `data/ledger.sqlite`).

A board counts as **checked** only with a clear answer: `open` (the feed lists jobs), `empty` (the normal feed shape with zero jobs) or `gone` (404/410 or the system's own not-found page). Everything else is `not_checked`, with the reason.

## Boards by state

| state | boards |
|---|---|
| not_checked | 10,584 |
| open | 8,332 |
| empty | 1,473 |
| gone | 753 |

```sql
SELECT state, count(*) AS boards FROM board GROUP BY state ORDER BY boards DESC
```

## Boards checked (clear answer)

| checked |
|---|
| 10,558 |

```sql
SELECT count(*) AS checked FROM board WHERE state IN ('open','empty','gone')
```

## Boards by system

| ats | known | open | empty | gone | not_checked | open_jobs | india | india_tech |
|---|---|---|---|---|---|---|---|---|
| greenhouse | 6,059 | 2,404 | 365 | 326 | 2,964 | 82,986 | 2,293 | 1,245 |
| ashby | 3,221 | 1,689 | 240 | 248 | 1,044 | 32,179 | 715 | 356 |
| lever | 2,113 | 880 | 215 | 122 | 896 | 31,192 | 976 | 505 |
| workable | 3,952 | 473 | 323 | 3 | 3,153 | 18,472 | 270 | 86 |
| personio | 1,917 | 1,721 | 185 | 1 | 10 | 17,081 | 33 | 14 |
| teamtailor | 913 | 700 | 95 | 51 | 67 | 13,056 | 84 | 23 |
| recruitee | 575 | 454 | 49 | 1 | 71 | 8,903 | 83 | 22 |
| zoho | 66 | 7 | 1 | 0 | 58 | 95 | 32 | 2 |
| keka | 213 | 4 | 0 | 1 | 208 | 84 | 70 | 37 |
| darwinbox | 14 | 0 | 0 | 0 | 14 |  |  |  |
| freshteam | 131 | 0 | 0 | 0 | 131 |  |  |  |
| workday | 1,968 | 0 | 0 | 0 | 1,968 |  |  |  |

```sql
SELECT ats, count(*) AS known, sum(state='open') AS open, sum(state='empty') AS empty, sum(state='gone') AS gone, sum(state='not_checked') AS not_checked, sum(jobs_open) AS open_jobs, sum(jobs_india) AS india, sum(jobs_india_tech) AS india_tech FROM board GROUP BY ats ORDER BY open_jobs DESC
```

## Why not checked

| ats | reason | boards |
|---|---|---|
| workable | workable.com refused today (http_429): not asked | 3,151 |
| greenhouse | not asked yet | 2,962 |
| workday | robots.txt answered 429 on 26 Dec 2026: closed for this run | 1,968 |
| ashby | not asked yet | 1,041 |
| lever | not asked yet | 892 |
| keka | keka.com refused (Cloudflare challenge, 26 Dec 2026 18:03): not asked | 191 |
| freshteam | no public feed verified: robots.txt closes the JSON feed; job pages answered 'not found' | 129 |
| recruitee | recruitee.com refused today (http_503): not asked | 62 |
| teamtailor | not asked yet | 62 |
| zoho | unexpected answer (application/rss+xml): ValueError the company has switched this feed off | 50 |
| darwinbox | robots.txt answered with a Cloudflare challenge on 26 Dec 2026: closed for this run | 14 |
| keka | its careers page names no feed | 13 |
| zoho | unexpected answer (text/html): ValueError not an RSS feed | 6 |
| personio | refused:robots | 5 |
| recruitee | refused:http_403 | 5 |
| personio | refused:dns_timeout | 4 |
| teamtailor | unexpected answer (text/html): JSONDecodeError Expecting value: line 1 column 1 (char 0) | 4 |
| keka | not a board: the vendor's own address | 3 |
| ashby | conn:ClientConnectorError | 2 |
| freshteam | not a board: the vendor's own address | 2 |
| greenhouse | conn:ClientConnectorError | 2 |
| lever | conn:ClientConnectorError | 2 |
| zoho | unexpected answer (application/rss+xml): ValueError not an RSS feed | 2 |
| ashby | timeout | 1 |
| keka | refused:robots_unreachable | 1 |
| lever | http 502 | 1 |
| lever | timeout | 1 |
| personio | conn:ClientConnectorError | 1 |
| recruitee | conn:ClientPayloadError | 1 |
| recruitee | refused:dns_timeout | 1 |
| recruitee | refused:http_503 | 1 |
| recruitee | timeout | 1 |
| teamtailor | refused:dns_timeout | 1 |
| workable | conn:ClientConnectorError | 1 |
| workable | refused:http_429 | 1 |

```sql
SELECT ats, coalesce(note,'?') AS reason, count(*) AS boards FROM board WHERE state='not_checked' GROUP BY 1,2 ORDER BY 3 DESC
```

## Open jobs

| rows | different_links |
|---|---|
| 204,048 | 204,026 |

```sql
SELECT count(*) AS rows, count(DISTINCT url) AS different_links FROM job WHERE closed_at IS NULL
```

## Open jobs in India

| rows | different_links | boards |
|---|---|---|
| 4,556 | 4,544 | 538 |

```sql
SELECT count(*) AS rows, count(DISTINCT url) AS different_links, count(DISTINCT ats||' '||slug) AS boards FROM job WHERE closed_at IS NULL AND is_india=1
```

## Open tech jobs in India

| rows | different_links | boards |
|---|---|---|
| 2,290 | 2,290 | 421 |

```sql
SELECT count(*) AS rows, count(DISTINCT url) AS different_links, count(DISTINCT ats||' '||slug) AS boards FROM job WHERE closed_at IS NULL AND is_india=1 AND is_tech=1
```

## India rule used

| rule | jobs |
|---|---|
| country field | 2,100 |
| text: india | 1,731 |
| a place name | 725 |

```sql
SELECT CASE WHEN india_rule LIKE 'place:%' THEN 'a place name' ELSE india_rule END AS rule, count(*) AS jobs FROM job WHERE closed_at IS NULL AND is_india=1 GROUP BY 1 ORDER BY 2 DESC
```

## Lower-bound boards

| boards |
|---|
| 9 |

```sql
SELECT count(*) AS boards FROM board WHERE complete=0 AND state='open'
```

## Check dates

| first | last |
|---|---|
| 2026-12-26 17:53 | 2026-12-26 19:26 |

```sql
SELECT strftime('%Y-%m-%d %H:%M', min(checked_at), 'unixepoch', 'localtime') AS first, strftime('%Y-%m-%d %H:%M', max(checked_at), 'unixepoch', 'localtime') AS last FROM board WHERE checked_at IS NOT NULL
```

## Requests and minutes of the main run

| requests | minutes | failed_requests | mb_unzipped |
|---|---|---|---|
| 14,310 | 92 | 25 | 1,225 |

```sql
SELECT count(*) AS requests, round((max(t0)-min(t0))/60) AS minutes, sum(error IS NOT NULL) AS failed_requests, round(sum(bytes)/1048576.0) AS mb_unzipped FROM request WHERE run='boards-20261226'
```

## Requests by host

| site | requests | set_gap_s | real_gap_s | avg_answer_s | failed |
|---|---|---|---|---|---|
| greenhouse.io | 3,093 | 1.15 | 1.78 | 0.47 | 2 |
| ashbyhq.com | 2,180 | 1.45 | 2.53 | 1.24 | 3 |
| personio.de | 1,940 | 1.45 | 2.38 | 1.22 | 3 |
| personio.com | 1,877 | 1.45 | 2.38 | 1.2 | 2 |
| teamtailor.com | 1,741 | 1.45 | 3.17 | 2.07 | 4 |
| lever.co | 1,376 | 1.45 | 4.01 | 2.84 | 6 |
| recruitee.com | 1,025 | 1.95 | 2.71 | 1.78 | 3 |
| workable.com | 798 | 1.75 | 2.01 | 0.91 | 1 |
| keka.com | 142 | 1.45 | 2.65 | 1.81 | 1 |
| zohorecruit.com | 90 | 2.45 | 4.32 | 3.02 | 0 |
| zohorecruit.in | 38 | 2.45 | 6.24 | 5.51 | 0 |

```sql
SELECT site, count(*) AS requests, round(min(gap),2) AS set_gap_s, round((max(t0)-min(t0))/count(*),2) AS real_gap_s, round(avg(t1-t0),2) AS avg_answer_s, sum(error IS NOT NULL) AS failed FROM request WHERE run='boards-20261226' GROUP BY site HAVING count(*)>=20 ORDER BY requests DESC
```

## Shortest time between two request starts, all runs of the engine that evening

| site | requests | shortest_gap_s | under_1_s |
|---|---|---|---|
| greenhouse.io | 3,115 | 1.06 | 0 |
| ashbyhq.com | 2,200 | 1.14 | 0 |
| personio.de | 1,955 | 1.23 | 0 |
| personio.com | 1,889 | 1.21 | 0 |
| teamtailor.com | 1,761 | 1.45 | 0 |
| lever.co | 1,404 | 1.5 | 0 |
| recruitee.com | 1,041 | 2 | 0 |
| workable.com | 807 | 1.23 | 0 |
| keka.com | 168 | 1.13 | 0 |
| zohorecruit.com | 109 | 1.31 | 0 |
| zohorecruit.in | 45 | 1.06 | 0 |

```sql
SELECT site, count(*) AS requests, round(min(g),2) AS shortest_gap_s, sum(g<1.0) AS under_1_s FROM (SELECT site, t0-lag(t0) OVER (PARTITION BY site ORDER BY t0) AS g FROM request WHERE site IN ('greenhouse.io','lever.co','ashbyhq.com','workable.com','personio.de','personio.com','teamtailor.com','recruitee.com','keka.com','zohorecruit.com','zohorecruit.in')) GROUP BY site ORDER BY requests DESC
```

## Hosts that refused, any job run today

| run | site | reason | at |
|---|---|---|---|
| jobs-probe-1226 | darwinbox.in | challenge:title>attention required! / cloudflare</ | 2026-12-26 17:35:44 |
| jobs-probe-1226 | myworkdayjobs.com | http_429 | 2026-12-26 17:35:45 |
| jobs-find-test-1226-1802 | meesho.io | challenge:title>access denied</title | 2026-12-26 18:02:32 |
| jobs-find-test-1226-1802 | freshworks.com | challenge:cf-mitigated | 2026-12-26 18:02:35 |
| jobs-find-test-1226-1802 | tcs.com | challenge:title>access denied</title | 2026-12-26 18:02:41 |
| jobs-find-test-1226-1802 | darwinbox.in | challenge:title>attention required! / cloudflare</ | 2026-12-26 18:03:23 |
| boards-20261226 | keka.com | challenge:cf-mitigated | 2026-12-26 18:03:29 |
| jobs-find-test-1226-1804 | meesho.io | challenge:title>access denied</title | 2026-12-26 18:04:05 |
| jobs-find-test-1226-1804 | freshworks.com | challenge:cf-mitigated | 2026-12-26 18:04:06 |
| jobs-find-test-1226-1804 | tcs.com | challenge:title>access denied</title | 2026-12-26 18:04:10 |
| jobs-find-20261226 | tcs.com | challenge:title>access denied</title | 2026-12-26 18:04:26 |
| jobs-find-dbg | freshworks.com | challenge:cf-mitigated | 2026-12-26 18:04:39 |
| jobs-find-test-1226-1805 | tcs.com | challenge:title>access denied</title | 2026-12-26 18:05:15 |
| jobs-find-test-1226-1805 | freshworks.com | challenge:cf-mitigated | 2026-12-26 18:05:17 |
| boards-20261226 | workable.com | http_429 | 2026-12-26 18:21:38 |
| boards-20261226 | recruitee.com | http_503 | 2026-12-26 18:41:10 |

```sql
SELECT run, site, reason, datetime(at,'unixepoch','localtime') AS at FROM parked WHERE (run LIKE 'boards-%' OR run LIKE 'jobs-%') ORDER BY at
```

## Company address -> live jobs: 15 real companies

Read between 18:02 and 18:06. After later changes to the code only CRED (18:14, 15 jobs) and Notion (19:26, 174 jobs, through `lead_engine jobs`) were read again.

| Company | System | Board | Jobs read | In India | What came back |
|---|---|---|---|---|---|
| www.meesho.io | lever | meesho | 63 | 63 | live list read |
| www.freshworks.com |  |  | 0 | 0 | The site gave no page we may read: https://www.freshworks.com/: refused:challenge 403 Lever board 'freshworks' has the same name, but its feed never names freshworks.com, so it is not counted as theirs: https://jobs.lever.co/freshworks |
| zerodha.com |  |  | 0 | 0 | Careers page found, but no machine-readable job list on it: https://careers.zerodha.com/ |
| www.tcs.com |  |  | 0 | 0 | The site gave no page we may read: https://www.tcs.com/: refused:robots_closed Greenhouse board 'tcs' has the same name, but its feed never names tcs.com, so it is not counted as theirs: https://job-boards.greenhouse.io/tcs |
| www.postman.com | workday | postman.wd108.myworkdayjobs.com/careers | 0 | 0 | linked from the company's site: the jobs are on Workday, which we do not read (closed to us, refusing, or no public list). See them here: https://postman.wd108.myworkdayjobs.com/careers |
| cred.club | lever | cred | 15 | 15 | live list read |
| www.swiggy.com |  |  | 0 | 0 | Careers page found, but no machine-readable job list on it: https://careers.swiggy.in/ |
| www.browserstack.com | workday | browserstack.wd3.myworkdayjobs.com/External | 0 | 0 | linked from the company's site: the jobs are on Workday, which we do not read (closed to us, refusing, or no public list). See them here: https://browserstack.wd3.myworkdayjobs.com/External |
| groww.in | greenhouse | eu:groww | 8 | 8 | live list read |
| www.notion.com | ashby | notion | 174 | 1 | live list read |
| www.10decoders.com | keka | 10decoders.keka.com | 45 | 34 | live list read |
| 37signals.com |  |  | 0 | 0 | Careers page found, but no machine-readable job list on it: https://37signals.com/jobs |
| mistral.ai | ashby | mistral.ai | 289 | 1 | live list read |
| www.treebo.com | darwinbox | treebo.darwinbox.in | 0 | 0 | linked from the company's site: the jobs are on Darwinbox, which we do not read (closed to us, refusing, or no public list). See them here: https://treebo.darwinbox.in |
| tibber.com | teamtailor | jobs.tibber.com | 8 | 0 | live list read |

## Notes

- **Jobs in India** is a rule, not a guess: the source's own country field, the word India, or an Indian place name with nothing foreign beside it. A bare "IN" never counts. A job open in several countries counts when India is one of them. Tests: `python -m lead_engine.jobs.india`.
- **Tech** is decided from the job title only, so some titles are misjudged. Check at 18:17 on 200 random, different titles of India jobs, read once by the builder (not by a person): about 5 of 100 titles called tech were not ("PMO - Value, AI and Measurement"), about 6 of 100 called not-tech were ("Business Intelligence Associate", "Field CTO"). Borderline cases such as product designers were not counted as errors.
- **India rule, read against real data at 18:16:** all 221 different location texts counted as India looked right. 17 India jobs had been missed ("Hong Kong; Bengaluru", "IN_Bangalore", "Indien"); the rule was mended and the stored jobs judged again with `python -m lead_engine.jobs relabel`. APAC or "Asia" without a country is not counted.
- **Links:** 10 stored India job links (2 each from Greenhouse, Lever, Ashby, Personio, Teamtailor; random) were opened at 19:28: all 10 answered 200 and showed the stored title.
- **No personal data:** at 19:27 no title, place, department or link held an email-shaped text (all rows searched).
- **Not every board was asked.** The run was stopped by hand at 19:26:42, with no request open, after it had passed 10,000. The order is a fixed shuffle, so within each system the checked boards are a fair sample. 46 of the checked boards were answered by the first test and by lookups, not by the main run.
- **Lever answered one 502** at 18:45:20 (board `nitra`, `not_checked`). The engine parks a host on 429, 503, a challenge or two 401/403 in a row, not on a 502, so Lever went on.
- **Request times** in the ledger are the moment a request was booked, not when it left the laptop. Until 19:04 the engine could send up to 0.15 s early when the ledger was busy (found by the engine's owner); this run used the corrected code from 19:12.
- **Rows and different links** are both given: one job can be listed on two boards of the same company.
- Personio's light list has no dates, so `posted_at` is empty for all Personio jobs.
- **Keka closed early through a mistake of ours.** The name list held `www.keka.com`, the vendor's own site. It answered with a Cloudflare challenge at 18:03:29 and the whole domain was parked, with 51 found feeds unread. The list is fixed; Keka can be tried on another day.
- **Our tests asked again after a refusal: 16 requests.** Each test run had a new name, and a refusal only counted inside one run. Freshworks 6, TCS 3 (robots.txt only), Keka 3, Workday 2, Meesho 1 and Darwinbox 1 (robots.txt only), all between 18:02 and 18:06. Now a site that refused any job run stays closed for 20 hours for every later job run (`PacedLedger`, `jobs/check.py`). The bulk run itself never asked a host again after its refusal.
- **Lookups during a bulk run.** Both share one request per host at a time. At first nothing gave a lookup its turn: CRED took 20 s once and more than 70 s another time. Since the restart at 18:27:42 a bulk run steps back 0.6 s after each request (`PacedLedger`, `jobs/check.py`). Tested with two processes on a throw-away ledger, without network: longest lookup wait 2.2 s instead of 20.3 s.
- **Workable refused at 18:21:38** with a 429 after 798 requests in 27 minutes at 1.8 s apart (its answers were normal until then). It was parked at once and not asked again; the rest of its boards are `not_checked`. A next run should ask it slower and in smaller parts over several days.
- **Recruitee answered one 503 at 18:41:08** (1,025 requests, 2 s apart) and was parked by the rule "the first 429 or 503 closes the site". 504 of its 575 boards had a clear answer by then; the rest are `not_checked`.
- **Dates:** all sources are brought to ISO form (Zoho's "Fri, 04 Dec 2026 12:00:00 PST" and Recruitee's "... UTC" were converted with `relabel` at 19:12, later answers on arrival). It is the date the source gives; some boards re-date or never remove old jobs, so an open job can carry a date years back.
- **Memory:** free RAM fell under 3 GB several times (the editor's own `pyrefly` language server held 6.5 GB); the crawl itself uses 0.1 GB and went down to 3 parallel each time. The run was restarted twice under the same name: at 18:27:42 because the older code did not go up again, and at 19:12:03 to load the engine's corrected timing code. At 18:27 the process was simply ended, so up to 3 open requests were cut; at 19:12 and 19:26 none was open.
- Workday (429 on robots.txt), Darwinbox (challenge) and Freshteam (no working feed seen) were not asked in the bulk run.
- Board names: ATS directory by **LastRound AI**, CC BY 4.0, https://lastroundai.com/blog/salary-transparency-study-2026, and names seen in Common Crawl CC-MAIN-2026-51.
