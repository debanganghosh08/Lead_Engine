"""Test 5: wait until a run has N pages, kill its whole process tree the hard way, take a snapshot, start it again.
Also writes the memory of the whole tree every 10 s. python evidence/crawl/kill_halfway.py <run> <pages>"""
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import psutil

run, goal = sys.argv[1], int(sys.argv[2])
HOME = Path(__file__).resolve().parents[2]
MEM = HOME / "evidence" / "crawl" / f"{run}.memory.csv"
say = lambda *a: print(time.strftime("%H:%M:%S"), *a, flush=True)  # noqa: E731


def tree():
    top = [p for p in psutil.process_iter(["cmdline"]) if p.info["cmdline"] and "big_run.py" in " ".join(p.info["cmdline"]) and run in p.info["cmdline"]]
    return {q.pid: q for p in top for q in (p, *p.children(recursive=True))}


def sample():
    mb = n = 0
    for p in tree().values():
        try:
            mb, n = mb + p.memory_info().rss / 1e6, n + 1
        except psutil.Error:
            pass
    with open(MEM, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%H:%M:%S')},{n},{mb:.0f}\n")
    return n


def pages():
    db = sqlite3.connect(f"file:{(HOME / 'runs' / run / 'crawl.sqlite').as_posix()}?mode=ro", uri=True, timeout=30)
    try:
        return db.execute("SELECT count(*) FROM page").fetchone()[0]
    finally:
        db.close()


while pages() < goal:
    if not sample():
        sys.exit("the run has ended before the kill")
    time.sleep(10)
t = tree()
say(f"{pages():,} pages. Killing {len(t)} processes the hard way:", sorted(t))
for p in t.values():
    try:
        p.kill()
    except psutil.Error:
        pass
psutil.wait_procs(list(t.values()), timeout=20)
say("still alive:", [p.pid for p in t.values() if p.is_running()])
py = [sys.executable, "-I", "-X", "utf8"]
print(subprocess.run([*py, "evidence/crawl/resume_proof.py", "before", run], cwd=HOME, capture_output=True, text=True, encoding="utf-8").stdout, flush=True)
with open(HOME / "logs" / f"{run}.log", "a", encoding="utf-8") as log:
    log.write(f"--- hard kill at {time.strftime('%H:%M:%S')}, started again ---\n")
    log.flush()
    new = subprocess.Popen([*py, "scripts/big_run.py", "go", run], cwd=HOME, stdout=log, stderr=subprocess.STDOUT)
    say("started again")
    while new.poll() is None:
        sample()
        time.sleep(10)
say("ended with code", new.returncode)
