"""Read one page of a hub (association, tech park, exhibitor list): which companies does it list, which profile pages,
which further list pages, and which outside links look like other hubs. Offline and generic: no rule names a site.

The idea: a member list is a block that repeats. Links that sit in the page frame (menu, footer, cookie bar), or that
do not share their place in the page with many others, are designers, sponsors and tools, not members.
"""
import re
import urllib.parse
from collections import defaultdict
from dataclasses import dataclass, field

from selectolax.lexbor import LexborHTMLParser

from ..bulk.select import website_kind
from ..extract.contacts import name_tokens
from ..fetch.guard import host_of, on_never_list, owner_domain

LISTY = re.compile(r"\bmembers?\b|member[-_ ]?(list|director|compan)|director(y|ies)|\bcompan(y|ies)\b|supplier|exhibitor|tenant|a-z|\bfirms\b|manufacturers\b|find[- _]a\b|who'?s who", re.I)
NOT_LISTY = re.compile(r"join|become|benefit|login|log-in|sign|application|apply|\bfaq|event|news|blog|article|career|job|training|course|webinar|privacy|cookie|terms|contact|"
                       r"award|board|committee|governance|staff|team|code[- ]of|cost|subscription|resource|upgrade|testimonial|spotlight|\bmap\b|portal|download|\.pdf|why[- ]|about[- ]the|of[- ]directors|/directors|"
                       r"magazine|policy|statement|area$|discount|warning|enquir|honorary|brochure|register|survey|scam", re.I)
CATS = re.compile(r"types?|categor|sector|capabilit|product|location|region|count(y|ies)|group|a-z|letter|phase|area|equipment|services?|industr|specialis|/companies/", re.I)
BADPATH = re.compile(r"news|blog|event|article|press|tags?/|jobs?/|career|training|course|knowledge|publication|video|podcast|webinar|download|wp-content|feed|author|policy|login|cookies|search|"
                     r"clickb|banner|advert", re.I)
ASSOC = re.compile(r"\bassociation\b|\bfederation\b|\bconfederation\b|trade (body|association|organi[sz]ation)|\bchamber of\b|\balliance\b|\bguild\b|\bcluster\b|(technology|science|business|it|cyber|info) ?park\b|"
                   r"\bconsortium\b|represent(s|ing) (the|over|more|our|uk|british)|\bmembership organi[sz]ation|exhibitors?\b.{0,30}\b(list|show|expo)|\bindustry body\b", re.I)
HUBWORD = re.compile(r"associat|federation|confederat|institut|chamber|alliance|council|society|cluster|trade body|guild|\bmember|network|forum|consortium|exhibit|directory|\bpark\b", re.I)
MEMBERSHIP = re.compile(r"membership|become a member|join us|join the|member login|members'? area|our members", re.I)
GENERIC = re.compile(r"^(visit|view|go to|open|see)?\s*(our|the|their)?\s*(web ?site|site|home ?page|website link|profile|details?|more|read more|find out more|learn more|more info(rmation)?|view all|click here|here|link|logo|image|"
                     r"company|member|website:?.*|www\..*|https?:.*|full profile|view profile|view company|get in touch|contact|email|enquire.*|\(?opens in.*)?\W*$", re.I)
