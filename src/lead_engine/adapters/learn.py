"""JavaScript page -> adapter. The installed Chrome only DRAWS the page: it is cut off from the internet, and every request the
page makes is caught and sent through our own Fetcher. So robots.txt, one request a second per site, the address guard, our own
user agent and "no cookies" hold for the browser exactly as for everything else."""
import asyncio
import base64
import hashlib
import json
import re
import time
import urllib.parse
from collections import Counter

from ..config import HOME, RUNS
from ..extract.rows import json_lists, snake
from ..fetch.browser import Chrome
from ..fetch.client import Fetcher
from ..fetch.guard import owner_domain
from . import spec as S

TRACK = re.compile(r"google-?(analytics|tagmanager|syndication)|googletagmanager|doubleclick|facebook|fbcdn|hotjar|clarity\.ms|segment\.(io|com)|mixpanel|amplitude|sentry|newrelic|nr-data|"
                   r"datadog|intercom|crisp\.chat|hubspot|hs-scripts|onetrust|cookielaw|cookiebot|adsbygoogle|criteo|taboola|outbrain|linkedin|twitter|tiktok|recaptcha|gstatic\.com/recaptcha|"
                   r"youtube|vimeo|maps\.google|fullstory|optimizely|moengage|clevertap|webengage|appsflyer|branch\.io|zendesk|freshchat|tawk\.to|drift", re.I)
CHECKS = re.compile(r"/cdn-cgi/|challenges\.cloudflare|captcha|datadome|perimeterx|px-cdn|px-cloud|/_Incapsula|imperva|arkoselabs|funcaptcha|kasada|/akam/|/_sec/", re.I)   # bot checks: never answered
SECRET = re.compile(r"(?:^|[_&?\"-])(api[-_]?key|apikey|token|access[-_]?token|auth|authorization|signature|sig|hmac|session|jwt|secret)\b", re.I)
PEOPLE = re.compile(r"(?:^|[/_.\[\]-])(users?|members?|speakers?|people|persons?|staff|team|authors?|mentors?|attendees?|participants?|profiles?|leaderboards?|organi[sz]ers?)(?:[/_.?\[\]-]|$)", re.I)
PERSON = re.compile(r"^(first_?name|last_?name|user_?name|full_?name|designation|job_?title|followers?(_?count)?)$", re.I)
PAGE = re.compile(r"^(page|pageno|page_?no|page_?num(ber)?|page_?index|current_?page|pg|p|paged)$", re.I)
OFFSET = re.compile(r"^(offset|start|skip|from|start_?(row|index|at)|first_?result|begin)$", re.I)
CACHE = HOME / "cache" / "js"
KEEP = {"accept", "content-type", "x-requested-with"}
MORE = r"""(()=>{const w=/^(load|show|view|see) more|^more (results|jobs|companies)|^next( page)?$|^›$|^»$|^>$/i;
const b=[...document.querySelectorAll('button,a,[role=button],li')].filter(e=>w.test((e.innerText||e.getAttribute('aria-label')||'').trim())&&e.offsetParent&&!e.disabled);
if(!b.length)return '';const e=b[b.length-1];e.scrollIntoView();e.click();return (e.innerText||e.getAttribute('aria-label')||'').trim()})()"""


