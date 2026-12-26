"""The loop: seed -> companies -> their sites -> the hubs they link to -> the companies on those hubs -> and so on.

One process, one event loop, one database writer. Many sites are worked on at once, each site at most once at a time (the
Fetcher holds the one-request-a-second rule; the scheduler only avoids queueing up behind it).
"""
import asyncio
import heapq
import json
import math
import os
import re
import time
import urllib.parse
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor

import psutil

from ..bulk.select import website_kind
from ..config import MAX_PARALLEL, RUNS
from ..extract.contacts import name_tokens, pick_links
from ..fetch.client import Fetcher
from ..fetch.guard import host_of, on_never_list, owner_domain, site_of
from ..frontier.visit import home_url
from .bandit import Arm
from .fit import grade, niche_terms, on_topic, page_text, place_of
from .hubread import ASSOC, HUBWORD, INFRA, canon, next_page, read_hub, read_profile
from .store import Store

HTML = ("text/html", "application/xhtml+xml", "")
PUBLIC = re.compile(r"\.(gov|ac|nhs|police|mod|sch|edu|mil)(\.[a-z]{2})?$|\.edu$|\.gov$|\.int$", re.I)
STRONG = re.compile(r"\bassociation|federation|confederat|chamber|alliance|\bsociety\b|member of|trade body|guild|directory|cluster|\bconsortium", re.I)
BOARDS = re.compile(r"(greenhouse\.io|lever\.co|workable\.com|bamboohr\.com|teamtailor\.com|recruitee\.com|breezy\.hr|smartrecruiters\.com|ashbyhq\.com|keka\.com|zohorecruit\.(com|in|eu)|personio\.(com|de)|"
                    r"myworkdayjobs\.com|freshteam\.com|darwinbox\.in|jobvite\.com|icims\.com|pinpointhq\.com|applytojob\.com)$", re.I)
HUB_KINDS = ("hub_home", "hub_list", "hub_page", "hub_cat", "hub_profile")


class RunLocked(Exception):
    pass


