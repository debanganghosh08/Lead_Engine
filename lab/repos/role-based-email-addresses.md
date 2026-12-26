# mixmaxhq/role-based-email-addresses
- Commit fc673f16a1c9 (2026-04-16). Licence: MIT (`LICENSE`, 2015 Mixmax). 274 KB: one list, `src/index.js`.

## What the code really does
- A flat list of 1,018 local parts that are not a person. No logic, network or telemetry.
- Compared with our `ROLE` set (`extract/contacts.py`): 938 are not in ours (many are other languages or junk such as `asdf`, years).

## Real gaps in our code (checked by running our own `clean_email`/`email_type`, 2026-12-26)
1. `clean_email` rejects only exact `noreply|no-reply|donotreply` (+ placeholders). `no.reply@` and `no_reply@` pass and are typed **`personal_name`**; `do-not-reply@`, `postmaster@` pass as `unknown`.
2. Business boxes typed `unknown`, so hidden by default: `events`, `investors`, `compliance`, `complaints`, `procurement`, `payments`, `payroll`, `invoices`, `recruiter`, `recruiting`, `customersuccess`, `quotes`, `editor`.

## Claimed vs code
- Matches.

## Verdict: use a hand-picked part (MIT notice in `docs/THIRD_PARTY.md`)
Do not take it whole: words like `india`, `uk`, `smile`, `la` would misclassify.

**Changes decision: named-people-off rule -> extend `ROLE` and the no-reply reject list in `extract/contacts.py`.**
