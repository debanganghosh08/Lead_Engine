"""Does this company fit the niche and the place? Judged from its own site first, from the hub's topic second.

`match/score.py` scores companies that came with an open-data category and city. A company found on a hub has neither, so
it is scored here from what its own pages say. Same idea: plain points, each with a reason a person can read.
"""
import re
import zlib
from dataclasses import dataclass

from selectolax.lexbor import LexborHTMLParser

from ..bulk.select import ALIASES, NICHES, niche_rules
from ..extract.contacts import FREEMAIL, name_tokens
from ..extract.enrich import build
from ..fetch.client import decode
from ..fetch.guard import host_of, owner_domain
from .hubread import ASSOC, clean, nice_name

# niche words people type -> (terms that prove it on a site, how many different ones the page text must show)
TERMS = {
    r"engineer|manufactur|industrial|machin|fabricat|toolmak": (
        ["manufactur", "engineer", "machin(ing|ery|e tool)", "precision", "fabricat", "tooling|toolmak", "hydraulic", "pneumatic", r"valves?\b", r"pumps?\b", "compressor|compressed air", "automation",
         "conveyor|conveying", "robot", r"weld(ing|ed)", "casting|foundry", "forging|forged", "injection mould|moulding|molding", "sheet metal|metalwork|metal press", "steel|alumini?um|stainless", "bearings?",
         "fasteners?", "gearbox|gears", "sensors?|instrumentation|transducer", "control (panel|system)s?", "switchgear|electric motors?|transformers?", r"cnc|turned parts|milling", "components?",
         "packaging machin|filling machin|labelling machin", "boilers?|burners?", "filtration|filters?", "hoses?", "seals?|gaskets?", "actuators?", "calibration|metrology", "polymer|plastics", "extrusion",
         "coating|plating|heat treatment", "oem", "iso ?9001", "production line|processing equipment|bulk handling", "agricultural machinery|tractors?"], 4),
    r"software|\bit\b|saas|\bapps?\b|technology|web dev": (
        ["software", "app development|mobile apps?", "web development", "cloud", "saas", "erp|crm", "devops", "machine learning|artificial intelligence", "it services|it solutions|it consult", "cyber ?security",
         "data analytics", "ui/ux|ux design", "qa testing|software testing", "digital transformation", "api\\b", "platform", "product engineering", "outsourc"], 4),
}
NOT_IT = re.compile(r"\binsurance\b|insurance broker|solicitors|law firm|chartered accountant|accountancy|recruitment (agency|consult|special)|\brecruiters?\b|staffing|\bbank(ing)?\b|asset finance|venture capital|"
                    r"\bmagazine\b|\bnews(paper)?\b|publisher|public relations|marketing agency|digital agency|web design|\buniversity\b|\bcollege\b|training provider|\bcharity\b|\bcouncil\b|\bmuseum\b|event organi[sz]er|\btax (credits?|relief|advis\w+)|certification (scheme|body)", re.I)


@dataclass(frozen=True)
class Place:
    region: str                 # phone region, ISO country code
    label: str
    names: tuple                # words that prove it; for a country: its names
    local: bool                 # narrower than a country


