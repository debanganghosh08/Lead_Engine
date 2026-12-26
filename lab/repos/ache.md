# VIDA-NYU/ache (focused crawler; read with `git show`, checkout fails on Windows names)
- Commit 81b29c09bd6c (2025-08-31). Licence: Apache-2.0 (`LICENSE.txt`). Shallow filtered clone 9 MB, Java.

## What the code really does (under `ache/src/main/java/achecrawler/`)
- Two learned link classifiers, retrained while crawling (`link/classifier/online/BipartiteOnlineLearning.java:36-110`):
  1. forward ("authority"): learns from link text/URL of links that led to relevant sites (`:61`), re-scores the frontier (`:69-75`).
  2. backlink ("hub"): weight of a target = its score; visited non-relevant ≈ 0 (`:78-84`).
- Hub label = **sum of its outlinks' weights / number of outlinks**, only for pages with **more than 20 outlinks**; features = hub URL + text around it (`link/classifier/builder/LinkClassifierBuilder.java:170-191`).
- Hub score offset keeps hubs in their own band (`link/classifier/LinkClassifierHub.java:26-31`).
- Selection takes a quota from each score band, so weak links still get explored (`link/frontier/selector/MultiLevelLinkSelector.java:10`, `:25-55`); per-domain cap (`MaximizeWebsitesLinkSelector.java:45-48`).
- Backlinks come from external search APIs (Moz/Google, `link/backlink/`): unusable for us.
- robots/retry/storage/telemetry: not read.

## Claimed vs code
- README not compared.

## Verdict: borrow the idea (no model needed)
Ours now: `graph/bandit.py` `credit()` pays an arm later when a hub it opened lists companies; `graph/engine.py` `_outlinks` promotes a site linked by 3+ companies. Not seen: ACHE's per-page share `hub = useful companies among off-site links / off-site links` (only if > 20), usable to order unopened look-alike hubs.

**Changes nothing** (design note for `graph/`).
