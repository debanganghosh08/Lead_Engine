"""An adapter is one small JSON file: the request that returns a site's data, how to turn its pages, and which value goes in
which column. Data, not code, so nothing a website sends can ever run here."""
import copy
import json
import re
import urllib.parse
from pathlib import Path

SITES = Path(__file__).parent / "sites"


def find(url):
    """The adapter made for this page, if there is one."""
    k = key(url)
    for f in SITES.glob("*.json"):
        if not f.name.endswith(".fixture.json"):
            s = json.loads(f.read_text(encoding="utf-8"))
            if key(s["page"]) == k:
                return s
    return None


def key(url):
    p = urllib.parse.urlsplit(url)
    return (p.hostname or "").removeprefix("www.") + p.path.rstrip("/")


def dig(o, path):
    """'data.items' -> the list. 'company.name' -> the value. 'tags[].name' -> joined names. '' -> the thing itself."""
    for i, part in enumerate(path.split(".") if path else []):
        many = part.endswith("[]")
        part = part[:-2] if many else part
        if part:
            if isinstance(o, list) and part.isdigit():
                o = o[int(part)] if int(part) < len(o) else None
            else:
                o = o.get(part) if isinstance(o, dict) else None
        if many:
            rest = ".".join(path.split(".")[i + 1:])
            vals = [dig(x, rest) for x in o] if isinstance(o, list) else []
            return ", ".join(dict.fromkeys(str(v) for v in vals if v not in (None, "", [], {}) and not isinstance(v, (dict, list)))) or None
        if o is None:
            return None
    return o


def leaves(o, pre="", depth=0, out=None):
    """{path: value} for everything in one JSON object that can become a column"""
    out = {} if out is None else out
    for k, v in o.items():
        if not isinstance(k, str) or "." in k or k.startswith("__"):
            continue
        p = f"{pre}{k}"
        if isinstance(v, dict) and depth < 3:
            leaves(v, p + ".", depth + 1, out)
        elif isinstance(v, list):
            if v and all(isinstance(x, (str, int, float)) for x in v):
                out[p + "[]"] = v
            elif v and isinstance(v[0], dict):
                n = next((n for n in ("name", "title", "label", "value", "city") if isinstance(v[0].get(n), (str, int))), None)
                if n:
                    out[f"{p}[].{n}"] = v
        elif v not in (None, ""):
            out[p] = v
    return out


def text(v):
    if isinstance(v, str):
        v = re.sub(r"<(br|/p|/li|/div)[^>]*>", " ", v)
        v = re.sub(r"<[^<>]{1,2000}>", "", v) if "<" in v else v
        if "&" in v:
            import html
            v = html.unescape(v)
        return re.sub(r"\s+", " ", v).strip()[:5000]
    return v


def rows(spec, answer):
    got = dig(answer, spec["rows"])
    got = list(got.values()) if isinstance(got, dict) else got if isinstance(got, list) else []
    out = []
    for o in got:
        if isinstance(o, dict):
            o = dig(o, spec["unwrap"]) if spec.get("unwrap") else o
            r = {c: text(dig(o, p)) for c, p in spec["fields"].items()} if isinstance(o, dict) else {}
            if any(v not in (None, "") for v in r.values()):
                out.append(r)
    return out


def request(spec, page, last=None):
    """(url, method, json body, form body) for page number 0, 1, 2... `last` = the answer before, for sites that page by a marker."""
    q, pg = copy.deepcopy(spec["request"]), spec.get("paging")
    url, body = q["url"], q.get("json")
    if pg and pg.get("kind") == "marker":
        if page:
            u = urllib.parse.urlsplit(url)
            ps = [(k, x) for k, x in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if k != pg["name"]] + [(pg["name"], str(dig(last, pg["from"])))]
            url = urllib.parse.urlunsplit(u._replace(query=urllib.parse.urlencode(ps)))
    elif pg:
        v = pg["start"] + page * pg["step"]
        if pg["where"] == "query":
            u = urllib.parse.urlsplit(url)
            ps = [(k, x) for k, x in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if k != pg["name"]] + [(pg["name"], str(v))]
            url = urllib.parse.urlunsplit(u._replace(query=urllib.parse.urlencode(ps)))
        else:
            o, ks = body, pg["name"].split(".")
            for k in ks[:-1]:
                o = o[k]
            o[ks[-1]] = str(v) if isinstance(o.get(ks[-1]), str) else v
    return url, q.get("method", "GET"), body, q.get("form")


async def run(spec, fetcher, max_pages=50, say=print):
    """Plain requests only. Returns (rows, raw first answer, why it stopped)."""
    out, seen, first, a = [], set(), None, None
    for page in range(max_pages if spec.get("paging") else 1):
        if page and (spec["paging"].get("kind") == "marker") and not dig(a, spec["paging"]["from"]):
            return out, first, "last page"
        url, method, body, form = request(spec, page, a)
        r = await fetcher.get(url, kind="api", method=method, json=body, data=form, headers={"Accept": "application/json"}, max_body=16 << 20)
        if not r.ok:
            return out, first, f"page {page + 1}: {r.outcome}"
        try:
            a = json.loads(r.text)
        except ValueError:
            return out, first, f"page {page + 1}: the answer is not JSON"
        first = first or r.body
        new = 0
        for x in rows(spec, a):
            k = json.dumps(x, sort_keys=True, ensure_ascii=False, default=str)
            if k not in seen:
                seen.add(k)
                out.append({**x, "source_url": url, "read_at": round(r.at)})
                new += 1
        say(f"  page {page + 1}: {new} new rows, {len(out)} in all")
        if not new:
            return out, first, "no new rows"
    return out, first, "last page" if not spec.get("paging") else "page limit"