CREDIT = re.compile(r"(web ?site|web|design(ed)?|site|powered|built|developed|created|marketing|hosted|maintained)\s*(design(ed)?|development|developed)?\s*(&|and)?\s*(design(ed)?|hosting|developed|built|seo)?\s*by\b", re.I)
CLICK = re.compile(r"[?&](?:url|u|link|target|website|redirect|goto|to|dest|destination|site)=((?:https?(?::|%3a)|www\.)[^&]+)", re.I)
FRAME = re.compile(r"(^|[-_ ])(footer|navbar|nav|menu|cookies?|breadcrumbs?|social|copyright|megamenu|offcanvas|site-header)([-_ ]|$)", re.I)
INFRA = set("""xing.com kununu.com crunchbase.com glassdoor.com indeed.com wordpress.org wordpress.com wix.com google.com google.co.uk gstatic.com googletagmanager.com adobe.com apple.com microsoft.com cookieyes.com cookiebot.com onetrust.com iubenda.com
cloudflare.com vimeo.com youtube.com issuu.com calendly.com mailchimp.com list-manage.com hubspot.com zoom.us eventbrite.co.uk eventbrite.com stripe.com paypal.com trustpilot.com w3.org mozilla.org
wa.me whatsapp.com addtoany.com sharethis.com gravatar.com jquery.com bootstrapcdn.com elementor.com shopify.com squarespace.com github.com pinterest.co.uk flickr.com tiktok.com bing.com allaboutcookies.org
aboutcookies.org ico.org.uk wikipedia.org jotform.com typeform.com surveymonkey.com dropbox.com office.com outlook.com sharepoint.com tracemyip.org what3words.com streetmap.co.uk goo.gl bit.ly gov.uk bbc.co.uk
theguardian.com ft.com europa.eu justgiving.com crunchbase.com glassdoor.co.uk glassdoor.com indeed.com indeed.co.uk ebay.co.uk ebay.com amazon.co.uk stackoverflow.com openstreetmap.org""".split())


@dataclass
class Link:
    url: str
    text: str
    alt: str
    frame: bool
    path: str                   # tag path from <body>, the "place in the page"
    node: object = field(repr=False, default=None)
    domain: str = ""
    kind: str = "in"            # in | own (a company-like outside site) | other


@dataclass
class HubPage:
    title: str = ""
    head: str = ""
    companies: list = field(default_factory=list)      # (domain, website, name or None, how)
    profiles: list = field(default_factory=list)       # (url, name)
    lists: list = field(default_factory=list)          # (score, url, text)
    cats: list = field(default_factory=list)           # (url, text)
    pages: list = field(default_factory=list)          # next pages of this same list
    outside: dict = field(default_factory=dict)        # domain -> (url, words) for every company-like outside link
    frame_domains: set = field(default_factory=set)
    listy: bool = False
    hub_score: int = 0
    hub_why: str = ""
    links: list = field(default_factory=list)          # every link as (url, words)

    @property
    def names_members(self):
        """An explicit "member directory" next to membership talk: a trade body, even when its title does not say so."""
        return self.hub_score >= 3 and any(s >= 5 and re.search(r"\bmember", f"{t} {re.sub(r'[-_/.]', ' ', u)}", re.I) for s, u, t in self.lists) and "membership" in self.hub_why


def clean(s):
    return re.sub(r"\s+", " ", (s or "").replace("\ufeff", " ").replace("\u200b", "")).strip()


def canon(url):
    """The address without fragment and tracking words, so one page is not opened twice."""
    u = urllib.parse.urlsplit(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if not re.match(r"utm_|fbclid|gclid|doing_wp_cron|sessionid|phpsessid", k, re.I)]
    return urllib.parse.urlunsplit((u.scheme.lower(), u.netloc.lower(), u.path or "/", urllib.parse.urlencode(q), ""))


