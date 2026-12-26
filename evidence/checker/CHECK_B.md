# Checker B: tests 7, 8, 9, 11 of Part C (26 December 2026, requests from 19:33 to 19:56)

| Test | Verdict | Number |
|---|---|---|
| 7 job boards | **pass**, with limits | 10,558 boards with a clear answer (needs 10,000). 9,242 are on the five systems I sampled live: state right 40 of 40, state and job count right 39 of 40. The other 1,316 I could check only against the request ledger. India jobs: place right 24 of 25, link opens 22 of 25 |
| 8 graph | **pass** on the count, weaker on "manufacturing" | 852 new L3 through 25 hub sites (needs 500 through 3). My sample: path, hub and contact right 25 of 25; UK engineering or manufacturing company 19 of 25 strictly, 24 of 25 generously |
| 9 adapters | **pass** | 3 of 3 sites without a browser; 29 of 30 rows exactly equal to the site's own data, 1 differs by a trailing space; 14 tests pass. commudle.com is only partly a JavaScript site: its first six rows are in the plain HTML |
| 11 any website | **miss** | 6 of 10 correct (needs 8), 1 said why not, 3 wrong |

Independent: I did not write or change any engine code. Requests: 208 in `data/ledger.sqlite` (runs `checkb-*` and `adapt-*-1226-1953`); pages read with WebFetch come on top and are not in the ledger.
My commands made the engine write `runs/checkb-t11-*`, `runs/adapt-*-1226-1953` and the same names in `exports/`. All commands: `source ./env.sh`, then `$PY -I -X utf8 <script>`.

## Test 11, any website: MISS, 6 of 10
Truth written first: `ten_urls.md`, frozen 19:42:33 (`ten_urls.sha256`, unchanged since). First engine command on any of the sites: 19:42:35. (Before that I had loaded each page once through the Fetcher, `truth_fetch.py`, to write down the truth.) One attempt each, no reruns.
Commands: `-m lead_engine jobs <url> --run checkb-t11-01` for #1, `-m lead_engine page <url> --run checkb-t11-NN` for the rest. Raw output in `t11/`, details in `t11_scores.md`.

| # | URL | Score | What came back |
|---|---|---|---|
| 1 | https://www.igalia.com/jobs/open | said why not | "Careers page found, but no machine-readable job list on it". The 7 jobs are plain links; `page` on the same address reads all 7 right (extra run, not scored) |
| 2 | https://zealong.com/product-category/origins-collection/ | correct | 15 of 15, 14 prices. "Origins Gift Set" (was $193.75, now $175.00) has no price |
| 3 | https://www.gov.mo/en/?p=397525 | wrong | 19 of 20. 1 January became the column names; `date` holds "*" or nothing, the dates sit in `date_january_1` |
| 4 | https://www.centralbank.ae/media/lmbpqcll/cb-register-sept-2026.pdf | wrong | 218 of 264 (82.6 %) and **no warning**. Missing: exchange houses 1-11 (p. 10), stored value 1-10 (p. 15), representative offices 1-10 (p. 18), retail payment 1-10 (p. 23), all 5 token rows (p. 27-28). 2 heading rows as data; the licence number column is called `date` |
| 5 | https://news.err.ee/k/business | correct | 50 of 50. The date is only inside `summary` |
| 6 | https://bbs.archlinux.org/viewforum.php?id=23 | correct | 30 of 30. `topic` is not clean in any row: it holds the number, the title and the name of the person who started it |
| 7 | https://nordcham.com.ph/membership-directory/corporate | correct | 96 of 96 |
| 8 | https://www.nch.ie/all-events-listing/ | correct | 12 of 12 with date |
| 9 | https://nginx.org/en/docs/ | correct | 133 of 133 with section |
| 10 | https://penralltgallerybookshop.squarespace.com/about-us | wrong | One row of text. The shop's phone, email and address are in the page's HTML and not in the row (compared by me, values left out here) |

Two scores depend on the rules: judging #1 by `page` and accepting #3 with its broken columns would give 8. By the rules written before the run it is 6. The strictest reading is 5, because in #6 the topic column is unclean in all 30 rows.
The faults went to "main" right after scoring. Fixes made since then do not change this score; a fair new score needs ten new URLs.
Selection: sites closed by robots.txt were sorted out before the list was frozen (cruisersforum, bogleheads, raspberrypi, nms.ac.uk, linuxmint; odoo did not answer). So the score measures reading, not reach.

## Test 8, graph: PASS on the count
Scripts: `graph_count.py` (count), `graph_25.py` (sample, **seed 8251**), `graph_all.py` and `graph_paths.py` (all 852). No request; everything from `runs/grow-uk-eng-3/graph.sqlite`, read-only.

