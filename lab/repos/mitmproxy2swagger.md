# alufers/mitmproxy2swagger
- Commit f432acafa590 (2026-06-24). Licence: `pyproject.toml` says MIT, no LICENSE file: **ideas only**. Clone 30 MB.

## What the code really does (`mitmproxy2swagger/`)
- Reads a HAR or mitmproxy capture offline and writes OpenAPI; two passes with a human in between.
- Unknown paths are only **proposed** as `ignore:/…` lines, with all-number segments turned into `{id}` (`mitmproxy2swagger.py:384-414`); you delete `ignore:` to accept them.
- A template matches a segment as `[^/]+` (`:27-33`).
- Body schema from one sample value; dicts keyed by numbers/UUIDs become maps (`swagger_util.py:113-135`).
- Headers/examples only with `--headers/--examples`, with a warning that they may leak secrets (`mitmproxy2swagger.py:80-89`).

## Claimed vs code
- README "automatically reverse-engineer REST APIs": path templates need hand editing.

## Verdict: skip
Our sources publish documented or obvious JSON. If an adapter is ever built from a browser capture, the propose-then-approve step is a good pattern.

**Changes nothing**.
