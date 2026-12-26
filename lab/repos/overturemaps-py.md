# OvertureMaps/overturemaps-py (official reader)
- Commit c32fb792ac7e (2026-12-22). Licence: MIT (`LICENSE`, 2024 Overture Maps). Clone 753 KB.

## What the code really does (`overturemaps/`)
- Picks files by bbox from a **STAC index** first: `https://stac.overturemaps.org/{release}/collections.parquet` (`core.py:19-20`, `:201-208`, used at `:365-372`).
- Then pyarrow `S3FileSystem` + dataset with a bbox filter (`core.py:374-389`); pyarrow parallelises requests itself.
- **Changelog per release**: `id` + `change_type` (added/modified/removed), filtered by bbox (`changelog.py:97-175`).
- Own HTTP helper honours Retry-After (`_http.py:28-57`).
- Sent home: nothing found.

## Claimed vs code
- Not compared.

## Verdict: skip the library (its parallel S3 reads break 1 req/s); borrow two things
1. One STAC index download tells which place files touch India; `bulk/overture.py` `blocks()` fetches a footer of **every** file (`:62`). Feed the file numbers to `only_files` (`:56`).
2. On a new release, read the changelog and re-check only added/modified ids instead of everything.

**Confirms: D4** (and adds: choose files via STAC first).