def links_of(tree, url):
    b = tree.css_first("base[href]")
    base = urllib.parse.urljoin(url, b.attributes.get("href") or "") if b else url
    own, out = owner_domain(host_of(url)), []
    for a in tree.css("a[href]")[:6000]:
        h = (a.attributes.get("href") or "").strip()
        if not h or h[0] == "#" or re.match(r"(javascript|mailto|tel|sms|data|whatsapp|skype|callto):", h, re.I):
            continue
        try:
            full = urllib.parse.urljoin(base, h)
            m = CLICK.search(full)
            if m:                                                   # clickthru.asp?url=http://member.com : read the address, skip the counter
                t = urllib.parse.unquote(m.group(1))
                t = t if "://" in t else "http://" + t
                if owner_domain(host_of(t)) != own and "." in host_of(t):
                    full = t
            full = full.split("#")[0]
            d = owner_domain(host_of(full))
        except ValueError:
            continue
        if not full.startswith("http") or not d:
            continue
        frame, tags, n = False, [], a.parent
        while n is not None and n.tag not in ("body", "html", "-undef", "-document"):
            tags.append(n.tag)
            ic = f"{n.attributes.get('id') or ''} {n.attributes.get('class') or ''}"
            if n.tag in ("footer", "nav") or (n.tag == "header" and "article" not in tags and "li" not in tags) or FRAME.search(ic):
                frame = True
            n = n.parent
        img = a.css_first("img")
        alt = clean((img.attributes.get("alt") or img.attributes.get("title") or "") if img else "")
        kind = "in" if d == own else ("own" if website_kind(full)[0] == "own" and not on_never_list(full) and d not in INFRA else "other")
        out.append(Link(full[:1000], clean(a.text(separator=" "))[:200], alt[:160] or clean(a.attributes.get("title") or a.attributes.get("aria-label"))[:160], frame, ">".join(reversed(tags)), a, d, kind))
    outside = [x for x in out if x.kind == "own"]
    if len(outside) >= 15 and sum(x.frame for x in outside) > 0.9 * len(outside):      # the whole page sits in something called "menu"
        for x in out:
            x.frame = bool(re.search(r"(^|>)(footer|nav)(>|$)", x.path))
    return out


def _ancestors(node, up=9):
    n = node.parent
    while n is not None and up and n.tag not in ("body", "html", "-undef", "-document"):
        yield n
        n, up = n.parent, up - 1


LAND = re.compile(r"^(united states|usa|united kingdom|uk|england|scotland|wales|ireland|northern ireland|germany|deutschland|france|italy|italia|spain|espa\u00f1a|portugal|netherlands|nederland|belgium|austria|switzerland|poland|polska|"
                  r"\u010desk\u00e1 republika|czech republic|slovakia|hungary|romania|bulgaria|sweden|sverige|norway|norge|denmark|danmark|finland|turkey|russia|china|japan|korea|south korea|india|australia|new zealand|canada|mexico|brazil|brasil|"
                  r"argentina|chile|israel|south africa|singapore|malaysia|thailand|indonesia|vietnam|europe|asia|global|international|worldwide|english|deutsch|fran\u00e7ais|espa\u00f1ol)$", re.I)


def nice_name(s, domain=""):
    """A usable company name, or None. "Visit Website", bare addresses and whole paragraphs are not names."""
    s = clean(re.sub(r"^copyright( ©)?\b|\(opens in.*?\)|\blogo\b|\bimage\b|\bbanner\b|\b\d{2,4} ?x ?\d{2,4}\b|^website:?|^company:?", " ", s or "", flags=re.I)).strip(" -–|:•·,;")
    if not 2 <= len(s) <= 90 or GENERIC.match(s) or not re.search(r"[A-Za-z]{2}", s) or re.fullmatch(r"\S+\.(com|co\.uk|net|org|in|uk|eu|de|png|jpe?g|webp|svg|gif)\S*", s, re.I):
        return None
    if LAND.match(s) or "_" in s or s.startswith(("/", "Follow ")) or re.fullmatch(r"(uk|gb) (&|and) (ireland|roi|eire)", s, re.I) or len(s.split()) > 12 or re.fullmatch(r"[\w-]*\d{3,}[\w-]*", s) or "@" in s:
        return None
    return s


def card_name(link, card):
    if card is not None:
        for sel in ("h1,h2,h3,h4,h5,h6", "[class*=title],[class*=name]", "strong,b"):
            for n in card.css(sel)[:3]:
                s = nice_name(n.text(separator=" "))
                if s:
                    return s
    for s in (link.text, link.alt):
        s = nice_name(s)
        if s:
            return s
    if card is not None:
        for i in card.css("img")[:3]:
            s = nice_name(i.attributes.get("alt"))
            if s:
                return s
        for line in card.text(separator="\n").split("\n")[:12]:
            s = nice_name(line)
            if s and len(s) > 3:
                return s
    return None