AREAS = """AB AL BA BB BD BH BL BN BR BS BT B CA CB CF CH CM CO CR CT CV CW DA DD DE DG DH DL DN DT DY EC EH EN EX E FK FY GL GU GY G HA HD HG HP HR HS HU HX IG IM IP IV JE KA KT KW KY LA LD LE LL LN LS LU L ME MK ML M
NE NG NN NP NR NW N OL OX PA PE PH PL PO PR RG RH RM SA SE SG SK SL SM SN SO SP SR SS ST SW SY S TA TD TF TN TQ TR TS TW UB WA WC WD WF WN WR WS WV W YO ZE"""       # the real postcode areas: BP802AR is a machine, not a place
GB_PC = re.compile(rf"\b((?:{'|'.join(AREAS.split())})\d[\dA-HJKMNPR-Y]?\s{{0,2}}\d[ABD-HJLNP-UW-Z]{{2}})\b")
IN_PC = re.compile(r"(?<![\d+-])([1-8]\d{2}\s?\d{3})(?![\d-])")
COUNTRY = {"GB": (("united kingdom", "uk", "u.k.", "great britain", "britain", "england", "scotland", "wales", "northern ireland"), GB_PC, (".uk",)),
           "IN": (("india", "bharat"), IN_PC, (".in",)), "IE": (("ireland",), re.compile(r"\b[A-Z]\d[\dW]\s?[A-Z0-9]{4}\b"), (".ie",)),
           "DE": (("germany", "deutschland"), re.compile(r"\bD?-?\d{5}\b"), (".de",)), "US": (("united states", "usa", "u.s.a."), re.compile(r"\b[A-Z]{2} \d{5}(-\d{4})?\b"), (".us",)),
           "AU": (("australia",), re.compile(r"\b(NSW|VIC|QLD|WA|SA|TAS|ACT|NT) \d{4}\b"), (".au",)), "AE": (("united arab emirates", "uae", "dubai", "abu dhabi"), None, (".ae",)),
           "SG": (("singapore",), re.compile(r"singapore \d{6}", re.I), (".sg",)), "CA": (("canada",), re.compile(r"\b[A-Z]\d[A-Z] \d[A-Z]\d\b"), (".ca",))}
STATES = {"kerala": ("IN", ("kerala", "kochi", "cochin", "ernakulam", "thiruvananthapuram", "trivandrum", "kozhikode", "calicut", "thrissur", "kakkanad", "technopark", "infopark"))}


def place_of(text, seed_host=""):
    t = (text or "").lower().strip()
    for cc, (names, _, tlds) in COUNTRY.items():
        if t in names:
            return Place(cc, text, names, False)
    if t in STATES:
        return Place(STATES[t][0], text, STATES[t][1], True)
    if not t:
        cc = next((c for c, (_, _, tl) in COUNTRY.items() if seed_host.endswith(tl)), "IN")
        return Place(cc, "", COUNTRY[cc][0], False)
    parts = [p.strip() for p in t.split(",")]                         # "Leeds, UK"
    cc = next((c for p in parts for c, (n, _, _) in COUNTRY.items() if p in n), None) or next((c for c, (_, _, tl) in COUNTRY.items() if seed_host.endswith(tl)), "IN")
    return Place(cc, text, tuple(ALIASES.get(parts[0], [parts[0]])), True)


def niche_terms(niche):
    """(compiled terms, how many different ones the page text must show, how it was understood)."""
    n = (niche or "").lower().strip()
    if not n:
        return [], 0, "no niche given: every company counts"
    for rx, (terms, need) in TERMS.items():
        if re.search(rx, n):
            return [re.compile(r"\b(?:" + x + ")", re.I) for x in terms], need, "word list for " + n
    _, name_rx, how = niche_rules(n)
    words = [w for w in re.findall(r"[a-z]{4,}", n)]
    return [re.compile(name_rx, re.I)] + [re.compile(r"\b" + re.escape(w[:-1] if w.endswith("s") else w), re.I) for w in words], 1, how


def on_topic(heads, text, terms):
    """Is a hub about this niche? A niche word in its headline, or two different ones in its text. None = too little text to say.
    Measured on 47 hubs of a real run: every engineering body passes, every cattle-breeders' society fails."""
    if not terms:
        return True
    head = " ".join(heads.values())
    if any(x.search(head) for x in terms):
        return True
    if len(text) < 300:
        return None
    return sum(1 for x in terms if x.search(text)) >= 2 or len(terms) <= 3 and sum(len(x.findall(text)) for x in terms) >= 2


def page_text(body, ctype):
    t = LexborHTMLParser(decode(zlib.decompress(body), ctype or ""))
    h = {k: clean(n.text(separator=" ")) if n else "" for k, n in (("title", t.css_first("title")), ("h1", t.css_first("h1")))}
    for k, s in (("site_name", 'meta[property="og:site_name"]'), ("desc", 'meta[name="description"]')):
        n = t.css_first(s)
        h[k] = clean(n.attributes.get("content")) if n else ""
    t.strip_tags(["script", "style", "noscript", "svg", "template", "iframe"])
    text = re.sub(r"[ \t\xa0\u200b]+", " ", t.body.text(separator="\n") if t.body else "")
    return h, re.sub(r"\s*\n\s*", "\n", text).strip()