class Watch:
    """Answers every request the page makes, from our own fetcher."""

    def __init__(self, tab, fetcher, first, say):
        self.tab, self.f, self.first, self.say = tab, fetcher, first, say
        self.checks = self.keyed = 0
        self.calls, self.busy, self.last, self.log, self.refused = [], 0, time.time(), {}, []

    async def start(self):
        self.tab.listen("Fetch.requestPaused", self.on)
        await self.tab.call("Fetch.enable", patterns=[{"urlPattern": "*"}])

    async def on(self, p):
        self.busy += 1
        try:
            await self.answer(p)
        except Exception as e:                                               # the tab may close while we answer
            self.log["error:" + type(e).__name__] = self.log.get("error:" + type(e).__name__, 0) + 1
        finally:
            self.busy -= 1
            self.last = time.time()

    async def give(self, i, status=200, body=b"", ctype="text/plain", extra=()):
        hs = [{"name": "content-type", "value": ctype}, {"name": "access-control-allow-origin", "value": "*"}, {"name": "access-control-allow-headers", "value": "*"},
              {"name": "access-control-allow-methods", "value": "*"}, *extra]
        await self.tab.call("Fetch.fulfillRequest", requestId=i, responseCode=status, responseHeaders=hs, body=base64.b64encode(body).decode())

    async def answer(self, p):
        i, q, kind = p["requestId"], p["request"], p.get("resourceType", "")
        url = q["url"].split("#")[0]
        self.log[kind] = self.log.get(kind, 0) + 1
        if not url.startswith("http"):
            return await self.tab.call("Fetch.continueRequest", requestId=i)
        if CHECKS.search(url):
            self.checks += 1
            return await self.tab.call("Fetch.failRequest", requestId=i, errorReason="BlockedByClient")
        if kind == "Stylesheet":
            return await self.give(i, ctype="text/css")
        if kind not in ("Document", "Script", "XHR", "Fetch", "Other", "Preflight") or TRACK.search(url) or (kind == "Document" and url != self.first.final_url):
            return await self.tab.call("Fetch.failRequest", requestId=i, errorReason="BlockedByClient")
        if kind != "Document" and re.search(r"\.(svg|png|jpe?g|gif|webp|avif|ico|css|woff2?|ttf|otf|mp4|webm|mp3|lottie|glb)$", urllib.parse.urlsplit(url).path, re.I):
            return await self.give(i, 200, b"<svg xmlns='http://www.w3.org/2000/svg'/>" if ".svg" in url else b"", "image/svg+xml" if ".svg" in url else "text/plain")
        if kind == "Document":
            return await self.give(i, 200, self.first.body, self.first.headers.get("content-type", "text/html"))
        if q["method"] == "OPTIONS":
            return await self.give(i, 204)
        if q["method"] not in ("GET", "POST"):
            return await self.tab.call("Fetch.failRequest", requestId=i, errorReason="BlockedByClient")
        hs = {k: v for k, v in q.get("headers", {}).items() if k.lower() in KEEP}
        body = q.get("postData")
        if kind != "Script" and (SECRET.search(urllib.parse.urlsplit(url).query) or SECRET.search(body or "")):
            self.keyed += 1                                                  # a call that carries a key or token is never sent, not even while learning
            return await self.tab.call("Fetch.failRequest", requestId=i, errorReason="BlockedByClient")
        if kind == "Script" and q["method"] == "GET":                        # a script we already have costs the site nothing
            c = CACHE / (hashlib.sha256(url.encode()).hexdigest()[:32] + ".js")
            if c.exists() and time.time() - c.stat().st_mtime < 86400:
                return await self.give(i, 200, c.read_bytes(), "text/javascript")
            for _ in range(3):                                               # a page is nothing without its main script; our line may have dropped
                r = await self.f.get(url, kind="script", headers=hs, max_body=16 << 20)
                if r.outcome not in ("timeout", "dns_timeout"):
                    break
            if r.ok:
                CACHE.mkdir(parents=True, exist_ok=True)
                c.write_bytes(r.body)
            else:
                self.refused.append((r.outcome, url[:160]))
            return await self.give(i, r.status or 502, r.body, r.headers.get("content-type", "text/javascript"))
        r = await self.f.get(url, kind="api", method=q["method"], data=body.encode() if body else None, headers=hs, max_body=16 << 20)
        if not r.ok:
            self.refused.append((r.outcome, url[:160]))
        await self.give(i, r.status or 502, r.body, r.headers.get("content-type", "text/plain"))
        if kind in ("XHR", "Fetch") and r.ok:
            try:
                self.calls.append({"url": url, "method": q["method"], "post": body, "ctype": hs.get("Content-Type") or hs.get("content-type") or "", "answer": json.loads(r.text), "bytes": len(r.body)})
            except ValueError:
                pass

    async def quiet(self, still=3.0, most=90):
        t0 = time.time()
        while time.time() - t0 < most and (self.busy or time.time() - self.last < still):
            await asyncio.sleep(.25)


def place(url):
    u = urllib.parse.urlsplit(url)
    return u.netloc + u.path


def where_is(o, value, pre="", depth=0):
    """The path of a value inside an answer: how the next page's marker is found"""
    if depth > 6:
        return None
    for k, v in (o.items() if isinstance(o, dict) else enumerate(o[:200]) if isinstance(o, list) else []):
        if v == value and isinstance(v, str):
            return f"{pre}{k}"
        if isinstance(v, (dict, list)):
            r = where_is(v, value, f"{pre}{k}.", depth + 1)
            if r:
                return r
    return None