- **Count:** 852 new L3 (`level='L3' and seed=0 and dup_of is null`), 851 owner domains (`eu.com` twice, a shared suffix), 849 after redirects. 3 pairs share a phone number (kensal.com and lasnek.com, altradgeneration.com and traduk.co.uk, galco.ie and sperringalvanisers.com). `companies.csv` has 852 rows.
- **Hubs:** 831 from 25 hub sites, 13 of them with 10 or more; 21 from partner pages of companies.
- **Seed's own list:** 0 of the 852 were found on btma.org, and none is named on its 87 saved pages.
- **Bulk data, search key:** bulk fields empty for all; no `keys.env`, no key read in `src`. The one google.com request is the redirect of `share.google/robots.txt`, not a search.
- **Plan before the run:** file time proves nothing (`PLAN.md` was edited at 19:40, results added). Git does: commit a0eca0a, 17:52:59, has seed, niche, place, target and counting rules; run 3 began 18:22:07.
- **Path:** all 852 start at btma.org. `graph_paths.py`: the paths have 888 different steps from one site to the next; for all 888 a saved page of the first site contains the domain of the next. Hub names occur in `src` only in comments (`graph/bandit.py:1-2`, `graph/engine.py:204`).
- **Why it stopped:** its own limit of 12,000 requests (12,020 in the ledger). Not dried up. `yield.csv` and `yield.svg` exist.
- **All 852, mechanical:** the hub page contains the company's domain 852 of 852; first phone on the page it names 839 of 839; first email 714 of 714.

**25 random companies:** hub page names or links the company 25 of 25; phone on its page 25 of 25; email on its page 22 of 22 (3 have none).
UK engineering or manufacturing company, read by me:
- 19 yes.
- 1 no: simms.co.uk, distributor of memory chips and drives (score 62).
- 5 only generously: castconnex.com (Toronto company with a London office), datech-scientific.co.uk (sells laboratory equipment), multipix.com (distributes cameras), aesmetals.uk (metal trader), compositesconsulting.co.uk (consultant, contact is a mobile number and a personal address).

If 19 of 25 holds for all, about 650 of the 852 are strictly engineering or manufacturing. A sample of 25 is small: the lower end (95 %) is about 480, so "500 strict manufacturers" is likely, not proven. The plan's own hand check says 29 of 30 fit; that is the generous reading.

Small faults: apsukltd.co.uk and johnkingchains.com have page text in the address; aesmetals.uk's address starts with its company number; visionprofiles.co.uk is called only "Vision"; 146 of 852 have no address.
Context: run 3 was the third attempt, rules changed after runs 1 (25 L3) and 2 (286, stopped by hand). The final figure is an offline re-judging of run 3 (864 became 852). An earlier run, `scout-hubs` (17:34, before the plan), had already opened 5 hubs that later gave 433 of the 831; the run still reached them by links from the seed.

## Test 7, job boards: PASS
Own SQL on `data/jobs.sqlite`: open 8,332, empty 1,473, gone 753, together **10,558**, no double board; not checked 10,584. Checked 17:53 to 19:26 on 26 December 2026. Every open and empty answer was HTTP 200, every gone was 404.
Open jobs 204,048 rows (204,026 links). India 4,556 rows (4,544 links) on 538 boards, 2,290 marked tech. All equal to `evidence/jobs/RESULT.md`. Job rows per board equal the board's own count on all 8,332.
Without the 753 "gone" boards it would be 9,805. The rule allows gone, so this is a pass, but the margin is made of dead addresses (670 of them from one open directory).

**40 boards** (`boards_40.py`, **seed 7126**, 18 open, 11 empty, 11 gone; greenhouse, ashby, lever, personio, teamtailor), each feed read with my own code:
- State right 40 of 40. State and count within 10 %: 39 of 40; the other 17 open boards had exactly the same number.
- Miss: https://api.ashbyhq.com/posting-api/job-board/shield has 726 jobs, the database says 426. It is one of 9 boards whose answer was cut at the size limit; the database marks them `complete=0`. For these 9 the true number is higher, so 204,048 is a lower bound.

