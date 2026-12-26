"""Phones, emails and useful links from a company's own page. Published values only: nothing is guessed or completed.

Every value says how it was found (`how`: tel_link, mailto_link, json_ld, microdata, page_text) and `why` in plain words. What looked like a contact but
is not one (sample numbers of a website template, the web designer's own number, GST and order numbers, prices, another company's address)
is listed under `dropped` with the reason, so a wrong rule can be seen and corrected."""
import difflib
import html as _html
import json
import os
import re
import urllib.parse
from collections import Counter

import phonenumbers as pn
from selectolax.lexbor import LexborHTMLParser

from ..fetch.guard import host_of, on_never_list, owner_domain
from .dom import clean

# Boxes of a job, not of a person. Our own list plus the business part of mixmaxhq/role-based-email-addresses src/index.js
# (commit fc673f16a1c9, MIT License, Copyright (c) 2015 Mixmax, Inc). Left out on purpose: places, first names and words such as "smile" or "la".
ROLE = set("""info contact contactus sales support help hello enquiry enquiries inquiry inquiries admin office careers career jobs job hr
recruitment hiring talent marketing service services customercare customerservice customersupport care feedback mail email reception
frontdesk booking bookings reservation reservations appointment appointments accounts account billing finance purchase orders order
team business partner partners partnership media press pr legal privacy grievance webmaster connect reachus query queries general
admissions admission principal college school clinic hospital hotel helpdesk operations export exports import trade corporate
projects tender tenders it tech dispatch logistics store shop online web headoffice ho branch enq reach write ask doctor dentist referral
referrals wholesale retail grievances placement placements bd rfq quote quotes estimate estimates studio
acquisition ads advertise advertising affiliate affiliates agency agents bizdev branding businessdevelopment campaign campaigns commercial content
corporatesales creative deals digital ecommerce franchise fundraising growth leads mkt mktg news newbusiness newsletter newsletters offers outreach partnerships
presales publisher publishers publishing sale salesteam seo socialmedia sponsorship subscriptions
administrator administrators chat clientservices complaint complaints crm customer customerfeedback customerservices customersuccess customers emergency faq
information itsupport maintenance questions reporting reports request requests response security servicedesk suggestions technical techsupport tickets
calendar conference event events invitations meeting meetings rsvp schedule webinar webinars workshop workshops
academy accountant accounting accountspayable advice administration adm alumni analytics applications apply associates auctions benefits bids biz catering central chef client
clients coach coaching committee communication communications community company compliance concierge consultant consultants consulting contracts coordinator copyright corp council course courses
data delivery design designer designers dev developer developers development director directors directory donate donations donors dpo editor editorial editors education employment
engineering engineers enquire enquires enrollment enterprise executive executives expenses expert experts facilities faculty fulfillment general grants graphics group
humanresources hosting ideas implementation inbound innovation insights insurance integration international internship internships investment investor investors investorrelations invoice invoices invoicing ir
join lab labs laboratory launch learning leasing library licensing logistic mailbox management manager managers master member members membership merchant merchants
network office officemanager onboarding ops owners parts payment payments payroll people personnel planning platform post president production products procurement product
program programs project property purchases purchasing qa quality recruit recruiter recruiters recruiting refunds register registrar registration rentals reservas returns revenue
secretary secretariat shareholders shipping site software solutions staff strategy student students submissions supervisor suppliers supply tax teachers technology technik tender time tour tours
trainers training transport travel treasurer trustees vendor vendors volunteer volunteers warehouse webadmin website welcome workshop inbox desk rent estimating cv comms invest oem quotation quotations opportunities spares spare hire repairs salesoffice accountsreceivable
ventas vendas compras contacto contato comercial administracion reservaciones recepcion kontakt vertrieb verkauf bestellung buchhaltung einkauf bewerbung contabilidad
presse recrutement secretariat comptabilite accueil commande biuro zentrale vorstand md ceo cto cfo coo vp gm pm hod""".split())
STRONG = {"info", "contact", "enquiry", "enquiries", "inquiry", "inquiries", "office", "support", "reception", "admin", "hello", "customercare", "bookings", "booking"}   # with any other word
AREA = set("""uk us usa eu uae in ind india de fr nl es it ie ca au nz sg my asia europe africa pacific scandinavia americas global intl world dubai mumbai delhi newdelhi ncr noida gurgaon gurugram pune bangalore bengaluru blr chennai
hyderabad hyd kolkata kochi cochin kerala ahmedabad surat jaipur indore nagpur london north south east west central apac emea mea""".split())
NOREPLY = re.compile(r"^(?:.*[._-])?(?:no|do[._-]?not|dont|never)[._-]?(?:reply|replay|response|respond|answer)(?:[._-].*|\d*)$|^(?:mailer-?daemon|postmaster|hostmaster|bounces?|abuse|spam|junk|devnull|nobody|root|www-data|listserv|majordomo|"
                     r"unsubscribe|undisclosed-recipients|auto-?(?:confirm|reply)|automated|notifications?|alerts?)(?:[._+-].*|\d*)$", re.I)
BAD_EMAIL_DOMAIN = re.compile(r"^(example\w*|(?:your|my|our|the|any|some)?-?(?:domain|site|website|company|companyname|business|store|email|mail|e-?mail|organi[sz]ation|brand|shop|server|host|name)(?:-?name|here)?|"
                              r"test|tests|demo|sample|dummy|placeholder|template|theme|sentry|sentry-next|address|abc|xyz|xxx+|lorem|ipsum|reallygreatsite|acme|johndoe)\.[a-z.]{2,12}$|"
                              r"\.(png|jpe?g|gif|webp|svg|css|js|avif|pdf|mp4|woff2?)$|(^|\.)(sentry|wixpress|sentry-next|example)\.|(^|\.)(godaddy|themeforest|envato|themezhut|templatemonster|colorlib|html5up|bootstrapmade|"
                              r"themefisher|elementor|squarespace|wixsite|webador|squareup)\.(com|net|io)$|wordpress\.(com|org)$", re.I)
SAMPLE_LOCAL = re.compile(r"^(name|your|you|user|username|xyz|abc|abcd|test|testing|demo|sample|dummy|example|email|e-?mail\.?address|someone|"
                          r"somebody|john|jane|(john|jane)[._]?(doe|smith)|first\.?name|last\.?name|nome\.cognome|nombre\.apellidos?|vorname\.nachname|max\.mustermann|prenom\.nom|first\.last|first(name)?[._]?last(name)?|full\.?name|your[._-]?(e?-?mail|name|id|company|address)\w*|my[._-]?(e?-?mail|name))$", re.I)
