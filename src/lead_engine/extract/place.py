"""Where a business is and when it is open, read from the lines a visitor sees. Nothing is put together that does not stand together on the page."""
import re

STREET = re.compile(r"\b(?:road|rd|street|st|lane|ln|avenue|ave|drive|dr|close|court|ct|way|place|pl|square|sq|crescent|terrace|parade|hill|row|gardens?|park|estate|quay|wharf|boulevard|blvd|highway|hwy|pike|parkway|pkwy|suite|ste|unit|floor|flr|"
                    r"building|bldg|house|block|tower|complex|plaza|mall|centre|center|chambers|mews|yard|nagar|marg|colony|layout|sector|phase|plot|flat|shop|opp|opposite|near|behind|beside|next to|bazaa?r|chowk|circle|cross|main|junction|post|p\.?o\.?|"
                    r"taluka?|tehsil|dist(?:rict)?|village|industrial|business|heol|stryd|ffordd|rue|quai|place|chemin|via|viale|piazza|corso|calle|avenida|plaza|paseo|rua|pra[cç]a|laan|weg|plein|gracht|platz|allee|ring|ul|ulica|gate|gata|gatan|vej|vei|katu)\b\.?|"
                    r"\w+(?:stra(?:ß|ss)e|str\.|straat|weg|platz|gasse|allee|gatan|gade|veien|vej|vägen|katu|tie|laan|kade|plein|gracht)\b", re.I)
CODE = {"GB": r"\b(?:GIR ?0AA|[A-PR-UWYZ][A-HK-Y]?\d[A-Z\d]? ?\d[ABD-HJLNP-UW-Z]{2})\b", "IN": r"(?<![\d+(.])(?<!\d[-/ ])[1-9]\d{2} ?\d{3}(?![\d-])(?!\.\d)", "US": r"\b(?:[A-Z]{2}|[A-Z][a-z]+(?: [A-Z][a-z]+)?),? \d{5}(?:-\d{4})?\b",
        "CA": r"\b[ABCEGHJ-NPRSTVXY]\d[A-Z][ -]?\d[A-Z]\d\b", "AU": r"\b(?:NSW|VIC|QLD|SA|WA|TAS|ACT|NT|Victoria|Queensland|New South Wales|Tasmania),? \d{4}\b", "IE": r"\b(?:D6W|[AC-FHKNPRTV-Y]\d{2})[ -]?[0-9AC-FHKNPRTV-Y]{4}\b|\bDublin \d{1,2}\b",
        "NL": r"\b[1-9]\d{3} ?[A-Z]{2}\b", "SG": r"\b(?:Singapore|S)[ (]*\d{6}\b\)?", "NZ": r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)? \d{4}\b", "AE": r"\bP\.? ?O\.? ?Box:? ?\d{3,7}\b[^\n]{0,60}"}
OTHER = r"\b(?:[A-Z]{1,2}[- ])?\d{4,5} [A-ZÄÖÜÉÅØÆŠŽČ][\w'’.-]{2,}(?: [A-ZÄÖÜÉÅØÆ][\w'’.-]+){0,3}|\b\d{3} ?\d{2} [A-ZÄÖÜÉÅØÆŠŽČ][\w'’.-]{2,}"
LABEL = re.compile(r"^\W*(?:(?:our |head |registered |main |corporate |regd\.? |office |postal |store |shop |clinic |visit(?:ing)? |mailing |full |street |business )*(?:address|office|location|locations?|visit us(?: at)?|find us(?: at| here)?|where (?:we are|to find us)|come and see us|"
                   r"adresse|direcci[oó]n|indirizzo|adres|adress))\W*(?:[:\-–]\W*|$)", re.I)
