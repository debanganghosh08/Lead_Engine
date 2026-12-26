"""Saved pages -> one checked company record. Offline, so it can be re-run with better rules without fetching again."""
import json
import re
import time
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone

from phonenumbers import SUPPORTED_REGIONS, country_code_for_region

from ..config import RUNS
from ..fetch.client import decode
from ..fetch.guard import host_of, owner_domain
from ..fetch.ledger import connect
from .contacts import ABOUT_THEM, PARKED_SAYS, e164, norm_phone, ownership, read

iso = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
ORDER = {"contact": 0, "home": 1, "about": 2, "careers": 3, "services": 4}
SCHEMA = """CREATE TABLE IF NOT EXISTS lead(key TEXT PRIMARY KEY, level TEXT, data TEXT, at REAL)"""


def say(why):
    """["name found in the page title", "web address matches the name"] -> one sentence for the reader"""
    s = "; ".join(why)
    return s[:1].upper() + s[1:]


WRITING = {"Persian or Arabic": (r"[\u0600-\u06ff]", "IR IQ AE SA QA KW OM BH EG JO LB SY YE PS LY TN DZ MA SD PK AF IL"), "Cyrillic letters": (r"[\u0400-\u04ff]", "RU UA BY BG RS MK KZ KG TJ UZ MN MD ME BA"),
           "Chinese or Japanese": (r"[\u3040-\u30ff\u4e00-\u9fff]", "CN TW HK MO JP SG MY"), "Korean": (r"[\uac00-\ud7af]", "KR KP"), "Thai": (r"[\u0e00-\u0e7f]", "TH"), "Hebrew": (r"[\u0590-\u05ff]", "IL")}


def foreign(text, country):
    """The page is mostly in a writing nobody uses in the company's country -> its name, else "" (an expired address that somebody else bought)."""
    letters = len(re.findall(r"[^\W\d_]", text[:20000]))
    return next((k for k, (r, c) in WRITING.items() if country and letters > 100 and country not in c.split() and len(re.findall(r, text[:20000])) > letters / 2), "")


TIMES = {1: "", 2: " twice"}
SILENT = [(r"(refused:)?dead_dns", "The web address no longer exists"),                  # the first one that fits is the reason given
          (r"refused:robots$", "The website asks programs not to read it (robots.txt), so we did not"),
          (r"refused:robots_", "We could not open the website's rules for programs (robots.txt), so we left the site alone"),
          (r"refused:challenge", "The website shows an anti-robot check, and we do not go around those"),
          (r"refused:http_(401|403|407|451)", "The website refused to let us in"),
          (r"refused:(http_(429|503)|parked)", "The website asked us to slow down, so we left it alone"),
          (r"refused:never_list", "The web address is on a site we never read, such as a social network"),
          (r"refused:(private_address|bad_url|bad_scheme|credentials_in_url)", "The web address is not a normal public one"),
          (r"refused:(too_many_redirects|redirect_loop)", "The website keeps sending visitors in a circle"),
          (r"(refused:)?tls", "The website's security certificate is not valid"),
          (r"(refused:)?(dns_)?timeout", "We could not reach the site (timed out{n})"),
          (r"(refused:)?conn:", "We could not reach the site (the connection failed{n})"),
          (r"http_error", "The website answers with an error page"),
          (r"skipped_type", "The web address opens a file, not a website"),
          (r"ok$", "The website opened, but the page was empty"),
          (r"refused", "The website refused our request")]


def silent(outcomes):
    """{"timeout": 2} -> We could not reach the site (timed out twice)"""
    for rx, words in SILENT:
        n = sum(v if isinstance(v, int) else 1 for k, v in (outcomes or {}).items() if re.match(rx, str(k)))
        if n:
            return words.replace("{n}", TIMES.get(n, f" {n} times"))
    return "The website was not read yet" if not outcomes or set(outcomes) & {"site page limit", "site parked"} else "We could not read the website"