FREEMAIL = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "yahoo.co.uk", "hotmail.com", "hotmail.co.uk", "outlook.com", "outlook.in", "rediffmail.com", "live.com", "live.in", "live.co.uk",
            "icloud.com", "me.com", "mac.com", "ymail.com", "aol.com", "protonmail.com", "proton.me", "zoho.com", "zohomail.in", "zohomail.com", "msn.com", "rocketmail.com", "btinternet.com", "sky.com", "gmx.com",
            "gmx.de", "gmx.net", "web.de", "t-online.de", "orange.fr", "free.fr", "wanadoo.fr", "comcast.net", "mail.com", "sify.com", "vsnl.com", "vsnl.net", "bsnl.in", "eth.net", "yandex.com", "mail.ru", "qq.com", "163.com"}
TRADE = re.compile(r"clinic|dent(?:al|ist|istry|cares?)|hospital|interiors?|architects?|studio|designs?(?!er)|enterprises?|traders|industr|hotel|resort|school|academy|institute|jewell|textile|motors|travels|realty|"
                   r"builders?|construct|solutions|services|engineer(?:s|ing)|furnitur|kitchens?|stores?|office|smiles?(?=clinic|care|dental)", re.I)
EMAIL = re.compile(r"(?<![\w.+%-])([a-z0-9][a-z0-9._%+-]{0,63})@((?:[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?\.)+[a-z]{2,24})(?![\w-])", re.I)
OBF = re.compile(r"([a-z0-9._%+-]{2,40})\s*[\[({]\s*at\s*[\])}]\s*([a-z0-9-]{2,60})\s*[\[({]\s*dot\s*[\])}]\s*([a-z.]{2,12})", re.I)
KIND = [("contact", r"contact|reach[- ]?us|get[- ]in[- ]touch|enquir|locate[- ]us|our[- ]offices?"),
        ("careers", r"career|jobs?\b|join[- ]us|work[- ]with[- ]us|vacanc|hiring|openings?"),
        ("about", r"about|who[- ]we[- ]are|company[- ]profile|overview"),
        ("services", r"services?|products?|solutions?|what[- ]we[- ]do|treatments?|courses?|offerings?"),
        ("partners", r"partners?|clients?|customers?|associat|member|affiliat|accredit|exhibit")]
KIND = [(k, re.compile(p, re.I)) for k, p in KIND]
SOCIAL = {"linkedin.com": "linkedin", "facebook.com": "facebook", "instagram.com": "instagram", "twitter.com": "x", "x.com": "x",
          "youtube.com": "youtube", "wa.me": "whatsapp", "api.whatsapp.com": "whatsapp"}


BUILDERS = {"squarespace.com", "webnode.com", "webnode.page", "jimdofree.com", "jimdosite.com", "strikingly.com", "mystrikingly.com", "godaddysites.com", "site123.me", "ueniweb.com", "carrd.co", "yolasite.com", "tripod.com", "bravesites.com",
            "wordpress.com", "weebly.com", "webflow.io", "myshopify.com", "wixsite.com", "wixstudio.com", "blogspot.com", "square.site", "business.site", "odoo.com", "zohosites.com", "zohosites.in", "dudaone.com"}     # each address under these is another company's site


def cf_decode(hexs):
    """Cloudflare's own email display encoding (the address the site shows to every visitor)."""
    try:
        b = bytes.fromhex(hexs)
        return bytes(c ^ b[0] for c in b[1:]).decode("utf-8", "replace")
    except ValueError:
        return ""


def clean_email(s):
    s = _html.unescape(urllib.parse.unquote(s or "")).strip().strip(".,;:<>()[]\"'").lower()
    m = EMAIL.fullmatch(s)
    if not m or BAD_EMAIL_DOMAIN.search(m.group(2)) or re.match(r"(?:www|demo|staging|test|dev)\.", m.group(2)) or len(s) > 100:
        return None
    if re.fullmatch(r"[0-9a-f]{16,}", m.group(1)) or SAMPLE_LOCAL.match(m.group(1)) or NOREPLY.match(m.group(1)):
        return None
    return s


def email_type(e, own_domain=None):
    """role | brand | personal_name | unknown. Only role and brand addresses are exported by default."""
    local, dom = e.split("@", 1)
    base = re.sub(r"[\d._-]+", " ", local).strip()
    words = base.split()
    brand = re.sub(r"\W", "", (own_domain or "").split(".")[0])
    flat = base.replace(" ", "")
    fits = lambda x: x in ROLE or x in AREA or len(x) > 2 and x in brand  # noqa: E731
    two = lambda x: any(x[:i] in ROLE and x[i:] in ROLE for i in range(3, len(x) - 2))  # noqa: E731    salesoffice.hamburg
    if flat in ROLE or STRONG & set(words) or any(map(two, words)) or words and all(w in AREA and (len(w) > 2 or w in ("uk", "us", "eu")) for w in words) or words and any(w in ROLE for w in words) and all(map(fits, words)) or \
            any(flat[:i] in ROLE and fits(flat[i:]) or fits(flat[:i]) and flat[i:] in ROLE for i in range(2, len(flat) - 1)):
        return "role"                                                       # sales, sales.uk, uksales, referralsupport; not md.imran or john.sales
    if brand and any(flat[:i] in brand and flat[i:] in brand for i in range(4, len(flat) - 3)):
        return "brand"                                                      # penralltbooks@gmail.com of penralltgallerybookshop
    if brand and len(flat) >= 4 and (flat in brand or brand in flat or all(len(w) > 3 and w in brand or w in AREA or len(w) == 2 for w in words)):
        return "brand"
    if any(map(TRADE.fullmatch, words)) or TRADE.search(flat) and not re.fullmatch(r"[a-z]+[._][a-z]+", local):                                                  # roseclinickochi@gmail.com belongs to a clinic, not to a person
        return "brand"
    if dom in FREEMAIL or re.fullmatch(r"[a-z]+[._][a-z]+", local):
        return "personal_name"
    return "unknown"


def phone_kind(num):
    t = pn.number_type(num)
    T = pn.PhoneNumberType
    return {T.MOBILE: "mobile", T.FIXED_LINE: "fixed", T.FIXED_LINE_OR_MOBILE: "fixed_or_mobile", T.TOLL_FREE: "toll_free",
            T.SHARED_COST: "shared_cost", T.PREMIUM_RATE: "premium", T.UAN: "uan", T.VOIP: "voip"}.get(t, "unknown")


