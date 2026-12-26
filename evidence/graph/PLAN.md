# Graph run: written before the run (26 Dec 2026)

- **Seed:** https://www.btma.org/ (British Turned-Parts Manufacturers Association)
- **Niche:** engineering and manufacturing
- **Place:** United Kingdom
- **Target:** at least 500 new L3 companies through at least 3 different hubs. No search-engine key, no bulk data.

## Counting rules (fixed now)
1. A company first found anywhere on the seed's own site is flagged `seed_list` and never counted.
2. A company is one owner domain. Its first discovery path is stored once and never rewritten.
3. It is credited to the hub site it was first found on.
4. L1 = its own site answered and is really theirs. L2 = L1 + phone or role/brand email read on its own site, with link and date.
   L3 = L2 + fits niche and place, scored, with reasons.
5. The run's request counter is stored when a company reaches L3. The yield chart is drawn from that.
6. Designer credits, sponsors, public bodies and shared hosts found on hub pages are not companies.

## Gate before the long run
About 150 requests first. If fewer than about 40 % of the first 50 visited companies reach L3, fix the reader or scorer before going on.
Numbers of every run are kept, also the ones that miss.

## What happened (26 Dec 2026, evening)
| Run | Requests | New L3 | Hub sites that gave L3 | Why it ended |
|---|---|---|---|---|
| `grow-uk-eng-1` (gate) | 312 | 25 | 3 | my limit of 300 requests. 25 of 32 read = 78 % L3, gate passed |
| `grow-uk-eng-2` | 7,139 | 286 | - | stopped by hand: it drifted into cattle societies and housing associations |
| **`grow-uk-eng-3`** | **12,020** | **852** | **25** | my limit of 12,000 requests. It had not dried up: about 7 new L3 per 100 requests to the end |
| `grow-kerala-software-1` | 491 | 0 | 0 | dried up by itself |
| `grow-kerala-software-2` | 2,375 | 0 | 0 | dried up by itself after 7.5 minutes |


- **What went wrong in run 2, and the fix:** hubs of other trades each got their own arm. Now a hub whose front page shows no niche word shares one arm with
  all other off-topic hubs, and nothing spreads from it (`fit.on_topic`). Partner pages of companies share one arm too.
- **Run 3 ran in two sessions.** The first ended after 62 requests because the computer had under 1.5 GB of memory free; it was resumed by name.
  The engine now pauses for up to 5 minutes instead.
- **Judged again offline.** Run 3 ended with 864 new L3. Its saved pages were then judged again with stricter rules made after hand checks
  (`python -m lead_engine.graph regrade`), without a request. That gives 852. `run3/proof_as_run.txt` holds the first count, `run3/proof.txt` the final one.
- Request counts of rejudged companies stay as they were in the run, so the curve is the run's own.

- **The count passed 500 at request 6,900** (final rules, `run3/yield.csv`).
- **Final code, checked offline.** The rules were still changing after run 3's pages were fetched, so the final code was run again from btma.org on the saved
  pages (`replay.py`, no request; a live rerun had to wait because the volume run held all 50 connections). It finds 807 new L3 through 23 hub sites, the 500th at
  request 6,140; 792 of them are run 3's companies. 1,164 pages it asked for had never been saved, so the live count would differ. `run5_replay/result.txt`.
  **The final code has not run live from this seed.**
- **Topic check, weak for software:** the US National Creditors Bar Association (lawyers) passed, because its page says "software" and "cybersecurity".
- **Kerala, software (seed `infopark.in/companies`), a second seed that failed.** Infopark's own list was read well: 169 of 407 reach L3, but they are the
  seed's list, so they do not count. New L3: 0. Infopark links to no other hub, and the hubs reached through its companies (MACH Alliance, Creditors Bar)
  list firms that are not in Kerala. The directories its companies link to (Clutch, GoodFirms, G2, DesignRush) were closed to us. Files: `run4_kerala/`.
  So the chain works where trade bodies link to each other, and not from every seed.

## Hand checks (30 random new L3 each time, read as name, title, contact, address, reasons; the sites were not opened a second time)
| Sample | Site theirs | In the UK | Fits niche | Contact right | Name right |
|---|---|---|---|---|---|
| before the last rules | 30 | 30 | 28 | 29 | 28 |
| second | 30 | 30 | 29 | 30 (1 wrong address) | 29 |
| final (`run3/handcheck_sample.txt`) | 30 | 30 | 29 | 30 | 30 |

Mechanical check on all 852: 839 phones, every one on the saved page it names; 663 emails, 604 in plain text and 59 decoded from Cloudflare's protection.

## Files
`run3/yield.svg` and `yield.csv` (curve), `run3/companies.csv` (all 852 with contact, source page, path), `run3/paths.txt`, `run3/show.txt` (hubs and arms),
`proof.py` (counts again straight from the database, not from the engine's counters).
