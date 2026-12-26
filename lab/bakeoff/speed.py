"""Speed table: speed.py [hosts] [minutes per step] [lo] [hi]   The fake web runs in its own process, 40 KB pages."""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def web(lo, hi, pages=5, size=40000):
    ready = Path(tempfile.mkdtemp(dir=ROOT / "cache" / "tmp")) / "port"
    p = subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(ROOT / "tests" / "fakeweb.py"), "--ready", str(ready), "--lo", str(lo), "--hi", str(hi), "--pages", str(pages), "--size", str(size), "--life", "3000"])
    while not ready.exists() or not ready.read_text().strip():
        time.sleep(0.1)
    return p, ready.read_text().strip()


def end(p):
    """The virtual environment's python.exe only starts the real one: stop both."""
    for q in [*psutil.Process(p.pid).children(recursive=True), p]:
        q.kill()


if __name__ == "__main__":
    hosts, minutes, lo, hi = (sys.argv[1:] + ["5000", "1", "0.3", "0.3"][len(sys.argv) - 1:])
    server, port = web(lo, hi)
    try:
        for parallel in (6, 12, 25, 50):
            subprocess.run([sys.executable, "-I", "-X", "utf8", str(HERE / "ours.py"), port, hosts, str(parallel), minutes, "5"], check=True)
    finally:
        end(server)
