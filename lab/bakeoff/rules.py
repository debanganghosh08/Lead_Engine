"""Which rules does Scrapy keep without extra code? Judged by the server's log: Scrapy with ROBOTSTXT_OBEY, one request at a time per domain and
DOWNLOAD_DELAY 1, everything else as it comes. Our engine has the same cases in tests/."""
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fakeweb import FakeWeb  # noqa: E402

SPIDER = '''
import sys, scrapy
from scrapy.crawler import CrawlerProcess
from scrapy.resolver import CachingThreadedResolver
from twisted.internet import defer
class Local(CachingThreadedResolver):
    def getHostByName(self, name, timeout=()): return defer.succeed("127.0.0.1")
port = sys.argv[1]
class S(scrapy.Spider):
    name = "rules"
    async def start(self):
        for h, p in (("r5xx-1.com", "/a"), ("hole.com", "/a"), ("a.many.com", "/1"), ("b.many.com", "/2"), ("c.many.com", "/3"), ("calm.com", "/1"), ("calm.com", "/2"), ("calm.com", "/3"),
                     ("tired.com", "/no"), ("tired.com", "/later"), ("odd.com", "/shut"), ("move.com", "/go")):
            yield scrapy.Request(f"http://{h}:{port}{p}", dont_filter=True)
    def parse(self, r): pass
p = CrawlerProcess({"USER_AGENT": "LeadEngineBot/0.1", "ROBOTSTXT_OBEY": True, "CONCURRENT_REQUESTS": 50, "DOWNLOAD_DELAY": 1, "CONCURRENT_REQUESTS_PER_DOMAIN": 1, "DNS_RESOLVER": Local, "TWISTED_DNS_RESOLVER": Local,
    "DOWNLOAD_TIMEOUT": 6, "LOG_LEVEL": "CRITICAL", "TELNETCONSOLE_ENABLED": False})
p.crawl(S); p.start()
'''
if __name__ == "__main__":
    with FakeWeb() as web, tempfile.TemporaryDirectory(dir=ROOT / "cache" / "tmp") as d:
        web.on("hole.com", "/robots.txt", web.never)
        web.on("calm.com", "/robots.txt", "User-agent: *\nCrawl-delay: 4")
        web.on("tired.com", "/no", (429, {}, ""))
        web.on("odd.com", "/robots.txt", (503, {}, "busy"))
        web.on("move.com", "/go", (302, {"Location": f"http://shut.com:{web.port}/x"}, ""))
        web.on("shut.com", "/robots.txt", "User-agent: *\nDisallow: /")
        f = Path(d) / "s.py"
        f.write_text(SPIDER)
        subprocess.run([str(HERE / ".venv" / "Scripts" / "python.exe"), "-I", "-X", "utf8", str(f), str(web.port)], check=True, timeout=150)
        t0 = min(x[0] for x in web.log)
        for h in ("r5xx-1.com", "odd.com", "hole.com", "many.com", "calm.com", "tired.com", "move.com", "shut.com"):
            print(h.ljust(12), [(x[2].split(".")[0] if h == "many.com" else "", x[3], x[4], round(x[0] - t0, 2)) for x in web.hits(h)])
