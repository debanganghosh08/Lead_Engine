# Hubs: pages that list companies (scouted 26 Dec 2026, run name `scout-hubs`)

All probes went through `Fetcher` (robots.txt first). Counts are links seen on the page, not checked companies.

## Chosen cluster: UK engineering and manufacturing

| Hub | Robots / access | Companies seen | Link type | How the engine can reach it by itself |
|---|---|---|---|---|
| BTMA `btma.org/supplier-directory.php` | open | about 60 profile links | profile page -> own site | **seed** |
| EAMA `eama.info/eama-members-and-membership/` | open | lists associations, not companies | direct links | linked from BTMA and GTMA |
| GTMA `gtma.co.uk/suppliers/`, `/types/...` | open | 30 profiles on one of 31 type pages | profile page -> own site | linked from EAMA |
| BFPA `bfpa.co.uk/about3/member-companies/` | open | 266 outside domains | direct links | linked from EAMA |
| Automate-UK (PPMA, BARA, UKIVA) `/membership/automate-uk-members/` | open | 556 profile links | profile page (not opened yet) | linked from EAMA |
| GAMBICA `/membership/member-directory.html` | open | 10 a page; a search snippet says 212 | direct links, "Show More" page=N | linked from EAMA |
| SHAPA `shapa.co.uk/members/` | open | 104 profile links | profile page (not opened yet) | linked from EAMA |
| BCAS `bcas.org.uk/directory/` | open | 20 outside domains on the first page | direct links | linked from EAMA |
| BPF `bpf.co.uk/members/members-directory.aspx` | open | none in the first page's links | not worked out | linked from EAMA |
| AEA `aea.uk.com`, PICON `picon.com` | open | member list not found yet | unknown | linked from EAMA |
| CBM `thecbm.co.uk/our-members/member-directory/` | open, one timeout | 117 outside domains | direct links | not on EAMA: must be learned |
| BEAMA `/about-beama/member-directory.html` | open | 149 outside domains, 10 profiles a page | direct + profile, page=N | not on EAMA: must be learned |
| BVAA `bvaa.org.uk/list-members.asp` | open | up to 165 query links | profile -> `clickthru.asp?...&url=` | not on EAMA: must be learned |
| CEA `cea.org.uk/members-directory/` | open | 40 outside domains | direct links | not on EAMA: must be learned |
| ADS, Midlands Aerospace | open | a few profile links seen | profile page | not on EAMA: must be learned |
| MTA, Made in Britain, BPMA | **challenge page: closed, not retried** | - | - | - |
| Reshoring UK | robots.txt gave no answer: closed | - | - | - |

## Other candidates

| Hub | Access | Seen | Why not first |
|---|---|---|---|
| HYSEA `hysea.in/existing-members/` | open | 399 outside domains on one page | one hub; no link to another hub seen |
| Infopark `infopark.in/companies` | open | 15 companies on the first page, with websites | no link to other hubs seen |
| UL Cyberpark `ulcyberpark.com/companies` | open | 43 outside domains | small |
| GTECH `gtechindia.org/members` | open | links to Technopark, Infopark, Cyberpark | no member websites in the page |
| Technopark `technopark.in/company-list` | open | no company links in the HTML | seems to need JavaScript (not checked) |
| GESIA `gesia.org/members-directory/` | open | 16 pages | names without websites |
| Cyberpark `cyberparkkerala.org` | robots.txt gave no answer: closed | - | - |

## What the engine found by itself (run `grow-uk-eng-3`, seed btma.org)

Only BTMA was given. "Read" = companies whose own site was opened. None of the hubs below was typed in by hand.

| Hub | New L3 / read | Reached through |
|---|---|---|
| automate-uk.com (PPMA, BARA, UKIVA) | 257 / 492 | btma > eama |
| bcsa.org.uk (constructional steelwork) | 102 / 136 | ... shapa > hoverdale.com (company) > cw-chamber > accutemp.co.uk (company) > thebesa > builduk |
| bssa.org.uk (stainless steel) | 91 / 148 | ... bcsa > alternativesteelco.co.uk (company) |
| gambica.org.uk (instruments, control) | 69 / 163 | btma > eama |
| shapa.co.uk (solids handling) | 66 / 103 | btma > eama |
| alfed.org.uk (aluminium) | 45 / 100 | ... bcsa > barnshaws.com (company) |
| plastikcity.co.uk (plastics suppliers) | 40 / 63 | ... shapa > vortexglobal.com (company) |
| thebesa.com (building engineering) | 27 / 82 | ... accutemp.co.uk (company) |
| bfpa.co.uk (fluid power) | 25 / 65 | btma > eama |
| spra.org.uk, lrwa.org.uk, bcas.org.uk, galvanizing.org.uk | 17, 17, 16, 15 | plastikcity; bssa > sfs.com (company); eama; bcsa > josephash.co.uk (company) |

Closed to us and not retried: bpf.co.uk, mta.org.uk, aea.uk.com (challenge pages). Not reached in run 3: beama.org.uk (run 2 found it, 19 L3 of 49 read).
PlastikCity prints product headings ("End caps") instead of company names: the engine takes the name from the company's own site.
Infopark (`infopark.in/companies`) is a good list but links to no other hub, so nothing grows from it.
