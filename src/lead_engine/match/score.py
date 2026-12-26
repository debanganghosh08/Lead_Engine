"""L3: does this company fit the request, and why. Plain points, each with a reason a person can read."""
import re


def score(rec, category_rule, name_rule, city=None, city_names=()):
    pts, why = 0, []
    cat, name, page = (rec.get("category") or ""), (rec.get("name") or "").lower(), ((rec.get("title") or "") + " " + (rec.get("about") or "")).lower()
    if re.search(category_rule, cat):
        pts += 35
        why.append(f"category is {cat}")
    if re.search(name_rule, name) or re.search(name_rule, page):
        pts += 25
        why.append("niche words on its name or home page")
    where = " ".join(str(rec.get(k) or "") for k in ("city", "address")).lower()
    if city and any(n in where for n in city_names or [city.lower()]):
        pts += 15
        why.append(f"located in {city}")
    elif not city:
        pts += 15
    if rec["level"] in ("L1", "L2"):
        pts += 10
        why.append("own website answers and is theirs")
    if any(e["type"] in ("role", "brand") for e in rec["emails"]):
        pts += 8
        why.append("published business email")
    if rec["phones"]:
        pts += 7
        why.append("phone on its own site")
    rec["score"], rec["why"] = pts, "; ".join(why)
    if rec["level"] == "L2" and pts >= 75:
        rec["level"] = "L3"
    return rec
