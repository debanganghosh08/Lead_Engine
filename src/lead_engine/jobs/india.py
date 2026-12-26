"""Is this job in India, and is it a tech job? Plain rules on the text the source gave; every yes names its rule.

A bare "IN" in free text is never read as India ("Indianapolis, IN"). `python -m lead_engine.jobs.india` runs the test table.
"""
import re
import unicodedata

CITIES = """bengaluru bangalore bangaluru mumbai bombay pune chennai kolkata gurugram gurgaon noida ahmedabad jaipur indore chandigarh
nagpur coimbatore mysore mysuru trivandrum thiruvananthapuram bhubaneswar bhubaneshwar vadodara visakhapatnam vizag vijayawada nashik nasik
faridabad ghaziabad ranchi raipur bhopal dehradun guwahati ludhiana mangalore mangaluru madurai tiruchirappalli trichy udaipur jodhpur
rajkot varanasi kanpur jamshedpur hosur hubli hubballi belgaum belagavi panaji siliguri kolhapur solapur amritsar jalandhar mohali
panchkula zirakpur sonipat sonepat manesar bhiwadi sriperumbudur secunderabad warangal guntur tirupati nellore kozhikode thrissur kollam
kannur gandhinagar vapi silvassa pondicherry puducherry shimla gwalior jabalpur durgapur howrah cuttack rourkela dhanbad bokaro anantapur
kakinada karimnagar tiruppur tirunelveli thoothukudi ernakulam kakkanad palakkad bathinda patiala ambala karnal panipat rohtak hisar
rudrapur haridwar roorkee meerut bareilly gorakhpur prayagraj allahabad ajmer bikaner bharuch ankleshwar jamnagar bhavnagar mehsana
sanand ahmednagar bhiwandi chakan talegaon taloja ambernath whitefield koramangala hinjewadi kharadi andheri powai gachibowli madhapur""".split()
PHRASES = ["navi mumbai", "new delhi", "delhi ncr", "gift city", "tamil nadu", "tamilnadu", "uttar pradesh", "andhra pradesh",
           "madhya pradesh", "himachal pradesh", "arunachal pradesh", "west bengal", "jammu and kashmir", "jammu & kashmir", "greater noida"]
STATES = "karnataka maharashtra telangana kerala gujarat haryana rajasthan odisha orissa bihar jharkhand chhattisgarh uttarakhand assam tripura meghalaya".split()
# Also names of places elsewhere: counted only when nothing in the same part of the text points to another country.
AMBIGUOUS = "delhi hyderabad kochi cochin surat goa punjab lucknow patna agra calcutta madras baroda aurangabad thane jammu srinagar calicut sikkim whitefield".split()
CITIES = [c for c in CITIES if c not in AMBIGUOUS]

_FOREIGN = re.compile(r"\b(pakistan|bangladesh|nepal|japan|united states|usa|canada|united kingdom|uk|england|ireland|australia|thailand|indonesia|malaysia|"
                      r"philippines|germany|france|spain|portugal|brazil|mexico|colombia|peru|argentina|singapore|china|taiwan|vietnam|ohio|ontario|oregon|"
                      r"new york|california|louisiana|tennessee|texas|pennsylvania|indiana|kentucky|iowa|maine|new hampshire|sindh|thani)\b|"
                      r",\s*(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|"
                      r"TX|UT|VT|VA|WA|WV|WI|WY|ON|QC|BC|AB|US|JP|PK)\b", re.I)
_INDIA = re.compile(r"\b(?:india|bharat|indien)\b(?! (?:st|street|ave|hook)\b)", re.I)
_SURE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, CITIES + PHRASES + STATES), key=len, reverse=True)) + r")\b", re.I)
_MAYBE = re.compile(r"\b(" + "|".join(AMBIGUOUS) + r")\b", re.I)
_HYD = re.compile(r"(hyderabad)", re.I)
_SPLIT = re.compile(r"[;|\n/•]|\s+or\s+|\s+and\s+", re.I)
CODES = {"in", "ind", "india", "bharat", "republic of india"}


def _plain(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))


