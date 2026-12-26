# Storage log

Start, 26 Dec 2026 17:12: 69.1 GB free on C:, page file 31.7 GB, 11.7 GB RAM free. Budget: this folder under 15 GB, C: at least 45 GB free. Live readings: `logs/health.log`.

| When | What | Size | Where |
|---|---|---|---|
| 26 Dec 17:22 | Python packages (locked in `uv.lock`) | 152 MB cache + ~110 MB venv | `cache/uv`, `.venv` |
| 26 Dec 17:24 | Overture 2026-12-16.0, footer of file 12 | 3.3 MB | `data/overture/.../footers` |
| 26 Dec 17:25 on | Overture India blocks, lead columns only | ~0.45 MB a block, ~220 MB for 498 | `data/overture/.../parts` |
| 26 Dec 17:50 | pdfplumber 0.11 + pdfminer.six, pypdfium2, pillow, cryptography; python-docx; xlrd (all MIT/BSD/Apache) | ~21 MB download | `cache/uv`, `.venv` |
| 26 Dec 17:47 | freehire clone (MIT), read for job-board address patterns; deleted 17:56 (`_vendor_tmp/CLONES.log`) | 134 MB on disk | `_vendor_tmp/freehire` (gone) |
| 26 Dec 17:38 to 18:01 | AllThePlaces 2026-12-12 run: directory, `_insights.json` and 144 Indian members, by range requests (the 3.6 GB zip was not downloaded) | ~45 MB over the line, 23 MB kept | `data/alltheplaces/` |
| 26 Dec 17:53 on | GLEIF API, Indian legal entities, 200 rows a request | finished 18:54: 422,642 rows, 40 MB on disk (415 MB of JSON before compression) | `data/gleif/IN` |
| 26 Dec 18:12 | Splink 5.0.0 + sqlglot (MIT), own test environment; duckdb and pyarrow came from the cache | 3 MB download, 100 MB on disk | `lab/splink/.venv` |
| 26 Dec 17:45-18:12 | Clones read and deleted (`_vendor_tmp/CLONES.log`): scrapy 7, crawlee 71, ache 9, protego 21, Zeno 2.5 (twice), ByteCrawl 2, CrawlViz 66 MB and small ones | ~200 MB, now gone | `_vendor_tmp/` |
| 26 Dec 18:03 on | Scripts of JavaScript pages, kept a day so a retry asks the site nothing | a few MB a site | `cache/js` |
| 26 Dec 17:35-19:15 | Growth runs from one seed (`grow-uk-eng-1/2/3`, `grow-kerala-software-1/2`): pages kept packed so companies can be judged again without a request | ~460 MB over the line, 389 MB kept (207 of it run 3) | `runs/grow-*` |
| 26 Dec 17:55 | Scrapy 2.20.0 with Twisted 26.10.0 and cryptography 51.0.1, own test environment for the race | 33 MB on disk (first try timed out on the slow line, second try went through) | `lab/bakeoff/.venv` |
| 26 Dec 17:57-19:26 | Job board feeds, run `boards-20261226` (answers read and dropped, not saved) | 1224 MB unzipped; 94 MB kept | `data/jobs.sqlite` |
