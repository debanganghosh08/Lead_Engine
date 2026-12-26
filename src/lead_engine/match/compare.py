"""Step 3: compare two rows. Every piece of evidence adds or takes points; the sentence that explains it is written with it.

Points are rough log-odds. AUTO links are used, REVIEW links wait for a person, everything else is dropped. A few facts forbid
an automatic link whatever the points say (`gate`).
"""
import math
import re

from rapidfuzz import fuzz

AUTO, REVIEW = 9.0, 6.0
NUM = str.isdigit
DIGIT = re.compile(r"\d")
DOOR = re.compile(r"[a-z]{0,2}\d{2,5}[a-z]?")
FILLER = set("""no number shop plot flat door house h building floor ground first second third 1st 2nd 3rd near opposite behind beside next to above below road street lane cross main nagar colony
layout phase sector block post po dist district taluk tal tehsil vill village city town state india the of and at in on by off old new limited private company bank branch p o b a s d r c
upper lower mezzanine complex market chowk""".split())
# Two names that carry different words of one group mean two things, however alike the rest is.
KINDS = [set(g.split()) for g in ("primary secondary high higher nursery middle", "junior senior", "boys girls", "men women", "gents ladies", "male female", "east west north south",
                                  "atm branch", "pharmacy clinic hospital laboratory", "securities bank insurance ergo life")]
# Parts of a school, college or hospital campus. 'X University' and 'X University Library' are two places, so are two departments of X.
CAMPUS = {"college", "university", "institute", "school", "vidyapeeth", "vidyalaya", "campus", "polytechnic", "department", "faculty"}
HOSTS = {"mall", "hospital", "airport", "multiplex"}                       # places that hold other businesses, named 'X - Y Mall' or 'Dr X, Y Hospital'
UNIT = set("""department library hostel canteen gate auditorium stadium ground engineering medical dental nursing pharmacy law management architecture design photography science arts commerce
education physical ayurved homoeopathic polytechnic diploma mba bca mca chemistry physics mathematics history economics biotechnology research""".split())
LEGAL = {"private", "limited", "llp", "company", "corporation", "p", "opc", "inc", "plc", "india", "indian", "the", "and", "of"}
ARMS = {"foundation", "trust", "holding", "holdings", "overseas", "exports", "international", "hospitality", "realty", "infra", "ventures", "global"}   # a sister company of the same group


class Words:
    """How rare a word is: 0 for a word in every name, about 15 for a word seen once in five million."""

    def __init__(self, df, n):
        self.df, self.n, self.top = df, max(n, 2), math.log(max(n, 2))

    def __call__(self, t):
        return self.top - math.log(self.df.get(t, 1))

    def slip(self, t, u, s):
        """Can t be a misspelling of u? 'electrical' and 'electronics' look alike, but both are everyday words."""
        x, y = sorted((self.df.get(t, 1), self.df.get(u, 1)))
        return s >= 91 or s >= 75 and (x <= 5 or x * 10 <= y)


def names(a, b, w, place=(), kind=(), own=((), ())):
    """(shared weight, weight only in a, weight only in b, part of the shared weight that is only an address). `place` = town and branch words of both rows, `own` = the address
    words of each row, `kind` = words of both categories: an extra 'Edappally' or 'Jewellery' says little about whether two
    names mean the same shop. The first word of a name is its brand and never counts as a place because of its own address."""
    if a == b or "".join(a) == "".join(b):
        return sum(w(t) for t in set(a)), 0.0, 0.0, 0.0
    A, B = list(dict.fromkeys(a)), list(dict.fromkeys(b))
    both = [t for t in A if t in B]
    local = lambda t: t in place or t in own[0] or t in own[1]  # noqa: E731
    where = sum(w(t) for t in both if local(t))
    m, A, B = sum(w(t) for t in both), [t for t in A if t not in both], [t for t in B if t not in both]
    for X, Y in ((A, B), (B, A)):                                       # 'sky line' = 'skyline'
        for i in range(len(X) - 1):
            j = X[i] + X[i + 1]
            if j in Y:
                m += w(j)
                where += w(j) if local(j) or local(X[i]) and local(X[i + 1]) else 0
                Y.remove(j)
                del X[i:i + 2]
                break
    for t in list(A):                                                   # 'sharma' = 'shrama'; codes, numbers and short words must be equal
        if len(t) < 4 or DIGIT.search(t):
            continue
        s, u = max(((fuzz.ratio(t, u), u) for u in B if len(u) >= 4 and not DIGIT.search(u)), default=(0, None))
        if u and w.slip(t, u, s):
            m += min(w(t), w(u), 10) * s / 100
            where += min(w(t), w(u), 10) * s / 100 if local(t) or local(u) else 0
            A.remove(t)
            B.remove(u)

    def cost(X, first, mine, theirs):
        c = 0.0
        for t in X:
            cheap = t in place or t in theirs or t in mine and t != first or len(t) > 5 and any(abs(len(t) - len(u)) < 3 and fuzz.ratio(t, u) >= 80 for u in place)
            c += w(t) * (0.12 if cheap else 0.3 if t in kind else 1.0)
        return c
    return m, cost(A, a[0] if a else None, own[0], own[1]), cost(B, b[0] if b else None, own[1], own[0]), where