def norm_phone(s, region="IN"):
    try:
        n = pn.parse(s, region)
    except pn.NumberParseException:
        return None
    return n if pn.is_valid_number(n) else None


def e164(n):
    return pn.format_number(n, pn.PhoneNumberFormat.E164)


# words that make the digits after them something else than a phone. The first group speaks for itself, the second needs "no", "number" or "id".
JUNK_CTX = re.compile(r"(?<![\w@.])(?:(?:gst(?:in)?|p\.? ?iva|partita iva|c\.? ?f\.|codice fiscale|siret|siren|ust-?id\w*|steuernummer|hrb|nif|cif|nip|regon|krs|abn|acn|cnpj|pan|cin|tin|tan|vat|din|llpin|isbn|issn|fssai|udyam|udyog|rera|iso|ifsc|micr|swift|iban|hsn|sac|sku|ean|upc|asin|imei|doi|aadhaa?r|pin ?code|zip ?code|postcode|version|lat(?:itude)?|"
                      r"long?(?:itude)?|price|mrp|cost|total|amount|salary|(?<!mail )(?<!e-mail )(?<!whatsapp )(?<!skype )id)\W{0,12}(?:no|number|num|code)?|"
                      r"(?:invoice|order|licen[cs]e|lic|reg(?:d|n|istration)?|policy|a/c|account|acc?t|patent|tender|ref(?:erence)?|cert(?:ificate)?|membership|application|roll|serial|file|model|part|item|product|company|charity|"
                      r"tracking|docket|case|bill|batch|employer|trademark)\W{0,4}(?:no|number|num|id|code|#)|(?<![\w@.])(?:vat|tax|btw|iva|ust|tva|cvr|coc|kvk|siren|siret|mwst)\W{0,4}(?:id|no|nr|number)?\W{0,4}[a-z]{2})\W{0,8}$|(?:₹|\brs\.?|\binr|us\$|\$|€|£)\s?$", re.I)
JUNK_AFTER = re.compile(r"^[a-z0-9@]|^ ?(?:/-|%|sq\b|sqft|km\b|kms\b|kg\b|years?\b|yrs\b|inr\b|rs\b|usd\b|lakhs?\b|crores?\b|students?\b|users?\b|views?\b|followers?\b|reviews?\b|downloads?\b)", re.I)
FAX = re.compile(r"(?:\b(?:tele)?fax\b(?: ?\([a-z ]{1,20}\)|: ?(?![a-z &]*(?:tel|phone|call|mob))[a-z &]{3,40}:?)?|(?:^|[\s|/])f(?= ?[:.])|(?:^|\n)\s*t\s*\n[^\n]*\n\s*f(?=\s*\n)|[\uf1ac\uf02f\ue103])[^a-z\uf095\ue090]{0,20}$", re.I)      # the three signs are the fax and printer icons of common icon fonts
PUBLIC = {"+448001111": "childline", "+443031231113": "information commissioner", "+443001232040": "action fraud", "+44800555111": "crimestoppers", "+448000234567": "financial ombudsman",
          "+448001116768": "financial conduct", "+448082231133": "citizens advice", "+443001231100": "acas", "+448088005000": "nspcc"}
BODY = re.compile(r"\b(ICO|Information Commissioner|Samaritans|Childline|Citizens Advice|Action Fraud|Crimestoppers|Ombudsman|Financial Conduct Authority|HMRC|Police|Ambulance|NSPCC|Consumer Helpline|Cyber ?Crime)\b[^.\d]{0,45}$")
PHONEWORD = re.compile(r"\b(?:tel|ph|phone|telephone|call|mobile|mob|cell|text|whatsapp|contact|toll|dial|fax|t|p|m)\b", re.I)
TELFAX = re.compile(r"\b(?:tel|ph|phone|telephone|call|t)\W{0,5}(?:no\W{0,3})?(?:and|&|/|cum)?\W{0,3}fax\b[^a-z]{0,20}$", re.I)
CREDIT = re.compile(r"(?:\b(?:web\s?-?site|web|site|theme|template|seo|digital marketing|software|app)\b[^.]{0,30}?\bby\b|\b(?:web|web\s?-?site)\s?(?:design|develop)\w*(?:\s?(?:&|and)\s?\w+)?\s?[:\-–]|"
                    r"\b(?:developed|powered|maintained|hosted|marketed|promoted|optimi[sz]ed)\b[^.]{0,14}?\bby\b)(?P<who>.{0,60})$", re.I | re.S)
CREDIT_FOOT = re.compile(r"\b(?:design(?:ed)?|creat(?:ed|ion)|craft(?:ed)?|made|built|conceptuali[sz]ed)\b[^.]{0,24}?\bby\b(?P<who>.{0,60})$", re.I | re.S)
OWNWORDS = re.compile(r"\b(call|phone|ph|tel|telephone|mobile|mob|whatsapp|contact|e-?mail|address|appointments?|enquir(?:y|ies)|reach|book|office|head ?office|branch|clinic|copyright|all rights)\b|©", re.I)
SPAM = re.compile(r"slot\s?gacor|\btogel\b|situs\s(?:slot|judi|toto)|\bjudi\b|bandar\s?(?:slot|toto)|toto\s?(?:macau|slot|togel)|\brtp\s(?:slot|live|tertinggi)|link alternatif|slot\s?(?:online|dana|deposit|qris)|"
                  r"maxwin|scatter\s(?:hitam|mahjong)|casino\s?(?:online|trực tuyến)|nhà cái|cá cược|kèo nhà cái|nổ hũ|bắn cá|deneme bonusu|bahis\s(?:sitesi|siteleri)|canlı bahis", re.I)
RUN7 = re.compile(r"(?:0123456|1234567|2345678|3456789|4567890|9876543|8765432|7654321|6543210)")


def sample_number(num):
    """1234567890, 98765 43210, 99999 99999 and the numbers regulators keep for films and templates"""
    d, cc = str(num.national_number), num.country_code
    return bool(len(set(d)) <= 2 or RUN7.search(d) or cc == 1 and d[3:6] == "555" and d[6:8] in ("01", "12") or
                len(d) == 10 and d[3:8] == "55501" or cc == 41 and d == "223456677" or                 # (603) 555-0123 read with another country's code
                cc == 44 and re.match(r"(?:2079460|1(?:1[345678]|[23456]1)4960|1914980|1632960|2920180|2896496|7700900|8081570|9098790|3069990)\d{3}$", d) or
                cc == 61 and re.match(r"(25550|35550|75550|85550|491570)", d))