def _pattern(url):
    u = urllib.parse.urlsplit(url)
    if u.query:
        return u.path + "?" + ",".join(sorted(k for k, _ in urllib.parse.parse_qsl(u.query, keep_blank_values=True)))
    p = u.path.rstrip("/")
    return p.rsplit("/", 1)[0] + "/*"


def _page_links(L, url):
    """Next pages of the same list: numbers, letters, next, show more."""
    here, out = urllib.parse.urlsplit(canon(url)), {}
    base = re.sub(r"/page/\d+/?$", "", here.path.rstrip("/"))
    for x in L:
        if x.kind != "in":
            continue
        u = urllib.parse.urlsplit(x.url)
        t = x.text.lower().strip()
        m = re.search(r"([?&](?:page|p|pg|paged|pageno|page_no|pagenum|_page|start|offset)=)(\d*)", "?" + u.query)
        if m and not m.group(2):                                      # a "Show More" button whose number is filled in by the page's script
            if re.search(r"more|next|load", t) or "ajax" in u.path.lower():
                out[re.sub(re.escape(m.group(1)[1:]) + r"(?=&|$)", m.group(1)[1:] + "2", x.url, count=1)] = 2
        elif m and (u.path == here.path or re.search(r"more|next|^\d+$|»|›", t)):
            out[x.url] = int(m.group(2))
        elif re.search(r"/page/\d+/?$", u.path) and re.sub(r"/page/\d+/?$", "", u.path.rstrip("/")) == base:
            out[x.url] = int(re.search(r"/page/(\d+)", u.path).group(1))
        elif re.fullmatch(r"[a-z]|0-9|#|a ?- ?z", t) and u.path.startswith(base[:max(4, len(base) - 2)]) and canon(x.url) != urllib.parse.urlunsplit(here):
            out[x.url] = 1
    return [canon(u) for u, _ in sorted(out.items(), key=lambda kv: kv[1])][:60]


def next_page(url):
    """page=3 -> page=4, for lists that never print their last page number."""
    m = re.search(r"([?&](?:page|paged|pg|pageno)=)(\d+)", url)
    return url[:m.start()] + m.group(1) + str(int(m.group(2)) + 1) + url[m.end():] if m else None