def other_kind(a, b, place):
    """'Primary School' / 'High School', 'Nagar East' / 'Nagar West', 'Sector 4' / 'Sector 9', 'M M Jewellers' / 'C M Jewellers'."""
    A, B = set(a), set(b)
    if any(A & g and B & g and not A & B & g for g in KINDS):
        return True
    if (A | B) & CAMPUS and any(all(fuzz.ratio(t, u) < 80 for u in Y) for X, Y in ((A, B), (B, A)) for t in X & UNIT - Y):
        return True
    x, y = {t for t in A - B if DIGIT.search(t) and t not in place}, {t for t in B - A if DIGIT.search(t) and t not in place}
    if x and y:
        return True
    i, j = initials(a), initials(b)
    return bool(i and j and i != j)


def initials(words):
    """'M M Jewellers' -> 'mm'."""
    out = ""
    for t in words:
        if len(t) > 1 or not t.isalpha():
            break
        out += t
    return out


def metres(a, b):
    if None in (a["lat"], a["lon"], b["lat"], b["lon"]):
        return None
    dy = (a["lat"] - b["lat"]) * 111_320
    dx = (a["lon"] - b["lon"]) * 111_320 * math.cos(math.radians((a["lat"] + b["lat"]) / 2))
    return math.hypot(dx, dy)


def addresses(a, b, w, skip):
    """(share 0..1 of the shorter address found in the other, weight of what they share, weight of the rarest thing they share),
    by rare words and numbers. None when one side says too little."""
    A = {t for t in a or [] if t not in FILLER and t not in skip}
    B = {t for t in b or [] if t not in FILLER and t not in skip}
    if not A or not B or min(len(A), len(B)) < 2:
        return None, 0.0, 0.0
    s, rare = sum(w(t) for t in A & B), max((w(t) for t in A & B if not NUM(t)), default=0.0)
    left_b = B - A
    for t in A - B:
        if len(t) > 4 and not NUM(t):
            u = max(left_b, key=lambda x: fuzz.ratio(t, x), default=None)
            if u and fuzz.ratio(t, u) >= 82:
                s += min(w(t), w(u))
                rare = max(rare, min(w(t), w(u)))
                left_b.discard(u)
    return s / max(1.0, min(sum(w(t) for t in A), sum(w(t) for t in B))), s, rare


def door(words, pin):
    """Door, plot and survey numbers of an address: at least two digits, not the pin code, not '12th'."""
    return {t.lstrip("0") for t in words or () if t != pin and DOOR.fullmatch(t)}