CCTLD = {"uk": "GB", "in": "IN", "ae": "AE", "au": "AU", "nz": "NZ", "ca": "CA", "us": "US", "de": "DE", "fr": "FR", "es": "ES", "it": "IT", "nl": "NL", "be": "BE", "ch": "CH", "at": "AT", "ie": "IE", "pl": "PL", "pt": "PT", "se": "SE",
         "no": "NO", "dk": "DK", "fi": "FI", "sg": "SG", "my": "MY", "id": "ID", "ph": "PH", "th": "TH", "vn": "VN", "jp": "JP", "kr": "KR", "cn": "CN", "hk": "HK", "tw": "TW", "lk": "LK", "bd": "BD", "np": "NP", "pk": "PK", "za": "ZA",
         "ng": "NG", "ke": "KE", "gh": "GH", "eg": "EG", "sa": "SA", "qa": "QA", "kw": "KW", "om": "OM", "bh": "BH", "tr": "TR", "il": "IL", "br": "BR", "mx": "MX", "ar": "AR", "cl": "CL", "ru": "RU", "ua": "UA", "ro": "RO", "gr": "GR", "cz": "CZ", "hu": "HU"}
NAMES = {"india": "IN", "united kingdom": "GB", "uk": "GB", "england": "GB", "scotland": "GB", "wales": "GB", "great britain": "GB", "usa": "US", "united states": "US", "united states of america": "US", "uae": "AE",
         "united arab emirates": "AE", "germany": "DE", "deutschland": "DE", "france": "FR", "australia": "AU", "canada": "CA", "singapore": "SG", "ireland": "IE", "netherlands": "NL", "new zealand": "NZ", "south africa": "ZA"}


STATES = "AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC|" \
         "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|" \
         "Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|" \
         "Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming"


TAGS = re.compile(r"<(script|style|svg)\b.*?</\1\s*>|<!--.*?-->|<[^>]*>", re.S | re.I)


def guess_region(url, html, listed=None):
    """Which country's way of writing phone numbers applies: web address, then the stated address country, then
    a vote of the international numbers, postcodes and country names on the page. `listed` = the country a register or map gives for the
    company: it decides when the page says little, but an American site is read the American way even if a British list names it."""
    cc = CCTLD.get(host_of(url).rsplit(".", 1)[-1])
    if cc:
        return cc
    votes = Counter()
    m = re.search(r'"addressCountry"\s*:\s*(?:\{[^}]*"name"\s*:\s*)?"([^"]{2,40})"', html)
    if m:
        v = m.group(1).strip()
        cc = v.upper() if len(v) == 2 and v.upper() in pn.SUPPORTED_REGIONS else NAMES.get(v.lower())
        if cc:
            votes[cc] += 3
    seen, head = set(), html[:20_000]
    calls = re.findall(r'href=["\']tel:\s*(?:\+|%2B|00)(\d{8,14})', html)[:20]
    html = TAGS.sub(">", html)                                             # what is left is a tenth of the page and is searched ten times faster
    for x in calls + re.findall(r"\+(\d[\d ().-]{7,17}\d)", html)[:40]:
        x = re.sub(r"\D", "", x.replace("(0)", ""))
        try:
            n = pn.parse("+" + x, None)
        except pn.NumberParseException:
            continue
        if x not in seen and pn.is_valid_number(n):
            seen.add(x)
            votes[pn.region_code_for_number(n)] += 2
    votes["GB"] += min(3, len(set(re.findall(r"\b(?:[A-Z]{1,2}\d[A-Z\d]?) \d[ABD-HJLNP-UW-Z]{2}\b", html)))) + bool(re.search(r"\bUnited Kingdom\b|, (?:England|Scotland|Wales)\b|>\s*England\b", html))
    votes["US"] += 2 * min(2, len(set(re.findall(rf"\b(?:{STATES}),? \d{{5}}(?:-\d{{4}})?\b", html))))
    votes["CA"] += 2 * min(2, len(set(re.findall(r"\b[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z] \d[ABCEGHJ-NPRSTV-Z]\d\b", html))))
    mails = {x.lower().split(".", 1)[1].rsplit(".", 1)[-1] for x in re.findall(r"@([\w-]+\.[\w.-]*[a-z]{2})\b", html, re.I)[:40]}
    for x in {CCTLD.get(x) for x in mails} - {None}:                         # a .com page that answers from an address in .co.uk
        votes[x] += 1
    votes["IN"] += bool(re.search(r"\bIndia\b", html)) + bool(re.search(r"₹|\bGSTIN?\b|\bPvt\b", html)) + min(2, len(set(re.findall(r"(?i:\b(?:pin|pincode|india|[a-z]{4,})) ?[-–:,.]? ?\b([1-8]\d{2} ?\d{3})\b(?=\s*[>,.]\s*(?:India|>))", html))))
    valid = lambda x, r: pn.is_valid_number_for_region(pn.parse(x, r), r)     # noqa: E731
    dial = r"(?<![\d+(.-])%s(?![\d.-]|\s?%%)"
    votes["US"] += 2 * min(2, sum(valid(x, "US") for x in set(re.findall(dial % r"\(?(?:[2-5]\d\d|8(?:00|33|44|55|66|77|88))\)?[-. ]\d{3}[-. ]\d{4}", html)[:20])))
    for x in list(dict.fromkeys(re.findall(r"(?<![\d+(.-])\([2-9]\d\d\) ?\d{3}-\d{4}(?![\d.-])", html)))[:2]:       # (613) 728-6946 is written like that in North America only
        n = pn.parse(x, "US")
        if pn.is_valid_number(n):
            votes[pn.region_code_for_number(n) or "US"] += 2
    if not votes["IN"] and listed != "IN":                                    # 712-579-1322; in India a mobile number can look like that
        votes["US"] += 2 * min(1, sum(valid(x, "US") for x in set(re.findall(dial % r"[6-9]\d\d-\d{3}-\d{4}", html)[:20])))
    home = {"GB": 0, "IN": 0}
    for x in set(re.findall(dial % r"\(?0\d{2,4}\)?[- ]\d{3,4}[- ]?\d{3,4}", html)[:30] + re.findall(dial % r"[6-9]\d{4} ?\d{5}", html)[:30]):
        a, b = valid(x, "GB"), valid(x, "IN")                                 # 020 2544 2311 rings in Pune only, 020 7946 1234 in London only
        if a != b:
            home["GB" if a else "IN"] += 1
    for k, n in home.items():
        votes[k] += min(2, n)
    m = re.search(r'<html[^>]*\slang=["\']?[a-z]{2}[-_]([A-Za-z]{2})\b|og:locale["\'][^>]*content=["\'][a-z]{2}_([A-Z]{2})\b', head)
    cc = (m.group(1) or m.group(2) or "").upper() if m else ""
    if cc in pn.SUPPORTED_REGIONS and cc != "US":                             # en-US is what most page builders write when nobody chose
        votes[cc] += 1
    if listed:
        votes[listed] += 1.5
    best = votes.most_common(1)[0]
    return best[0] if best[1] > 0 and best[0] else "IN"