SPLIT = r"\s[|–—:-]\s|[|»]"


def own_name(heads, text, domain):
    """The name a site gives itself, only when it agrees with its own address. Used when the hub showed no name."""
    lab = re.sub(r"\W", "", domain.split(".")[0])
    m = re.search(r"(?:©|\(c\)|copyright)\s*(?:19|20)?\d{0,2}\s*[-–]?\s*(?:20\d\d)?\s*([A-Z][^\n|.©]{2,60}?(?:Ltd|Limited|PLC|plc|LLP|Pvt\.? Ltd)?)(?:[.|\n]| all rights|$)", text)
    cand = [p for h in heads for p in re.split(SPLIT, h["site_name"])] + ([m.group(1)] if m else []) + [p for h in heads for k in ("title", "h1") for p in re.split(SPLIT, h[k])]
    for c in cand:
        c = nice_name(re.sub(r"^\W*(19|20)\d\d\s*[-–]?\s*|^(contact|about|welcome to|discover|home)\s+(us\b)?|\s*[-–|,.]?\s*all rights reserved.*$", "", c or "", flags=re.I))
        if not c or len(c) > 60 or len(c.split()) > 6 and not re.search(r"\b(ltd|limited|plc|llp|gmbh|inc)\b", c, re.I):      # longer than that is a slogan
            continue
        joined, toks = re.sub(r"\W", "", c.lower()), name_tokens(c)
        initials = "".join(w[0] for w in re.findall(r"[a-z0-9]+", c.lower()))
        if (len(lab) >= 3 and (lab in joined or joined in lab and len(joined) >= 4)) or any(len(t) >= 4 and t in lab for t in toks) or (len(lab) >= 3 and initials.startswith(lab)):
            return c
    return None


_STREET = re.compile(r"\b(unit|suite|house|works|mill|park|road|rd|street|st|lane|way|avenue|ave|drive|close|court|place|estate|centre|building|farm|yard|square|crescent|hill)\b", re.I)
LEGAL = re.compile(r"\b([A-Z][\w&'-]*(?: (?:[A-Z&(][\w&')-]*|and|of|the)){0,6},? (?:Ltd|Limited|PLC|plc|LLP))\b")


def _like(name, *domains):
    """Does a name have anything to do with a web address?"""
    toks = [t for t in name_tokens(name) if len(t) >= 3]
    initials = "".join(w[0] for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in ("ltd", "limited", "plc", "llp", "uk", "the", "gb"))
    return any(any(t in d for t in toks) or len(initials) >= 2 and d.startswith(initials) or len(initials) >= 4 and d.startswith(initials[:3]) for d in (re.sub(r"^the-?|\W", "", x.split(".")[0].lower()) for x in domains))


_ADDR = re.compile(r"\b(unit|suite|floor|house|works|mill|park|road|rd|street|st|lane|ln|way|avenue|ave|drive|close|court|place|estate|est|centre|building|block|farm|yard|square|crescent|hill|ltd|limited|plc|llp|"
                   r"pvt|nagar|marg|plot|sector|phase|tower|complex|p\.?o\.? box)\b|\b(?!(?:19|20)\d\d\b)\d{1,4}[a-z]?\b(?! ?%)", re.I)


