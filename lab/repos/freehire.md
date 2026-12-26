# strelov1/freehire (job-board recognition only; skimmed)
- Commit bb74fac904df (2026-12-26). Licence: MIT (`LICENSE`). GitHub size 184 MB. Read with `git show` in another agent's partial clone (not mine, left in place).

## What the code really does
- Recognise a board: 4 ordered regexes (greenhouse incl. `embed/job_board?for=`, lever, ashby) (`internal/ingest/atsdetect/atsdetect.go:25-33`), then **every absolute URL in the page** through the URL recogniser (`:153-174`, `fromurl.go:24`).
- Boards on the employer's own domain: vendor bundle fingerprints (talentbrew, phenompeople, jibeapply, teamtailor, bizneo) (`atsdetect.go:49-61`); skipped on the vendor's own domains (`:71-101`); `og:url` may only narrow to a sub-domain of the fetched host (`:123-130`).
- Find the careers page: home → `/careers /jobs /career /vacancies /employment /about/careers /join-us` → `careers.|jobs.|hr.` hosts → careers link → one hop deeper (`cmd/harvest-ats/resolve.go:13-18`, `:93-145`).
- Prove ownership: an expected posting id on the board beats a name match; "cannot answer" falls back to name, not to reject (`cmd/harvest-boards/expectid.go:28-60`).
- Harvest tenants from the Common Crawl CDX index (`cmd/harvest-boards/commoncrawl.go:18`, `:128`).
- robots / retry / pacing: **not verified** (not read). One worker pool over sites (`cmd/harvest-ats/main.go:34`, `:150-181`).

## Claimed vs code
- README not compared.

## Verdict: already taken (MIT)
While this round ran, `jobs/recognise.py` appeared; its docstring credits this `atsdetect` idea with its own table and code. Still worth checking there: a system on the company's own domain (vendor asset names), and `og:url` may only narrow to a sub-domain of the fetched host.
Guessed hosts and paths cost requests at 1/s per site: use only after a home-page careers link failed.

**Changes nothing** (**Confirms: D5**: recognition needs no new fetch).