STOP = re.compile(r"@|https?:|www\.|©|\b(?:copyright|all rights|open(?:ing)?\b|hours|closed|phone|tel|mobile|call|fax|whats ?app|e-?mail|cookies?|privacy|terms|menu|read more|click|book now|directions|view (?:on )?map|google map|follow|subscribe|newsletter|"
                  r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|\+ ?\(?\d|\(0\d|\d{5} ?\d{5}|\d{7}|\?$|!$", re.I)
LAND = re.compile(r"^\W*(?:united kingdom|uk|england|scotland|wales|northern ireland|ireland|india|usa|u\.s\.a\.?|united states(?: of america)?|canada|australia|new zealand|germany|deutschland|france|netherlands|nederland|spain|españa|italy|italia|singapore|uae|united arab emirates|"
                  r"belgium|austria|switzerland|sweden|norway|denmark|finland|portugal|poland|czech republic|south africa)\W*$", re.I)


FIRM = re.compile(r"\b(?:ltd|limited|plc|llp|llc|inc|gmbh|b\.?v|pvt|corp|company|group|association|trust|institute)\b\.?", re.I)


def tidy_line(s):
    return re.sub(r"[\s\ue000-\uf8ff]+", " ", s).strip(" ,;|•·-–\t")


def _back(lines, i, first, exact=False):
    """The lines above a postcode that belong to the same address"""
    out = [first]
    up = next((j for j in range(i - 1, max(-1, i - 8), -1) if LABEL.match(lines[j])), None)
    if up is not None and up < i - 1 and all(len(x) < 90 and not STOP.search(x) for x in lines[up + 1:i]):
        head = LABEL.sub("", lines[up]).strip()                             # all that stands between the word "Address" and the postcode
        return [x for x in (head, *lines[up + 1:i]) if x.strip()] + out
    if exact and not re.search(r"\d|,", first[:-8]):                          # "Unit D, Chiltern Centre / Asheridge Road / Chesham / HP5 2PY": one part on each line
        j, got = i - 1, []
        while j >= 0 and len(got) < 7 and lines[j].strip() and len(lines[j].split()) <= 7 and len(lines[j]) < 60 and not STOP.search(lines[j]) and not LABEL.match(lines[j]):
            if FIRM.search(lines[j]):
                break
            got.insert(0, lines[j].strip())
            j -= 1
            if re.match(r"(?:unit |suite |floor )?\d+\w?(?:[-–]\d+\w?)?,? [A-Z]", got[0], re.I) and STREET.search(got[0]) and not (j >= 0 and re.match(r"(?:unit|suite|floor|\w+ house|\w+ floor)\b", lines[j], re.I)):
                break
        if 2 <= len(got) <= 6 and (any(STREET.search(x) or re.search(r"\d", x) for x in got) or j >= 0 and FIRM.search(lines[j])):
            return got + out
    for j in range(i - 1, max(-1, i - 8), -1):
        s = lines[j].strip()
        if not s:
            continue
        if LABEL.match(s):
            rest = LABEL.sub("", s).strip()
            if rest and len(rest) < 120 and not STOP.search(rest):
                out.insert(0, rest)
            break
        if len(s) > 110 or STOP.search(s) or len(out) >= 7:
            break
        comma, number = s.endswith(","), bool(re.search(r"\d", s))
        begun = re.match(r"\W*(?:no\.? ?|unit |shop |plot |flat |suite |#)?\d", out[0], re.I)
        if s.endswith(".") and len(s.split()) > 6 and not number or s[:1].islower() and len(s.split()) > 7:
            break                                                           # a sentence
        if comma or number and len(s.split()) <= 12 or STREET.search(s) or "," in s and len(s.split()) <= 12:
            out.insert(0, s)
        elif not begun and len(s.split()) <= 3 and j - 1 >= 0 and not STOP.search(lines[j - 1]) and (re.search(r"\d", lines[j - 1]) or STREET.search(lines[j - 1])) and len(lines[j - 1]) < 90:
            out.insert(0, s)                                                # a village or town alone on its line, with the street above it
        else:
            break
    return out


def addresses(text, region=None, limit=4):
    """[address] in page order: a postcode with the street that stands before it, or what stands under the label "Address" """
    lines, out = re.sub(r"\s*\n\s*,", ",", text).split("\n"), []
    rx = re.compile(CODE.get(region) or (OTHER if region else "|".join([CODE["GB"], CODE["US"], CODE["CA"], CODE["AU"]])))
    keys = set()

    def add(parts):
        s = tidy_line(", ".join(tidy_line(p) for p in parts if tidy_line(p)))
        s = re.sub(r"^(?:address|adresse|office)\W+", "", re.sub(r"(?:\s*,\s*){2,}", ", ", s), flags=re.I)
        words = re.findall(r"[^\W\d_]{2,}", s)
        k = re.sub(r"\W", "", s).lower()
        if 12 <= len(s) <= 260 and len(words) >= 2 and k not in keys:
            same = [x for x in out if re.sub(r"\W", "", x).lower() in k or k in re.sub(r"\W", "", x).lower()]
            keys.add(k)
            if same and len(s) > len(same[0]):
                out[out.index(same[0])] = s                                 # the longer way of writing it
            elif not same:
                out.append(s)

    for i, ln in enumerate(lines):
        if len(out) >= limit:
            break
        for m in rx.finditer(ln):
            before, after = ln[:m.start()], ln[m.end():]
            if len(before) > 170:                                           # inside a paragraph: from the last sentence end or colon
                cut = max((x.end() for x in re.finditer(r"(?:[.:;!?]|\bat|\bto|\bis)\s+(?=[A-Z\d])", before)), default=None)
                if cut is None or len(before) - cut > 170 or len(before) - cut < 10:
                    continue
                before = before[cut:]
            lab = LABEL.match(before)
            if lab:
                before = before[lab.end():]
            else:
                p = [x.end() for x in re.finditer(r"(?:address|office|located at|visit us at|find us at)\s*[:\-–]?\s*(?=[A-Z\d#])", before, re.I)]
                before = before[p[-1]:] if p and len(before) - p[-1] >= 8 else before
            if STOP.search(before):
                p = [x.end() for x in STOP.finditer(before)][-1]
                before = before[p:] if len(before) - p >= 25 and "," in before[p:] else ""
                if not before:
                    continue
            own = before + m.group(0)
            full = "," in before and len(before) > 25 and (re.search(r"\d", before) or STREET.search(before))
            parts = [own] if lab or full and re.match(r"\W*(?:no\.? ?|unit |shop |plot |flat |suite |#)?\d", before, re.I) else _back(lines, i, own, region == "GB")
            joined = " ".join(parts)
            rest = joined[:joined.rfind(m.group(0))] if m.group(0) in joined else joined
            if not (STREET.search(rest) or re.search(r"\d+\w? [A-Z]|[a-zß]+ \d+", rest) and region not in ("IN",) or rest.count(",") >= 2) or len(re.findall(r"[^\W\d_]{2,}", rest)) < 2:
                continue
            nxt = after.strip(" ,.") if LAND.match(after) else next((x.strip() for x in lines[i + 1:i + 2] if LAND.match(x)), "") if not after.strip(" .,") else ""
            if not nxt and (w := re.match(r"\W*([A-Z][\w ]{2,24})\W*$", after)) and LAND.match(w.group(1)):
                nxt = w.group(1)
            add([*parts, nxt])
    if not out:                                                             # no postcode: only what follows the word "Address"
        for i, ln in enumerate(lines):
            m = LABEL.match(ln)
            if not m or not re.search(r"address|adress|adres|direcci|indirizzo|office|visit|find us", m.group(0), re.I):
                continue
            got = [ln[m.end():]] if ln[m.end():].strip() else []
            for s in lines[i + 1:i + 6]:
                if not s.strip() or STOP.search(s) or len(s) > 170 or got and LABEL.match(s) or got and not (got[-1].strip().endswith(",") or "," in s or re.search(r"\d", s) or STREET.search(s)):
                    break
                got.append(s)
            s = " ".join(got)
            if got and len(s) < 260 and not STOP.search(got[0]) and (STREET.search(s) and ("," in s or re.search(r"\d", s)) or s.count(",") >= 2 and re.search(r"\d", s)):
                add(got)
                break
    return out


# --- opening hours -----------------------------------------------------------------------------------------------------
DAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:days?)?\b\.?|\b(?:daily|every ?day|week ?days|week ?ends?|7 days|all days|bank holidays?)\b"
CLOCK = r"(?:[01]?\d|2[0-4])(?:[:.h]\d{2})?\s*(?:a\.?m\.?|p\.?m\.?|noon|hrs?|uhr|h)?"
RANGE = rf"(?<![\d.:]){CLOCK}\s*(?:-|–|—|to|till|til|until|bis|à)\s*{CLOCK}(?![\d:])"
DAYS, RANGES = re.compile(rf"\b(?:{DAY})", re.I), re.compile(RANGE, re.I)
SHUT = re.compile(r"\b(?:closed?|by appointment(?: only)?|24 ?(?:hours|hrs|/ ?7)|open 24)\b", re.I)
OPEN = re.compile(r"\b(?:open(?:ing)?(?: hours| times)?|(?:business|office|working|shop|store|clinic|reception|visiting|consult\w*) (?:hours|times?|timings?)|hours|timings?)\b", re.I)
FILL = re.compile(r"[\s,;:&/|()\-–—+.*•]+|\b(?:to|and|till|until|from|between|am|pm|a\.m|p\.m|noon|midnight|open|opening|we are|we're|our|hours|times?|timings?|hrs|lunch|break|only|by|appointment|closed?|ist|gmt|the|on|except|public|holidays?|including|excluding|"
                  r"business|office|working|shop|store|clinic|reception|visiting|phone lines|morning|evening|afternoon|last|entry|admission|orders?|kitchen|is|are|24|7|days?|a|week|through|thru|alternate|1st|2nd|3rd|4th|first|second)\b", re.I)


def _pure(s):
    """The line holds days and times and hardly anything else"""
    left = FILL.sub(" ", SHUT.sub(" ", DAYS.sub(" ", RANGES.sub(" ", s))))
    return len(re.sub(r"[\d\s:.]", "", left)) <= max(6, 0.2 * len(s))


def hours(text):
    """The first block of days and times on the page, as it is written, or ''"""
    lines = [re.sub(r"\s+", " ", x).strip() for x in text.split("\n")]
    best = ""
    for i, s in enumerate(lines):
        if not s or not (DAYS.search(s) or RANGES.search(s) and i and OPEN.search(" ".join(lines[max(0, i - 2):i]))):
            continue
        if len(s) > 160:                                                    # in a sentence
            m = re.search(rf"\b(?:{DAY})[^\n.!?]{{0,60}}?{RANGE}", s, re.I)
            if m and OPEN.search(s[max(0, m.start() - 60):m.end() + 30]):
                best = best or m.group(0)
            continue
        if not _pure(s):
            m = re.search(rf"\b(?:{DAY})[^\n!?]{{0,60}}?{RANGE}(?:[^\n!?]{{0,30}}(?:{DAY})[^\n!?]{{0,40}}?(?:{RANGE}|closed))*", s, re.I)
            if m and OPEN.search(s + " ".join(lines[max(0, i - 1):i])):
                return m.group(0).strip()
            continue
        got = []
        for x in lines[i:i + 24]:
            if re.fullmatch(r"\W+", x):
                got.append(x)
                continue
            if not x or len(x) > 160 or not _pure(x) or not (DAYS.search(x) or RANGES.search(x) or SHUT.search(x) or re.fullmatch(rf"\W*{CLOCK}\W*|\W*(?:-|–|to)\W*", x, re.I)):
                break
            got.append(x)
        whole = " ".join(got)
        if RANGES.search(whole) or DAYS.search(whole) and re.search(r"24 ?(?:hours|hrs)", whole, re.I):
            out = ""
            for n, x in enumerate(got):
                if x in got[:n] and RANGES.search(x) and not DAYS.search(x) and not DAYS.search(got[n - 1]):
                    continue
                if not out:
                    out = x
                elif DAYS.match(x) and re.search(r"\d|closed|m\.?$|hours$", out[-8:], re.I):
                    out += "; " + x
                else:
                    out += " " + x
            if OPEN.search(whole + " ".join(lines[max(0, i - 4):i])) or len(DAYS.findall(whole)) >= 2:
                return re.sub(r"\s+:", ":", out)[:400].strip(" ;,:-|")
    return best[:200]
