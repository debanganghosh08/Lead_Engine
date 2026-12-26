"""A light copy of the page tree. Every element gets `cid`: the id of its place in the layout (same parent place, same tag,
similar classes). Two elements with one cid are "the same thing again", which is what tables, cards and listings are made of."""
import re

from selectolax.lexbor import LexborHTMLParser

from ..fetch.guard import host_of, site_of

SKIP = {"script", "style", "template", "svg", "iframe", "object", "canvas", "head", "link", "meta", "math", "noscript", "audio", "video", "select", "option", "textarea"}
INLINE = {"b", "strong", "i", "em", "u", "font", "sup", "sub", "mark", "small", "abbr", "code", "tt", "ins", "s", "strike", "wbr", "q", "cite", "kbd", "big", "bdi", "label"}
STATE = re.compile(r"^(odd|even|first|last|active|current|selected|open|closed?|show|shown|hide|hidden|featured|sticky|new|in-?stock|instock|out-?of-?stock|outofstock|on-?sale|"
                   r"sale|alt|alternate|clearfix|highlight(ed)?|is-\w+|has-\w+|js-\w+|lazy\w*|loaded|visible|collapsed?|expanded|disabled|enabled|row-?(odd|even)|wow|animated|"
                   r"fade\w*|status-\w+|(category|tag|post|page|item|menu-item|node|product_cat|product_tag|pa|term|nth)-.+)$|\d{3,}|[-_]\d+$|^\d+$", re.I)
BOILER = re.compile(r"(?:^|[\s_-])(footer|foot|cookies?|consent|gdpr|onetrust|sharedaddy|modal|popup|newsletter|subscribe|topbar|top-bar|offcanvas|off-canvas|skip-link|toolbar|"
                    r"advert|ads|login|signin|search-?form|filters?|facets?|refine)(?:[\s_-]|$)", re.I)
COOKIE = re.compile(r"(?:^|[\s_-])(cookies?|gdpr|onetrust|cookie-?(notice|consent|banner|law)\w*|cmplz|cky|cookieyes|cookiebot|cybotcookiebot\w*|borlabs\w*|iubenda|complianz|didomi|usercentrics|osano|termly)(?:[\s_-]|$)", re.I)
LINKY = re.compile(r"(?:^|[\s_-])(nav|navbar|navigation|navs|menu|submenu|megamenu|breadcrumbs?|pagination|pager|social|socials|share|sharing|tagcloud|tag-cloud|lang|language)(?:[\s_-]|$)", re.I)
REVIEWS = re.compile(r"(?:^|[\s_-])(ti-widget|trustindex|grw|rplg|wp-google-reviews?|google-reviews?|sk-ww-google\S*|elfsight-app\S*)(?:[\s_-]|$)", re.I)      # what a review service puts on every page
OFFSCREEN = re.compile(r"(?:left|top|right|text-indent)\s*:\s*-\d{4,}px|(?:left|top)\s*:\s*-\d{3,}(?:em|rem|vw)", re.I)      # text no visitor sees: advertising links put in by intruders
TOP = re.compile(r"(?:^|[\s_-])(\w*nav(?:igation|bar)?|\w*menu\w*|header|site-?header|masthead)(?:[\s_-]|$)", re.I)
SIDE = re.compile(r"(?:^|\s)widgets?(?:_\S+|-area\S*)?(?=\s|$)|(?:^|[\s_-])(sidebar|side-bar|aside|related|recommend(?:ed|ations?)|upsells?|cross-?sells?|promo|trending|most-?read|popular|recent-posts|also-?like|"
                  r"recently-viewed|testimonials?|trustindex)(?:[\s_-]|$)", re.I)
MENU = re.compile(r"^(home( ?page)?|about( us)?|who we are|contact( us)?|news( (&|and) events)?|latest news|events|membership|gallery|faqs?|careers|jobs|vacancies|blog|privacy( policy)?|cookies?( policy)?|"
                  r"site ?map|useful links|accessibility( statement)?|privacy (statement|notice)|terms( (&|and) conditions| of use)?|disclaimer|legal|cookies? (statement|notice|settings)|links|my account|log ?in|sign in|register|search|resources|shop|store|services|products|publications|our (team|people|work|services))$", re.I)
FOOT = re.compile(r"(?:^|\s)(?:(?:site|main|page|global)[-_]?)?footer(?:\s|$)", re.I)
DROP = re.compile(r"(?:^|[\s_-])drop-?(?:down|content|menu)\w*(?:[\s_-]|$)", re.I)
BIGMENU = re.compile(r"(?:^|[\s_-])(mega-?(?:sub-?)?menu|nav-?menu|navbar-nav|(?:main|primary|header|site|top|mobile)-?(?:nav|menu))(?:[\s_-]|$)", re.I)
ADDRESS = re.compile(r"(?:https?://(?:www\.)?|www\.)((?:[a-z0-9-]+\.)+[a-z]{2,15})(?:[/?]\S*)?", re.I)
WS = re.compile(r"[\s\u200b\u200c\u200d\ufeff\u00ad]+")


