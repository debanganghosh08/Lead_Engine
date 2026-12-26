"""robots.txt per RFC 9309, with this project's stricter reading: 429, 5xx or no answer = closed for the run.

Parser and matcher come from _tools/webkit/polite.py, with percent-encoding normalised on both sides. Misspelt keys, lines
without a colon and Request-rate count too (which slips are common: google/robotstxt, Apache-2.0, and scrapy/protego, BSD-3).
Where a file is unclear the closed reading wins: a misspelt Disallow closes, an unclear Allow opens nothing.
"""
import re
import urllib.parse
from functools import lru_cache

from ..config import ROBOTS_CAP, UA_TOKEN


_LINE = re.compile(r"(?:(?P<agent>user[\s_-]*agents?)|(?P<disallow>d(?:is{1,2}al{1,2}[ao]w|iasllow))|(?P<delay>crawl[\s_-]*delay)|(?P<rate>request[\s_-]*rate)"
                   r"|(?P<map>site[\s_-]*maps?))(?P<sep>\s*:|(?=[\s/*])|$)(?P<v>.*)|(?P<allow>allow)\s*:(?P<av>.*)", re.I)
_UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_SECS = re.compile(r"(\d+(?:[.,]\d+)?|[.,]\d+)\s*([smhd]?)", re.I)
_RATE = re.compile(r"(\d+)\s*/\s*(\d*)\s*([smhd]?)", re.I)


def _delay(v):
    """Crawl-delay: 5 | 2.5 | 0,5 | 10s | 2 min -> seconds"""
    m = _SECS.match(v)
    return min(float("0" + m[1].replace(",", ".")) * _UNIT.get(m[2].lower(), 1), 1e6) if m else 0.0


def _rate(v):
    """Request-rate: pages/seconds, as 1/5, 1/10m or 100/24h. The hours it is meant for are ignored: it holds all day."""
    m = _RATE.match(v)
    if not m or not (m[2] or m[3]):
        return 0.0
    return min(int(m[2] or 1) * _UNIT.get(m[3].lower(), 1) / max(1, int(m[1])), 1e6)


def parse_robots(txt, token=UA_TOKEN):
    """-> (rules [(allow, pattern)], crawl_delay seconds, sitemap urls) for our agent token."""
    if len(txt) >= ROBOTS_CAP:
        txt = txt[:ROBOTS_CAP]
        txt = txt[:txt.rfind("\n")] if "\n" in txt else txt          # the last line may be cut in half
    groups, cur, maps = [], None, []
    for raw in txt.lstrip("\ufeff").splitlines():
        m = _LINE.match(raw.split("#", 1)[0].strip())
        if not m:
            continue
        k = next(x for x in ("allow", "agent", "disallow", "delay", "rate", "map") if m[x] is not None)
        v = (m["av"] if k == "allow" else m["v"]).strip()
        if k == "map":
            maps.append(v)
        elif k == "agent":
            if not m["sep"] and len(v.split()) != 1:                          # "user agents may read": a sentence, not a key
                continue
            if cur is None or cur["started"]:
                cur = {"agents": [], "rules": [], "delay": 0.0, "started": False}
                groups.append(cur)
            cur["agents"].append(v.lower())
        elif cur is None and k != "disallow":
            continue
        elif k in ("allow", "disallow"):
            if cur is None:                                                   # forbidden, but to nobody we can read: to everybody
                cur = {"agents": ["*"], "rules": [], "delay": 0.0, "started": False}
                groups.append(cur)
            cur["started"] = True
            if v:
                cur["rules"].append((k == "allow", v))
        else:
            cur["started"] = True
            cur["delay"] = max(cur["delay"], _delay(v) if k == "delay" else _rate(v))
    mine = [g for g in groups if any(re.split(r"[/\s]", a)[0] == token for a in g["agents"])]
    use = mine or [g for g in groups if "*" in g["agents"]]
    return [tuple(r) for g in use for r in g["rules"]], max([g["delay"] for g in use] or [0.0]), maps


_FREE = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _norm(p, pattern=False):
    """One spelling for percent-encoding (RFC 9309 2.2.2): /a%7Eb equals /a~b, an accented letter equals its %C3%A9 form. An
    encoded * or $ stays a plain character: only a bare one in a rule is a wildcard."""
    if "%" in p:
        def one(m):
            c = chr(int(m[1], 16))
            return c if c in _FREE else m[0].upper()
        p = re.sub("%([0-9A-Fa-f]{2})", one, p)
    p = urllib.parse.quote(p, safe="/*$?&=;:@+,!~'()[]#%-._", errors="surrogateescape")
    return p if pattern else p.replace("*", "%2A").replace("$", "%24")


@lru_cache(maxsize=20_000)
def _compiled(pat):
    pat = _norm(pat, True)
    anchored = pat.endswith("$")
    return anchored, (pat[:-1] if anchored else pat).replace("$", "%24").split("*"), len(pat)


def _match(pattern, path):
    """Length of the rule if it covers this path, else -1."""
    anchored, parts, length = pattern if isinstance(pattern, tuple) else _compiled(pattern)
    if not path.startswith(parts[0]):
        return -1
    pos = len(parts[0])
    for i, lit in enumerate(parts[1:], 1):
        if anchored and i == len(parts) - 1:
            return length if path.endswith(lit) and len(path) - len(lit) >= pos else -1
        j = path.find(lit, pos)
        if j < 0:
            return -1
        pos = j + len(lit)
    if anchored and len(parts) == 1 and pos != len(path):
        return -1
    return length


class Rules(list):
    """Rules compiled once, so a site with thousands of lines costs the parsing once and not per URL."""

    def __init__(self, rules):
        super().__init__((bool(a), _compiled(p)) for a, p in rules)


def allowed(rules, url):
    """May this URL be asked? `url` must be the address as it is sent (guard.wire_url)."""
    u = urllib.parse.urlsplit(url)
    path = _norm((u.path or "/") + (f"?{u.query}" if u.query else ""))
    if path == "/robots.txt":
        return True
    best, ok = -1, True
    for is_allow, pat in rules:
        n = _match(pat, path)
        if n > best or (n == best and n >= 0 and is_allow):
            best, ok = n, is_allow
    return ok