def address_near(text, rx, names=()):
    """The published address: the line with the postcode and the short lines just above it. Nothing is completed."""
    for m in rx.finditer(text):
        if names is not None and rx is IN_PC and not re.search(r"[a-z]", text[max(0, m.start() - 30):m.start()], re.I):
            continue
        lines = text[max(0, m.start() - 260):m.end()].split("\n")
        keep = [lines[-1].strip()]
        for x in reversed(lines[:-1]):
            x = x.strip()
            if len(" ".join(keep)) > 110 or len(x) > 70 or re.search(r"@|www\.|https?:|tel\b|phone|fax|email|menu|cookie|copyright|©|contact|\bcall\b|registered (in|no)|vat\b", x, re.I) or not x:
                break
            keep.append(x)
        keep = [x for x in reversed(keep) if not re.fullmatch(r"(our |head |registered |uk )*(address|office|details)?\W*", x, re.I)]
        keep = [x for x in keep if not re.search(r"\b\d{1,2}([:.]\d\d)? ?[ap]\.?m\b|\b(mon|tues?|wed|thurs?|fri|satur|sun)(day)?s?\b ?(-|to|:)|\bopen(ing)? (hours|times)|monday", x, re.I)] or keep
        keep = [re.sub(r"^(©|\(c\)|copyright)?\s*(19|20)\d\d\b\s*", "", x) for x in keep if not re.fullmatch(r"submit|\d+ ?\+ ?\d+( ?=)?|all rights reserved\.?", x, re.I)] or keep
        keep = [x for x in keep if not re.fullmatch(r"(t|p|m|dd)?[\s.:]*[+(]?\d[\d\s().+-]{7,}", x, re.I)] or keep
        while len(keep) > 1 and not _ADDR.search(keep[0]):                  # menu words and headlines that happened to stand above it
            keep.pop(0)
        a = re.sub(r"\s*,\s*(,\s*)*", ", ", ", ".join(keep)).strip(" ,.")
        if rx is GB_PC and not re.search(r"\s", m.group(1)) and not _STREET.search(a):      # S690QL is a steel grade, EX151AJ below a street is a postcode
            continue
        a = re.sub(r"^(registered in|company (no|number|reg))[^:,]{0,60}[:,] *|^(head |registered |uk )?(office|address) ?[:–-] *", "", a, flags=re.I)
        return a[-220:], re.sub(r"\s+", " ", m.group(1) if m.groups() else m.group(0))
    return None, None


REG = re.compile(r"(?:compan(?:y|ies)|registered|registration|incorporated|reg)[^\n]{0,60}?(?:no|number|num|nr|england|wales)\b[^\n\d]{0,30}?\b((?:SC|NI|OC)?\d{6,8})\b", re.I)