def _numbers(text, region, cap=1500):
    """Phone numbers in running text -> (number, raw, start, end). The library's matcher is slow on long pages, so it only sees the short
    pieces that hold seven or more digits close together."""
    pos = n = 0
    for line in text[:600_000].split("\n"):
        if len(line) > 6:
            for w in DENSE.finditer(line):
                d = sum(c.isdigit() for c in w.group(0))
                if d > 60 or re.fullmatch(r"\d{14,}", w.group(0)):
                    continue
                n += 1
                if n > cap:
                    return
                for m in pn.PhoneNumberMatcher(w.group(0), region, leniency=pn.Leniency.VALID, max_tries=30):
                    yield m.number, m.raw_string, pos + w.start() + m.start, pos + w.start() + m.end
        pos += len(line) + 1


PIN = re.compile(r"(?<![\d+-])[1-9]\d{2} ?\d{3}(?![\d-])|\b[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}\b|(?<=[A-Z]{2} )\d{5}(?!\d)")
DATED = re.compile(r"(?<!\d)(?:19|20)\d\d[-/.](?:0?[1-9]|1[0-2])[-/.]\d|(?<!\d)(?:0?[1-9]|[12]\d|3[01])[-/.](?:0?[1-9]|1[0-2])[-/.](?:19|20)\d\d(?!\d)|(?<!\d)(?:19|20)\d\d ?[-–] ?(?:19|20)\d\d(?!\d)")
DENSE = re.compile(r"[+(\[]{0,2}\d(?:[\s().\-\u2010-\u2015\u2212/\[\]+]{0,3}\d){6,}")


def own_profile(ls, own, kind):
    """Which of the page's links to one network is the company's own: the one that carries its name, else one in the header or footer.
    Partners, members and share buttons link to the same networks."""
    good = {}
    for u, a in ls:
        p = urllib.parse.urlsplit(u)
        path = p.path.strip("/").lower()
        if kind != "whatsapp" and (not path or re.match(r"(sharer?|share|intent|home|login|hashtag|search|sharearticle|sharing|dialog)(\.php)?(/|$)", path)):
            continue
        if kind == "whatsapp" and not re.search(r"\d{8,}", path + p.query):
            continue                                                         # "send this page to a friend"
        k = path if kind != "whatsapp" else path + p.query
        if k in good:
            continue
        name = re.sub(r"\W", "", re.sub(r"^(company|in|school|channel|user|c|pages|groups|showcase)/", "", path))
        label = re.sub(r"\W", "", own.split(".")[0]).lower()
        m = difflib.SequenceMatcher(None, name, label, autojunk=False).find_longest_match().size if name and label else 0
        frame = inside = False
        x = a
        for _ in range(25):
            x = x.parent
            if x is None or x.tag in ("body", "html"):
                break
            s = f"{x.attributes.get('class') or ''} {x.attributes.get('id') or ''}"
            frame = frame or x.tag in ("footer", "header", "nav") or bool(re.search(r"foot|header|social|topbar|top-bar", s, re.I))
            inside = inside or x.tag in ("dl", "article", "table") or bool(re.search(r"(^|[\s_-])(modal|popup|card|member|partner|testimonial|team)", s, re.I))
        good[k] = (3 * (m >= min(4, len(label)) and m >= 0.5 * len(label)) + 2 * frame - 2 * inside, u)
    if not good:
        return None
    best = max(good.values(), key=lambda x: x[0])                            # the first one of equals
    return None if best[0] <= 0 and len(good) >= 3 or best[0] < 0 else best[1]


def _around(a, seen, cap=170):
    """(text of the small box this link sits in, text before the link inside that box, in the footer?)"""
    own, up = clean(a.text(separator=" ")), a.parent
    t = own
    for _ in range(4):
        if up is None or up.tag in ("body", "html"):
            break
        if up.mem_id not in seen:                                           # one big list holds a thousand links: measure it once
            x = up.text(separator=" ")
            seen[up.mem_id] = clean(x) if len(x) <= 900 else None
        x = seen[up.mem_id]
        if x is None or len(x) > cap:
            break
        t, up = x, up.parent
    i = t.find(own) if own else -1
    foot, x = False, a
    for _ in range(25):
        x = x.parent
        if x is None:
            break
        if x.tag == "footer" or re.search(r"foot", f"{x.attributes.get('class') or ''} {x.attributes.get('id') or ''}", re.I) and x.tag not in ("body", "html"):
            foot = True
            break
    return t, t[:i] if i > 0 else "", foot


def _credit(before, foot):
    """The text before a contact says that someone else made this website -> True"""
    before = clean(before[-120:]) + " "
    m = CREDIT.search(before) or (CREDIT_FOOT.search(before) if foot else None)
    return bool(m and not OWNWORDS.search(m.group("who")))


