"""Our engine against Scrapy: same fake web, same hosts, same pages, same rules, one after the other.
race.py [hosts] [minutes at most, each] [parallel] [lo] [hi]"""
import subprocess
import sys

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from speed import HERE, end, web

if __name__ == "__main__":
    hosts, minutes, parallel, lo, hi = (sys.argv[1:] + ["5000", "7", "50", "0.3", "0.3"][len(sys.argv) - 1:])
    for name, py in (("ours.py", sys.executable), ("spider.py", str(HERE / ".venv" / "Scripts" / "python.exe"))):
        server, port = web(lo, hi)                                      # a fresh server each, so nobody inherits a warm one
        try:
            subprocess.run([py, "-I", "-X", "utf8", str(HERE / name), port, hosts, parallel, minutes, "5"], check=True)
        finally:
            end(server)
