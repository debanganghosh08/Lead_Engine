# Job boards: what each public feed answered (probed 26 Dec 2026, 17:35-17:55)

All requests went through `Fetcher` (runs `jobs-probe-1226`, `boards-20261226-first5` in `data/ledger.sqlite`). "Texts" = job descriptions, which we never keep.

| System | Feed (one request = one board) | robots.txt seen | Live answer seen | Used |
|---|---|---|---|---|
| Greenhouse | `boards-api.greenhouse.io/v1/boards/{slug}/jobs` (no `content=true`) | 200, only `/embed/` closed | stripe: 721 jobs, 450 KB (about 34 KB on the wire). Unknown slug: 404 | yes |
| Lever | `api.lever.co/v0/postings/{slug}?mode=json&limit=100&skip=N` | 200, all open, Crawl-delay 1 | palantir: 315 jobs in 4 pages; texts cannot be left out (~1.5 KB a job on the wire). `mode=html` is lighter but has no place or date. Unknown: 404 | yes, 100 a page |
| Ashby | `api.ashbyhq.com/posting-api/job-board/{slug}` | 401 = no rules published | 0x: 5 jobs, 74 KB. openai: timed out at 90 s on the slow line. Unknown: 404 | yes, cut at 6 MB |
| Workable | `apply.workable.com/api/v1/widget/accounts/{slug}` (no `details`) | 200, no rule for us | huggingface: 7 jobs, 5 KB. Unknown: 404. **In the bulk run: 797 normal answers at 1.8 s apart, then a 429 at 18:21:38**; parked | started, then stopped: 3,151 boards not asked |
| Personio | `{tenant}.jobs.personio.de` or `.com` `/search.json` | 200, `Allow: /` (an unknown tenant answers `Disallow: /`) | 21torr: 4 jobs, 1.7 KB. `/xml` was 53 KB for the same board, not zipped, and timed out on a big one. **`/search.json` has no date**, so `posted_at` stays empty | yes |
| Teamtailor | `{tenant}.teamtailor.com/jobs.json` | 200, `/jobs` open | 4subsea: 4 jobs, 65 KB. Pages through `next_url` when it is there. Unknown: 404 | yes |
| Recruitee | `{tenant}.recruitee.com/api/offers/` | 200, only `/v/` closed | 12build: 7 offers, 188 KB. The feed holds a mailbox address per job: dropped. In the bulk run: one 503 at 18:41:08 after 1,025 requests, parked | yes, 504 of 575 answered |
| Zoho Recruit | `{tenant}.zohorecruit.in` or `.com` `/jobs/Careers/rss` | 200, `/jobs` open | bhumi: 26 jobs, 299 KB, not zipped, with place and date. Some tenants answer a feed of another shape | yes |
| Workday | `/wday/cxs/{tenant}/{site}/jobs`, or the tenant's `siteMap.xml` | **429 on the first robots.txt** (17:35) | none | **no**: closed for this run. 1,968 boards stay `not_checked` |
| Darwinbox | `/ms/candidateapi/...` | **Cloudflare "Attention required"** | none | **no**: 14 boards |
| Keka | `/careers/api/embedjobs/default/active/{portal id}` | `/careers` open, the rest closed | the careers page names the portal id; the feed timed out twice at 25 s, then answered: 10decoders 45 jobs, 321 KB, with place, country code and date. **In the bulk run Keka answered with a Cloudflare challenge at 18:03:29 and was parked** | started, then stopped: most of its 213 boards stay `not_checked` |
| Freshteam | `/hire/widgets/jobs.json` closed by robots.txt; `/jobs` open | see left | 2 tenants: Freshteam's own 404 page; 1 timed out | **no**: 131 boards |
| SmartRecruiters | `api.smartrecruiters.com` | closes its API to us (research, 26 Dec) | not asked | **no** |
| BambooHR | `/careers/list` | not asked | the list holds the vendor's own hosts, not companies | **no** |

## Board names

- **ATS directory by LastRound AI, CC BY 4.0** (Greenhouse, Ashby, Lever). Credit and link required wherever it is used: *LastRound AI*, https://lastroundai.com/blog/salary-transparency-study-2026 (data: https://datahub.io/lastroundai-hiring-data/lastroundai-hiring-data/ats-directory).
- **Names seen in Common Crawl CC-MAIN-2026-51** (all other systems, and extra Greenhouse and Ashby names). Common Crawl's terms of use apply.
- Merged and de-duplicated: 21,135 boards. The `board` table has 7 rows more: 5 are the vendors' own addresses (Keka 3, Freshteam 2, noted as such) and 2 were found by lookups on company sites (Groww, Tibber). A Personio tenant listed on both `.de` and `.com` is one board (`.de` kept).
- `board.lead` says which list a board came from.

## Pace

Seconds between two request starts (`jobs/check.py`, `FLOOR`), always slower than the engine's 1.05 s: Greenhouse 1.2, Lever, Ashby, Personio and Teamtailor 1.5, Workable 1.8 (still too fast for 800 in a row: next time slower and spread over days), Recruitee 2.0, Zoho 2.5, Keka 1.5. Tenant systems need two requests a board (robots.txt per tenant).
