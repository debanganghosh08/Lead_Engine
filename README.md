# Lead engine

Turns public web pages, feeds, files and open data into clean, dated rows with a source for every value. Give it a kind of company and a city, a company website, a directory page or a JavaScript page; it returns Excel, CSV, JSON, text and Parquet.

- **Use it:** [HOW_TO_RUN.md](HOW_TO_RUN.md) (double-click `open_app.cmd`)
- **What it can really do, measured:** [RESULTS.md](RESULTS.md)
- **Every way to get data, tested:** [METHODS.md](METHODS.md)

## How it works

1. **Open data first.** Overture Maps gives names, addresses, phones and websites of places in India (level 0).
2. **Then the company's own website.** The engine reads the home page and up to four more pages: contact, about, careers, services. It checks that the site is live and belongs to that company (level 1) and reads the phone and business email there (level 2).
3. **Then the request.** A score with plain reasons says whether the company fits what was asked (level 3).
4. **It grows by itself.** From one page that lists companies it follows links to other lists, spends its requests where new companies turn up, and stops when a search brings little.

## Rules built into it

These sit in one place, the fetcher (`src/lead_engine/fetch/`), and every request goes through it.

- robots.txt is read first. No answer means closed.
- At most one request a second to one site, and at most 50 pages at once in total, across all running programs.
- A refusal is final: a block page, a CAPTCHA, "too many requests" or a login ends that site for the run. There is no way around it in the code, on purpose.
- LinkedIn, X, Instagram, Facebook, Threads and Google Maps pages are never asked.
- Named people are left out. Mobile numbers are marked, and one switch removes them.
- Anyone on `data/suppression.txt` is left out of every file.

## Folders

| Folder | What is in it |
|---|---|
| `src/lead_engine/fetch` | The only door to the internet: robots, pacing, refusals, request log |
| `src/lead_engine/frontier` | The queue: resume after a crash, 6 to 50 pages at once |
| `src/lead_engine/bulk` | Loaders for open data |
| `src/lead_engine/extract` | Reading contacts, tables, lists, feeds, PDFs, Excel and Word |
| `src/lead_engine/jobs` | Job boards |
| `src/lead_engine/match` | Finding the same company twice, scoring |
| `src/lead_engine/graph` | The self-growing company graph |
| `src/lead_engine/adapters` | JavaScript sites turned into small request files |
| `src/lead_engine/app` | The local app and the exports |
| `tests` | Tests, with a made-up web that runs on this laptop |
| `evidence` | Proof for each test in RESULTS.md |
| `lab` | Notes on the 23 projects read, source checks, experiments |
| `data`, `runs`, `exports`, `cache`, `logs` | Made while it works; not in git |

## For the next developer

- Start every shell with `source ./env.sh` (Git Bash) or `. .\env.ps1` (PowerShell), then run Python as `$PY -I -X utf8 -m lead_engine ...`. All caches then stay in this folder.
- Tests: `$PY -I -X utf8 -m pytest -q tests`. None of them touches the internet.
- Decisions with reasons: [DECISIONS.md](DECISIONS.md). Ideas, also the failed ones: `IDEAS.json`. Sizes: [STORAGE_LOG.md](STORAGE_LOG.md). Credits: [ATTRIBUTION.md](ATTRIBUTION.md).
- Packages are pinned in `uv.lock`. To rebuild the environment: `uv sync --frozen`.

## Not in this repository

The lists the engine makes, the open data it loads, and every test file that holds real phone numbers, emails or saved copies of other sites' pages stay on the laptop that ran it. Run `python scripts/push_check.py` before every push: it looks for keys and contact details.