def compare(a, b, nw, aw):
    """-> (points, band, reason, facts). a and b are rows of `rec` with the counters of `profile` joined on."""
    pts, why, f = 0.0, [], {}
    skip = {t for r in (a, b) for t in re.split(r"\W+", f"{r['loc'] or ''} {r['region'] or ''} {r['pc'] or ''}") if t}
    town, own = skip | set(a["bw"] or ()) | set(b["bw"] or ()), (set(a["aw"] or ()), set(b["aw"] or ()))
    kind = {t for r in (a, b) for t in re.split(r"[_=\W]+", r["cat"] or "") if t}
    if "jewelry" in kind:
        kind.add("jewellery")
    m, ua, ub, where = names(a["toks"], b["toks"], nw, town, kind, own)
    two, one = min(ua, ub), max(ua, ub)
    cover = m / (m + one) if m else 0.0
    level = "same" if m and cover >= 0.8 else "part" if m and two <= 0.12 * m and cover >= 0.45 else "clash" if m else "none"
    if level in ("same", "part") and other_kind(a["nw"], b["nw"], town | own[0] | own[1]):
        level = "clash"
    host = HOSTS & set(a["toks"]) & set(b["toks"])
    if level in ("same", "part") and one >= 3 and (where > 0.7 * m or host):  # 'Seiko - South City Mall' / 'Thai Spa - South City Mall': only the building is shared
        level = "clash"
    f["name"] = level
    pts += min(7.0, 0.45 * m) * (0.4 + 0.6 * cover) - 0.6 * two           # a rare name alone, on the same street corner, is enough
    why.append({"same": "same name", "part": "one name inside the other", "clash": "names differ in part", "none": "different names"}[level])

    pa, pb, busy = a["phones"], b["phones"], set(a["busy"] or ()) | set(b["busy"] or ())
    common = set(pa) & set(pb)
    good = sorted(common - busy)
    if good:
        pts += 7
        why.append("same phone " + good[0])
    elif common:
        pts += 0.5
        why.append("same call-centre number (weak)")
    elif set(pa) - busy and set(pb) - busy:
        mob = lambda ps: {p[3:4] in "6789" for p in ps}  # noqa: E731
        pts -= 1.5 if mob(pa) == mob(pb) else 0.7
        why.append("other phone")
    f["phone"] = bool(good)

    f["page"] = bool(a["page"] and a["page"] == b["page"] and a["page_n"] and a["page_n"] <= 6)
    if f["page"]:
        pts += 5
        why.append("same page " + a["page"][:80])
    f["dom"] = bool(a["dom"] and a["dom"] == b["dom"] and not a["portal"])
    if f["dom"]:
        pts += 1.0 if a["chain"] else 4.0
        why.append(("same chain site " if a["chain"] else "same own site ") + a["dom"])
        if a["chain"] and a["page"] and b["page"] and a["page"] != b["page"] and a["page_n"] and b["page_n"] and max(a["page_n"], b["page_n"]) <= 6:
            pts -= 1.0
            why.append("other branch page")
    elif a["dom"] and b["dom"] and a["dom"] != b["dom"] and not (a["portal"] or b["portal"] or a["chain"] or b["chain"]):
        pts -= 1.5
        why.append("other website")

    d = metres(a, b)
    f["m"] = None if d is None else round(d)
    loose = f["loose"] = max(a["spot"] or 0, b["spot"] or 0) >= 6       # many rows on one point: a town centre pin, not a door
    if d is not None:
        p = 4 if d <= 30 else 3.2 if d <= 80 else 2.2 if d <= 160 else 1 if d <= 300 else -0.5 if d <= 1000 else -2 if d <= 5000 else -5
        pts += min(p, 1.0) if loose else p
        why.append(f"{d:.0f} m apart" + (" (shared town pin)" if loose else ""))
    f["pin"] = None if not (a["pc"] and b["pc"]) else a["pc"] == b["pc"]
    if f["pin"] is not None:
        pts += 1.5 if f["pin"] else -1.0 if a["pc"][:3] == b["pc"][:3] else -2.5
        why.append("same pin code" if f["pin"] else f"pin codes {a['pc']} / {b['pc']}")
    ad, shared, rare = addresses(a["aw"], b["aw"], aw, skip | set(a["toks"]) | set(b["toks"]))
    if ad is None and a["aw"] and a["aw"] == b["aw"] and good:          # short but word for word the same, with the same phone: one listing copied to another point
        ad = 1.0
    na, nb = door(a["aw"], a["pc"]), door(b["aw"], b["pc"])
    f["door"] = None if not (na and nb) else bool(na & nb)
    if f["door"] is False:                                              # same street, other door
        ad = min(ad or 0, 0.3)
        pts -= 1.5
        why.append("door numbers differ")
    f["addr"] = None if ad is None else round(ad, 2)
    if ad is not None:
        pts += min(6.0, 1.5 + shared / 8) if ad >= 0.6 else 2 if ad >= 0.4 else 0.7 if ad >= 0.25 else -1.2 if ad < 0.08 else 0
        why.append(f"addresses agree {ad:.0%}")
    band, stop = gate(a, b, level, f, d, pts, shared, rare, why)
    if stop:
        why.append("held: " + stop)
    return round(pts, 2), band, "; ".join(why), f