def judge(rec, heads, text, niche, place, topic, terms=None):
    """Adds score, why, level (L3 when it fits), address, registry number. `rec` is an extract/enrich.py record."""
    rx, need, _ = terms or niche_terms(niche)
    home = heads[0] if heads else {"title": "", "h1": "", "site_name": "", "desc": ""}
    head = " ".join([rec.get("name") or "", *(h[k] for h in heads[:1] for k in ("title", "h1", "site_name", "desc"))])
    pts, why = 0, []
    low = text[:150_000]
    hit_head, hit_body = sorted({m.group(0).lower() for r in rx for m in [r.search(head)] if m}), sorted({m.group(0).lower() for r in rx for m in [r.search(low)] if m})
    own_niche = 0
    if not rx:
        own_niche, pts = 30, 30
    else:
        if hit_head:
            own_niche += 30
            why.append("name or home page heading says " + ", ".join(hit_head[:3]))
        if len(hit_body) >= need:
            own_niche += 15
            why.append("its site mentions " + ", ".join(hit_body[:6]))
        pts += min(35, own_niche)
        if own_niche and topic and any(r.search(topic) for r in rx):
            pts += 10
            why.append("listed by a hub on this subject")
    names, pc, tlds = COUNTRY.get(place.region, ((), None, ()))
    addr, code = address_near(text, pc, names) if pc else (None, None)
    here = host_of(rec.get("final_url") or rec.get("website") or "")
    at_home = here.endswith(tlds) or place.region == "GB" and bool(re.search(r"[-.]uk\.|uk\.(com|net)$", here) or re.search(r"\bUK\b", rec.get("name") or ""))
    if not code and not at_home:                                          # 800 652 9755 on an American site is not a British number
        rec["phones"] = [p for p in rec["phones"] if printed_local(p, place.region)]
    _own_emails(rec)
    if rec["level"] == "L2" and not rec["phones"] and not any(e["type"] in ("role", "brand") for e in rec["emails"]):
        rec["level"], rec["why_level"] = "L1", "no phone or email of its own on the pages read"
    local_phone = [p for p in rec["phones"] if _region(p["value"]) == place.region]
    if not code and not at_home and 2 * sum(p["type"] not in ("mobile", "toll_free") for p in local_phone) < len(rec["phones"]):
        local_phone = []                                                  # one British mobile among a Danish maker's numbers is not a British company
    own_place = 0
    if place.local:
        near = [n for n in place.names if re.search(rf"\b{re.escape(n)}\b", (addr or "") + "\n" + low, re.I)]
        if near:
            own_place += 20 if addr and any(n in addr.lower() for n in near) else 15
            why.append(f"its site names {near[0].title()}")
        elif any(any(n in g.lower() for n in place.names) for g in map(_area, local_phone)):
            own_place += 15
            why.append("phone area code of " + place.label)
    else:
        if code:
            own_place += 15
            why.append(f"{place.label or place.region} address on its site ({code})")
        if local_phone:
            own_place += 15
            why.append(f"{place.label or place.region} phone on its site")
        if own_place and at_home:
            pts += 5
    pts += min(30, own_place)
    if addr:
        rec["address"], rec["postcode"], rec["country"] = addr, code, place.region
    m = REG.search(text)
    rec["registry_no"] = m.group(1).upper().zfill(8) if m and place.region == "GB" else None
    if rec["level"] == "L2" and not rec["phones"]:                       # a lone email must be the company's own, not its web designer's
        key, brand = {rec["key"], owner_domain(host_of(rec.get("final_url") or ""))}, re.sub(r"\W", "", rec["key"].split(".")[0])
        if not any(e["type"] in ("role", "brand") and (e["value"].split("@")[1] in key | FREEMAIL or owner_domain(e["value"].split("@")[1]) in key or brand in e["value"]) for e in rec["emails"]):
            rec["level"], rec["why_level"] = "L1", "the only email on the site belongs to somebody else"
    rec["phones"].sort(key=lambda p: _region(p["value"]) != place.region)
    if rec["level"] in ("L1", "L2"):
        pts += 10
        why.append("own website answers and is theirs")
    if any(e["type"] in ("role", "brand") for e in rec["emails"]):
        pts += 8
        why.append("published business email")
    if rec["phones"]:
        pts += 7
        why.append("phone on its own site")
    label = " ".join([rec.get("name") or "", home["title"], home["site_name"]])
    org = ASSOC.search(label) or re.search(r"\b(society|institute|council|university|academy)\b", label, re.I)
    off = NOT_IT.search(" ".join([label, home["desc"], home["h1"]])) if rx and re.search(TERMS_ENG, niche or "", re.I) else None
    if org:
        why.append(f"but it is an organisation, not a company ({org.group(0).strip()})")
    elif off:
        why.append(f"but its heading says {off.group(0).lower()}")
    rec["score"], rec["fits_niche"], rec["fits_place"] = min(100, pts), bool(own_niche >= 15 and not org and not off), own_place >= 15
    abroad = bool(rec["phones"]) and place.region and not any(_region(p["value"]) == place.region for p in rec["phones"])
    if rec["level"] == "L2" and rec["fits_niche"] and rec["fits_place"] and pts >= 60 and not abroad:
        rec["level"] = "L3"
    elif rec["level"] == "L2" and abroad and rec["fits_place"]:
        why.append(f"but every phone number on its site is outside {place.label or place.region}")
    elif rec["level"] == "L2":
        why.append("not in the niche by its own words" if not own_niche else "" if rec["fits_place"] else f"no {place.label or place.region} address or phone on its site")
    rec["why"] = "; ".join(w for w in why if w)
    return rec


TERMS_ENG = next(iter(TERMS))
TRUNK0 = {"GB": "44", "IE": "353", "DE": "49", "FR": "33", "AU": "61", "IT": "39", "NL": "31"}      # places where a number is written with its 0 or its country code


