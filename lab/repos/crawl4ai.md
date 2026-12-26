# unclecode/crawl4ai (only the model-writes-a-CSS-recipe part; skimmed)
- Head ae5bf8403c68 (`git ls-remote`, end of session); read `crawl4ai/extraction_strategy.py` on `main` by web-fetch, no line numbers. Licence (`LICENSE`): Apache-2.0 **plus an added attribution clause** (credit UncleCode / Crawl4AI in README, About or help output). 152 MB.

## What the code really does (`JsonElementExtractionStrategy.generate_schema` / `agenerate_schema`)
- Sends a trimmed page to a model: `preprocess_html_for_schema(text_threshold=2000, attr_value_threshold=500, max_size=500_000)`.
- Prompt for CSS or XPath; output is a JSON recipe (base selector + fields).
- **Runs the recipe on the real page** (`_validate_schema`): success = base elements > 0 and every expected field filled at least once; without expected fields, any field filled.
- On failure appends feedback and asks again, up to `1 + max_refinements` (default 3); flags a repeated answer; keeps the best; the last attempt is returned even if it failed.
- After that the recipe runs with no model. Caching inside the function: not seen (excerpt only).

## Claimed vs code
- Docstring says `validate` defaults to False; the signature says True.

## Verdict: borrow the idea
One model call per site layout, then offline reuse fits "must work without a key". Stricter than theirs for us: accept only if every field is filled on **most** rows (not once), and **discard** a failed recipe instead of returning best effort. The check needs no model, so it suits any saved recipe in `adapters/`.

**Changes nothing** (no model-recipe decision). Copy no code because of the credit clause.