def read_hub(html, url, skip=frozenset(), trusted=False):
    """`skip`: outside domains already known to sit in this hub's page frame. `trusted`: we already know this is a hub."""
    t = LexborHTMLParser(html)
    r = HubPage()
    q = lambda s, a=None: clean((t.css_first(s).attributes.get(a) if a else t.css_first(s).text(separator=" ")) if t.css_first(s) else "")  # noqa: E731
    r.title = q("title")[:200]
    r.head = " | ".join(x for x in (r.title, q("h1"), q('meta[property="og:site_name"]', "content"), q('meta[name="description"]', "content")) if x)[:700]
    L = links_of(t, url)
    r.links = [(x.url, x.text or x.alt) for x in L]
    path = urllib.parse.urlsplit(url).path + "?" + urllib.parse.urlsplit(url).query
    r.listy = bool(LISTY.search(re.sub(r"[-_/.]", " ", path)) or LISTY.search(r.title.split("|")[0] + " " + q("h1"))) and not NOT_LISTY.search(path)

    # --- outside companies: links that repeat at the same place in the page ---
    ext = [x for x in L if x.kind == "own"]
    for x in ext:
        w = clean(f"{x.text} {x.alt}")
        up = x.node.parent
        if CREDIT.search(w) or (up is not None and len(up.css("a[href]")) == 1 and CREDIT.search(clean(up.text(separator=" "))[:120])):     # "Site by <a>Maker</a>"
            r.frame_domains.add(x.domain)
            continue
        if x.frame:
            r.frame_domains.add(x.domain)
        old = r.outside.get(x.domain)
        r.outside[x.domain] = (x.url, clean((old[1] + " " if old else "") + w)[:300])
    body = [x for x in ext if not x.frame and x.domain not in skip and not CREDIT.search(f"{x.text} {x.alt}")]
    inner = [x for x in L if x.kind == "in" and not x.frame and not re.search(r"\.(pdf|docx?|xlsx?|jpe?g|png|zip|mp4|svg|webp)($|\?)", x.url, re.I)]
    under_ext, under_in = defaultdict(set), defaultdict(set)
    for x in body:
        for n in _ancestors(x.node, 14):
            under_ext[n.mem_id].add(x.domain)

    # --- profile pages on the hub itself ---
    groups = defaultdict(dict)
    for x in inner:
        if canon(x.url) != canon(url):
            groups[_pattern(x.url)].setdefault(canon(x.url), []).append(x)
    pag = set(_page_links(L, url))
    filters = {}
    prof, page_words = {}, re.sub(r"[-_/.?=&]", " ", path) + " " + r.title.split("|")[0]
    for pat, m in groups.items():
        m = {u: v for u, v in m.items() if u not in pag and not re.search(r"/page/\d+", u)}
        pw = re.sub(r"[-_/.?=&*]", " ", pat)
        member = re.search(r"member|compan|supplier|exhibitor|tenant|profile|director|listing|firm|manufacturer|partner", pw, re.I)
        if len(m) < (3 if member and r.listy else 8) or BADPATH.search(pat) or not (member or (r.listy and LISTY.search(page_words) and pat.count("/") > 1)):
            continue
        if re.search(r"(^|/)membership/\*$", pat) or (urllib.parse.urlsplit(url).path == pat.split("?")[0] and "?" in pat):
            if "?" in pat:                                            # the same page with a filter: a slice of the list, not a company
                filters.update(m)
            continue
        if pat in ("/*",) or (CATS.search(pw) and not member) or NOT_LISTY.search(re.sub(r"director", "", pw)) and not re.search(r"compan|supplier|profile|listing", pw, re.I):
            continue
        if sum(bool(NOT_LISTY.search(u.rsplit("/", 2)[-1] or u)) for u in m) > 0.3 * len(m) and not member:
            continue
        prof.update(m)
    for u, v in prof.items():
        for x in v:
            for n in _ancestors(x.node, 14):
                under_in[n.mem_id].add(u)

    def card(x, inside, want):
        best = None
        for n in _ancestors(x.node, 14):
            if inside[n.mem_id] != {want} or (inside is under_ext and len(under_in[n.mem_id]) > 1) or (inside is under_in and len(under_ext[n.mem_id]) > 1):
                break
            best = n
        return best

    by_path = defaultdict(set)
    for x in body:
        by_path[x.path].add(x.domain)
    need = 3 if r.listy else 8
    good = {p for p, ds in by_path.items() if len(ds) >= need}
    if not good and r.listy and len({x.domain for x in body}) >= 6:              # cards of slightly different shape
        good = set(by_path)
    stems = {p.rsplit(">", 3)[0] for p in good}
    seen, with_site = {}, set()
    for x in body:
        if x.path not in good and x.path.rsplit(">", 3)[0] not in stems:
            continue
        c = card(x, under_ext, x.domain)
        name = card_name(x, c)
        if c is not None:
            with_site |= under_in[c.mem_id]
        if x.domain not in seen or (name and not seen[x.domain][1]):
            seen[x.domain] = (x.url, name, "list link")
    r.companies = [(d, *v) for d, v in seen.items()]
    if len(prof) >= 20 and len(r.companies) < 0.1 * len(prof):                  # three trade-show banners above 556 members
        r.companies, with_site = [], set()
    for u, v in prof.items():
        if u in with_site:
            continue
        name = next((n for n in (nice_name(x.text) for x in v) if n), None) or card_name(v[0], card(v[0], under_in, u))
        r.profiles.append((u, name))

    # --- where the lists are, and more pages of this one ---
    best = {}
    for x in L:
        if x.kind != "in" or re.search(r"\.(pdf|docx?|jpe?g|png|zip)($|\?)", x.url, re.I) or canon(x.url) in prof or canon(x.url) in pag:
            continue
        u, tx = canon(x.url), x.text[:80]
        p = re.sub(r"[-_/.]", " ", urllib.parse.urlsplit(u).path)
        s = 0.0
        for w, k in ((tx, 2.0), (p, 1.5)):
            if LISTY.search(w) and len(w) < 90:
                s += k + (1.5 if re.search(r"director(y|ies)|a-z|member (list|compan)|(our|current|all|full|existing|view all|find a|manufacturing|technical) (members?|compan|supplier)|members? director|exhibitor list|company list|companies$|members$|suppliers$", w.strip(), re.I) else 0)
            if NOT_LISTY.search(re.sub(r"director(y|ies)", "", w)):
                s -= 2.5
        s -= 0.4 * max(0, urllib.parse.urlsplit(u).path.strip("/").count("/") - 1)
        if s >= 1.4 and u != canon(url):
            best[u] = max(best.get(u, (0, "")), (s, tx))
    r.lists = sorted(((s, u, tx) for u, (s, tx) in best.items()), reverse=True)[:12]
    r.pages = _page_links(L, url) if (r.companies or r.profiles or r.listy) else []
    if r.listy:
        r.cats += [(u, v[0].text[:80]) for u, v in filters.items() if u not in pag]
        for pat, m in groups.items():
            if len(m) >= 5 and CATS.search(pat) and not BADPATH.search(pat) and not (set(m) & set(prof)):
                r.cats += [(u, v[0].text[:80]) for u, v in m.items() if u not in pag and not NOT_LISTY.search(urllib.parse.urlsplit(u).path)][:80]

    # --- is this a hub at all? ---
    why = []
    if ASSOC.search(r.head):
        why.append((2, "calls itself " + ASSOC.search(r.head).group(0).lower()))
    if r.lists and r.lists[0][0] >= 2:
        why.append((2, f"has a list page ({r.lists[0][2] or r.lists[0][1]})"))
    if any(MEMBERSHIP.search(x.text) for x in L):
        why.append((1, "offers membership"))
    if len(r.companies) >= 12 or len(r.profiles) >= 12:
        why.append((2, f"lists {max(len(r.companies), len(r.profiles))} companies on this page"))
    r.hub_score, r.hub_why = sum(a for a, _ in why), "; ".join(b for _, b in why)
    return r


