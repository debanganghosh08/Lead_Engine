"""Paths and fixed politeness constants. Nothing here can be changed from the command line on purpose."""
import os
from pathlib import Path

HOME = Path(os.environ.get("LEAD_ENGINE_HOME") or Path(__file__).resolve().parents[2])
DATA, RUNS, EXPORTS, CACHE, LOGS = (HOME / n for n in ("data", "runs", "exports", "cache", "logs"))
LEDGER = DATA / "ledger.sqlite"

UA = "LeadEngineBot/0.1"            # generic on purpose: no name, no email, no browser look-alike
UA_TOKEN = "leadenginebot"          # the product token robots.txt groups are matched against

MIN_GAP = 1.0                       # seconds between two request starts on one site, never lower
GAP_MARGIN = 0.05                   # clock safety on top of MIN_GAP
MAX_PARALLEL = 50                   # total requests in flight
STEPS = (6, 12, 25, 50)             # parallel ladder
MAX_BODY = 2 * 1024 * 1024
TIMEOUT = 90.0                      # whole answer; a silent socket is given up after 25 s
ROBOTS_CAP = 500 * 1024
ROBOTS_TTL = 24 * 3600

# Never fetched, whatever robots.txt says.
NEVER = ("linkedin.com", "lnkd.in", "x.com", "twitter.com", "t.co", "instagram.com", "facebook.com", "fb.com", "fb.me",
         "messenger.com", "threads.net", "threads.com")
# Google Maps is not scraped (its terms ban it). Host + path prefix.
NEVER_PATHS = (("google.", "/maps"), ("maps.google.", "/"), ("maps.app.goo.gl", "/"), ("goo.gl", "/maps"), ("g.page", "/"))

for _p in (DATA, RUNS, EXPORTS, LOGS):
    _p.mkdir(parents=True, exist_ok=True)