def marker(calls, b):
    """Paging by a marker: a text parameter whose value came out of the answer before it."""
    same = [c for c in calls if place(c["url"]) == place(b["url"])]
    for i, c in enumerate(same):
        for k, v in urllib.parse.parse_qsl(urllib.parse.urlsplit(c["url"]).query):
            if len(v) > 5 and not v.isdigit() and not SECRET.search("&" + k + "="):
                for e in same[:i]:
                    p = where_is(e["answer"], v)
                    if p and not p.startswith(b["rows"] + "."):
                        return {"where": "query", "name": k, "kind": "marker", "from": p, "learned": "the page did it"}
    return None


def strip(path):
    return path.lstrip(".")


def of_people(c, sample):
    """A list of persons (speakers, members, users): off by default"""
    keys = Counter(k for d in sample for k in d if PERSON.match(k))
    return bool(PEOPLE.search(urllib.parse.urlsplit(c["url"]).path + "/" + c["path"])) or sum(n >= .5 * len(sample) for n in keys.values()) >= 2


def ranked(calls, seen_text, page_url=""):
    """Lists in the answers, best first: rows the visitor sees, many of them, with real content. Menus lose."""
    low, out = seen_text.lower(), []
    topic = {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", urllib.parse.urlsplit(page_url).path.lower())} - {"content", "search", "html", "home", "index", "page"}
    asked = Counter(place(c["url"]) for c in calls)
    for c in calls:
        for path, ds in json_lists(c["answer"]):
            if "[]" in path or "{}" in path:
                continue
            sample = ds[:25]
            if of_people({**c, "path": path}, sample):
                continue
            words = [str(v).strip().lower() for d in sample for v in S.leaves(d).values() if isinstance(v, str) and 4 <= len(v.strip()) <= 90 and not v.startswith("http")]
            shown = sum(w in low for w in words) / len(words) if words else 0
            named = sum(any(isinstance(v, str) and 4 <= len(v) <= 90 and v.strip().lower() in low for v in S.leaves(d).values()) for d in sample) / len(sample)
            facts = sum(len(S.leaves(d)) for d in sample) / len(sample)
            about = any(t in (c["url"] + " " + path).lower() for t in topic)
            menu = re.search(r"menu|header|footer|nav|section|banner|faq|language|filter|setting|config|social|pillar|translation", c["url"].split("?")[0] + " " + path, re.I)
            score = named * (1 + shown) * min(len(ds), 100) ** .5 * min(facts, 12) ** .5 * (2 if about else 1) * (.2 if menu else 1) * min(3, asked[place(c["url"])])   # the list a page keeps asking for is its main one
            if named >= .4:
                out.append((score, {**c, "rows": strip(path), "n": len(ds), "on_page": round(named, 2)}))
    out.sort(key=lambda x: -x[0])
    if out:                                                                  # start from the first time the page asked for it
        top = out[0][1]
        same = [x for _, x in out if (place(x["url"]), x["rows"], x["method"]) == (place(top["url"]), top["rows"], top["method"])]
        out.insert(0, (out[0][0], min(same, key=lambda x: next(i for i, c in enumerate(calls) if c["url"] == x["url"] and c["post"] == x["post"]))))
    return [x for _, x in out]


def fields(objs):
    """Columns: paths filled in at least a fifth of the rows and not the same everywhere."""
    seen, vals = {}, {}
    for o in objs:
        for p, v in S.leaves(o).items():
            seen[p] = seen.get(p, 0) + 1
            vals.setdefault(p, set()).add(str(v)[:80])
    keep = [p for p in seen if seen[p] >= .2 * len(objs) and (len(vals[p]) > 1 or len(objs) < 4) and not re.search(r"(^|\.)(_|\$|@)", p)]
    keep = [p for p in keep if not re.search(r"((^|\.)(\w*_)?[iI]ds?$|\w[a-z]Ids?$|logo|banner|image|icon|avatar|short_?id|hash|undefined)", p)] or keep   # our own columns, not the site's keys
    keep.sort(key=lambda p: (0 if re.fullmatch(r"(name|title|company_?name|text|label)", p, re.I) else 1 if re.search(r"(^|\.)(name|title|\w*url|slug)$", p, re.I) else 2))
    keep = [p for p in keep if not re.search(r"(blurhash|css|theme|tracking|seo|thumbnail|width|height|created_?by|updated_?by)", p, re.I)][:30]
    return named(keep)


def named(keep):
    """["end_date", "festival.end_date"] -> {"end_date": .., "festival_end_date": ..}"""
    names, last = {}, lambda p: snake(p.replace("[]", "").split(".")[-1])
    for p in sorted(keep, key=lambda p: p.count(".")):                       # the row's own fields choose first
        parts, n = p.replace("[]", "").split("."), last(p)
        twice = sum(last(x) == n for x in keep) > 1
        if len(parts) > 1 and (twice or n in ("name", "title", "id", "url", "value", "label") or re.search(r"(^|_)(date|dt|at|on|time|deadline|start|end)$", n)):
            n = snake("_".join(parts if twice else parts[-2:]))              # a parent's date never stands under the plain name
        while n in names:
            n += "_2"
        names[n] = p
    return {n: p for p in keep for n in names if names[n] == p}


def numbers(o, pre=""):
    for k, v in (o.items() if isinstance(o, dict) else []):
        if isinstance(v, dict):
            yield from numbers(v, f"{pre}{k}.")
        elif isinstance(v, int) and not isinstance(v, bool) or isinstance(v, str) and v.isdigit():
            yield f"{pre}{k}", int(v)


def guesses(req, n_rows, calls, url0):
    """Ways to ask for the next page: first what the page itself did, then the usual names."""
    out = []
    u = urllib.parse.urlsplit(req["url"])
    q = {k: int(v) for k, v in urllib.parse.parse_qsl(u.query) if v.isdigit()}
    b = dict(numbers(req.get("json") or {}))
    for c in calls:                                                          # the same address asked twice with another number
        v = urllib.parse.urlsplit(c["url"])
        if (v.netloc, v.path) != (u.netloc, u.path):
            continue
        q2 = {k: int(x) for k, x in urllib.parse.parse_qsl(v.query) if x.isdigit()}
        try:
            b2 = dict(numbers(json.loads(c["post"]))) if c["post"] else {}
        except ValueError:
            b2 = {}
        for where, a, z in (("query", q, q2), ("json", b, b2)):
            d = [k for k in z if z[k] != a.get(k, z[k])]
            if len(d) == 1:
                lo, hi = sorted((a[d[0]], z[d[0]]))
                out.append({"where": where, "name": d[0], "start": lo, "step": hi - lo, "learned": "the page did it"})
    for where, a in (("query", q), ("json", b)):
        for k, v in a.items():
            last = k.split(".")[-1]
            if PAGE.match(last):
                out.append({"where": where, "name": k, "start": v, "step": 1, "learned": "usual name"})
            elif OFFSET.match(last):
                out.append({"where": where, "name": k, "start": v, "step": n_rows, "learned": "usual name"})
    if req["method"] == "GET" and not out:
        out += [{"where": "query", "name": "page", "start": 1, "step": 1, "learned": "tried"}, {"where": "query", "name": "offset", "start": 0, "step": n_rows, "learned": "tried"}]
    return out


async def learn(url, name=None, run="adapt", say=print, fetcher=None):
    """Returns (spec or None, notes). The spec is saved only after it worked again without the browser."""
    own = fetcher is None
    f = await Fetcher(run, parallel=6).__aenter__() if own else fetcher
    try:
        say(f"1. Plain request to {url}")
        first = await f.get(url)
        if not first.ok:
            return None, f"The page did not give a plain 200 answer ({first.outcome}), so no browser is used on it."
        say(f"2. Drawing it in Chrome; every request goes through our fetcher ({len(first.body) // 1024} KB page)")
        async with Chrome(["--host-resolver-rules=MAP * ~NOTFOUND", "--disable-web-security", "--blink-settings=imagesEnabled=false"]) as c:
            tab = await c.tab(1366, 2400)
            w = Watch(tab, f, first, say)
            await w.start()
            await tab.call("Network.enable")
            await tab.call("Network.setBlockedURLs", urls=["ws://*", "wss://*"])          # web sockets don't pass through our fetcher, so there are none
            await tab.call("Page.navigate", url=first.final_url)
            await asyncio.sleep(1)
            await w.quiet(most=900)
            seen = await tab.js("document.body ? document.body.innerText : ''") or ""
            say(f"   {len(w.calls)} data answers caught, {len(seen)} characters on the page, requests by kind {w.log}")
            for _ in range(2):
                await tab.js("window.scrollTo(0, document.documentElement.scrollHeight)")
                pressed = await tab.js(MORE)
                await asyncio.sleep(.6)
                await w.quiet(still=2, most=60)
                if not pressed:
                    break
                say(f"   pressed '{pressed[:30]}': {len(w.calls)} data answers now")
            seen += await tab.js("document.body ? document.body.innerText : ''") or ""
        (RUNS / run).mkdir(parents=True, exist_ok=True)
        (RUNS / run / "answers.json").write_text(json.dumps([{k: c[k] for k in ("url", "method", "post", "bytes")} | {"lists": [(p, len(d)) for p, d in json_lists(c["answer"])][:8]}
                                                             for c in w.calls] + [{"refused": w.refused, "kinds": w.log, "text": seen[:4000]}], indent=1, ensure_ascii=False), encoding="utf-8")
        found = ranked(w.calls, seen, url)
        for x in found[:4]:
            say(f"   candidate: {x['n']} rows at '{x['rows']}' in {x['url'][:110]}")
        b = found[0] if found else None
        if not b:
            why = f"; refused on the way: {w.refused[:3]}" if w.refused else ""
            why += f"; {w.keyed} requests carried a key or token and were not sent" if w.keyed else ""
            return None, f"No data answer matched what the page shows ({len(w.calls)} answers seen{why})."
        if SECRET.search(b["url"]) or SECRET.search(b["post"] or ""):
            return None, "The site's data request carries a key or token, so it is left alone."
        req = {"url": b["url"], "method": b["method"]}
        if b["post"]:
            try:
                req["json"] = json.loads(b["post"])
            except ValueError:
                req["form"] = b["post"]
        objs = S.dig(b["answer"], b["rows"])
        unwrap = next((k for k in ("node", "attributes", "_source", "fields") if isinstance(objs[0].get(k), dict) and len(objs[0]) <= 6 and len(objs[0][k]) >= 2), None)
        fl = fields([S.dig(o, unwrap) if unwrap else o for o in objs if isinstance(o, dict)])
        sp = {"name": name or re.sub(r"[^a-z0-9]+", "-", S.key(url).lower()).strip("-")[:50], "page": url, "owner": owner_domain(urllib.parse.urlsplit(url).hostname), "request": req,
              "rows": b["rows"], "unwrap": unwrap, "fields": fl, "paging": None, "made": time.strftime("%Y-%m-%d"), "rows_seen_on_page": b["on_page"]}
        say(f"3. Found it: {b['method']} {b['url'][:140]}  ({b['n']} rows at '{b['rows']}', {b['on_page']:.0%} of them visible on the page)")
        got, raw, why = await S.run(sp, f, 1, say=lambda s: None)
        if not got:
            return None, f"The request did not work without the browser ({why})."
        ks = {json.dumps({k: v for k, v in r.items() if k in fl}, sort_keys=True, default=str) for r in got}
        sp["paging"] = marker(w.calls, b)
        for g in [] if sp["paging"] else guesses(req, len(got), w.calls, url)[:4]:
            t = {**sp, "paging": g}
            u2, m2, j2, fm2 = S.request(t, 1)
            r = await f.get(u2, kind="api", method=m2, json=j2, data=fm2, headers={"Accept": "application/json"}, max_body=16 << 20)
            try:
                more = S.rows(sp, json.loads(r.text)) if r.ok else []
            except ValueError:
                more = []
            fresh = [x for x in more if json.dumps(x, sort_keys=True, default=str) not in ks]
            if fresh and len(fresh) >= .5 * len(more):
                sp["paging"] = g
                break
        say(f"4. Works without the browser: {len(got)} rows; next pages: {sp['paging'] or 'none found, one answer holds everything'}")
        save(sp, raw)
        return sp, f"{len(got)} rows on the first page"
    finally:
        if own:
            await f.__aexit__(None, None, None)


def save(sp, raw, keep=5):
    """The adapter plus a small saved answer, which the tests replay with no internet."""
    a = json.loads(raw)
    o, ks = a, [k for k in sp["rows"].split(".") if k]
    if ks:
        for k in ks[:-1]:
            o = o[int(k)] if isinstance(o, list) else o[k]
        o[ks[-1]] = o[ks[-1]][:keep]
    else:
        a = a[:keep]
    S.SITES.mkdir(exist_ok=True)
    sp["fixture_rows"] = len(S.rows(sp, a))
    sp["fixture_first"] = S.rows(sp, a)[0]
    (S.SITES / f"{sp['name']}.fixture.json").write_text(json.dumps(a, ensure_ascii=False)[:2_000_000], encoding="utf-8")
    (S.SITES / f"{sp['name']}.json").write_text(json.dumps(sp, ensure_ascii=False, indent=1), encoding="utf-8")
