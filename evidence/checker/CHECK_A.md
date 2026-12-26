# CHECK A: tests 2, 3, 4, 5, 6 and 10 (26 Dec 2026)

Checker A. I did not write the code I checked and changed nothing in it. All my files here start with `a_`. Databases were opened read-only. Every number below comes from my own scripts unless it says otherwise.

Disclosure: before my own counts I saw two example rows each of `plant_result.csv` and `pairs100.csv` (a `head -3` while listing columns), and I read `run.json` before I recounted the plants. The recount uses the raw link table, not that file.

## Test 2, volume

Scripts: `a_t2_counts.py`, `a_t2_volume.py`, `a_t2_sites.py`, `a_t2_companies*.py`, `a_t2_sample.py`, `a_t2_doubles.py`. Run each with `$PY -I -X utf8 evidence/checker/<file>`.

| What | Number |
|---|---|
| Rows in `data/overture/*/parts` | 6,033,498, all ids different |
| of these in India (`country='IN'`) | 4,969,985 (the rest are neighbour countries inside the same map box and must not be counted) |
| **India rows with a phone or website, after cleaning** | **3,821,749** (phone 3,640,112; website 1,927,946; both 1,746,309) |
| Distinct companies in `companies.parquet` / `place_company.parquet` | 4,180,176 in total; 2,755,582 have at least one phone or website |
| Distinct companies by my own definition, rows with contact only | 2,907,880 |
| Distinct own registrable domains, strict (mine) | 782,369 |
| Distinct own websites by the engine (`own_domain`) | 820,393 |

- Cleaning: phones to digits, 91 or 0 in front dropped, 8 to 13 digits, not all the same digit, not 1234567890 (3,129 phone entries fell out). Websites need a valid registrable domain (25,043 fell out, mostly empty strings).
- My company definition: one per own domain; without an own domain, one per cleaned name + phone; without a phone, name + town.
- The website difference is explained: the engine counts 37,507 subdomains on site builders (`x.ueniweb.com`, `x.blogspot.com`) as a company's own site. I count registrable domains only and also leave out 4,165 domains that many unrelated names share. 780,216 domains are in both lists.
- `companies.parquet` was rewritten at 19:49:45 while I was counting; the numbers are from the later file.

**50 random rows** (order `md5(id||'checka-2')`): 48 look like real companies or places (96%). Doubtful: "Income Tax Office parking" (a car park, not a company) and "My Basic Skincare" (Lahore address and +92 phone, filed under Amritsar). By eye I can only say "looks real", not "still exists": Overture's own confidence averages 0.63 on these rows, and 569,918 of the 3.82 million are under 0.3.

**Doubles are real:** 6 of the 50 have a second row for the same place (Ram Chandra School, Rachana Granites, AdbajaaR, Kharagpur Atulmoni School, Dosa Factory, Auston Hygiene). Over everything, 212,456 rows (5.6%) repeat the same name + phone + pin code. The matcher joined all six and about 70% of the 212,456; 63,957 stay apart, and among 12 I read, several are truly different branches or cash machines. So 3.82 million is a count of rows, not of places.

**Verdict: pass** (needs 1,000,000).

## Test 10, matching

Scripts: `a_t10_a.py`, `a_t10_plants.py`, `a_t10_pairs.py` (its output is `a_private_t10_pairs.txt`, not public because it holds phone numbers), `a_t10_doubt.py`, `a_t10_groups.py`.

**Rows, counted from the files:** Overture 4,893,713 + GLEIF 316,371 + AllThePlaces 108,398 = 5,318,482 in `entity.parquet`. Raw files hold more: 76,272 India rows of Overture are left out (76,170 came from AllThePlaces, so this avoids matching a source with itself), and GLEIF is cut from 422,642 to active companies. One run id on every link.

**Planted copies:**
- `links.parquet` and `entity.parquet` contain **no plant rows**: the code takes them out before writing. So the plant result can't be recounted from the delivered files. I recounted from the matcher's own link table in `cache/match/work.duckdb`. If that cache is cleaned, this evidence is gone.
- **934 of 1,000 are auto-linked straight to their original.** 53 more only reached the review band, 13 have no link to it. Needs 900.
- Auto-linked to a different place as well: 0. 69 have a review link to another place.
- How hard are they: 233 have the same name after lower-casing, 406 the same words in any order. All moved 20 to 150 m, 470 keep a phone (in another format), 180 lose the pin code. Without a phone 479 of 530 were found, without a phone and with a typo 253 of 287. I compared 20 pairs in full: all are really altered. But no copy ever has a *conflicting* fact (another phone, a wrong pin code, a far-off point), and real duplicates often do. Fair, on the easy side.

**100 random auto links across sources** (order `md5(a_id||b_id||'checka-10x')`): **98 right, 1 wrong, 1 unsure.**
- Wrong: "Aditya Birla Capital" (Overture) = "ADITYA BIRLA CAPITAL DIGITAL LIMITED" (GLEIF). A subsidiary in the same building; the group's own entity, Aditya Birla Capital Limited, is in GLEIF under another address. Linked because one name is inside the other and the address agrees 100%. The sister-company rule has no word "digital".
- Unsure: a PNB cash machine in Mandi, linked to NC031100 at 31 m; a second PNB machine stands 41 m from that one.
- Most cross-source pairs are chain branches whose two sources copy the same store locator, so this sample is easier than independent lists would be.

**50 random auto links inside Overture** (`md5(a_id||b_id||'checka-10o')`): **47 right, 0 clearly wrong, 3 unsure**: J. P. College of Education / JP Group of Education; Titan Bishnupur / Titan Eyewear Bishnupur; Palm Grove Beach Resort / Palma Beach Resort (82 m apart, no shared phone or site, the likeliest error).

**Weak spot, outside the pass rule:** links are followed in chains. Of 25 random groups with 5 or more rows, 4 join different places: a spa inside Country Club Andheri; three different KIIT schools; "Puri Beach Resort" with "Park Beach Resort"; two restaurants with the hotel Alila Diwa. Only 330 groups are that large.

Time (1,073.5 s) and memory (3,847 MB) are from `run.json`. I did not repeat the 18-minute run.

**Verdict: pass.**