**The other 1,316 clear answers** (workable 799, recruitee 504, zoho 8, keka 5; `boards_refused.py`, no request). They are more than the margin of 558, so the pass depends on them:
- All 10,558 clear answers have their own request in `data/ledger.sqlite`, with the same status and within 60 s of `checked_at`.
- workable: last clear answer 18:21:29, its refusal (429) 18:21:30, nothing after it. 323 of 799 are empty (40 %, against 10 to 18 % on the sampled systems). In eighths over time the share is 31, 49, 39, 42, 40, 44, 39, 39 %, so it does not climb towards the refusal as it would with throttling.
- recruitee: last clear answer 18:41:05, refusal (503) 18:41:08. All 49 empty answers have the same 13 bytes. Five single boards answered 403 earlier and are not counted.
- keka: its own site refused at 18:03:28 and five boards were still answered up to 18:06:52. That is a question for the politeness test, not for this count.
- This proves that the answers came as recorded. It does not prove that open and empty were read correctly there: the saved request has the size, not the text.

**25 India jobs** (`india_25.py`, `india_followup.py`, **seed 2525**):
- Place in India: 24 of 25.
  - Wrong: https://jobs.ashbyhq.com/d-Matrix/526d15cb-2b1c-470d-ab8c-f1bb277298bd is "Santa Clara". The site contradicts itself: it displays "Santa Clara", while the postal address in its data says Bangalore, India, region "Ca". I judge by the displayed place; the page text gave no further proof. The engine takes the country from the postal address (`src/lead_engine/jobs/ats.py:180-185`). **35 d-Matrix rows are tagged India this way.** I looked through all 65 India rows whose text names no Indian place my list knows and saw no second board like it.
  - Place right, but no real job (counted as right): https://job-boards.eu.greenhouse.io/janes/jobs/4557504101 is an open application ("Don't see what you are looking for?") that lists the whole world. By title about 14 India rows are open applications.
- Link opens: 22 of 25. 20 show the job. Two open but draw the job with JavaScript (stripe.com, okta.com); the public feed still lists both.
  - Dead: https://jobs.lever.co/levelai/0e0cd345-09e0-4da3-87a5-75315d99c75d answers 404 although Lever's own feed still lists it.
  - Could not open: two ensono.com links (its bot check refused the first, I did not ask again). The feed lists both.
- Tech mark: "Urdu Language Specialist - Freelance AI Trainer Project" is marked tech. I did not measure the tech mark.

## Test 9, adapters: PASS
`adapt_watch.py` starts the command, follows its whole process tree about 15 times a second (longest gap 0.21 s), and looks for browser processes and new `cache/tmp/chrome-*` folders.
**Control:** with the engine's own browser class on about:blank it saw 11 Chrome processes and the profile folder. (My first version missed them, because the venv's python starts a second python; corrected before the real runs.)

| `adapt <url> --pages 5` | Rows | Browsers | 10 random rows (seed 909) against the site |
|---|---|---|---|
| https://unstop.com/hackathons | 89 | 0 | 10 of 10, own data answer (one title differs by a trailing space) |
| https://open-vsx.org/ | 35 | 0 | 10 of 10, own data answer read with WebFetch, numbers exact |
| https://www.commudle.com/communities | 30 | 0 | 10 of 10, own data answer; first six names and members also as on the page |

`$PY -I -X utf8 -m pytest -q tests/test_adapters.py`: 14 passed.
I used `--pages 5` instead of the normal 20 to stay in my request limit.

- **Fault, wrong date under the obvious name:** in the unstop rows `end_regn_dt` is the date of the parent festival. It is empty in 62 of 89 rows and differs from the hackathon's own date in the other 27. The right date is in `regn_requirements_end_regn_dt`. Example "Capture The Flag": `end_regn_dt` 2026-12-31, registration really ends 2027-01-27. `start_date` and `end_date` also come from the festival.
- commudle.com is only partly a JavaScript site: the first six communities are in the plain HTML. The plain pages of unstop and open-vsx hold no rows.
- The adapter tests read a saved answer and compare its first row with one saved in the same adapter file. They would not notice a site that changes.

## Not checked
- The live feeds of workable, recruitee and keka: 1,308 of the 10,558 clear answers (they refused today, so I did not ask again). Also the 8 zoho boards. Checked against the ledger only, see test 7.
- Whether a "gone" address was ever a real board.
- Whether the 25 company sites are live now: I read the pages saved during the run. That a site names the next one is proven; whether every hub is a real trade body I did not judge.
- The unstop item pages: without a browser they show nothing, so unstop is compared only with its own data answer.
- `adapt` with the normal 20 pages, and learning a new site with the browser.
- Whether main's fixes for test 11 work.
- Personal data in the rest of the repository. Two raw outputs of mine, `t11/checkb-t11-06.json` (forum user names) and `t11/checkb-t11-10.json` (first names of shop owners), are in commit 3ee51d4 on the public remote. Reported to main, not changed by me.