def read_profile(html, url, name=None, skip=frozenset()):
    """A member's page on the hub -> (domain, website, name) of the member's own site, or None."""
    t = LexborHTMLParser(html)
    L = [x for x in links_of(t, url) if x.kind == "own" and x.domain not in skip and not CREDIT.search(f"{x.text} {x.alt}")]
    h1 = t.css_first("h1") or t.css_first("h2")
    name = nice_name(name) or nice_name(h1.text(separator=" ") if h1 else "")
    toks = name_tokens(name) if name else []
    best = None
    for i, x in enumerate(L):
        lab = re.sub(r"\W", "", x.domain.split(".")[0])
        near = clean(x.node.parent.text(separator=" "))[:80] if x.node.parent is not None else ""
        s = (3 if toks and any(len(k) > 2 and k in lab for k in toks) or lab and lab in "".join(toks) else 0) + \
            (2 if re.search(r"web ?site|www\.|https?://|\.co\.uk|\.com", f"{x.text} {x.alt} {near}", re.I) else 0) - (3 if x.frame else 0) - i * 0.01
        if best is None or s > best[0]:
            best = (s, x)
    if best is None or best[0] < 1.5 and len({x.domain for x in L if not x.frame}) != 1:
        return None
    if best[1].frame and best[0] < 1.5:
        return None
    return best[1].domain, best[1].url, name
