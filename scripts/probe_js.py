"""Which JavaScript sites answer a plain, honest request? One page each."""
import asyncio, re, sys
from lead_engine.fetch.client import Fetcher
URLS = sys.argv[1:] or """https://devpost.com/hackathons
https://lu.ma/bengaluru
https://hub.docker.com/search
https://www.grants.gov/search-grants
https://clinicaltrials.gov/search?cond=diabetes&country=India
https://startups.startupmission.in/
https://infopark.in/companies/company
https://jobs.ashbyhq.com/openai
https://crates.io/crates?sort=downloads
https://www.techstars.com/portfolio
https://www.nasscom.in/members-listing
https://www.hackerearth.com/challenges/
https://smapp.nasscom.in/
https://opencollective.com/search
https://open-vsx.org/
https://www.producthunt.com/categories
https://commons.wikimedia.org/wiki/Special:MediaSearch
https://www.reuters.com/
https://www.ifscautomation.com/
https://www.sidbi.in/
https://portal.startupmission.in/
https://hackclub.com/hackathons/
https://ethglobal.com/events
https://www.tiecon.org/
https://www.eventbrite.com/d/india--bengaluru/startup/
https://konfhub.com/
https://hasgeek.com/
https://tldr.tech/jobs
https://weworkremotely.com/
https://himalayas.app/jobs/countries/india""".split()

async def one(f, u):
    r = await f.get(u)
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", r.text, flags=re.S | re.I)
    words = len(re.sub(r"<[^>]+>", " ", t).split())
    print(f"{r.outcome:28} {r.status} {len(r.body)//1024:5}KB words={words:6} {u}  {r.final_url if r.final_url != u else ''}", flush=True)

async def main():
    async with Fetcher("probe-js", parallel=8) as f:
        await asyncio.gather(*(one(f, u) for u in URLS))
asyncio.run(main())
