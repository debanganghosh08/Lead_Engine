"""Steps a, b, c of the ladder: feeds, sitemaps, CSV and JSON answers; JSON-LD and microdata; data objects embedded in the page."""
import csv
import gzip
import html as _html
import io
import json
import re
import urllib.parse
import zlib
from collections import Counter

from lxml import etree

from .contacts import _loads
from .dom import clean
from .rows import C, Cand, cell, flatten, grid_rows, json_lists, label_of, objects, scalar, snake, tidy, unhtml, unwrap


def gunzip(b, cap=60 * 1024 * 1024):
    if b[:2] != b"\x1f\x8b":
        return b
    try:
        return zlib.decompressobj(31).decompress(b, cap)
    except zlib.error:
        return b


def absolute(rows, columns, base):
    """Relative links in link-like columns become full addresses."""
    for c in columns:
        if re.search(r"(^|_)(url|link|href|path|permalink|image|logo|thumbnail|src|canonical_url)(_\d+)?$", c):
            for r in rows:
                v = r.get(c)
                if isinstance(v, str) and re.match(r"^(/|\./|\?)[^\s]*$", v):
                    r[c] = urllib.parse.urljoin(base, v)
    return rows


# --- a. feeds, sitemaps, XML, CSV, JSON ---------------------------------------------------------------------------------
def _tag(e):
    return etree.QName(e).localname.lower() if isinstance(e.tag, str) else ""


def _xml(body):
    p = etree.XMLParser(recover=True, resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False)
    try:
        return etree.fromstring(body.lstrip(b"\xef\xbb\xbf \r\n\t"), p)
    except (etree.XMLSyntaxError, ValueError):
        return None


def _entry(e):
    r, cats = {}, []
    for k in e:
        t, v = _tag(k), clean("".join(k.itertext()))
        pre = (k.prefix or "").lower()
        if t == "link":
            u = k.get("href") or v
            if u and (k.get("rel") in (None, "alternate") and pre in ("", "atom", "a10")) and "url" not in r:
                r["url"] = u
            elif k.get("rel") == "enclosure":
                r.setdefault("enclosure_url", u)
        elif t == "category":
            cats.append(k.get("term") or v)
        elif t in ("pubdate", "published", "date", "issued"):
            r.setdefault("date", v)
        elif t in ("updated", "modified", "lastbuilddate"):
            r.setdefault("updated", v)
        elif t == "enclosure":
            r.setdefault("image" if (k.get("type") or "").startswith("image") else "enclosure_url", k.get("url"))
        elif t in ("content", "thumbnail") and pre == "media":
            if k.get("url") and (t == "thumbnail" or "image" in (k.get("medium") or k.get("type") or "image")):
                r.setdefault("image", k.get("url"))
        elif t in ("description", "summary", "content", "encoded", "subtitle"):
            x = unhtml(v)
            if x and len(x) > len(r.get("summary", "")) and (t not in ("content", "encoded") or not r.get("summary")):
                r["summary"] = x[:5000]
        elif t == "guid":
            if re.match(r"https?://", v):
                r.setdefault("_guid", v)
        elif t == "title" and pre != "media":
            r["title"] = unhtml(v)
        elif t == "comments":
            r["comments_url"] = v
        elif v and not len(k) and len(v) < 2000 and t not in ("id", "credit", "generator", "copyright"):
            r.setdefault(snake(t), unhtml(v))
    if "url" not in r and "_guid" in r:
        r["url"] = r["_guid"]
    r.pop("_guid", None)
    if cats:
        r["category"] = ", ".join(dict.fromkeys(c for c in map(clean, cats) if c))
    return r


def _obj(e, depth=0):
    """XML element -> plain object, so the JSON list finder can look at it"""
    kids = [k for k in e if isinstance(k.tag, str)]
    o = {a.split("}")[-1]: v for a, v in e.attrib.items()}
    if not kids:
        t = clean(e.text or "")
        return {**o, "text": t} if o and t else o or t
    if depth > 12:
        return {}
    for k in kids:
        t, v = etree.QName(k).localname, _obj(k, depth + 1)
        if t in o:
            o[t] = (o[t] if isinstance(o[t], list) else [o[t]]) + [v]
        else:
            o[t] = v
    return o


