# Every way in

One row per way to get data. "Tested" says on what and when. Status: **in** = used by the engine, **ready** = works, used only when asked, **parked** = not worth it now, **no** = not allowed by our rules, so it is not built.

| Way in | Tested how, on what (26 Dec 2026) | Result | Use it when | Status |
|---|---|---|---|---|
| Plain page request | Every run | Fast, light. Most Indian company sites answer it | Always first | in |
| Sitemaps | `fetch/client.py` reads the ones robots.txt names | Works where a site has one | To find contact, careers and profile pages without guessing | in |
| RSS and Atom | Zoho Recruit job feeds, news feeds in `lab/pages/` | Clean dated rows, almost no work | News, jobs, blogs, releases | in |
| Public APIs and job-board feeds | Greenhouse, Lever, Ashby, Workable, Personio, Teamtailor, Recruitee, Zoho (`lab/sources/jobs.md`) | One request returns a whole board | Always before reading a careers page | in |
| Data calls the page itself makes (JSON) | `lead_engine adapt`: unstop.com hackathons, a practice site | The engine finds the call alone, then never needs the browser again | A page is empty without JavaScript | in |
| GraphQL calls the page makes | Same tool; a plain POST body is replayed as it was | Works if the call carries no key or token. With one, the site is left alone | Same | ready |
| Data hidden in the page (`__NEXT_DATA__`, Nuxt, Astro, inline JSON) | `extract/data.py` on saved pages | Complete rows with no browser | Before any browser | in |
| JSON-LD and microdata | `extract/data.py`, `extract/contacts.py` | Best source for phone, address, job and event fields, when it is there | Company, product, event and job pages | in |
| Reading rows from HTML | `extract/blocks.py`, `extract/tables.py` | Finds repeated blocks and tables without a recipe | Any list page | in |
| Recipes that repair themselves | The reader finds the list again from its shape on every read, so there is no fixed recipe to break. Adapters stop with a clear message and are learned again (`--again`) | No recipe to look after | - | in |
| Light browsers | Blood Browser, earlier test in `Content_System/70_*` | 97 % less memory than Chrome, but one day old and not checked for safety | Known sites, inside WSL | parked |
| Chrome (the installed one) | `fetch/browser.py`: Chrome only draws, our fetcher makes every request | Slow (minutes for a page with 200 scripts) because the one-a-second rule holds | Once per site, to learn its data call | in |
| PDF, Excel, Word, CSV | `extract/docs.py` on saved files | Tables and text come out as rows | A list is published as a file | in |
| Pictures with text (local reading) | Not built | Needs a model download; few lists are pictures | - | parked |
| Common Crawl index | Used for job-board names and `.in` domains (`Content_System/research/lead_engine_2026-12-26/03`) | 231,659 `.in` domains seen; the search page often fails, the column files work | To find sites and boards without asking them | in |
| Common Crawl web graph | Size check only: 2.45 GB for the rank file | Too big for this disk and line today | On a server | parked |
| Certificate logs | crt.sh closes itself to all robots | Reading the logs directly is a big stream with mostly noise | - | parked |
| Government registers | GLEIF 422,617 Indian entities (CC0); Companies House (UK) | Legal names, no phone or website | To confirm a legal identity | ready |
| data.gov.in, Startup India | robots.txt gives no answer, or closes the data address | Left alone | Ask for a file or a key | no |
| Overture Maps places | India, block by block, 16 Dec 2026 release | Phone, website, address, open licence. This is the base layer | "Companies of kind X in place Y" | in |
| AllThePlaces | Second source for matching | Chain shops, CC0, no phone in India rows | Chains; checking matches | in |
| OpenStreetMap | Not loaded | Good data, but its licence spreads to any merged list | Only as a separate layer | parked |
| Open datasets on GitHub, Hugging Face | ATS directory (CC BY 4.0) gave 9,935 board names | Useful, credit is required | Starting lists | in |
| Following links between directories (the graph) | `graph/`, UK engineering associations | One seed page leads to other member lists | A trade with associations and directories | in |
| Search APIs with a key | Not tested, no key | Optional; the engine works without | He adds a key in `keys.env` | parked |
| Apify Actors with a key | Not tested, no key, costs money | Same | Same | parked |
| AI reading of a page | Not tested, no key | The rules above did not need it | Odd one-off pages | parked |
| Google Maps pages | - | Its terms ban it. Overture gives most of the same shops | - | no |
| LinkedIn, X, Instagram, Facebook, Threads | - | Off limits by his rule; the fetcher refuses them | - | no |
| Pages behind a login, a CAPTCHA or a block page | - | A refusal is final | - | no |