def read(html, url, region=None):
    """-> dict(title, h1, text, phones, emails, links, social, org, lang, dropped, region). `region` = the company's country if it is known; the site itself may say otherwise."""
    region = guess_region(url, html, region)
    t = LexborHTMLParser(html)
    own = owner_domain(host_of(url))
    if own in BUILDERS and host_of(url).removeprefix("www.") != own:
        own = host_of(url).removeprefix("www.")
    base = url
    b = t.css_first("base[href]")
    if b:
        base = urllib.parse.urljoin(url, b.attributes.get("href") or "")
    phones, emails, links, social, dropped, makers = {}, {}, [], {}, [], set()
    profiles = {}
    boxes, others = {}, []

    def drop(v, why):
        if len(dropped) < 60 and all(x["value"] != v for x in dropped):
            dropped.append({"value": v, "why": why})

    def add_phone(num, how, raw, why=""):
        k = e164(num)
        if sample_number(num):
            return drop(k, "a sample number, not a real one")
        if region == "IN" and num.country_code == 91 and re.fullmatch(r"\(?8(?:00|33|44|55|66|77|88)\)?[-. ]\d{3}[-. ]\d{4}", raw.strip()):
            return drop(k, "written like a toll-free number of the USA")
        if k not in phones or (how == "tel_link" and phones[k]["how"] != "tel_link"):
            phones[k] = {"value": k, "how": how, "raw": raw.strip()[:40], "type": phone_kind(num), "why": why[:120]}

    def add_email(s, how, why=""):
        e = clean_email(s)
        if e and e not in emails:
            emails[e] = {"value": e, "how": how, "type": email_type(e, own), "why": why[:120]}

    org, stated = {}, []
    for n in t.css('script[type="application/ld+json"]'):
        for o in _walk(_loads(n.text())):
            tp = o.get("@type")
            tp = tp if isinstance(tp, list) else [tp]
            if any(isinstance(x, str) and re.search(r"Organi[sz]ation|Business|Store|Corporation|Hotel|Restaurant|School|Hospital|Clinic|Dentist|Physician|Service$|Agent$", x) for x in tp):
                stated.append((o, next((x for x in tp if isinstance(x, str)), "")))
    for n in t.css('[itemprop~="telephone"], [itemprop~="email"]')[:200]:           # microdata: visible text, or a value in content= or href=
        v = n.attributes.get("content") or (n.attributes.get("href") if n.tag in ("a", "link", "area") else "") or n.text(separator=" ")
        box = n.parent
        while box is not None and "itemscope" not in box.attributes:
            box = box.parent
        tp = ((box.attributes.get("itemtype") or "") if box is not None else "").rstrip("/").rsplit("/", 1)[-1]
        if tp in ("Person", "Review", "JobPosting", "Offer", "Product"):
            continue
        o = {}
        for x in box.css("[itemprop]") if box is not None else []:            # the name and address of the same thing, not of something inside it
            k, up = x.attributes.get("itemprop"), x.parent
            while up is not None and "itemscope" not in up.attributes:
                up = up.parent
            if k in ("name", "url") and k not in o and up is not None and up.mem_id == box.mem_id:
                o[k] = x.attributes.get("content") or (x.attributes.get("href") if k == "url" else "") or x.text(separator=" ")
        v = urllib.parse.unquote(v or "").strip()
        for k in (n.attributes.get("itemprop") or "").split():
            if k in ("telephone", "email"):
                o[k] = re.sub(r"^(?:tel|mailto):", "", v, flags=re.I).split("?")[0]
        stated.append((o, tp or "marked up"))
        o["_how"] = "microdata"
    for n in t.css('.fax, [class*="fa-fax"], [class*="icon-fax"], [class*="fax-icon"]')[:20]:
        n.insert_before(" Fax: ")                                          # said with a picture only
    for a in t.css("a[href]"):
        h = (a.attributes.get("href") or "").strip()
        low = h.lower()
        if low.startswith("tel:"):
            raw = urllib.parse.unquote(h[4:].split(";")[0].split("?")[0])
            num = norm_phone(raw, region)
            if num:
                box, before, foot = _around(a, boxes)
                shown = a.text(separator=" ") or ""
                shown = norm_phone(shown, region) if re.fullmatch(r"[^\w+(]*(?:[A-Za-z]{1,9}\W{1,4}){0,3}\+?[\d ().\-–\xa0]{8,22}\W*", shown) else None
                if shown and shown.national_number != num.national_number and not sample_number(shown):
                    drop(e164(num), "the link rings another number than the one it shows")
                    num, raw = shown, a.text(separator=" ").strip()
                if _credit(before, foot):
                    drop(e164(num), f"belongs to the maker of the website: {box[:80]}")
                elif FAX.search(before) and not TELFAX.search(before):
                    drop(e164(num), "a fax number")
                else:
                    add_phone(num, "tel_link", raw, f"call link{' in the footer' if foot else ''}" + (f", next to: {before[-60:].strip()}" if before.strip() else ""))
        elif low.startswith("mailto:"):
            box, before, foot = _around(a, boxes)
            for x in urllib.parse.unquote(h[7:].split("?")[0]).split(","):
                if _credit(before, foot):
                    if clean_email(x):
                        drop(clean_email(x), f"belongs to the maker of the website: {box[:80]}")
                else:
                    add_email(x, "mailto_link", f"mail link{' in the footer' if foot else ''}" + (f", next to: {before[-60:].strip()}" if before.strip() else ""))
        elif "/cdn-cgi/l/email-protection#" in low:
            add_email(cf_decode(low.split("#", 1)[1]), "mailto_link")
        elif not low.startswith(("#", "javascript:", "data:", "whatsapp:", "sms:", "skype:")):
            try:
                full = urllib.parse.urljoin(base, h).split("#")[0]
            except ValueError:
                continue
            if not full.startswith("http"):
                continue
            hh = host_of(full)
            for d, nm in SOCIAL.items():
                if hh == d or hh.endswith("." + d):
                    profiles.setdefault(nm, []).append((full[:300], a))
            if owner_domain(hh) != own and not any(hh == d or hh.endswith("." + d) for d in SOCIAL):
                others.append((a, hh))
            if not on_never_list(full):
                links.append((full[:1000], re.sub(r"\s+", " ", a.text(separator=" ") or a.attributes.get("title") or "").strip()[:160]))
    for nm, ls in profiles.items():
        x = own_profile(ls, own, nm)
        if x:
            social[nm] = x
    for a, hh in others[-40:]:                                               # makers sign at the bottom of the page
        box, before, foot = _around(a, boxes)
        if _credit(before, foot) or re.search(r"\bweb\s?-?(?:site)?\s?(?:design|develop)|digital marketing (?:agency|company)", a.text(separator=" ") or "", re.I):
            makers.add(owner_domain(hh))
    for n in t.css("[data-cfemail]"):
        x = cf_decode(n.attributes.get("data-cfemail") or "")
        add_email(x, "page_text")
        if x:
            n.insert_before(f" {x} ")                                      # the text says "[email protected]" there
            n.decompose()
    title = t.css_first("title")
    h1 = t.css_first("h1")
    desc = t.css_first('meta[name="description"]')
    site_name = t.css_first('meta[property="og:site_name"]')
    lang = (t.css_first("html").attributes.get("lang") or "") if t.css_first("html") else ""
    frames = [urllib.parse.urljoin(base, f.attributes.get("src") or "") for f in t.css("frame[src]")][:3]
    t.strip_tags(["script", "style", "noscript", "svg", "template", "iframe"])
    text = re.sub(r"[ \t\xa0\u200b]+", " ", t.body.text(separator="\n") if t.body else "")
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    heads = f"{_t(title)} {_t(h1)} {(site_name.attributes.get('content') or '') if site_name else ''}"
    low = text.lower()
    tail = len(text) - max(600, len(text) // 8)                              # the last part of the page: where makers sign their work

    def said(i):
        return clean(text[max(0, i - 60):i].replace("\n", " "))[-45:]

    for m in EMAIL.finditer(text):
        if re.match(r"\.\.|…", text[m.end():m.end() + 2]):                   # "enquiries@abhi.org..." is an address cut short
            continue
        if _credit(text[max(0, m.start() - 110):m.start()], m.start() > tail):
            if clean_email(m.group(0)):
                drop(clean_email(m.group(0)), "belongs to the maker of the website")
            continue
        add_email(m.group(0), "page_text", f"written on the page after: {said(m.start())}")
    for m in OBF.finditer(text):
        add_email(f"{m.group(1)}@{m.group(2)}.{m.group(3)}", "page_text", f"written on the page after: {said(m.start())}")
    spots, spans = {}, []
    for num, raw, i, j in _numbers(text, region):
        before = text[max(0, i - 110):i]
        k = e164(num)
        spans.append((i, j))
        body = BODY.search(before)
        first = k not in spots
        spots.setdefault(k, i)
        if k in PUBLIC and PUBLIC[k] not in heads.lower() and PUBLIC[k] not in own or body and body.group(1).lower() not in heads.lower() and body.group(1).lower() not in own:
            drop(k, f"belongs to a public body ({PUBLIC.get(k) or body.group(1)})")
            phones.pop(k, None)
            continue
        if first and k in phones and phones[k]["how"] == "tel_link" and FAX.search(before) and not TELFAX.search(before):
            del phones[k]                                                   # fax numbers can be call links too
        if k in phones:
            continue
        if DATED.search(raw) or JUNK_CTX.search(before[-40:]) or JUNK_AFTER.match(text[j:j + 12]) or before[-1:].isalnum() or num.country_code == 1 and raw.isdigit() and not PHONEWORD.search(before[-40:]) or raw.count(".") == 1 and re.search(r"\d\.\d{4,}", raw) or re.search(r"[\d][.,-]$", before[-2:]):
            drop(k, f"not a phone here: {clean(before[-30:] + raw + text[j:j + 10])}")
        elif FAX.search(before) and not TELFAX.search(before):
            drop(k, "a fax number")
        elif _credit(before, i > tail):
            drop(k, f"belongs to the maker of the website: {clean(before[-60:])}")
        else:
            add_phone(num, "page_text", raw, f"written on the page after: {said(i)}")
    pins = [(m.start(), m.group(0).replace(" ", "")) for m in PIN.finditer(text)] if len(phones) >= 4 else []
    pins = [(s, p) for s, p in pins if not any(i <= s < j for i, j in spans)]    # six digits inside a phone number are no postcode
    at = {k: next((p for s, p in reversed(pins) if spots[k] - 250 <= s <= spots[k]), None) for k in phones if k in spots}
    if len({p for p in at.values() if p}) >= 4:                             # a list of branches or dealers, each with its own address
        for k, p in at.items():
            if p:
                phones[k]["listed"], phones[k]["why"] = len(phones), f"one of {len(phones)} numbers in a list of places (postcode {p})"
    flat = re.sub(r"\W+", "", low[:200_000])
    stem = own.split(".")[0].replace("-", "")
    said_names = {re.sub(r"\W+", "", o["name"].lower()) for o, _ in stated if isinstance(o.get("name"), str) and o["name"].strip()}
    ours_named = len(said_names) > 1 and any(stem in x or family(stem, x) for x in said_names)      # the page names its own company, so the others are agents and dealers
    for o, tp in stated:
        nm = clean(o["name"])[:200] if isinstance(o.get("name"), str) else ""
        squeezed, ou = re.sub(r"\W+", "", nm.lower()), o.get("url") if isinstance(o.get("url"), str) else ""
        theirs = ou.startswith("http") and owner_domain(host_of(ou)) != own
        known = not nm or stem in squeezed or family(stem, squeezed) or squeezed and squeezed in re.sub(r"\W+", "", heads.lower()) or \
            ou.startswith("http") and not theirs and len(said_names) <= 3 or not ours_named and (squeezed and squeezed in flat or ou.startswith("http") and not theirs)
        if known and not theirs and nm and not org.get("name"):
            org["name"] = nm
        for key, f in (("telephone", lambda v: norm_phone(v, region)), ("email", lambda v: clean_email(v.replace("mailto:", "")))):
            for v in _as_list(o.get(key)):
                x = f(str(v))
                if not x:
                    continue
                val = x if key == "email" else e164(x)
                if val not in phones and val not in emails and (theirs or not known) and not (key == "email" and owner_domain(val.split("@")[1]) == own):
                    drop(val, f"structured data about another company: {nm[:60]}")
                elif key == "email":
                    add_email(val, o.get("_how", "json_ld"), f"structured data ({tp}{': ' + nm[:60] if nm else ''})")
                else:
                    add_phone(x, o.get("_how", "json_ld"), str(v), f"structured data ({tp}{': ' + nm[:60] if nm else ''})")
    ours = [e for e in emails if owner_domain(e.split("@")[1]) == own or e.split("@")[1] in FREEMAIL]
    foreign = set()
    away = {owner_domain(e.split("@")[1]) for e in emails if e.split("@")[1] not in FREEMAIL and not family(owner_domain(e.split("@")[1]).split(".")[0], own.split(".")[0])}
    agents = bool(ours) and len(away) >= 3                                  # a page that lists its agents and dealers
    for e in list(emails):                                                  # addresses at someone else's domain
        dom = owner_domain(e.split("@")[1])
        stem = dom.split(".")[0]
        if dom == own or e.split("@")[1] in FREEMAIL or stem == own.split(".")[0]:
            continue
        if dom in makers:
            drop(e, "belongs to the maker of the website")
            foreign.add(e)
            del emails[e]
        elif family(stem, own.split(".")[0]):                               # centuriongroup, centurioncrs
            emails[e]["other_domain"] = True
        elif ours and (agents or not re.search(rf"(?<![\w@.]){re.escape(stem)}(?![\w.])", low)) and stem.replace("-", "") not in re.sub(r"\W+", "", heads.lower()):
            drop(e, f"address of another company ({dom})")
            foreign.add(e)
            del emails[e]
        else:
            emails[e]["other_domain"] = True
    if foreign:                                                             # the phone written next to that address belongs to them too
        where = [(m.start(), m.end(), m.group(0).lower()) for m in EMAIL.finditer(text)]
        for k in [k for k in phones if k in spots]:
            gap, e = min((max(s - spots[k] - len(k), spots[k] - z, 0), e) for s, z, e in where) if where else (999, "")
            if gap <= 90 and e in foreign:
                drop(k, f"stands next to an address of another company ({e})")
                del phones[k]
    spam = len(SPAM.findall(low[:200_000])) >= 3 or len(SPAM.findall(heads)) >= 1
    if spam:
        for v in [*phones, *emails]:
            drop(v, "the page carries gambling spam: taken over or not a real company")
        phones, emails = {}, {}
    return {"title": _t(title), "h1": _t(h1), "description": (desc.attributes.get("content") or "")[:500] if desc else "",
            "site_name": (site_name.attributes.get("content") or "")[:200] if site_name else "", "lang": lang[:12], "text": text,
            "phones": list(phones.values()), "emails": list(emails.values()), "links": links, "social": social, "org": org, "frames": frames,
            "dropped": dropped, "region": region, "spam": spam}


def family(a, b):
    """Two web names of one group: centuriongroup and centurioncrs, not kitchenworld and kitchenart"""
    a, b = a.replace("-", ""), b.replace("-", "")
    p = min(a, b, key=len) if a in b or b in a else os.path.commonprefix([a, b])       # fairport, pxfairport
    return len(p) >= 5 and not TRADE.fullmatch(p)


def _t(n):
    return re.sub(r"\s+", " ", n.text() or "").strip()[:300] if n else ""


def _loads(s):
    try:
        return json.loads(s, strict=False)
    except (ValueError, TypeError):
        try:
            return json.loads(re.sub(r",\s*([}\]])", r"\1", re.sub(r"[\x00-\x1f]+", " ", s)), strict=False)
        except (ValueError, TypeError):
            return None


def _walk(o, depth=0):
    if depth > 12:
        return
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v, depth + 1)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v, depth + 1)


