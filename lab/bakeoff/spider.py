"""Scrapy on the same fake web, with our rules as far as its settings and a small middleware reach.
spider.py <port> <hosts> <parallel> <minutes> <pages per site>     One JSON line, same fields as ours.py."""
import json
import logging
import sqlite3
import sys
import tempfile
import time
import zlib
from pathlib import Path

import psutil
import scrapy
from scrapy.crawler import CrawlerProcess
from scrapy.exceptions import IgnoreRequest
from scrapy.resolver import CachingThreadedResolver
from twisted.internet import defer


class Local(CachingThreadedResolver):
    """Test only: every made-up name is this laptop."""

    def getHostByName(self, name, timeout=()):
        return defer.succeed("127.0.0.1")


class Refusals:
    """Glue Scrapy doesn't have: the first 429/503 closes the site, 401/403 twice in a row too."""

    def __init__(self):
        self.closed, self.strikes = set(), {}

    def process_request(self, request):
        if request.meta.get("download_slot") in self.closed:
            raise IgnoreRequest("site parked")

    def process_response(self, request, response):
        s = request.meta.get("download_slot")
        if response.status in (429, 503):
            self.closed.add(s)
        elif response.status in (401, 403):
            self.strikes[s] = self.strikes.get(s, 0) + 1
            if self.strikes[s] >= 2:
                self.closed.add(s)
        else:
            self.strikes.pop(s, None)
        return response


class Sites(scrapy.Spider):
    name = "race"

    async def start(self):
        for i in range(self.hosts):
            yield scrapy.Request(f"http://fast-{i}.com:{self.port}/", meta={"download_slot": f"fast-{i}.com"}, priority=0)

    def parse(self, response):
        Sites.pages += 1
        self.db.execute("INSERT INTO page VALUES(?,?)", (response.url, zlib.compress(response.body, 6)))
        if Sites.pages % 50 == 0:
            self.db.commit()
        if response.meta.get("depth", 0) == 0:
            for href in response.css("a::attr(href)").getall()[:self.per_site - 1]:
                yield response.follow(href, meta={"download_slot": response.meta["download_slot"]}, priority=-1)


def main(port, hosts, parallel, minutes, per_site):
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "cache" / "tmp", ignore_cleanup_errors=True) as d:
        Sites.port, Sites.hosts, Sites.per_site, Sites.pages = int(port), int(hosts), int(per_site), 0
        Sites.db = sqlite3.connect(Path(d) / "pages.sqlite")
        Sites.db.execute("CREATE TABLE page(url TEXT, body BLOB)")
        p = CrawlerProcess({
            "USER_AGENT": "LeadEngineBot/0.1", "ROBOTSTXT_OBEY": True, "CONCURRENT_REQUESTS": int(parallel), "CONCURRENT_REQUESTS_PER_DOMAIN": 1, "DOWNLOAD_DELAY": 1.05,
            "DOWNLOAD_DELAY_JITTER": 0, "RETRY_ENABLED": False, "COOKIES_ENABLED": False, "DNS_RESOLVER": Local, "TWISTED_DNS_RESOLVER": Local, "LOG_LEVEL": "ERROR", "TELNETCONSOLE_ENABLED": False,
            "DOWNLOADER_MIDDLEWARES": {Refusals: 50}, "CLOSESPIDER_TIMEOUT": float(minutes) * 60, "DOWNLOAD_TIMEOUT": 90, "JOBDIR": str(Path(d) / "job")})
        c = p.create_crawler(Sites)
        t, cpu = time.perf_counter(), time.process_time()
        p.crawl(c)
        p.start()
        secs, s = time.perf_counter() - t, c.stats.get_stats()
        Sites.db.commit()
        Sites.db.close()
        n = s.get("downloader/request_count", 0)
        print(json.dumps({"engine": "scrapy", "parallel": int(parallel), "why": s.get("finish_reason"), "requests": n, "pages": Sites.pages, "secs": round(secs, 1), "req_s": round(n / secs, 1),
                          "pages_min": round(Sites.pages / secs * 60), "cpu_pct": round(100 * (time.process_time() - cpu) / secs), "rss_mb": round(psutil.Process().memory_info().peak_wset / 2**20)}), flush=True)


if __name__ == "__main__":
    logging.getLogger("twisted").setLevel(logging.CRITICAL)
    main(*sys.argv[1:])
