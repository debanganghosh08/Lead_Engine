"""Writes ATTRIBUTION.md: packages from the installed metadata, data sources and borrowed code from the lists here and in the code."""
import importlib.metadata as M
import re
import subprocess
import sys
from pathlib import Path

DATA = [
    ("Overture Maps places 2026-12-16.0", "CDLA-Permissive-2.0, Apache-2.0 and CC0-1.0, by source; each row carries its own licence", "https://docs.overturemaps.org/attribution/", "Pass the licence text on with the data. Overture Maps Foundation, overturemaps.org"),
    ("AllThePlaces", "CC0-1.0", "https://www.alltheplaces.xyz/", "No credit needed; named here anyway"),
    ("ATS directory by LastRound AI", "CC BY 4.0", "https://datahub.io/lastroundai-hiring-data/lastroundai-hiring-data/ats-directory", "**Credit and link are required** wherever the board list is used: LastRound AI, https://lastroundai.com/blog/salary-transparency-study-2026"),
    ("Common Crawl CC-MAIN-2026-51 (names of job boards seen)", "Common Crawl terms of use", "https://commoncrawl.org/terms-of-use", "Only host names were taken, no page text"),
    ("Public Suffix List (inside tldextract)", "MPL-2.0", "https://publicsuffix.org/", "Unchanged"),
]
EXTRA = Path("lab/attribution_extra.md")


def lic(d):
    m = d.metadata
    x = m.get("License-Expression") or ""
    if not x:
        c = [v.split("::")[-1].strip() for k, v in m.items() if k == "Classifier" and v.startswith("License")]
        x = ", ".join(dict.fromkeys(c)) or (m.get("License") or "").strip().splitlines()[0:1]
        x = x if isinstance(x, str) else (x[0] if x else "")
    return x[:80] or "not stated"


rows = sorted({(d.metadata["Name"], d.version, lic(d)) for d in M.distributions() if d.metadata["Name"] and d.metadata["Name"].lower() not in ("lead-engine", "lead_engine")}, key=lambda x: x[0].lower())
code = []
for f in sorted(Path("src").rglob("*.py")):
    for i, l in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
        if re.search(r"adapted from|ported from|taken from|list from|\((MIT|BSD|Apache)", l, re.I) and "attribution" not in f.name:
            code.append((f"{f.as_posix()}:{i}", re.sub(r"^[#\s\"]+", "", l).strip()[:200]))
bad = [r for r in rows if re.search(r"\bA?GPL", r[2]) and "LGPL" not in r[2]]
out = ["# Credits and licences", "", "Made by `scripts/attribution.py` from the installed packages and the code. Run it again after adding anything.", "", "## Data", "", "| Source | Licence | Where | What you must do |", "|---|---|---|---|"]
out += [f"| {' | '.join(r)} |" for r in DATA]
out += ["", "## Ideas or code taken from other projects", "", "| Where in our code | Note in the code |", "|---|---|"] + [f"| `{a}` | {b.replace('|', '/')} |" for a, b in code]
if EXTRA.exists():
    out += ["", EXTRA.read_text(encoding="utf-8").strip()]
out += ["", f"## Packages ({len(rows)})", "", ("**Needs a look (GPL family):** " + ", ".join(r[0] for r in bad)) if bad else "No package here is under the GPL or AGPL.", "", "| Package | Version | Licence |", "|---|---|---|"]
out += [f"| {a} | {b} | {c} |" for a, b, c in rows]
Path("ATTRIBUTION.md").write_text("\n".join(out) + "\n", encoding="utf-8")
print(len(rows), "packages;", len(code), "code notes; not stated:", [r[0] for r in rows if r[2] == "not stated"], "; GPL:", bad)
