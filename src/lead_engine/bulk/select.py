"""Niche + place -> companies from the local open-data store. Works by rules; needs no key and no model."""
import json
import re
from collections import defaultdict
from functools import lru_cache

import duckdb

from ..config import CACHE, DATA
from ..extract.contacts import e164, email_type, norm_phone, phone_kind, clean_email
from ..fetch.guard import host_of, on_never_list, owner_domain

# A website on one of these is somebody else's page about the company, never the company's own site and never a merge key.
SHARED = set("""facebook.com fb.com instagram.com twitter.com x.com linkedin.com youtube.com youtu.be linktr.ee linktree.com bio.link beacons.ai wa.me whatsapp.com
google.com goo.gl g.page business.site sites.google.com justdial.com jsdl.in indiamart.com tradeindia.com exportersindia.com sulekha.com practo.com zomato.com
swiggy.com magicpin.in dineout.co.in booking.com tripadvisor.com tripadvisor.in agoda.com airbnb.com airbnb.co.in makemytrip.com goibibo.com oyorooms.com expedia.com
hotels.com trivago.in cleartrip.com yatra.com olx.in quikr.com amazon.in amazon.com flipkart.com meesho.com wikipedia.org wikimapia.org wixsite.com wix.com
wordpress.com blogspot.com blogspot.in weebly.com godaddysites.com medium.com behance.net pinterest.com pinterest.in t.me telegram.me threads.net threads.com bit.ly
tinyurl.com ow.ly cutt.ly rb.gy lybrate.com credihealth.com yelp.com foursquare.com mappls.com nearbuy.com bookmyshow.com urbanclap.com urbancompany.com
shiksha.com collegedunia.com careers360.com schoolmykids.com keralatourism.org fssai.gov.in gov.in nic.in play.google.com apps.apple.com forms.gle docs.google.com
drive.google.com canva.site myshopify.com dotpe.in thrivenow.in petpooja.com ueni.com page.link mystrikingly.com carrd.co about.me smartslides.com
houzz.in houzz.com shaadi.com weddingwire.in wedmegood.com threebestrated.in asklaila.com yellowpages.in grotal.com getit.in magicbricks.com 99acres.com housing.com""".split())