def sister(a, b):
    """A legal entity against a place: 'X Pvt Ltd' is not 'X Finance Pvt Ltd', 'X' is not 'X Foundation', 'Students' Union, X University' is not X University."""
    l, o = (a, b) if a["src"] == "lei" else (b, a)
    L, O = set(l["nw"]), set(o["nw"])
    if CAMPUS & L and O - L - LEGAL:
        return True
    joined = "".join(o["nw"])
    extra = {t for t in L - O - LEGAL if t not in joined and not any(fuzz.ratio(t, u) >= 80 for u in O)}
    return bool(extra & ARMS or any(len(t) <= 2 for t in extra) or extra and O & {"private", "limited", "llp"})


def gate(a, b, level, f, d, pts, shared, rare=0.0, why=()):
    """Facts that forbid an automatic link. auto | review | no, and the reason for holding it back."""
    if pts < REVIEW:
        return "no", ""
    if a["money"] and b["money"] and a["money"] != b["money"]:
        if {a["money"], b["money"]} == {"atm", "cdm"}:
            return "review", "a cash machine and a deposit machine"
        return ("review", "bank branch or cash machine: unclear") if "unclear" in (a["money"], b["money"]) else ("no", "a branch and a cash machine are two things")
    if d is not None and d > 25_000 and not f["page"]:
        return "no", "too far apart"
    addr = f["addr"] or 0
    if level in ("clash", "none"):
        return "review", "names do not agree"
    if "lei" in (a["src"], b["src"]) and sister(a, b):
        return "review", "maybe another company of the same group"
    if not f["page"] and (d is not None and d > 2000 and addr < 0.6 or f["addr"] is not None and addr < 0.35 and (d is None or d > 160 or f["loose"])):
        return "review", "same company, maybe another branch"
    if f["page"] and d is not None and d > 1000 and f["addr"] is not None and addr < 0.6:
        return "review", "same page, but another address"
    if f["page"] and not f["phone"] and f["addr"] is not None and addr < 0.15 and (d is None or d > 160):
        return "review", "same page, but another address"
    if level == "part" and not (f["phone"] or f["page"] or f["dom"]):
        ka, kb = ({t for t in re.split(r"[_=\W]+", r["cat"] or "") if len(t) > 3} for r in (a, b))
        if ka and kb and not ka & kb and not (addr >= 0.6 and f["door"]):
            return "review", "a shop inside a bigger place?"
        if f["door"] is False or "other phone" in why and addr < 0.6:
            return "review", "alike names, nothing else in common"
    if level == "part" and a["src"] == b["src"] and not f["phone"] and not f["page"] and "weak" in " ".join(why):
        return "review", "one company, maybe another service at this address"      # 'Apollo Sugar Clinic' / 'Apollo Health Check', one hotline
    if level == "part" and a["src"] == b["src"] and f["dom"] and a["page"] and b["page"] and a["page"] != b["page"]:
        return "review", "one site, but each has its own page"                      # the restaurants of one hotel
    if a["src"] == b["src"] and "other branch page" in why and not f["phone"] and (not f["door"] or "other phone" in why):
        return "review", "the company itself lists them as two branches"
    near = d is not None and not f["loose"]
    if a["src"] == b["src"]:                                            # one list, one chain, one neighbourhood: usually two branches, so the address must say more
        place = (addr >= 0.85 and shared >= 14 or addr >= 0.6 and shared >= 10 and (f["door"] or near and d <= 160)) and (f["door"] or rare >= 8.5)
    else:
        place = addr >= 0.6 and shared >= 10 or addr >= 0.4 and shared >= 8 and (f["door"] or near and d <= 300)
    if max(a["name_n"] or 0, b["name_n"] or 0) >= 8 and not (f["phone"] or f["page"] or place
                                                           or f["pin"] and d is not None and d <= 60 and not f["loose"] and f["addr"] is None):
        return "review", "common or chain name without a second proof"
    if d is None and not (f["phone"] or f["page"] or f["pin"] and addr >= 0.6 and shared >= 12):
        return "review", "no point and too little else"
    if d is None and "atp" in (a["src"], b["src"]) and not (f["phone"] or f["page"] or f["door"] or addr >= 0.8 and rare >= 8.5):
        return "review", "no point, and the addresses share only the area"      # two cash machines in one tech park
    return ("auto", "") if pts >= AUTO else ("review", "not enough points")
