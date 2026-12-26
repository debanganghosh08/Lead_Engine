# google/robotstxt
- Commit 22b355ff8554 (2026-04-01). Licence: Apache-2.0 (`LICENSE`). 296 KB, C++.

## What the code really does
- Parser + matcher only: no fetch, retry, queue, storage or telemetry.
- Accepts misspelt keys by default (`kAllowFrequentTypos`, `robots.cc:44`): `useragent`, `user agent` (`:215-224`); `dissallow dissalow disalow diasllow disallaw` (`:232-245`); `site-map` (`:248-252`).
- Keys matched by prefix (`StartsWithIgnoreCase`).
- Agent token = leading `[a-zA-Z_-]` run (`:602-610`); `* something` still counts as the global group (`:622-627`).
- `Allow: .../index.html` also allows the directory itself (`:652-668`).
- Longest match wins (`:472` on).

## Claimed vs code
- Matches its purpose (reference parser behind RFC 9309).

## Verdict: borrow the idea
`fetch/robots.py` `parse_robots` compares keys exactly (`k == "user-agent"`, `k in ("allow", "disallow")`), so `Disalow: /private` is ignored and we would request a path the owner meant to close. Our rule is "stricter reading": accept the `disallow` and `user-agent` typos above.

**Changes decision: D7 -> widen it: besides half files, misspelt `Disallow`/`User-agent` lines must also count as Google reads them.**