def build(job):
    """(company, [(url, final_url, kind, at, ctype, body)], outcomes) -> record. Runs in a worker process."""
    c, pages, outcomes = job
    region = c.get("country") if c.get("country") in SUPPORTED_REGIONS else None      # None: read() works it out from the site
    known = {e164(n) for n in (norm_phone(p, region or "IN") for p in c.get("l0_phones") or []) if n}
    rec = {"key": c["key"], "name": c["name"], "category": c.get("category"), "address": c.get("address"), "city": c.get("city"), "postcode": c.get("postcode"),
           "region": c.get("region"), "country": c.get("country"), "lat": c.get("lat"), "lon": c.get("lon"), "places": c.get("places", 1), "website": c.get("website"),
           "level": "L0", "why_level": "", "phones": [], "emails": [], "social": {}, "social_from": {}, "careers_url": None, "contact_url": None, "about": "",
           "l0_phones": sorted(known), "l0_emails": c.get("l0_emails") or [], "source": c.get("source"), "source_id": c.get("source_id"),
           "licence": c.get("licence"), "pages_read": len(pages), "site_status": outcomes, "match_score": 0.0, "match_why": ""}
    if not pages:
        rec["why_level"] = silent(outcomes)
        return rec
    phones, emails, left, best = {}, {}, {}, (-1.0, [], None)
    moved = None
    for url, final, kind, at, ctype, body in sorted(pages, key=lambda p: ORDER.get(p[2], 9)):
        if ctype and "html" not in ctype and "xml" not in ctype:
            continue
        try:
            p = read(decode(zlib.decompress(body), ctype), final, region)
        except Exception as e:  # noqa: BLE001  one broken page never loses the company
            rec.setdefault("page_errors", []).append(f"{final}: {e!r}"[:200])
            continue
        if owner_domain(host_of(final)) != c["key"] and "." in c["key"]:
            moved = owner_domain(host_of(final))
        s, why = max((ownership(n, known, p, final) for n in (c.get("names") or [c["name"]])[:6]), key=lambda x: (x[0], len(x[1])))
        if kind == "home" and why == ["web address matches the name"] and foreign(p["text"], region):
            why = [f"the website is in {foreign(p['text'], region)} and does not name the company: somebody else seems to use this web address now"]
            rec["why_level"] = say(why)
            return rec
        if kind == "home" and why and (why == [PARKED_SAYS] or why[0].startswith(ABOUT_THEM)):
            rec["why_level"] = say(why)
            return rec
        if kind == "home" and p["spam"]:
            rec["why_level"] = "The website is full of gambling adverts: it was taken over, or it is not a real company"
            return rec
        if s > best[0]:
            best = (s, why, final)
        for x in p["phones"]:
            y = phones.setdefault(x["value"], {**x, "url": final, "at": iso(at), "pages": 0})
            y["pages"] += 1
            if x["how"] == "tel_link" and y["how"] != "tel_link":
                y.update({**x, "url": final, "at": iso(at)})
        for x in p["emails"]:
            y = emails.setdefault(x["value"], {**x, "url": final, "at": iso(at), "pages": 0})
            y["pages"] += 1
        for x in p["dropped"]:
            left.setdefault(x["value"], {**x, "url": final})
        for k, v in p["social"].items():
            rec["social"].setdefault(k, v)
            rec["social_from"].setdefault(k, {"url": final, "at": iso(at)})
        if kind in ("careers", "contact"):
            rec[f"{kind}_url"] = final
        if kind == "home":
            rec["title"], rec["about"], rec["lang"] = p["title"], p["description"][:400], p["lang"]
            rec["checked_at"], rec["final_url"] = iso(at), final
            rec["_text"] = len(p["text"])
    s, why, wurl = best
    rec["match_score"], rec["match_why"] = round(max(s, 0), 2), "; ".join(why)
    if moved:
        rec["moved_to"] = moved
    if s >= 0.4:
        rec["level"], rec["why_level"] = "L1", say(why)
    else:
        rec["why_level"] = "The website opened, but the company's name is not on it, so it may belong to somebody else"
    how = {"tel_link": 0, "json_ld": 1, "microdata": 1, "page_text": 2}
    code = f"+{country_code_for_region(region)}" if region else ""
    rec["phones"] = sorted(phones.values(), key=lambda x: (x["value"] not in known, "listed" in x, not x["value"].startswith(code), how.get(x["how"], 3), -x["pages"]))[:12]
    typ = {"role": 0, "brand": 1, "unknown": 2, "personal_name": 3}
    own = lambda e: e["value"].split("@")[1] == c["key"]  # noqa: E731
    rec["emails"] = sorted(emails.values(), key=lambda x: (typ[x["type"]], not own(x), -x["pages"]))[:12]
    rec["left_out"] = [x for v, x in left.items() if v not in phones and v not in emails][:12]      # looked like a contact, with the reason it is not one
    if rec["level"] == "L1" and (rec["phones"] or any(e["type"] in ("role", "brand") for e in rec["emails"])):
        rec["level"] = "L2"
    return rec


def jobs(run):
    db = connect(RUNS / run / "crawl.sqlite")
    out = {}
    for ref, kind, o in db.execute("SELECT ref, kind, outcome FROM url WHERE state!='queued'"):
        out.setdefault(ref, Counter())[o] += 1
    for key, l0 in db.execute("SELECT key, l0 FROM company"):
        pages = db.execute("SELECT url, final_url, kind, at, ctype, body FROM page WHERE ref=?", (key,)).fetchall()
        yield json.loads(l0), pages, dict(out.get(key, {}))


def enrich(run, workers=6, say=print):
    """Every company of a run -> `lead` table. Returns counts per level."""
    t0, db, n = time.time(), connect(RUNS / run / "crawl.sqlite", SCHEMA), Counter()
    with ProcessPoolExecutor(workers) as ex:
        batch = []
        for rec in ex.map(build, jobs(run), chunksize=8):
            n[rec["level"]] += 1
            batch.append((rec["key"], rec["level"], json.dumps(rec, ensure_ascii=False), time.time()))
            if len(batch) >= 200:
                db.executemany("INSERT OR REPLACE INTO lead VALUES(?,?,?,?)", batch)
                batch = []
        db.executemany("INSERT OR REPLACE INTO lead VALUES(?,?,?,?)", batch)
    say(f"read {sum(n.values())} companies in {time.time() - t0:.0f}s: " + ", ".join(f"{k} {v}" for k, v in sorted(n.items())))
    return n


def leads(run):
    db = connect(RUNS / run / "crawl.sqlite", SCHEMA)
    return [json.loads(x) for (x,) in db.execute("SELECT data FROM lead ORDER BY rowid")]