def uncloak(h):
    """Cloudflare writes mail addresses as hex and lets the browser put them back; the visitor sees the address"""
    try:
        b = bytes.fromhex(h)
        s = bytes(x ^ b[0] for x in b[1:]).decode()
        return s if "@" in s else ""
    except (ValueError, IndexError):
        return ""


def clean(s):
    return WS.sub(" ", s).strip() if s else ""


class N:
    __slots__ = ("tag", "a", "kids", "up", "cid", "cls", "tlen", "llen", "reg", "pos", "end", "depth")

    def __init__(self, tag, a, up):
        self.tag, self.a, self.up, self.kids = tag, a, up, []
        self.cid = self.pos = self.end = self.tlen = self.llen = 0
        self.reg, self.depth, self.cls = 1.0, up.depth + 1 if up else 0, frozenset()

    def els(self):
        return [k for k in self.kids if not isinstance(k, str)]

    def iter(self):
        """All elements below and including this one, in page order."""
        st = [self]
        while st:
            n = st.pop()
            yield n
            st.extend(k for k in reversed(n.kids) if not isinstance(k, str))

    def text(self, limit=100_000):
        out, st, size = [], [self], 0
        while st:
            n = st.pop()
            if isinstance(n, str):
                out.append(n)
                size += len(n)
                if size > limit:
                    break
                continue
            if n.tag == "br":
                out.append("\n")
                continue
            sep = n.tag not in INLINE and n.tag != "a"
            if sep:
                out.append(" ")
                st.append(" ")
            st.extend(reversed(n.kids))
        return clean("".join(out))

    def find(self, *tags):
        return [n for n in self.iter() if n.tag in tags]

    def ups(self):
        n = self.up
        while n:
            yield n
            n = n.up

    def __repr__(self):
        return f"<{self.tag} {self.a.get('class') or ''} cid={self.cid} t={self.tlen}>"


