# scrapinghub/extruct
- Read: installed release **0.18.0** (`.venv/Lib/site-packages/extruct`); no clone. Upstream HEAD d24f5414fd (2026-10-15).
- Licence: BSD 3-clause (`extruct-0.18.0.dist-info/LICENSE`, Scrapinghub). Size: 1,302 lines of Python.

## What the code really does
- Pure offline parsing: no fetch, retry, robots, queue, storage or telemetry.
- JSON-LD: XPath for `script[@type="application/ld+json"]` exactly (`jsonld.py:20-22`); `json.loads(strict=False)`, on failure `jstyleson` after removing a leading comment line (`:39-44`).
- One bad block raises out of the list comprehension (`jsonld.py:29-34`), so with `errors="ignore"` the whole page's JSON-LD is at risk, not one block.
- Returns top-level objects; `@graph` is not flattened by the extractor.
- Microdata: reads `itemprop` values, taking `content=` for meta-style nodes (`w3cmicrodata.py:192-240`).
- Also microformat, RDFa, OpenGraph, Dublin Core (`_extruct.py`); RDFa drags in rdflib + pyrdfa3.

## Claimed vs code
- Nothing material found (not checked syntax by syntax).

## Verdict: use for microdata only (already done)
Our code moved while this was being read: `extract/data.py` `micro()` now calls extruct for microdata. Keep the hand-rolled JSON-LD (`extract/contacts.py` `_loads`, `_walk`): per-block isolation, trailing-comma repair, `@graph` walk.
Still open: `contacts.read()` reads `telephone` from JSON-LD only, so `itemprop="telephone"|"email"` held in `content=` can be missed there. RDFa must stay off (rdflib + pyrdfa3).

**Changes nothing**.