NICHES = {   # words people type -> category regex, name regex
    "dentist|dental|dental clinic": (r"dent", r"\bdent(al|ist)|\borthodon|\bsmile"),
    "software|software company|it company|it services|it|saas|app development|web development|tech company": (
        r"software|information_technology|it_service|web_design|internet_service|b2b_science_and_tech|app_dev|computer_software", r"\bsoftware|\binfotech|\btechnolog(y|ies)\b|\bit solutions|\bsoftech|\binfosys|\bwebsol"),
    "digital marketing|marketing agency|advertising|seo|ad agency": (r"marketing|advertis|media_agency", r"\bmarketing|\badvertis|\bdigital media|\bbranding"),
    "gym|fitness|fitness centre": (r"^gym|fitness|yoga|pilates", r"\bgym\b|\bfitness|\bcrossfit"),
    "restaurant|restaurants|food": (r"restaurant|eatery|diner", r"\brestaurant|\bkitchen|\bbiryani"),
    "cafe|coffee shop|coffee": (r"cafe|coffee|tea_room", r"\bcaf[eé]\b|\bcoffee"),
    "hotel|hotels|resort|stay": (r"hotel|resort|lodging|guest_house|hostel|inn$", r"\bhotel|\bresort|\bresidency\b|\binn\b"),
    "hospital|clinic|doctor|healthcare": (r"hospital|clinic|doctor|health_care|physician|medical_center", r"\bhospital|\bclinic|\bmedical cent"),
    "school|schools": (r"school|k12", r"\bschool\b|\bvidyalaya|\bvidya mandir"),
    "college|university|institute": (r"college|universit|educational_institut", r"\bcollege|\buniversit|\binstitute"),
    "coaching|tuition|training institute": (r"tutor|test_prep|training|educational_service|vocational", r"\bcoaching|\btutori|\bacademy|\bclasses"),
    "real estate|builder|builders|property": (r"real_estate|property|home_developer|builder", r"\bbuilders?\b|\bdevelopers\b|\brealt|\bproperties|\bestates?\b"),
    "architect|interior design|interior designer|interiors": (r"architect|interior_design", r"\barchitect|\binterior"),
    "ca|chartered accountant|accountant|accounting|tax": (r"account|tax_|bookkeep", r"\bchartered account|\bassociates\b.*\bca\b|\btax\b|& co\b.*account"),
    "lawyer|law firm|advocate|legal": (r"lawyer|legal|attorney|law_firm", r"\badvocate|\blaw\b|\blegal"),
    "salon|beauty parlour|spa|beauty": (r"beauty|salon|spa$|hair", r"\bsalon|\bspa\b|\bparlour|\bbeauty"),
    "manufacturer|manufacturers|factory|manufacturing": (r"manufactur|industrial", r"\bindustries|\bmanufactur|\bengineering works"),
    "travel agency|travel|tour operator|tours": (r"travel|tour", r"\btravels?\b|\btours?\b|\bholidays"),
    "car dealer|automobile|car repair|garage": (r"auto|car_|vehicle|motorcycle", r"\bmotors?\b|\bautomobiles?|\bcar\b"),
    "jeweller|jewellery": (r"jewel", r"\bjewel|\bgold\b"),
    "pharmacy|chemist": (r"pharmac|drug_store", r"\bpharma(cy)?\b|\bmedicals?\b|\bchemist"),
    "logistics|transport|courier|packers and movers": (r"logistic|transport|courier|shipping|moving|freight|storage_service", r"\blogistic|\bpackers|\bcargo|\bcourier"),
    "event management|wedding planner|events": (r"event|wedding", r"\bevents?\b|\bwedding"),
    "photographer|photography|studio": (r"photograph", r"\bphotograph|\bstudio"),
    "recruitment|staffing|consultancy|hr": (r"employment|staffing|recruit", r"\bconsultan|\brecruit|\bstaffing|\bplacement"),
}


def store():
    parts = str(DATA / "overture" / "*" / "parts" / "*.parquet").replace("\\", "/")
    con = duckdb.connect()
    con.execute(f"SET memory_limit='4GB'; SET temp_directory='{(CACHE / 'duckdb').as_posix()}'; SET max_temp_directory_size='6GB'; SET threads=8")
    con.execute(f"CREATE VIEW place AS SELECT * FROM read_parquet('{parts}')")
    return con


def niche_rules(niche):
    """(category regex, name regex, how it was understood)."""
    n = re.sub(r"\s+", " ", niche.lower().strip())
    best = None
    for keys, rule in NICHES.items():
        for k in keys.split("|"):
            if n == k or n == k + "s" or n + "s" == k:
                return (*rule, f"known niche '{k}'")
            if re.search(rf"\b{re.escape(k)}s?\b", n) and (best is None or len(k) > best[1]):
                best = (rule, len(k), k)
    if best:
        return (*best[0], f"known niche '{best[2]}'")
    words = [w.rstrip("s") for w in re.findall(r"[a-z0-9]+", n) if len(w) > 2]
    if not words:
        raise ValueError("Tell me a niche, for example: dentist")
    return ("|".join(map(re.escape, words)), r"\b" + r"|\b".join(map(re.escape, words)), "matched your words against categories and names")


def city_box(city, con):
    """Bounding box of a city, learnt from the places that carry its name (robust 2-98 % range)."""
    q = """SELECT quantile_cont(lon,0.02), quantile_cont(lat,0.02), quantile_cont(lon,0.98), quantile_cont(lat,0.98), count(*)
           FROM place WHERE lower(locality)=lower(?)"""
    return con.execute(q, [city]).fetchone()


