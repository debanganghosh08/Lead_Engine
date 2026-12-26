"""One line of plain text -> what to run. Rules only: no key, no model, and the person sees the reading before it starts."""
import re

URL = re.compile(r"(https?://\S+|\b(?:[a-z0-9-]+\.)+(?:com|in|org|net|io|co|ai|dev|app|edu|gov|info|biz|tech|xyz|co\.in|org\.in|ac\.in|co\.uk|de|uk|us|eu)\b(?:/\S*)?)", re.I)
NUM = re.compile(r"\b(\d[\d,]{0,6}|\d+(?:\.\d+)?k)\b(?!\s*(?:km|star|year))", re.I)
FILLER = re.compile(r"\b(find|get|give|show|search|list|me|please|want|need|i|all|some|the|of|for|top|best|leads?|companies|company|businesses|business|with|websites?|phones?|"
                    r"numbers?|emails?|e-?mails?|and|contacts?|details?|export|as|csv|excel|xlsx|json|parquet|txt|up to|around|about|upto|bhai|mujhe|chahiye|ke|ka|ki|mein|me|se)\b", re.I)


def understand(text):
    t = re.sub(r"\s+", " ", (text or "").strip())
    out = {"mode": None, "url": None, "niche": None, "city": None, "limit": 100, "text": t}
    if not t:
        return {**out, "problem": "Type what you want, for example: dentists in Kochi"}
    m = URL.search(t)
    if m:
        out["url"] = m.group(1).rstrip(".,)")
        if not out["url"].lower().startswith("http"):
            out["url"] = "https://" + out["url"]
        t = t.replace(m.group(1), " ")
    for n in NUM.finditer(t):
        v = n.group(1).lower().replace(",", "")
        v = int(float(v[:-1]) * 1000) if v.endswith("k") else int(float(v))
        if v >= 5:
            out["limit"] = min(v, 5000)
            t = t.replace(n.group(0), " ", 1)
            break
    low = t.lower()
    place = re.search(r"\b(?:in|near|around|at|from)\s+([a-z][a-z .'-]{2,40}?)(?=\s+(?:with|and|who|that|for|up to|upto|export|as|from|start|starting|using)\b|[,.;]|\s*$)", low)
    if place:
        out["city"] = place.group(1).strip(" .").title()
        low = low.replace(place.group(0), " ")
    low = re.sub(r"^\s*(a|an)\s+", "", low)
    niche = re.sub(r"\s+", " ", FILLER.sub(" ", re.sub(r"[^\w\s&+/-]", " ", low))).strip()
    if out["url"]:
        if re.search(r"\b(job|jobs|career|careers|hiring|vacanc|openings?|roles?)\b", low):
            out["mode"] = "jobs"
        elif re.search(r"\b(grow|graph|expand|similar|more like|find more|spread|network|tree)\b", low) or (niche and out["city"]):
            out["mode"], out["niche"] = "grow", re.sub(r"\s+", " ", re.sub(r"\b(grow|graph|expand|similar|more like|find more|spread|network|tree|start|starting|from|using|an?)\b", " ", niche)).strip() or None
        else:
            out["mode"] = "page"
        return out
    out["mode"], out["niche"] = "find", niche or None
    if not niche:
        out["problem"] = "Which kind of company? For example: dentists in Kochi"
    return out