class Engine:
    def __init__(self, run, niche="", place="", max_companies=None, max_requests=None, minutes=None, say=print, fetcher=None, root=RUNS, parallel=12, max_parallel=25, workers=3):
        self.run, self.root, self.say = run, root, say
        self.s = Store(run, root)
        self.niche, self.place_label = self.s.meta("niche") or self.s.meta("niche", niche), self.s.meta("place") or self.s.meta("place", place)
        self.place, self.seed_sites, self.terms = place_of(self.place_label), set(), niche_terms(self.niche)[0]
        self.max_companies, self.max_requests, self.minutes = max_companies, max_requests, minutes
        self.f = fetcher or Fetcher(run, parallel)
        self.f.on_line = say
        self.max_parallel, self.workers = min(max_parallel, MAX_PARALLEL), workers
        self.low_since, self.paused = 0, False                       # short of memory: wait for it instead of ending the run
        self.tries, self.later = Counter(), []                       # pages whose answer did not arrive, and when to ask again
        self.base_req, self.stop_reason, self.pool = self.s.meta("requests") or 0, None, None
        self.arms, self.heap, self.tasks, self.busy = {}, defaultdict(list), {}, set()
        self.comp, self.hubs, self.alias, self.words = {}, {}, {}, defaultdict(lambda: [0, 0])
        self.inlinks, self.by_phone, self.by_reg, self.hub_l3 = defaultdict(set), defaultdict(set), {}, Counter()
        self.visited = Counter()                                     # hub -> companies finished, for the conversion estimate
        self.new_l3, self.errors = 0, self.s.meta("errors") or 0
        self._load()

    # --- state ------------------------------------------------------------------------------------------------------
    def _load(self):
        db = self.s.db
        for r in db.execute("SELECT name,n,reward,found,recent,state,why FROM arm"):
            self.arms[r[0]] = Arm(r[0], r[1], r[2], r[3], json.loads(r[4]), r[5], r[6])
        for site, name, path, state, topic, frame, arm, n, off in db.execute("SELECT site,name,path,state,topic,frame,arm,companies,off FROM hub"):
            self.hubs[site] = {"name": name, "path": json.loads(path), "state": state, "topic": topic or "", "frame": set(json.loads(frame or "[]")), "arm": arm, "n": n, "seen": set(), "held": [], "pages": 0, "off": bool(off)}
        for key, name, web, hub, path, seed, state, level, dup, data in db.execute("SELECT key,name,website,hub,path,seed,state,level,dup_of,data FROM company"):
            c = self.comp[key] = {"name": name, "website": web, "hub": hub, "path": json.loads(path), "seed": seed, "state": state, "level": level, "pages": [], "out": Counter(), "left": 0}
            if state == "done":
                self.visited[hub] += 1
                rec = json.loads(data) if data else {}
                self._index(key, rec)
                if level == "L3" and not seed and not dup:
                    self.new_l3 += 1
                    self.hub_l3[hub] += 1
            else:
                c["pages"] = [tuple(p) for p in db.execute("SELECT url,final_url,kind,at,ctype,body FROM page WHERE ref=?", (key,))]
        self.alias = dict(db.execute("SELECT domain,key FROM alias"))
        self.words.update({w: [g, b] for w, g, b in db.execute("SELECT w,good,bad FROM word")})
        for d, c in db.execute("SELECT domain,company FROM outlink"):
            self.inlinks[d].add(c)
        db.execute("UPDATE task SET state='queued' WHERE state='doing'")
        for r in db.execute("SELECT id,url,kind,arm,ref,prio,depth,name FROM task WHERE state='queued'"):
            self._push(*r)
        for r in db.execute("SELECT url,ref,prio,name FROM task WHERE state='held'"):
            if r[1] in self.hubs:
                self.hubs[r[1]]["held"].append((r[0], r[2], r[3]))

    def _push(self, i, url, kind, arm, ref, prio, depth, name):
        self.tasks[i] = (i, url, kind, arm, ref, prio, depth, name)
        heapq.heappush(self.heap[arm], (-prio, i))
        if arm not in self.arms:
            self.arms[arm] = Arm(arm)
        if kind in ("home", "contact", "about", "partners") and ref in self.comp:
            self.comp[ref]["left"] += 1

    def task(self, url, kind, arm, ref, prio=0.0, depth=0, name=None, state="queued"):
        url = canon(url)
        if on_never_list(url):
            return False
        c = self.s.db.execute("INSERT OR IGNORE INTO task(url,kind,arm,ref,prio,depth,name,state) VALUES(?,?,?,?,?,?,?,?)", (url, kind, arm, ref, prio, depth, name, state))
        if not c.rowcount:
            return False
        if state == "queued":
            self._push(c.lastrowid, url, kind, arm, ref, prio, depth, name)
        return True

    @property
    def par(self):
        return self.f.permits.limit                                  # the fetcher lowers it by itself when our own line is bad

    @property
    def requests(self):
        return self.base_req + self.f.stats["requests"]

    def conv(self, hub):
        """Share of a hub's companies that end up fitting, with a cautious starting guess."""
        if self.hubs.get(hub, {}).get("off"):                         # hubs of other trades are one group: what one teaches holds for all
            group = [s for s, h in self.hubs.items() if h.get("off")]
            return (sum(self.hub_l3[s] for s in group) + 0.5) / (sum(self.visited[s] for s in group) + 5)
        return (self.hub_l3[hub] + 2) / (self.visited[hub] + 5)

    # --- finding ----------------------------------------------------------------------------------------------------
    def arm_of(self, action, hub):
        """One arm per hub. Hubs of other trades share one, and so do the partner pages of companies: a group is tried once, not one by one."""
        if hub in self.hubs:
            return f"{action} @ {'hubs of other trades' if self.hubs[hub].get('off') else hub}"
        return f"{action} @ {'partner pages of companies' if hub in self.comp else hub}"

    def add_company(self, dom, url, name, hub, src_kind, how, page_url, path, step, cost=0, seed=0, prio=0.0, edge="LISTED_ON"):
        """Returns 1 when nobody had seen it before. A second hub only adds an edge: the first path stays."""
        dom = self.alias.get(dom, dom)
        if dom == hub or dom in INFRA or PUBLIC.search(dom) or website_kind(url)[0] != "own":
            return 0
        if dom in self.hubs:
            return 0
        at = self.s.node("Hub", hub) if src_kind == "hub" else self.s.node("Company", hub) if src_kind == "company" else self.s.node("Query", hub)
        if dom in self.comp:
            c = self.comp[dom]
            self.s.edge(self.s.node("Company", dom), edge, at, page_url, step, cost, why=how)
            if name and not c["name"] and c["state"] == "waiting":
                c["name"] = name
                self.s.db.execute("UPDATE company SET name=? WHERE key=?", (name, dom))
            return 0
        full, seed = path + [["company", dom, name or dom]], int(bool(seed or hub in self.seed_sites))      # the seed's own list never counts
        if self.place.region == "GB":
            prio += (1 if dom.endswith(".uk") or re.search(r"\b(uk|ltd|limited|plc)\b", name or "", re.I) else 0) - (2 if re.search(r"\.(de|it|fr|nl|ch|at|es|cn|in|se|dk|be|jp|pl|cz|tr)$", dom) else 0)
        self.comp[dom] = {"name": name, "website": url, "hub": hub, "path": full, "seed": seed, "state": "waiting", "level": None, "pages": [], "out": Counter(), "left": 0}
        self.s.db.execute("INSERT INTO company(key,name,website,hub,src_kind,arm,found_url,path,seed,prio,found_at,found_req) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                          (dom, name, url, hub, src_kind, step, page_url, json.dumps(full, ensure_ascii=False), seed, prio, time.time(), self.requests))
        self.s.edge(self.s.node("Company", dom, name or dom), edge, at, page_url, step, cost, why=how)
        u = urllib.parse.urlsplit(home_url(url))                       # /uk or /en-gb is a front door, /exhibitions/2019 is not
        deep = u.path.strip("/").count("/") or len(u.path.strip("/")) > 6
        self.task(f"{u.scheme}://{u.netloc}/" if deep else urllib.parse.urlunsplit(u), "home", self.arm_of("visit", hub), dom, prio)
        return 1

    def add_hub(self, dom, url, name, words, path, arm, why, page_url, prio=0.0):
        dom = self.alias.get(dom, dom)
        if dom in self.hubs or dom in INFRA or PUBLIC.search(dom) or website_kind(url)[0] != "own":
            return False
        if dom in self.comp and self.comp[dom]["state"] == "done" and self.comp[dom]["level"] in ("L2", "L3"):
            return False                                              # already read: it is a company
        full = path + [["hub", dom, name or dom]]
        self.hubs[dom] = {"name": name or dom, "path": full, "state": "waiting", "topic": "", "frame": set(), "arm": arm, "n": 0, "seen": set(), "held": [], "pages": 0, "words": words or ""}
        self.s.db.execute("INSERT INTO hub(site,name,parent,found_url,arm,path,why,at) VALUES(?,?,?,?,?,?,?,?)",
                          (dom, name or dom, json.dumps(path[-1] if path else None), page_url, arm, json.dumps(full, ensure_ascii=False), why, time.time()))
        self.s.node("Hub", dom, name or dom, why=why)
        root = urllib.parse.urlsplit(url)
        self.task(f"{root.scheme}://{root.netloc}/", "hub_home", arm, dom, prio + self.word_score(words, dom))
        return True

    # what the words around a link say about hubs, learned from the hubs that worked and the ones that did not
    def _tokens(self, words, dom):
        return {w for w in re.findall(r"[a-z]{3,}", f"{words or ''} {dom}".lower()) if w not in ("www", "com", "org", "the", "and", "for", "logo", "https", "http")}

    def word_score(self, words, dom):
        return max(-3.0, min(3.0, sum(math.log((self.words[w][0] + 1) / (self.words[w][1] + 1)) for w in self._tokens(words, dom) if w in self.words)))

    def learn(self, dom, good):
        h = self.hubs[dom]
        if h.get("learned"):
            return
        h["learned"] = True
        for w in self._tokens(h.get("words") or h["name"], dom):
            self.words[w][0 if good else 1] += 1
            self.s.db.execute("INSERT OR REPLACE INTO word VALUES(?,?,?)", (w, *self.words[w]))

    def hub_state(self, site, state, why=None):
        self.hubs[site]["state"] = state
        self.s.db.execute("UPDATE hub SET state=?, why=coalesce(?,why) WHERE site=?", (state, why, site))

    # --- reading hub pages ---------------------------------------------------------------------------------------------
    def on_hub_page(self, r, t, cost):
        i, url, kind, arm, site, prio, depth, name = t
        h = self.hubs[site]
        if not (r.ok and r.body and r.ctype in HTML):
            if kind == "hub_home":
                self.hub_state(site, "closed" if r.outcome.startswith("refused") else "no answer", r.outcome)
            return 0
        final = owner_domain(host_of(r.final_url))
        if final != site and kind == "hub_home":                      # an old address of a hub (ppma.co.uk -> automate-uk.com)
            self.alias[site] = final
            self.s.db.execute("INSERT OR REPLACE INTO alias VALUES(?,?)", (site, final))
            self.hub_state(site, "moved", "now at " + final)
            if final not in self.hubs and final not in self.comp:
                self.add_hub(final, r.final_url, h["name"], h.get("words"), h["path"][:-1], h["arm"], "moved from " + site, url, prio)
            return 0
        self.s.db.execute("INSERT INTO page(url,final_url,ref,kind,at,ctype,body) VALUES(?,?,?,?,?,?,?)", (url, r.final_url, "hub:" + site, kind, r.at, r.ctype, zlib.compress(r.body, 6)))
        self.s.node("Page", r.final_url, None, step=kind, hub=site)
        html, step, src = r.text, arm.split(" @ ")[0], {"path": h["path"], "page_url": r.final_url}
        if kind == "hub_profile":
            got = read_profile(html, r.final_url, name, h["frame"])
            if got:
                return self.add_company(got[0], got[1], got[2], site, "hub", "profile page", step=step, cost=cost, **src)
        p = read_hub(html, r.final_url, h["frame"], trusted=True)
        h["pages"] += 1
        if kind == "hub_profile" and len(p.companies) + len(p.profiles) < 3:
            return 0
        if kind == "hub_home":
            h["frame"] |= p.frame_domains
            h["topic"] = p.head[:400]
            if site not in self.seed_sites and on_topic(*page_text(zlib.compress(r.body, 1), r.ctype), self.terms) is False:
                h["off"] = True
                self.s.db.execute("UPDATE hub SET off=1 WHERE site=?", (site,))
            nm = next((x.strip() for x in re.split(r"\s[|–—:-]\s", p.title) if ASSOC.search(x)), None) or (h["name"] if h["name"] != site else None) or p.title.split("|")[0].strip()[:80] or site
            h["name"] = nm
            h["path"][-1][2] = nm
            self.s.node("Hub", site, nm)
            self.s.db.execute("UPDATE hub SET name=?, topic=?, frame=?, path=?, why=coalesce(why,'')||' / '||? WHERE site=?",
                              (nm, h["topic"], json.dumps(sorted(h["frame"])), json.dumps(h["path"], ensure_ascii=False), p.hub_why, site))
            wall = site in self.seed_sites and len(p.companies) + len(p.profiles) >= 15      # the page the user gave shows a long list: take their word for it
            if p.hub_score < 3 and not wall and not (p.listy and (p.companies or p.profiles)):
                if site in self.seed_sites:                             # the seed is a company: read it, then follow what it links to
                    self.hub_state(site, "a company")
                    del self.hubs[site]
                    return self.add_company(site, r.final_url, None, "seed", "query", "the seed", url, [], "seed", cost, seed=1, prio=100)
                self.hub_state(site, "not a hub")
                self.learn(site, False)
                return 0
            self.hub_state(site, "open")
            if not h.get("off"):                                       # a cattle breeders' society is a real hub, but nothing for us grows behind it
                self.more_hubs(p, h["path"], r.final_url)
        new, fresh = 0, 0
        for dom, web, nm in ((c[0], c[1], c[2]) for c in p.companies):
            fresh += dom not in h["seen"]
            h["seen"].add(dom)
            if nm and ASSOC.search(nm) or re.search(r"\bsociety\b|\bconfederation\b", nm or "", re.I):     # a hub that lists hubs
                if not h.get("off") or any(x.search(nm) for x in self.terms):
                    self.add_hub(dom, web, nm, nm, h["path"], "try hub @ hubs", "listed by " + h["name"], r.final_url, 4)
                continue
            new += self.add_company(dom, web, nm, site, "hub", "list link", step=step, cost=cost, prio=1.0 if nm else 0.0, **src)
        for u, nm in p.profiles:
            fresh += u not in h["seen"]
            h["seen"].add(u)
            self.task(u, "hub_profile", self.arm_of("open profile", site), site, 5 - depth, depth + 1, nm)
        la = self.arm_of("open list", site)
        if kind != "hub_profile":
            for sc, u, _ in p.lists[:6]:
                if depth < 3 and (depth == 0 or sc >= 3):
                    self.task(u, "hub_list", la, site, 10 + sc - 3 * depth, depth + 1)
            if fresh or kind in ("hub_home", "hub_list"):
                for u in p.pages:
                    self.task(u, "hub_page", la, site, 12 - 0.01 * len(h["seen"]), depth + 1)
                nxt = next_page(url) if kind == "hub_page" and fresh and not p.pages else None
                if nxt:
                    self.task(nxt, "hub_page", la, site, 12, depth)
            if p.cats and kind in ("hub_list", "hub_cat") and depth < 3:
                room = 3 if not h.get("cats_ok") else 80
                for j, (u, _) in enumerate(p.cats):
                    if self.task(u, "hub_cat", la, site, 6, depth + 1, None, "queued" if j < room else "held") and j >= room:
                        h["held"].append((u, 6, None))
            if kind == "hub_cat" and fresh and not h.get("cats_ok"):    # the first slices of the directory paid off: open the rest
                h["cats_ok"] = True
                for u, pr, _ in h["held"]:
                    r0 = self.s.db.execute("SELECT id FROM task WHERE url=? AND kind='hub_cat' AND state='held'", (canon(u),)).fetchone()
                    if r0:
                        self.s.db.execute("UPDATE task SET state='queued' WHERE id=?", r0)
                        self._push(r0[0], canon(u), "hub_cat", la, site, pr, 2, None)
                h["held"] = []
        if p.companies or p.profiles:
            self.hub_state(site, "lists companies")
            self.learn(site, not h.get("off"))
        self.say_hub(site, kind, p, new)
        return new

    def say_hub(self, site, kind, p, new):
        if len(p.companies) + len(p.profiles) >= 5:
            self.say(f"  hub {self.hubs[site]['name'][:60]} ({site}): {len(p.companies)} companies and {len(p.profiles)} profile pages on one page, {new} new")

    def more_hubs(self, p, path, page_url):
        """Outside links on a hub's own home page: sister associations, umbrella bodies."""
        n = 0
        for dom, (u, w) in sorted(p.outside.items(), key=lambda kv: -bool(STRONG.search(kv[1][1]))):
            if n >= 15 or re.search(r"(website|site|design\w*|marketing|powered|built|developed)\s+by\b", w, re.I):
                continue
            if len(p.companies) >= 8 and any(dom == c[0] for c in p.companies) and not STRONG.search(w):
                continue
            strong = bool(STRONG.search(w) or HUBWORD.search(dom))
            n += self.add_hub(dom, u, None, w, path, "try hub @ hubs", "linked from " + path[-1][2], page_url, 3 if strong else 1)

    # --- reading company pages -----------------------------------------------------------------------------------------
    async def on_company_page(self, r, t, cost):
        i, url, kind, arm, key, prio, depth, name = t
        c = self.comp[key]
        c["left"] -= 1
        c["out"][r.outcome] += 1
        c["cost"] = c.get("cost", 0) + cost
        if c["state"] in ("done", "hub") and kind != "partners":
            return 0
        if kind == "home" and depth == 0 and r.outcome in ("dead_dns", "refused:dead_dns", "refused:robots_unreachable") or r.outcome.startswith("conn:") and kind == "home" and depth == 0:
            u = urllib.parse.urlsplit(url)                               # one honest second address: with or without www
            other = u.netloc[4:] if u.netloc.startswith("www.") else "www." + u.netloc
            if self.task(f"{u.scheme}://{other}/", "home", arm, key, prio + 5, 1):
                return 0
        if kind == "home" and r.outcome == "http_error" and urllib.parse.urlsplit(url).path != "/":
            u = urllib.parse.urlsplit(url)                               # the front door the hub printed is gone: try the main one
            if self.task(f"{u.scheme}://{u.netloc}/", "home", arm, key, prio + 5, 1):
                return 0
        if r.ok and r.body and r.ctype in HTML:
            page = (url, r.final_url, kind, r.at, r.ctype, zlib.compress(r.body, 6))
            self.s.db.execute("INSERT INTO page(url,final_url,ref,kind,at,ctype,body) VALUES(?,?,?,?,?,?,?)", (page[0], page[1], key, *page[2:]))
            c["pages"].append(page)
            final = owner_domain(host_of(r.final_url))
            p = read_hub(r.text, r.final_url)
            if kind == "home":
                if final != key and not self._moved(key, final):
                    return 0
                said = " ".join([p.title, c["name"] or ""])
                if (p.hub_score >= 5 or p.names_members or p.hub_score >= 3 and ASSOC.search(said)) and not c["seed"]:    # it was a hub all along
                    return self._to_hub(key, r, p, cost)
                c["links"] = pick_links(p.links, final, ("contact", "about", "services", "partners", "careers"))
            self._outlinks(key, c, p, r.final_url)
            if kind == "partners":
                return self._partners(key, c, p, r.final_url, cost)
        elif kind == "partners":
            return 0
        if not c["pages"]:
            if c["left"] <= 0:
                self.finish(key, None, r.outcome)
            return 0
        job = self._job(key, c)
        rec = await asyncio.get_running_loop().run_in_executor(self.pool, grade, job) if self.pool else grade(job)
        if c["state"] in ("done", "hub"):
            return 0
        if rec["level"] != "L3" and len(c["pages"]) < 3 and "links" in c:
            want = "contact" if rec["level"] in ("L0", "L1") or not rec["fits_place"] else "about"
            opts = [want] + [k for k in ("contact", "about", "services") if k != want]
            if rec["fits_niche"] and rec["fits_place"] and rec["level"] == "L2":
                opts = []
            for k in opts:
                u = c["links"].pop(k, None)
                if u and self.task(u, k if k != "services" else "about", arm, key, prio + 20, 1):
                    c["state"] = "visiting"
                    return 0
        return self.finish(key, rec)

    def _moved(self, key, final):
        """a.com now answers at b.com. One company, two addresses: linked, not merged. Returns False when b is known already."""
        a = self.s.node("Company", key)
        known = final in self.comp or final in self.hubs
        if website_kind("http://" + final)[0] != "own":
            self.finish(key, None, "address now belongs to a shared host")
            return False
        self.s.edge(a, "SAME_AS", self.s.node("Company" if final not in self.hubs else "Hub", final), "http://" + key, "redirect", 0, 0.95, "its address redirects there")
        if known:
            self.s.db.execute("UPDATE company SET dup_of=? WHERE key=?", (final, key))
            self.finish(key, None, "redirects to " + final)
            return False
        self.alias[final] = key
        self.s.db.execute("INSERT OR IGNORE INTO alias VALUES(?,?)", (final, key))
        return True

    def _to_hub(self, key, r, p, cost):
        c = self.comp.pop(key)
        self.s.db.execute("UPDATE company SET state='hub', level=NULL WHERE key=?", (key,))
        c["state"] = "hub"
        path = c["path"][:-1]
        arm = "try hub @ hubs" if self.hubs.get(c["hub"]) else "try hub @ companies"
        for d in [d for d, k in self.alias.items() if k == key]:
            self.alias.pop(d)
        site = owner_domain(host_of(r.final_url))
        if self.add_hub(site, r.final_url, c["name"], c["name"], path, arm, "looked like a company, is a hub: " + p.hub_why, c["path"][-1][1], 4):
            if site != key:
                self.alias[key] = site
        return 0

    def _outlinks(self, key, c, p, page_url):
        """Outside links of a company site: a job board, a trade body, a partner. Two companies pointing at one unknown site make it worth a look."""
        good = c["level"] in ("L2", "L3") or c["state"] != "done"
        a = self.s.node("Company", key)
        for dom, (u, w) in list(p.outside.items())[:60]:
            if dom in (key, c["hub"]) or not good:
                continue
            if BOARDS.search(dom):
                self.s.edge(a, "HIRES_ON", self.s.node("JobBoard", host_of(u)), page_url, "visit")
                continue
            if dom in INFRA or PUBLIC.search(dom) or re.search(r"(website|site|design\w*|marketing|powered|built|developed|hosted)\s+by\b", w, re.I):
                continue
            self.s.db.execute("INSERT OR IGNORE INTO outlink VALUES(?,?,?,?)", (dom, key, u, w))
            self.inlinks[dom].add(key)
            strong = bool(STRONG.search(w) or ASSOC.search(w))
            if dom in self.hubs:
                self.s.edge(a, "LINKS_TO", self.s.node("Hub", dom), page_url, "visit")
            elif dom not in self.comp and (strong or len(self.inlinks[dom]) >= 3):
                why = f"{'called a trade body' if strong else 'linked'} by {len(self.inlinks[dom])} companies found so far"
                if self.add_hub(dom, u, None, w, c["path"], "try hub @ companies", why, page_url, len(self.inlinks[dom]) + 2 * strong):
                    self.s.edge(a, "LINKS_TO", self.s.node("Hub", dom), page_url, "visit")

    def _partners(self, key, c, p, page_url, cost):
        new = 0
        if len(p.companies) >= 4:
            for dom, web, nm, _ in p.companies[:60]:
                if nm and ASSOC.search(nm):
                    new += bool(self.add_hub(dom, web, nm, nm, c["path"], "try hub @ companies", "on the partners page of " + key, page_url, 3))
                else:
                    new += self.add_company(dom, web, nm, key, "company", "partners page", page_url, c["path"], "look deeper", cost, edge="PARTNER_OF", prio=-1)
        return new

    def _index(self, key, rec):
        """-> (key of the same company under another address, score, why) or None."""
        hit = None
        if rec.get("registry_no"):
            o = self.by_reg.setdefault(rec["registry_no"], key)
            if o != key:
                hit = (o, 0.9, "same company registration number " + rec["registry_no"])
        toks = set(name_tokens(rec.get("name") or ""))
        for p in [p["value"] for p in rec.get("phones") or [] if p["type"] not in ("toll_free", "shared_cost")][:4]:
            for o, ot in list(self.by_phone[p]):
                if not hit and o != key and toks and ot and len(toks & set(ot)) / min(len(toks), len(ot)) >= 0.6:
                    hit = (o, 0.8, f"same phone {p} and a matching name")          # a shared number alone never joins two companies
            self.by_phone[p].add((key, tuple(sorted(toks))))
        return hit

    def finish(self, key, rec, why=""):
        c, now = self.comp[key], time.time()
        c["state"] = "done"
        self.visited[c["hub"]] += 1
        level = rec["level"] if rec else "L0"
        c["level"] = level
        dup, found = None, 0
        if rec:
            hit = self._index(key, rec)
            if hit and level in ("L2", "L3"):
                dup = hit[0]
                self.s.edge(self.s.node("Company", key), "SAME_AS", self.s.node("Company", dup), rec.get("final_url") or "", "compare", 0, hit[1], hit[2])
            self._facts(key, rec)
            found = level == "L3" and not c["seed"] and not dup
            if found:
                self.new_l3 += 1
                self.hub_l3[c["hub"]] += 1
            if level in ("L2", "L3") and c.get("links", {}).get("partners"):
                self.task(c["links"]["partners"], "partners", "look deeper @ companies", key, 1.0 if level == "L3" else 0.0, 1)
        self.s.db.execute("UPDATE company SET state='done', level=?, score=?, dup_of=coalesce(?,dup_of), done_at=?, done_req=?, cost=?, name=coalesce(?,name), data=? WHERE key=?",
                          (level, rec.get("score") if rec else None, dup, now, self.requests, c.get("cost", 0), rec["name"] if rec else None,
                           json.dumps(rec, ensure_ascii=False) if rec else json.dumps({"why_level": "site did not answer: " + why, "site_status": dict(c["out"])}), key))
        c["pages"] = []
        return int(found)

    def _facts(self, key, rec):
        if rec["level"] == "L0":
            return
        a, src = self.s.node("Company", key, rec["name"]), rec.get("final_url") or ""
        for x in rec["phones"][:4] + [e for e in rec["emails"][:6] if e["type"] in ("role", "brand")]:
            self.s.edge(a, "HAS_CONTACT", self.s.node("Contact", x["value"], sort=x["type"]), x["url"], "visit", why=x["how"])
        if rec.get("address"):
            self.s.edge(a, "LOCATED_AT", self.s.node("Place", rec["postcode"], rec["address"], country=rec["country"]), src, "visit")
        if rec.get("registry_no"):
            self.s.edge(a, "OWNED_BY", self.s.node("RegistryRecord", rec["registry_no"]), src, "visit", why="number printed on its own site")

    # --- the scheduler ------------------------------------------------------------------------------------------------
    def pick(self):
        """The best arm that has a page on a site we may ask right now."""
        now = time.time()
        while self.later and self.later[0][0] <= now:
            _, prio, i, arm = heapq.heappop(self.later)
            heapq.heappush(self.heap[arm], (-prio, i))
        total = sum(a.n for a in self.arms.values())
        waiting = any(self.heap[n] for n in self.heap if n.startswith("visit"))
        hub_busy = sum(1 for x in self.busy if x in self.hubs)
        for a in sorted((a for a in self.arms.values() if a.state == "awake" and self.heap[a.name]), key=lambda a: -a.value(total)):
            if waiting and a.name.startswith(("open", "try")) and hub_busy >= max(3, self.par // 2):
                continue
            h, back, got = self.heap[a.name], [], None
            while h and len(back) < 40:
                x = heapq.heappop(h)
                t = self.tasks.get(x[1])
                if t is None:
                    continue
                site = site_of(host_of(t[1]))
                if site in self.busy or self.f.ledger.ready_in(site) > 0.05:
                    back.append(x)
                    if t[2] in HUB_KINDS and "try hub" not in a.name and "other trades" not in a.name:
                        break                                                  # the whole arm sits on this one site
                    continue
                got = t
                break
            for x in back:
                heapq.heappush(h, x)
            if got:
                self.busy.add(site_of(host_of(got[1])))
                return got
        return None

    async def work(self, t):
        i, url, kind, arm_name, ref, prio, depth, name = t
        arm, site = self.arms[arm_name], site_of(host_of(url))
        self.s.db.execute("UPDATE task SET state='doing' WHERE id=?", (i,))
        try:
            before = self._asked(site)
            r = await self.f.get(url, kind="page")
            cost = max(1, self._asked(site) - before)
            if r.outcome == "refused:stopped" or r.soft and self.tries[i] < 2:   # silence is not a refusal: ask again some minutes later
                self.s.db.execute("UPDATE task SET state='queued' WHERE id=?", (i,))
                if r.soft:
                    self.tries[i] += 1
                    arm.pay(cost, 0, 0)
                    heapq.heappush(self.later, (time.time() + self.f.soft_wait + 3, prio - 5, i, arm_name))
                return
            self.tasks.pop(i, None)
            c = self.comp.get(ref) if kind not in HUB_KINDS else None
            was = c and c["state"] == "done"
            new = self.on_hub_page(r, t, cost) if kind in HUB_KINDS else await self.on_company_page(r, t, cost)
            visit = arm_name.startswith("visit")
            if visit and c and c["seed"] and not was and c["state"] == "done" and c["level"] == "L3":
                arm.pay(cost, 0.3, 1)                                          # on the user's own page: never counted as new, but still worth reading
            else:
                arm.pay(cost, float(new) if visit else min(25, new) * self.conv(ref), new)
            if kind in HUB_KINDS and new and ref in self.hubs:                 # the arm that opened this hub earned it too
                src = self.arms.get(self.hubs[ref]["arm"])
                if src and src is not arm and not self.hubs[ref].get("off"):
                    src.credit(min(3, new) * 0.3, new)
                self.hubs[ref]["n"] += new
                self.s.db.execute("UPDATE hub SET companies=companies+? WHERE site=?", (new, ref))
            if kind in HUB_KINDS and (r.outcome == "refused:parked" or self.f.ledger.parked(site)):
                why = "the site refused: " + (self.f.ledger.parked(site) or r.outcome)
                for n in (f"open list @ {ref}", f"open profile @ {ref}"):      # never the shared arm: only this site refused
                    if n in self.arms:
                        self.arms[n].close(why)
                if ref in self.hubs:
                    self.hub_state(ref, "closed", why)
            self.s.db.execute("UPDATE task SET state='done', outcome=?, status=?, cost=?, new=?, at=? WHERE id=?", (r.outcome, r.status, cost, new, r.at, i))
        except Exception as e:  # noqa: BLE001  one bad page never stops the run
            self.errors += 1
            self.say(f"  could not read {url}: {e!r}")
            self.s.db.execute("UPDATE task SET state='done', outcome=? WHERE id=?", ("error:" + repr(e)[:200], i))
            self.tasks.pop(i, None)
            if kind not in HUB_KINDS and ref in self.comp and self.comp[ref]["state"] != "done":
                self.finish(ref, None, "error while reading")
        finally:
            self.busy.discard(site)

    def _asked(self, site):
        return self.f.ledger.db.execute("SELECT count(*) FROM request WHERE run=? AND site=?", (self.run, site)).fetchone()[0]

    # --- run ----------------------------------------------------------------------------------------------------------
    def seed(self, seeds):
        """A page that lists companies, a company's own address, or nothing but the niche and the place."""
        first = next((s for s in seeds if "." in s and " " not in s.strip()), "")
        self.place = place_of(self.place_label, host_of(first if "://" in first else "http://" + first))
        if self.s.meta("seeds"):
            return
        self.s.meta("seeds", list(seeds))
        self.s.meta("started", time.time())
        self.s.node("Query", f"{self.niche} in {self.place_label}")
        for s in seeds:
            if "." not in s or " " in s.strip():
                continue
            url = s if "://" in s else "https://" + s
            dom = owner_domain(host_of(url))
            self.hubs[dom] = {"name": dom, "path": [["hub", dom, dom]], "state": "waiting", "topic": "", "frame": set(), "arm": "seed", "n": 0, "seen": set(), "held": [], "pages": 0, "words": ""}
            self.s.db.execute("INSERT INTO hub(site,name,parent,found_url,arm,path,why,at) VALUES(?,?,NULL,?,'seed',?,'the seed',?)", (dom, dom, url, json.dumps([["hub", dom, dom]]), time.time()))
            self.s.node("Hub", dom)
            self.arms.setdefault("seed", Arm("seed"))
            u = urllib.parse.urlsplit(url)
            self.task(f"{u.scheme}://{u.netloc}/", "hub_home", "seed", dom, 100)
            if canon(url) != f"{u.scheme}://{u.netloc}/":
                self.task(url, "hub_list", "seed", dom, 99, 0)
        if not any("." in s and " " not in s.strip() for s in seeds):        # niche + place only: start from the open place data we already hold
            from ..bulk.select import pick
            rows, _ = pick(self.niche, self.place_label if self.place.local else None, self.place.region, 40)
            for c in rows:
                self.add_company(c["key"], c["website"], c["name"], "open place data", "query", "open place data", c["source"], [["query", "open place data", f"{self.niche} in {self.place_label}"]], "seed", seed=1)

    async def go(self, seeds):
        lock = self._lock()
        self.seed(seeds)
        self.seed_sites = {owner_domain(host_of(s if "://" in s else "https://" + s)) for s in self.s.meta("seeds")}
        self.t0, self.used = time.time(), self.s.meta("seconds") or 0
        self.s.meta("stop_reason", "")
        self.pool = ProcessPoolExecutor(self.workers) if self.workers else None
        running, last, last_say = set(), 0.0, time.time()
        ramp = asyncio.create_task(self._ramp())
        try:
            async with self.f:
                while True:
                    why = self._limit()
                    if why:
                        self.stop_reason = why
                        break
                    while len(running) < self.par and not self.paused:
                        t = self.pick()
                        if t is None:
                            break
                        running.add(asyncio.create_task(self.work(t)))
                    if not running and not self.paused and not any(a.state == "awake" and self.heap[a.name] for a in self.arms.values()) and not any(self.arms[x[3]].state == "awake" for x in self.later):
                        if self._settle():
                            continue
                        self.stop_reason = self._dried()
                        break
                    if running:
                        done, running = await asyncio.wait(running, timeout=0.15, return_when=asyncio.FIRST_COMPLETED)
                    else:
                        await asyncio.sleep(0.1)
                    if time.time() - last > 0.7:
                        last = time.time()
                        self.save()
                    if time.time() - last_say > 30:
                        last_say = time.time()
                        self.status()
                self.f.stop()                                                  # requests in flight may finish, no new ones start
                if running:
                    await asyncio.wait(running, timeout=45)
                    for x in running:
                        x.cancel()
        finally:
            ramp.cancel()
            if self.pool:
                self.pool.shutdown(wait=False, cancel_futures=True)
            self.s.meta("stop_reason", self.stop_reason or "stopped by the user")
            self.save()
            self.status()
            self.s.close()
            lock.unlink(missing_ok=True)
        self.say("Stopped: " + (self.stop_reason or "stopped by the user"))
        return self.stop_reason

    def _settle(self):
        """Companies whose second page will never be opened (its arm sleeps): judge them on what was read."""
        n = 0
        for key, c in list(self.comp.items()):
            if c["state"] == "visiting" and c["pages"]:
                n += 1
                self.finish(key, grade(self._job(key, c)))
        return n

    def _job(self, key, c):
        return {"key": key, "name": c["name"], "website": c["website"]}, c["pages"], dict(c["out"]), self.niche, self.place, self.hubs.get(c["hub"], {}).get("topic", "")

    def _limit(self):
        if self.max_companies and self.new_l3 >= self.max_companies:
            return f"your limit of {self.max_companies} new companies is reached"
        if self.max_requests and self.requests >= self.max_requests:
            return f"your limit of {self.max_requests} requests is reached"
        if self.errors >= 3 and self.errors >= self.requests / 3:
            return f"stopped because of our own errors: {self.errors} pages could not be read, see the log"
        if self.minutes and time.time() - self.t0 > self.minutes * 60:
            return f"your time limit of {self.minutes:g} minutes is reached"
        free = psutil.virtual_memory().available
        if free >= 2 * 2**30:
            self.low_since = 0
        elif free < 1.5 * 2**30 and not self.low_since:
            self.low_since = time.time()
            self.say("  paused: this computer has less than 1.5 GB of memory free; going on when it has 2 GB")
        self.paused = bool(self.low_since)
        if self.paused and time.time() - self.low_since > 300:
            return "this computer was short of memory (under 1.5 GB free) for 5 minutes"

    def _dried(self):
        if self.errors > max(3, 0.05 * self.requests):                          # our own fault must never look like a dry web
            return f"stopped because of our own errors: {self.errors} pages could not be read, see the log"
        asleep = [a for a in self.arms.values() if a.state == "asleep"]
        closed = [a for a in self.arms.values() if a.state == "closed"]
        if asleep:
            left = sum(len(self.heap[a.name]) for a in asleep)
            return (f"it dried up: {len(asleep)} ways of searching found fewer than 3 new companies in their last 150 requests and sleep ({left} pages left unopened), the others have nothing left to open"
                    + (f"; {len(closed)} closed because a site refused" if closed else ""))
        return "it dried up: every page and site it found has been opened, and no new company or hub came out of the last ones"

    def save(self):
        self.s.meta("requests", self.requests)
        self.s.meta("seconds", self.used + time.time() - self.t0)
        self.s.meta("bytes", self.f.stats["bytes"])
        self.s.meta("errors", self.errors)
        self.s.db.executemany("INSERT OR REPLACE INTO arm VALUES(?,?,?,?,?,?,?)", [a.row() for a in self.arms.values()])
        self.s.commit()

    def status(self):
        lv = Counter(c["level"] for c in self.comp.values() if c["state"] == "done" and not c["seed"])
        self.say(f"  {time.strftime('%H:%M:%S')} {self.requests} requests | {len(self.comp)} companies known, {sum(c['state'] == 'done' for c in self.comp.values())} read | "
                 f"new L3 {self.new_l3} (all L3 {lv['L3']}, L2 {lv['L2']}, L1 {lv['L1']}, L0 {lv['L0']}) | hubs with lists {sum(h['state'] == 'lists companies' for h in self.hubs.values())} of {len(self.hubs)} tried | "
                 f"parallel {self.par}, timeouts {self.f.stats['timeouts']}, {self.f.stats['bytes'] / 2**20:.0f} MB" + (f", {self.errors} pages failed in our reader" if self.errors else ""))

    async def _ramp(self):
        """One step up after a clean half minute, a step down when our own line is full."""
        steps, last = (6, 12, 18, 25, 35, 50), (0, 0)
        while True:
            await asyncio.sleep(30)
            now = (self.f.stats["requests"], self.f.stats["timeouts"])
            req, late = now[0] - last[0], now[1] - last[1]
            last, new = now, self.par
            if psutil.virtual_memory().available < 3 * 2**30 or late > max(2, 0.08 * req):
                new = max([s for s in steps if s < self.par] or [steps[0]])
            elif late <= 0.03 * req and len(self.busy) >= self.par * 0.7:
                new = min([s for s in steps if s > self.par] or [self.par])
            new = min(new, self.max_parallel)
            if new != self.par:
                self.f.permits.limit = new

    def _lock(self):
        p = self.s.dir / "run.pid"
        if p.exists():
            try:
                old = int(p.read_text().split()[0])
                if old != os.getpid() and psutil.pid_exists(old) and "python" in psutil.Process(old).name().lower():
                    raise RunLocked(f"run {self.run} is already being worked on by process {old}")
            except (ValueError, IndexError, psutil.Error):
                pass
        p.write_text(str(os.getpid()))
        return p