class Page:
    """tree + the numbers every step needs"""

    def __init__(self, html, url=""):
        self.url, self.html = url, html
        self.parser = LexborHTMLParser(html or "<body></body>")
        self.root = self._build(False)
        if self.root.tlen < 300 and "<noscript" in html.lower():
            r = self._build(True)
            if r.tlen > 600:
                self.root = r
        self._regions()
        self._layout()
        b = self.parser.css_first("base[href]")
        self.base = b.attributes.get("href") if b else None

    def _build(self, noscript):
        body = self.parser.body
        root = N("body", dict(body.attributes) if body else {}, None)
        if not body:
            self.nodes = [root]
            return root
        st, count = [(body, root)], 0
        while st:
            src, dst = st.pop()
            c = src.first_child
            while c is not None:
                tag = c.tag
                if tag == "-text":
                    s = c.text_content
                    if s and not s.isspace():
                        dst.kids.append(s)
                    elif s and dst.kids and isinstance(dst.kids[-1], N):
                        dst.kids.append(" ")
                elif tag and "style" in c.attributes and OFFSCREEN.search(c.attributes["style"] or ""):
                    pass
                elif tag and tag[0] not in "-!_" and (tag not in SKIP or (noscript and tag == "noscript")):
                    k = N(tag, {a: (v or "") for a, v in c.attributes.items()}, dst)
                    dst.kids.append(k)
                    count += 1
                    if "/cdn-cgi/l/email-protection#" in k.a.get("href", ""):
                        k.a["href"] = "mailto:" + uncloak(k.a["href"].split("#", 1)[1].split("?")[0])
                    if k.a.get("data-cfemail"):
                        k.kids.append(uncloak(k.a["data-cfemail"]))          # instead of "[email protected]"
                    elif count < 200_000 and k.depth < 250:
                        st.append((c, k))
                c = c.next
        order = list(root.iter())
        for i, n in enumerate(order):
            n.pos = i
        for n in reversed(order):                                           # children come after parents, so reversed = bottom up
            t = l = 0
            end = n.pos
            for k in n.kids:
                if isinstance(k, str):
                    t += len(k.strip())
                else:
                    t += k.tlen
                    l += k.llen
                    end = max(end, k.end)
            n.tlen, n.llen, n.end = t, (t if n.tag == "a" else l), end
        self.nodes = order
        home = site_of(host_of(self.url or ""))
        for n in order:                                                     # the page shows "www.acme.com" and links somewhere else: what is shown is what is meant
            if n.tag == "a" and 8 < n.tlen < 200 and n.a.get("href", "").startswith("http"):
                t = n.text().strip()
                m = ADDRESS.fullmatch(t)
                if m and "..." not in t and "\u2026" not in t and site_of(host_of(n.a["href"])) not in (home, site_of(m.group(1).lower())):
                    n.a["href"] = t if t.lower().startswith("http") else "https://" + t
        return root

    def _regions(self, by_class=True):
        """reg: 1 = the page itself, 0.35 = beside it (sidebar, related), 0.1 = around it (menus, footer, pop-ups, cookie notice)"""
        total = max(1, self.root.tlen)
        h1 = next((n for n in self.nodes if n.tag == "h1" and n.tlen), None)
        reviews = re.search(r"review|testimonial|feedback", self.url + (h1.text() if h1 else ""), re.I)
        for n in self.nodes:
            p = n.up
            r = p.reg if p else 1.0
            if n.llen > 0.65 * n.tlen > 0 and n.tag not in ("body", "main", "article", "a", "li", "ul", "h2", "h3"):
                if n.tlen >= 0.6 * total and (n.tag == "nav" or n.a.get("role", "").lower() in ("navigation", "menu")) and n.llen > 0.8 * n.tlen:
                    r = min(r, 0.1)                                          # an app page without its scripts: the menu is all there is to see
                elif h1 and n.end < h1.pos and n.tlen > 200 and (n.tag in ("nav", "header") or TOP.search(f"{n.a.get('class', '')} {n.a.get('id', '')}")):
                    r = min(r, 0.1)                                          # a big menu above the heading, on a page with little text of its own
            if (n.tag == "footer" or n.tag in ("div", "section") and FOOT.search(f"{n.a.get('class', '')} {n.a.get('id', '')}") and n.tlen < 0.9 * total) and not any(u.tag in ("article", "li") for u in n.ups()):
                r = min(r, 0.1)                                              # also when an app has nothing else to show without its scripts
            if n.tag not in ("body", "main", "article") and COOKIE.search(f"{n.a.get('class', '')} {n.a.get('id', '')}"):
                r = min(r, 0.1)
            if not reviews and n.tag not in ("body", "main", "article") and REVIEWS.search(f"{n.a.get('class', '')} {n.a.get('id', '')}"):
                r = min(r, 0.1)
            if n.llen > 0.75 * n.tlen > 0 and n.tag != "a" and DROP.search(n.a.get("class", "")):
                r = min(r, 0.1)
            if n.tag in ("ul", "nav") and BIGMENU.search(f"{n.a.get('class', '')} {n.a.get('id', '')}"):
                r = min(r, 0.1)                                              # with pictures and texts in it a drop-down menu can be most of the page
            if n.tlen < 0.6 * total:                                        # a wrapper called "has-sidebar" is not a sidebar
                name = f"{n.a.get('class', '')} {n.a.get('id', '')}"
                role = n.a.get("role", "").lower()
                in_item = r == 1.0 and any(u.tag in ("article", "li", "main", "tr") for u in n.ups()) if n.tag == "header" else False
                if n.tag in ("nav", "footer") and not (n.tag == "footer" and any(u.tag in ("article", "li") for u in n.ups())) or (n.tag == "header" and not in_item) or \
                        role in ("navigation", "banner", "contentinfo", "menu", "menubar", "search", "dialog") or n.tag == "dialog" or \
                        COOKIE.search(name) or (by_class and n.tag not in ("a", "li", "h1", "h2", "h3", "tr", "td", "p", "body") and len(name) > 1 and (BOILER.search(name) or
                                                                            (LINKY.search(name) and (n.tlen < 300 or n.llen > 0.75 * n.tlen)))):
                    r = min(r, 0.1)
                elif n.tag == "aside" or role == "complementary" or (by_class and n.tag not in ("a", "li", "tr", "td", "body") and SIDE.search(re.sub(r"\b(with|has|no)-\S+", " ", name))):
                    r = min(r, 0.35)
            n.reg = r
        self._menus()
        self.main_len = sum(len(k.strip()) for n in self.nodes if n.reg >= 0.5 for k in n.kids if isinstance(k, str))
        if by_class:                                                        # a theme that calls half the page "widget" or "popup": then names say nothing
            kept = self.main_len
            regs = [n.reg for n in self.nodes]
            if kept < 0.35 * total:
                self._regions(False)
                if kept >= 0.35 * self.main_len:
                    for n, r in zip(self.nodes, regs):
                        n.reg = r
                    self.main_len = kept

    def _menus(self):
        """A menu without a name: a block of links in which Home, About us, Contact, News ... turn up"""
        if re.search(r"site-?map|links", self.url, re.I):
            return
        links, hits = {}, {}
        for n in reversed(self.nodes):
            i = id(n)
            if n.tag == "a" and n.tlen:
                links[i], hits[i] = links.get(i, 0) + 1, hits.get(i, 0) + (n.tlen < 30 and bool(MENU.match(n.text())))
            if n.up is not None and links.get(i):
                u = id(n.up)
                links[u], hits[u] = links.get(u, 0) + links[i], hits.get(u, 0) + hits[i]

        def menu(n):
            h, a = hits.get(id(n), 0), links.get(id(n), 0)
            return h >= 3 and a >= 4 and h >= 0.04 * a and n.tag not in ("body", "main", "article", "a") and n.llen > 0.8 * n.tlen and n.tlen < 40 * a

        for n in self.nodes:
            if n.up is not None and n.up.reg <= 0.1 and n.reg > 0.1:
                n.reg = 0.1
            elif n.reg > 0.1 and menu(n):                                    # the smallest block that holds the menu: a wrapper around menu, logos and footer is the page
                ks = n.els()
                if max((hits.get(id(k), 0) for k in ks), default=0) < 0.75 * hits[id(n)] and sum(menu(k) and k.tag not in ("li", "ul") for k in ks) < 2:
                    n.reg = 0.1

    def _layout(self):
        stems = {}
        for c in {c for n in self.nodes for c in n.a.get("class", "").split()}:
            m = re.fullmatch(r"(.*[a-zA-Z])(\d+)", c)
            if m:
                stems.setdefault(m.group(1), set()).add(c)
        count = {c for s in stems.values() if len(s) >= 4 for c in s}        # eq1, eq2, eq3 ... only number the boxes
        for n in self.nodes:
            n.cls = frozenset(c for c in n.a.get("class", "").split() if c not in count and not STATE.search(c)) if n.a.get("class") else frozenset()
        self.root.cid = 0
        nxt, level = 1, [self.root]
        self.info = {0: (None, "body", frozenset())}                        # cid -> (parent cid, tag, shared classes)
        while level:
            groups, below = {}, []
            for p in level:
                for k in p.kids:
                    if not isinstance(k, str):
                        below.append(k)
                        groups.setdefault((p.cid, k.tag), {}).setdefault(k.cls, []).append(k)
            for (pc, tag), by in groups.items():
                clusters = []
                for cs, ms in sorted(by.items(), key=lambda x: (-len(x[1]), sorted(x[0]))):
                    for c in clusters:
                        rep = c[0]
                        inter = rep & cs
                        if rep == cs or (inter and len(inter) / len(rep | cs) >= 0.5) or \
                                (len(ms) <= 0.25 * len(c[1]) and (not rep or inter) and _alike(ms[0], c[1][0])):
                            c[0] = inter
                            c[1].extend(ms)
                            break
                    else:
                        clusters.append([cs, list(ms)])
                for rep, ms in clusters:
                    self.info[nxt] = (pc, tag, rep)
                    for m in ms:
                        m.cid = nxt
                    nxt += 1
            level = below
        self.by_cid = {}
        for n in self.nodes:
            self.by_cid.setdefault(n.cid, []).append(n)

    def main_text(self):
        return clean(" ".join(k for n in self.nodes if n.reg >= 0.5 for k in n.kids if isinstance(k, str)))

    def by_tag(self, tag):
        if not hasattr(self, "_tags"):
            self._tags = {}
            for n in self.nodes:
                self._tags.setdefault(n.tag, []).append(n)
        return self._tags.get(tag, [])

    def css(self, cid):
        """A selector for one place in the layout: up to four steps, classes that are safe in CSS only."""
        parts = []
        while cid and len(parts) < 4:
            pc, tag, cls = self.info[cid]
            parts.append(tag + "".join("." + c for c in sorted(cls) if re.fullmatch(r"-?[A-Za-z_][\w-]*", c))[:160])
            if cls and len(parts) >= 2:
                break
            cid = pc
        return " > ".join(reversed(parts))

    def heading_before(self, pos, skip_inside=None):
        """The closest heading above a position: used as `section` for grouped lists and tables."""
        if not hasattr(self, "_heads"):
            self._heads = [n for n in self.nodes if n.tag in ("h1", "h2", "h3", "h4", "h5", "h6", "caption", "legend", "summary") and n.reg >= 0.35 and n.tlen]
        best = None
        for h in self._heads:
            if h.pos >= pos:
                break
            best = h
        return best


def _alike(a, b):
    x, y = {(k.tag) for k in a.els()}, {(k.tag) for k in b.els()}
    return not (x | y) or len(x & y) / len(x | y) >= 0.6