def feed(body, url):
    """RSS, Atom, RDF, sitemap, or any XML with a list in it -> Cand or None"""
    root = _xml(body)
    if root is None:
        return None
    top = _tag(root)
    if top in ("html", "svg"):
        return None
    items = [e for e in root.iter() if _tag(e) in ("item", "entry")]
    if top in ("rss", "feed", "rdf") and items:
        t = next((clean("".join(e.itertext())) for e in root.iter() if _tag(e) == "title"), "")
        rows, cols, notes = tidy([_entry(e) for e in items], ["title", "url", "date", "updated", "category", "summary", "image"] + [k for e in items[:50] for k in _entry(e)])
        return Cand("feed", absolute(rows, cols, url), cols, unhtml(t), notes=notes)
    if top in ("urlset", "sitemapindex"):
        rows = []
        for e in root:
            if not isinstance(e.tag, str):
                continue
            r = {}
            for k in e.iter():
                t, v = _tag(k), clean(k.text or "")
                if v and not len(k):
                    t = {"loc": "image" if "image" in (etree.QName(k).namespace or "") else "url", "title": "title", "publication_date": "date"}.get(t, t)
                    r.setdefault(t, v)
            rows.append(r)
        rows, cols, notes = tidy(rows)
        c = Cand("sitemap" if top == "urlset" else "sitemap index", rows, cols, notes=notes)
        return c
    best = None
    for path, ds in json_lists(_obj(root)):
        c = objects(ds, "xml list")
        s = len(c.rows) * min(6, len(c.columns))
        if best is None or s > best[0]:
            best = (s, c)
    return best[1] if best else None


def table_text(body, url, sure=False):
    """CSV / TSV -> Cand or None. `sure`: the server or the address says it is CSV."""
    s = None
    for enc in ("utf-8-sig", "utf-16" if body[:2] in (b"\xff\xfe", b"\xfe\xff") else "cp1252", "latin-1"):
        try:
            s = body.decode(enc)
            break
        except UnicodeError:
            continue
    lines = [x for x in s.splitlines()[:60] if x.strip()]
    if len(lines) < 2:
        return None
    best = (0, None)
    for d in ",;\t|":
        n = [len(r) for r in csv.reader(lines, delimiter=d)]
        m, k = Counter(n).most_common(1)[0]
        if m > 1 and k / len(n) * min(m, 8) > best[0] and k / len(n) >= (0.5 if sure else 0.9):
            best = (k / len(n) * min(m, 8), d)
    if not best[1] and not sure:
        return None
    csv.field_size_limit(10_000_000)
    grid = [[C(x.strip()) for x in r] for r in csv.reader(io.StringIO(s, newline=""), delimiter=best[1] or ",")]
    rows, cols, title, head, notes = grid_rows(grid)
    if not head and grid and len(grid[0]) == len({c.v for c in grid[0]}) and all(c.v and not re.fullmatch(r"[\d.,-]+", c.v) for c in grid[0]):
        rows, cols, title, head, notes = grid_rows([[C(c.v, th=True) for c in grid[0]], *grid[1:]])
    rows, cols, more = tidy(rows, cols)
    return Cand("csv file", rows, cols, title, notes=notes + more)