def _as_list(v):
    return v if isinstance(v, list) else [] if v in (None, "") else [v]


def pick_links(links, own_domain, want=("contact", "about", "careers", "services")):
    """The best same-company page for each kind, by link text first and address second."""
    out = {}
    for full, text in links:
        if owner_domain(host_of(full)) != own_domain or re.search(r"\.(pdf|docx?|xlsx?|jpe?g|png|zip|mp4)($|\?)", full, re.I):
            continue
        path = urllib.parse.urlsplit(full).path.lower()
        for k, rx in KIND:
            if k not in want:
                continue
            s = (3 if rx.search(text) and len(text) < 40 else 0) + (2 if rx.search(path) else 0) - path.count("/") * 0.3 - len(path) / 200
            if s > 1.2 and s > out.get(k, (0, ""))[0]:
                out[k] = (s, full)
    return {k: v[1] for k, v in out.items()}


PARKED = re.compile(r"domain (?:name )?(?:is|may be) (?:for sale|available|parked)|buy this domain|this domain (?:has expired|is parked|name has expired)|"
                    r"parked (?:free|domain)|hugedomains|sedoparking|account (?:has been )?suspended|website coming soon|under construction|"
                    r"website (?:is )?(?:currently |temporarily )?unavailable|(?:domain|hosting)\b[^.\n]{0,40}\b(?:renewal|(?:has|have) expired)|"
                    r"default web ?page|apache2? (?:ubuntu|debian) default|welcome to nginx|index of /$|site not found|future home of", re.I)