ALIASES = {"bangalore": ["bengaluru", "bangalore"], "bengaluru": ["bengaluru", "bangalore"], "mumbai": ["mumbai", "bombay", "navi mumbai", "thane"],
           "delhi": ["delhi", "new delhi"], "kolkata": ["kolkata", "calcutta", "howrah"], "chennai": ["chennai", "madras"], "gurgaon": ["gurgaon", "gurugram"],
           "gurugram": ["gurgaon", "gurugram"], "kochi": ["kochi", "cochin", "ernakulam", "kakkanad", "aluva", "edappally", "kalamassery"], "cochin": ["kochi", "cochin", "ernakulam"],
           "trivandrum": ["thiruvananthapuram", "trivandrum"], "thiruvananthapuram": ["thiruvananthapuram", "trivandrum"], "pune": ["pune", "pimpri-chinchwad", "pimpri chinchwad"]}


_SHARED_DEEP = tuple("." + s for s in SHARED if s.count(".") > 1)
_GOV = re.compile(r"\.(gov|nic)\.in$")


@lru_cache(maxsize=200_000)
def website_kind(url):
    """own | shared | none, and the owner domain."""
    if not url:
        return "none", None
    u = url if "://" in url else "http://" + url
    h = host_of(u)
    if not h or "." not in h:
        return "none", None
    d = owner_domain(h)
    if d in SHARED or h in SHARED or h.endswith(_SHARED_DEEP) or _GOV.search(h) or on_never_list(u):
        return "shared", d
    return "own", d


def pick(niche, city=None, country="IN", limit=500, need_site=True, chain_over=25):
    """Companies (one per own domain, else per phone) with their places. L0 rows only: nothing here was checked."""
    con = store()
    cat, name, how = niche_rules(niche)
    where, args = ["country = ?", "(regexp_matches(coalesce(category,'') , ?) OR regexp_matches(coalesce(basic_category,''), ?) OR regexp_matches(lower(coalesce(name,'')), ?))",
                   "coalesce(status,'open') NOT LIKE '%closed%'"], [country, cat, cat, name]
    if city:
        names = ALIASES.get(city.lower(), [city.lower()])
        where.append("(lower(locality) IN (SELECT unnest(?)) OR lower(address) LIKE ?)")
        args += [names, f"%{city.lower()}%"]
    rows = con.execute(f"""SELECT id,name,category,basic_category,confidence,websites,phones,emails,address,locality,postcode,region,country,lon,lat,datasets,licences,release,
        regexp_matches(coalesce(category,'')||' '||coalesce(basic_category,''), ?) AS by_cat FROM place WHERE {' AND '.join(where)}
        ORDER BY by_cat DESC, confidence DESC""", [cat, *args]).fetchall()
    cols = [d[0] for d in con.description]
    by, order = defaultdict(list), []
    for r in rows:
        d = dict(zip(cols, r))
        site = next((w for w in d["websites"] or [] if website_kind(w)[0] == "own"), None)
        key = website_kind(site)[1] if site else None
        if not key:
            if need_site:
                continue
            key = "tel:" + d["phones"][0] if d["phones"] else "place:" + d["id"]
        d["site"] = site
        if key not in by:
            order.append(key)
        by[key].append(d)
    out = []
    for k in order:
        ps = by[k]
        if len(ps) > chain_over:
            continue
        p = ps[0]
        out.append({"key": k, "name": p["name"], "website": p["site"], "category": p["category"], "places": len(ps), "address": p["address"], "city": p["locality"],
                    "postcode": p["postcode"], "region": p["region"], "country": p["country"], "lat": p["lat"], "lon": p["lon"], "confidence": p["confidence"],
                    "l0_phones": sorted({x for q in ps for x in q["phones"] or []}), "l0_emails": sorted({x.lower() for q in ps for x in q["emails"] or []}),
                    "source": f"Overture Maps places {p['release']}", "source_id": p["id"], "licence": "; ".join(sorted({x for q in ps for x in q["licences"] or []})),
                    "datasets": "; ".join(sorted({x for q in ps for x in q["datasets"] or []})), "names": sorted({q["name"] for q in ps if q["name"]})[:20]})
        if len(out) >= limit:
            break
    return out, {"understood": how, "category_rule": cat, "name_rule": name, "places_matched": len(rows), "companies": len(by)}