def json_answer(o, url, method="json answer"):
    """A JSON document (API answer, JSON Feed, GeoJSON) -> its best list, or one row"""
    if isinstance(o, dict) and str(o.get("version", "")).startswith("https://jsonfeed.org"):
        rows = [{"title": i.get("title"), "url": i.get("url") or i.get("external_url"), "date": i.get("date_published"), "summary": i.get("summary") or i.get("content_text") or unhtml(i.get("content_html") or ""),
                 "image": i.get("image"), "category": ", ".join(i.get("tags") or [])} for i in o.get("items", [])]
        rows, cols, n = tidy(rows)
        return Cand("feed", rows, cols, clean(o.get("title")), notes=n)
    if isinstance(o, dict) and o.get("type") == "FeatureCollection":
        o = [{**(f.get("properties") or {}), **({"lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]} if (f.get("geometry") or {}).get("type") == "Point" else {})}
             for f in o.get("features", []) if isinstance(f, dict)]
    best = (0, None)
    for path, ds in json_lists(o):
        c = objects(ds, method)
        s = len(c.rows) ** 0.7 * min(8, len(c.columns)) * (0.6 if "[]" in path or "{}" in path[:-2] else 1)
        if s > best[0]:
            best = (s, c)
    c = best[1]
    if c is None and isinstance(o, list) and len(o) >= 3 and all(isinstance(x, list) and all(map(scalar, x)) for x in o):
        rows, cols, t, _, n = grid_rows([[C(cell(x)) for x in r] for r in o])
        c = Cand(method, rows, cols, notes=n)
    if c is None and isinstance(o, list) and len(o) >= 3 and all(map(scalar, o)):
        c = Cand(method, [{"value": x} for x in o], ["value"])
    if c is None:
        ds = [x for x in map(unwrap, o)] if isinstance(o, list) else [o]
        ds = [x for x in ds if isinstance(x, dict)]
        if ds:
            c = objects(ds, method)
            c.single = len(c.rows) == 1
    if c:
        absolute(c.rows, c.columns, url)
    return c


# --- b. JSON-LD and microdata -------------------------------------------------------------------------------------------
ENTITY = [("Product", r"Product|ProductGroup|IndividualProduct|Vehicle|Car"), ("JobPosting", r"JobPosting"), ("Event", r"\w*Event|Festival|Hackathon"), ("Recipe", r"Recipe"), ("Course", r"Course|CourseInstance"),
          ("Book", r"Book"), ("Movie", r"Movie|TVSeries|VideoGame"), ("App", r"SoftwareApplication|MobileApplication|WebApplication"), ("Place", r"RealEstateListing|Apartment|House|Accommodation|TouristAttraction"),
          ("Dataset", r"Dataset"), ("Article", r"\w*Article|BlogPosting|Report|DiscussionForumPosting|LiveBlogPosting"),
          ("Business", r"\w*Business|\w*Store|Hotel|LodgingBusiness|Restaurant|Dentist|Hospital|\w*Clinic|Physician|School|CollegeOrUniversity|\w*Agent|\w*Service|FoodEstablishment|Organization|Corporation|NGO|"
                       r"SportsActivityLocation|HealthClub|Pharmacy|BankOrCreditUnion|EducationalOrganization|Library|Museum")]
ENTITY = [(k, re.compile(rf"^(?:https?://schema\.org/)?(?:{p})$")) for k, p in ENTITY]
LD_DROP = re.compile(r"^(potential_action|main_entity_of_page|breadcrumb|is_part_of|publisher_logo|in_language|image_object|speakable|is_accessible_for_free|has_part|review|reviews|author|creator|editor|"
                     r"thumbnail_url|has_merchant_return_policy|shipping_details|word_count|copyright_\w+|article_body|contributor|actor|director|performer|employee|founder|founders|member|alumni)$")


def entity(o):
    t = o.get("@type")
    for x in t if isinstance(t, list) else [t]:
        for k, rx in ENTITY:
            if isinstance(x, str) and rx.match(x):
                return k
    return None


def _url(v):
    v = v[0] if isinstance(v, list) and v else v
    if isinstance(v, dict):
        v = v.get("url") or v.get("contentUrl") or v.get("@id")
    v = v[0] if isinstance(v, list) and v else v
    return v if isinstance(v, str) else None


def address(v):
    if isinstance(v, list):
        return "; ".join(dict.fromkeys(x for x in map(address, v) if x))
    if isinstance(v, dict):
        if "address" in v or v.get("@type") in ("Place", "VirtualLocation"):
            a = address(v.get("address"))
            n = label_of(v)
            return ", ".join(x for x in (n if n and n not in a else "", a) if x) or (v.get("url") if isinstance(v.get("url"), str) else "") or ""
        parts = [v.get(k) for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode", "addressCountry")]
        return ", ".join(dict.fromkeys(clean(label_of(p) if isinstance(p, dict) else ", ".join(map(str, p)) if isinstance(p, list) else str(p)) for p in parts if p)) or (label_of(v) if "name" in v else "")
    return unhtml(str(v)) if v else ""


def ld_row(o, base):
    r = {}
    for k in ("name", "title", "headline"):
        if o.get(k):
            r["title" if k != "name" else "name"] = unhtml(str(o[k][0] if isinstance(o[k], list) else o[k]))
            break
    u = _url(o.get("url")) or (o.get("@id") if str(o.get("@id", "")).startswith("http") and "#" not in str(o.get("@id")) else None)
    if u:
        r["url"] = urllib.parse.urljoin(base, u)
    org = o.get("hiringOrganization") or o.get("publisher") or o.get("organizer") or o.get("provider") or o.get("brand")
    if org:
        r["company" if o.get("hiringOrganization") else "organisation" if not o.get("brand") else "brand"] = label_of(org[0] if isinstance(org, list) and org else org)
    loc = o.get("jobLocation") or o.get("location") or o.get("address")
    if loc:
        r["location" if not o.get("address") else "address"] = address(loc)
    if o.get("jobLocationType"):
        r["remote"] = str(o["jobLocationType"]).title()
    off = o.get("offers")
    off = off if isinstance(off, list) else [off] if off else []
    off = [x for y in off if isinstance(y, dict) for x in ([y] if "price" in y or "lowPrice" in y or not isinstance(y.get("offers"), list) else y["offers"]) if isinstance(x, dict)]
    if off:
        f = off[0]
        ps = f.get("priceSpecification")
        ps = ps[0] if isinstance(ps, list) and ps else ps if isinstance(ps, dict) else {}
        r["price"] = f.get("price") if f.get("price") not in (None, "") else f.get("lowPrice") if f.get("lowPrice") not in (None, "") else ps.get("price")
        r["currency"] = f.get("priceCurrency") or ps.get("priceCurrency")
        r["availability"] = str(f.get("availability") or "").rsplit("/", 1)[-1]
        if len(off) > 1:
            r["offers"] = len(off)
    sal = o.get("baseSalary")
    if isinstance(sal, dict):
        v = sal.get("value")
        v = v if isinstance(v, dict) else {"value": v}
        lo, hi = v.get("minValue"), v.get("maxValue")
        r["salary"] = clean(f"{sal.get('currency') or sal.get('priceCurrency') or ''} {lo if lo is not None else v.get('value') or ''}{f' - {hi}' if hi not in (None, lo) else ''} {v.get('unitText') or ''}")
    rt = o.get("aggregateRating")
    if isinstance(rt, dict):
        r["rating"], r["reviews"] = rt.get("ratingValue"), rt.get("reviewCount") or rt.get("ratingCount")
    g = o.get("geo")
    if isinstance(g, dict):
        r["lat"], r["lon"] = g.get("latitude"), g.get("longitude")
    done = {"name", "title", "headline", "url", "hiringOrganization", "publisher", "organizer", "provider", "brand", "jobLocation", "location", "address", "jobLocationType", "offers", "baseSalary", "aggregateRating",
            "geo", "image", "logo", "sameAs", "openingHoursSpecification", "description"}
    for k, v in flatten({k: v for k, v in o.items() if k not in done}).items():
        if not LD_DROP.match(k) and k not in r:
            r[k] = v.rsplit("/", 1)[-1] if isinstance(v, str) and v.startswith(("http://schema.org/", "https://schema.org/")) else v
    if o.get("description"):
        r["description"] = unhtml(str(o["description"]))[:5000]
    im = _url(o.get("image") or o.get("logo"))
    if im:
        r["image"] = urllib.parse.urljoin(base, im)
    s = o.get("sameAs")
    if s:
        r["same_as"] = ", ".join(x for x in (s if isinstance(s, list) else [s]) if isinstance(x, str))
    return r


def _all(o, depth=0, inside=None):
    """Every typed object, with the kind of list it sits in"""
    if depth > 12:
        return
    if isinstance(o, dict):
        if o.get("@type"):
            yield o, inside
        for k, v in o.items():
            if k in ("review", "reviews", "isRelatedTo", "isSimilarTo", "publisher", "author"):
                continue
            yield from _all(v, depth + 1, k if isinstance(v, list) or k in ("itemListElement", "item") else inside if k == "@graph" else k)
    elif isinstance(o, list):
        for v in o:
            yield from _all(v, depth + 1, inside)


def twins(rows):
    """One product described twice or three times in the code of a page (by the shop, by a review plugin, as a group) -> one row"""
    out = []
    for r in rows:
        name = str(r.get("name") or r.get("title") or "").strip().lower()
        for x in out if name else []:
            both = [k for k in r if k not in ("image", "description", "url") and r[k] not in (None, "") and x.get(k) not in (None, "")]
            if name == str(x.get("name") or x.get("title") or "").strip().lower() and all(str(r[k]) == str(x[k]) for k in both) and \
                    (not r.get("url") or not x.get("url") or str(r["url"]).split("?")[0] == str(x["url"]).split("?")[0]):
                x.update({k: v for k, v in r.items() if x.get(k) in (None, "")})
                break
        else:
            out.append(dict(r))
    return out


def structured(docs, base, method):
    """JSON-LD style objects -> [Cand]: lists of one kind, FAQ pairs, and the page's one main thing"""
    out, by = [], {}
    for o, inside in _all(docs):
        t = o.get("@type")
        t = t if isinstance(t, list) else [t]
        if "FAQPage" in t or "QAPage" in t:
            qs = o.get("mainEntity") or []
            rows = []
            for q in qs if isinstance(qs, list) else [qs]:
                if isinstance(q, dict):
                    a = q.get("acceptedAnswer") or q.get("suggestedAnswer") or {}
                    a = a[0] if isinstance(a, list) and a else a
                    rows.append({"question": label_of(q), "answer": unhtml(str(a.get("text") or "")) if isinstance(a, dict) else ""})
            if len(rows) >= 2:
                out.append(Cand(f"{method} FAQ", rows, ["question", "answer"]))
        if "ItemList" in t or "OfferCatalog" in t or "DataFeed" in t:
            es = o.get("itemListElement") or o.get("dataFeedElement") or []
            its = []
            for e in es if isinstance(es, list) else []:
                if not isinstance(e, dict):
                    continue
                i = e.get("item") if isinstance(e.get("item"), dict) else e.get("itemOffered") if isinstance(e.get("itemOffered"), dict) else None
                if i is None:
                    i = {**e, "url": e.get("url") or (e.get("item") if isinstance(e.get("item"), str) else None)}
                    i.pop("position", None)
                    i.pop("item", None)
                its.append({k: v for k, v in i.items() if v not in (None, "")})
            if len(its) >= 3:
                rows, cols, n = tidy([ld_row(i, base) for i in its])
                out.append(Cand(f"{method} list", rows, cols, clean(str(o.get("name") or "")), notes=n))
        k = entity(o)
        if k and (inside in (None, "@graph", "mainEntity", "itemListElement", "item", "about", "event", "events", "subEvent", "hasPart", "makesOffer", "itemOffered") or k in ("Product", "JobPosting", "Event")):
            by.setdefault(k, []).append(o)
    order = [k for k, _ in ENTITY]
    for k in sorted(by, key=order.index):
        rows, cols, n = tidy([ld_row(o, base) for o in by[k]])
        rows = [r for r in rows if sum(v not in (None, "") for v in r.values()) >= 2]
        if len(rows) > 1:
            rows, cols, _ = tidy(twins(rows))
        here = urllib.parse.urlsplit(base)
        if len(rows) == 1 and k != "Business" and here.path.strip("/"):          # "our company, rated 4.6", repeated on every page: not what this page is about
            there = urllib.parse.urlsplit(str(rows[0].get("url") or "-"))
            if there.netloc.removeprefix("www.") == here.netloc.removeprefix("www.") and not there.path.strip("/") and not there.query:
                continue
        if len(rows) >= 3 and k != "Business" or len(rows) >= 4:
            out.append(Cand(f"{method} {k} list", rows, cols, notes=n))
        elif rows:
            rows.sort(key=lambda r: -sum(v not in (None, "") for v in r.values()))
            one, cols, _ = tidy(rows[:1])
            out.append(Cand(f"{method} {k}", one, cols, single=True, notes=n))
    return out


def ld(page):
    docs = [d for n in page.parser.css('script[type="application/ld+json"]') if (d := _loads(n.text())) is not None]
    return structured(docs, page.url, "JSON-LD") if docs else []


def micro(page):
    if "itemscope" not in page.html or "itemprop" not in page.html:
        return []
    import extruct
    try:
        docs = extruct.extract(page.html, base_url=page.url, syntaxes=["microdata"], errors="ignore", uniform=True).get("microdata") or []
    except Exception:  # noqa: BLE001  broken markup: the other steps still run
        return []
    return structured(docs, page.url, "microdata")


# --- c. data embedded in the page ---------------------------------------------------------------------------------------
ASSIGN = re.compile(r"(?:^|[;\s{(,])(?:window|self|globalThis|var|let|const)?[.\s]*([\w$.\[\]\"'-]{2,80})\s*=\s*(?=[{\[])")
PARSE = re.compile(r"JSON\.parse\(\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')", re.S)
NEXTF = re.compile(r"self\.__next_f\.push\(\s*(\[.*?\])\s*\)\s*;?\s*$", re.S)
JUNKPATH = re.compile(r"(menu|nav(?!i?gator)|locale|i18n|translat|footer|header|breadcrumb|routes?\b|flags?\b|language|countr(y|ies)Codes?|experiment|social|cookie|consent|gdpr|currenc|analytics|tracking|gtm|manifest|"
                      r"breakpoints?|config\b|settings\b|stylesheets?|fonts?\b|assets\b|scripts\b|metaTags|seo\b|\.head\b|buildManifest|polyfill|featureToggle)", re.I)
NOTREAL = re.compile(r"(^|_|[a-z](?=[A-Z]))(id|ids|uuid|guid|key|slug|uri|path|file|type|kind|hash|token|class|css|style|color|icon|order|index|position|width|height)(name|seo)?$", re.I)
_dec = json.JSONDecoder(strict=False)


def _nuxt(a):
    """Nuxt 3 payload: one flat list whose objects point at each other by index"""
    done = {}

    def get(i, depth=0):
        if not isinstance(i, int) or isinstance(i, bool) or i < 0 or i >= len(a) or depth > 40:
            return None
        if i in done:
            return done[i]
        v = a[i]
        if isinstance(v, dict):
            done[i] = o = {}
            for k, x in v.items():
                o[k] = get(x, depth + 1)
            return o
        if isinstance(v, list):
            if len(v) == 2 and isinstance(v[0], str) and v[0] in ("Reactive", "ShallowReactive", "Ref", "ShallowRef", "EmptyRef", "Date"):
                return v[1] if v[0] == "Date" else get(v[1], depth + 1)
            done[i] = o = []
            o.extend(get(x, depth + 1) for x in v)
            return o
        done[i] = v
        return v
    return get(0)


def _astro(v):
    if isinstance(v, list) and len(v) == 2 and v[0] in (0, 1):
        x = v[1]
        return [_astro(i) for i in x] if v[0] == 1 and isinstance(x, list) else {k: _astro(i) for k, i in x.items()} if isinstance(x, dict) else x
    return v


def blobs(page):
    """Every JSON object the page carries -> (where, object)"""
    flight = []
    for n in page.parser.css("script"):
        a = n.attributes
        ty = (a.get("type") or "").lower()
        if a.get("src") and not n.text() or ty == "application/ld+json":
            continue
        s = n.text() or ""
        if len(s) < 60 or len(s) > 12_000_000:
            continue
        if "json" in ty or s.lstrip()[:1] in "{[" and ty not in ("", "text/javascript", "module"):
            o = _loads(_html.unescape(s) if s.lstrip().startswith(("{&quot;", "[&quot;")) else s)
            if o is not None:
                if isinstance(o, list) and "NUXT" in (a.get("id") or "").upper():
                    o = _nuxt(o)
                yield a.get("id") or "script", o
            continue
        if ty and "javascript" not in ty and ty not in ("module", "text/babel"):
            continue
        m = NEXTF.search(s)
        if m:
            x = _loads(m.group(1))
            if isinstance(x, list) and len(x) == 2 and isinstance(x[1], str):
                flight.append(x[1])
            continue
        tries, at = 0, 0
        for m in ASSIGN.finditer(s):
            if m.start() < at or tries > 80:
                continue
            tries += 1
            try:
                o, at = _dec.raw_decode(s, m.end())
            except (ValueError, RecursionError):
                continue
            if isinstance(o, (dict, list)) and o:
                yield m.group(1), o
        for m in list(PARSE.finditer(s))[:20]:
            q = m.group(1)
            try:
                o = json.loads(json.loads(q if q[0] == '"' else '"' + q[1:-1].replace("\\'", "'").replace('"', '\\"').replace('\\\\"', '\\"') + '"', strict=False), strict=False)
            except (ValueError, TypeError):
                continue
            if isinstance(o, (dict, list)):
                yield "JSON.parse", o
    if flight:
        out = []
        for line in "".join(flight).split("\n"):
            m = re.match(r"^[0-9a-f]+:(?:[A-Z]+)?(?=[\[{])", line)
            if m:
                try:
                    out.append(json.loads(line[m.end():], strict=False))
                except ValueError:
                    pass
        if out:
            yield "__next_f", out
    for n in page.nodes:
        for k, v in n.a.items():
            if v and len(v) > 300 and v[:1] in "{[" and k not in ("style", "class", "d", "srcset"):
                o = _loads(v)
                if isinstance(o, dict) and k == "props" and n.tag == "astro-island":
                    o = {a: _astro(b) for a, b in o.items()}
                if isinstance(o, (dict, list)):
                    yield k, o


def embedded(page, main_low):
    """Best lists of similar objects in the page's own data -> [Cand]. A list counts when its names are visible on the page, or when
    the page shows next to nothing without JavaScript and the objects look like real records."""
    out, bare = [], page.main_len < 400
    for where, o in blobs(page):
        for path, ds in json_lists(o):
            labs = [label_of(d) for d in ds[:60]]
            labs = [x.lower()[:60] for x in labs if len(x) > 1]
            if not labs:
                continue
            hit = sum(x in main_low for x in labs) / len(ds[:60])
            keys = Counter(k for d in ds for k in d)
            solid = sum(v >= 0.5 * len(ds) for v in keys.values())
            real = sum(v >= 0.5 * len(ds) and not NOTREAL.search(k) and not isinstance(next(d[k] for d in ds if k in d), (bool, dict, list)) for k, v in keys.items())
            words = sum(len(v) for d in ds[:60] for k, v in d.items() if isinstance(v, str) and not NOTREAL.search(k)) / len(ds[:60])
            if (hit >= 0.25 and hit * len(ds[:60]) >= 3 and len(set(labs)) >= 0.5 * len(labs)) or (bare and real >= 3 and words >= 30 and len(set(labs)) >= 0.7 * len(labs) and not JUNKPATH.search(where + path)):
                out.append((hit * min(len(ds), 200) * min(12, solid), where + path, ds, hit))
    cands = []
    for _, path, ds, hit in sorted(out, key=lambda x: -x[0])[:8]:
        c = objects(ds, "data in the page")
        absolute(c.rows, c.columns, page.url)
        c.recipe = {"path": path}
        if bare and hit < 0.5:
            c.notes.append("the page itself shows this only with JavaScript; the rows come from the data it carries")
            c.cov = -1.0
        cands.append(c)
    return cands