def name_tokens(name):
    stop = set("the and of for in at a an pvt private ltd limited llp inc co company india indian services service solutions group enterprises enterprise "
               "store shop center centre clinic hospital dental restaurant hotel school college academy institute technologies technology tech systems dr mr mrs".split())
    w = [x for x in re.findall(r"[a-z0-9]+", (name or "").lower()) if len(x) > 1]
    strong = [x for x in w if x not in stop and len(x) > 2]
    return strong or w


ABOUT_THEM = "the address given is one page about the company on somebody else's website"
PARKED_SAYS = "the website is only a placeholder: parked, suspended or still under construction"


def ownership(company, known_phones, page, url):
    """Is this website really that company's? -> (score 0..1, reasons). 0.5 and above counts as L1."""
    why, s = [], 0.0
    head = " ".join([page["title"], page["h1"], page["site_name"], page["org"].get("name", ""), page["description"]]).lower()
    toks = name_tokens(company)
    dom = re.sub(r"\W", "", owner_domain(host_of(url)).split(".")[0])
    if toks:
        hit = sum(t in head for t in toks) / len(toks)
        said = re.sub(rf"[\w.+-]*@?(?:www\.)?{re.escape(owner_domain(host_of(url)))}", " ", page["text"].lower()[:60000])      # its own web address does not count as its name
        body = sum(t in said for t in toks) / len(toks)
        if hit >= 0.5:
            s += 0.6
            why.append("name found in the page title" if hit >= 0.99 else "most of the name found in the page title")
        elif body >= 0.99 and len(toks) > 1:
            s += 0.4
            why.append("full name found in the text of the page")
        joined = "".join(toks)
        if dom and (dom in joined or joined in dom or any(len(t) >= 5 and t in dom for t in toks) or
                    (len(dom) >= 3 and dom == "".join(t[0] for t in re.findall(r"[a-z0-9]+", (company or "").lower())))):
            s += 0.4
            why.append("web address matches the name")
    if set(known_phones) & {p["value"] for p in page["phones"]}:
        s += 0.6
        why.append("the listed phone is on the site")
    path = re.sub(r"[^a-z0-9]+", " ", urllib.parse.unquote(urllib.parse.urlsplit(url).path).lower()).split()
    if toks and why and "web address matches the name" not in why and "the listed phone is on the site" not in why and sum(t in path for t in toks) >= max(1, len(toks) / 2):
        if not any(t in f"{page['site_name']} {page['org'].get('name', '')}".lower() for t in toks):
            return 0.0, [f"{ABOUT_THEM} ({host_of(url).removeprefix('www.')})"]
    if len(page["text"]) < 3000 and PARKED.search(page["title"] + "\n" + page["text"][:3000]):
        return 0.0, [PARKED_SAYS]
    return min(1.0, s), why