def printed_local(p, region):
    cc = TRUNK0.get(region)
    if not cc or not p["value"].startswith("+" + cc):
        return True
    raw = re.sub(r"[^\d+]", "", p.get("raw") or "")
    return not raw or raw.startswith(("0", "+", cc))


def _own_emails(rec):
    """An address at somebody else's domain (an agency, a project partner) stays in the record but is not called theirs."""
    keys = {rec["key"], owner_domain(host_of(rec.get("final_url") or ""))}
    toks = {t for t in name_tokens(rec.get("name") or "") if len(t) >= 4} | {k.split(".")[0] for k in keys if len(k.split(".")[0]) >= 3}
    initials = "".join(w[0] for w in re.findall(r"[a-z0-9]+", (rec.get("name") or "").lower()))
    for e in rec["emails"]:
        dom = e["value"].rsplit("@", 1)[-1].lower()
        lab = owner_domain(dom).split(".")[0]
        if e["type"] in ("role", "brand") and not (dom in FREEMAIL or owner_domain(dom) in keys or any(t in lab for t in toks) or len(lab) >= 2 and initials.startswith(lab)):
            e["type"], e["why"] = "unknown", "at another company's domain"
    rec["emails"].sort(key=lambda e: e["type"] not in ("role", "brand"))


def _region(e164):
    import phonenumbers as pn
    try:
        return pn.region_code_for_number(pn.parse(e164))
    except pn.NumberParseException:
        return None


def _area(p):
    import phonenumbers as pn
    from phonenumbers import geocoder
    try:
        return geocoder.description_for_number(pn.parse(p["value"]), "en")
    except pn.NumberParseException:
        return ""


def grade(job):
    """(company, pages, outcomes, niche, place, topic) -> finished record. Pure and picklable: runs in a worker process or
    offline over saved pages. pages: [(url, final_url, kind, at, ctype, zlib body)]"""
    c, pages, outcomes, niche, place, topic = job
    heads, texts = [], []
    for p in sorted(pages, key=lambda p: p[2] != "home"):
        try:
            h, t = page_text(p[5], p[4])
        except Exception:  # noqa: BLE001  a broken page never loses the company
            continue
        heads.append(h)
        texts.append(t)
    text = "\n".join(texts)
    final = owner_domain(host_of(pages[0][1])) if pages else c["key"]
    said = own_name(heads, text, final) or own_name(heads, text, c["key"])
    c, hub_name = {**c, "country": place.region}, c.get("name")
    category = bool(re.fullmatch(r"\S.*\s[a-z]{3,}", c.get("name") or ""))     # "End caps": the hub's product heading, not a company
    if not said and category:
        said = next((x for x in LEGAL.findall(text) if _like(x, final, c["key"]) and nice_name(x)), None)
    c["names"] = [said] if said and category else [c["name"]] if c.get("name") else [said] if said else []      # a product heading proves nothing about whose site it is
    from_site = not c.get("name")
    if said and c.get("name") and (c["name"] == c["name"].lower() and " " not in c["name"] or category or not _like(c["name"], final, c["key"]) and not set(name_tokens(c["name"])) & set(name_tokens(said))):
        c["name"], from_site = said, True                                   # "golconda" from a logo, or "Rotational moulding machinery" from a product list: the site knows its own name better
    elif category and not _like(c["name"], final, c["key"]):
        c["name"], from_site = final, True                                  # no name to be had: the web address is honest, "Static control technology" is not
    c["name"] = c.get("name") or said or c["key"]
    if not c["names"]:
        c["names"] = ["\u0000"]                                             # no name anywhere: ownership cannot be shown
    rec = build((c, pages, outcomes))
    rec["hub_name"] = hub_name                                              # judging again must start from what the hub said, not from today's answer
    rec["country"] = None                                                   # set again only from an address on its own site
    rec["name_from"] = "the hub's product heading, so the web address is shown" if from_site and category and not said else "its own site" if from_site and said else "its web address" if from_site else "the hub"
    if from_site and not said and not category and rec["level"] != "L0":
        rec["level"], rec["why_level"] = "L0", "nobody gives a name for this site"
    return judge(rec, heads, text, niche, place, topic)
