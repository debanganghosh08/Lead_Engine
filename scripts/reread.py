"""Read the saved pages of a run again with today's rules; no page is fetched.
python scripts/reread.py <run> [workers]   -> logs/reread.log, last line starts with DONE"""
import sys
import time

from lead_engine.config import ROOT
from lead_engine.extract.enrich import enrich

if __name__ == "__main__":
    run, workers = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 5
    with open(ROOT / "logs/reread.log", "a", encoding="utf-8") as f:
        def say(s):
            print(s, flush=True)
            print(time.strftime("%H:%M:%S"), s, file=f, flush=True)
        say(f"reading {run} again with {workers} workers")
        say(f"DONE {run} {dict(enrich(run, workers, say))}")
