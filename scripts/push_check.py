"""Run before every push: the repository is public, so no key and no real person's or company's contact details may be in it.
python scripts/push_check.py   -> lists what git would publish and should not; ends with code 1 if there is anything"""
import re
import subprocess
import sys

import phonenumbers as pn

KEY = re.compile(rb"AIza[\w-]{35}|sk-[\w-]{20,}|[spr]k_live_\w+|rzp_live_\w+|gh[pousr]_\w{30,}|github_pat_\w{20,}|AKIA[0-9A-Z]{16}|xox[abprs]-[\w-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY"
                 rb"|eyJ[\w-]{15,}\.eyJ[\w-]{15,}\.|hf_[A-Za-z0-9]{30,}|SG\.[\w-]{20,}|[ps]k\.eyJ")
MAIL = re.compile(r"[\w.%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
PRIVATE = re.compile(r"[A-Z]:[\\/]+Users[\\/]|C:[\\/]+Jobs", re.I)
READ_BY_HAND = ("src/", "tests/", "evidence/rules/", "uv.lock", "lab/bakeoff/uv.lock", "lab/splink/uv.lock")        # made-up companies and public help lines; looked through on 26 Dec 2026
FINE = re.compile(r"example|@\d|\.(sha|vsix|sigzip|png|js|css)$", re.I)
DATE = re.compile(r"\d{4}-\d\d-\d\d|\d{4}-\d{6}$")


def look(path):
    raw = open(path, "rb").read()
    out = ["a key"] if KEY.search(raw) and not path.startswith(("tests/", "scripts/push_check")) else []
    if path.endswith((".png", ".jpg", ".parquet", ".bin", ".xlsx", ".sqlite")):
        return out + ["a picture or data file: open it and look"]
    t = raw.decode("utf-8", "replace")
    if PRIVATE.search(t) and path != "scripts/push_check.py":
        out.append("a private folder name")
    if not path.startswith(READ_BY_HAND) or path.endswith(".fixture.json"):
        m = {x for x in MAIL.findall(t) if not FINE.search(x)}
        p = {t[x.start:x.end] for r in ("IN", "GB") for x in pn.PhoneNumberMatcher(t, r, leniency=pn.Leniency.VALID, max_tries=10**6) if re.search(r"^[+(0]|[ -]", x.raw_string) and not DATE.match(x.raw_string)}
        out += [f"{len(x)} {what}, like {min(x)}" for what, x in (("emails", m), ("phones", p)) if x]
    return out


if __name__ == "__main__":
    files = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")[:-1]
    bad = 0
    for f in files:
        for why in look(f):
            bad += 1
            print(f"{f}: {why}")
    print(f"{len(files)} files, {bad} things to look at")
    sys.exit(bool(bad))