def india_rule(location="", countries=()):
    """-> the rule that says India, or None. `countries` are the source's own country fields (names or ISO codes)."""
    named = [_plain(str(c)).strip().lower() for c in countries if c]
    if any(c in CODES for c in named):
        return "country field"
    text = _plain(location).replace("_", " ")
    if _INDIA.search(text):
        return "text: india"
    if named:                                                # the source names another country: that is about the first place of a list,
        for part in text.split(";")[1:]:                     # so a later place still counts when it is an Indian city by itself
            m = _SURE.search(part) or _HYD.fullmatch(part.strip())
            if m and not _FOREIGN.search(part):
                return "place: " + m.group(1).lower()
        return None
    m = _SURE.search(text)
    if m:
        return "place: " + m.group(1).lower()
    for part in _SPLIT.split(text):
        m = _MAYBE.search(part)
        if m and not _FOREIGN.search(part):
            return "place: " + m.group(1).lower()
    return None


_TECH = re.compile(r"\b(software|engineer(?:ing)?|developer|programmer|sde[- ]?\d?|sdet|swe|back[- ]?end|front[- ]?end|full[- ]?stack|data|machine learning|"
                   r"deep learning|ml|mlops|ai|genai|llm|nlp|computer vision|scientist|devops|devsecops|sre|site reliability|cloud|cyber ?security|security analyst|"
                   r"infosec|android|ios|mobile|flutter|react|angular|node(?:\.?js)?|python|java|javascript|golang|php|dotnet|sap|"
                   r"oracle|database|dba|qa|test(?:er|ing)?|automation|analytics|technical lead|tech lead|architect|firmware|embedded|asic|vlsi|rtl|fpga|"
                   r"silicon|gpu|network|system administrator|sysadmin|it support|product manager|ui|ux)\b|\.net\b", re.I)
_NOT_TECH = re.compile(r"\b(sales|account (?:executive|manager|director)|recruit\w*|talent|legal|counsel|finance|financial|accountant|accounts|payroll|marketing|"
                       r"collections?|hr|human resources|facilities|office manager|executive assistant|customer success|business development|bdr|sdr|"
                       r"procurement|audit(?:or)?|tax|treasury|partnerships?|communications|benefits|civil|mechanical|electrical|hvac|maintenance|chemical|"
                       r"structural|site engineer|process engineer|production engineer|project engineer|service engineer|field engineer|piping|mining|"
                       r"petroleum|teacher|nurse|physician|driver|chef|warehouse|data entry|interior|landscape)\b", re.I)


def is_tech(title):
    t = title or ""
    return bool(_TECH.search(t)) and not _NOT_TECH.search(t)


TESTS = [("Indianapolis, IN", (), False), ("Indiana", (), False), ("Indianola, IA", (), False), ("Hyderabad, Pakistan", (), False),
         ("Hyderabad, Sindh", (), False), ("Delhi, NY", (), False), ("Kochi, Japan", (), False), ("Surat Thani", (), False), ("Indian Land, SC", (), False),
         ("Punjab, Pakistan", (), False), ("Calcutta, Ohio", (), False), ("Lahore, Punjab", ("PK",), False), ("Fort Wayne, IN", ("US",), False),
         ("Kota Kinabalu", (), False), ("Remote - India", (), True), ("Hyderabad", (), True), ("Hyderabad, TG", (), True), ("Chennai, TN", (), True),
         ("Kochi, Kerala", (), True), ("Bengaluru, KA", (), True), ("London; Bangalore", (), True), ("Remote", ("IN",), True), ("Remote", ("India",), True),
         ("New Delhi", (), True), ("Gurugram / Noida", (), True), ("", (), False), ("Goa", (), True), ("Genoa", (), False), ("San Diego, India Street", (), False),
         ("Mumbai", ("US",), False), ("London, UK or Hyderabad", (), True), ("Hong Kong; Bengaluru", ("HK",), True), ("Boulder, CO; Hyderabad", ("US",), True),
         ("IN_Bangalore; IN Remote", (), True), ("Indien", (), True), ("Lahore; Hyderabad, Pakistan", ("PK",), False), ("Albany, NY; Delhi, NY", ("US",), False),
         ("Austin, TX; Columbus, IN", ("US",), False)]
TECH_TESTS = [("Senior Software Engineer", True), ("SDE-2", True), ("Sales Engineer", False), ("Civil Engineer", False), ("Data Scientist", True),
              ("Account Executive, AI Sales", False), ("Chef", False), (".NET Developer", True), ("HR Business Partner", False)]


def selftest():
    bad = [(t, c, want, india_rule(t, c)) for t, c, want in TESTS if bool(india_rule(t, c)) != want]
    bad += [(t, want) for t, want in TECH_TESTS if is_tech(t) != want]
    return len(TESTS) + len(TECH_TESTS), bad


if __name__ == "__main__":
    n, bad = selftest()
    print(f"{n - len(bad)}/{n} right", *bad, sep="\n")
    raise SystemExit(bool(bad))
