"""Which job-board system does this page or address belong to? Address shapes only, no requests.

The idea (scan a careers page for known board addresses, embeds first; treat a system on the company's own domain by its
asset names) comes from freehire's atsdetect (MIT, github.com/strelov1/freehire); the table and code here are our own.
"""
import html as _html
import re
import urllib.parse
from collections import OrderedDict

from ..fetch.guard import host_of, on_never_list, owner_domain

B = r"(?:^|(?<![\w.-]))"                                          # a host must start here: "notjobs.lever.co" is somebody else
S = r"([A-Za-z0-9][\w.&-]*)"
F = r"([A-Za-z0-9][\w.-]*)"                                     # inside a query string "&" ends the name
T = r"([a-z0-9][a-z0-9-]*)"
_RAW = [
    # systems we can read. (system, how to turn the match into a board name, pattern)
    ("greenhouse", "{0}", B + r"(?:boards|job-boards)\.greenhouse\.io/embed/job_(?:board|app)(?:/js)?/?\?(?:[^\"'\s<>]*?&)?for=" + F),
    ("greenhouse", "eu:{0}", B + r"(?:boards|job-boards)\.eu\.greenhouse\.io/embed/job_(?:board|app)(?:/js)?/?\?(?:[^\"'\s<>]*?&)?for=" + F),
    ("greenhouse", "{0}", B + r"(?:boards-api|api)\.greenhouse\.io/v1/boards/" + S),
    ("greenhouse", "eu:{0}", B + r"(?:boards|job-boards)\.eu\.greenhouse\.io/(?!embed\b)" + S),
    ("greenhouse", "{0}", B + r"(?:boards|job-boards)\.greenhouse\.io/(?!embed\b)" + S),
    ("lever", "{0}", B + r"(?:jobs\.lever\.co|api\.lever\.co/v0/postings)/" + S),
    ("lever", "eu:{0}", B + r"(?:jobs\.eu\.lever\.co|api\.eu\.lever\.co/v0/postings)/" + S),
    ("ashby", "{0}", B + r"(?:jobs\.ashbyhq\.com|api\.ashbyhq\.com/posting-api/job-board)/([A-Za-z0-9][\w.%&-]*)"),
    ("workable", "{0}", B + r"apply\.workable\.com/(?:api/v\d/(?:widget/)?accounts/)?(?!api/|j/|static/|assets/)" + S),
    ("workable", "{0}", r"whr(?:_embed)?\(\s*(\d{3,})"),
    ("workable", "{0}", B + r"(?!www\.|apply\.|help\.|resources\.|careers\.|get\.|jobs\.|id\.)" + T + r"\.workable\.com"),
    ("personio", "{0}", B + r"([a-z0-9][a-z0-9-]*\.jobs\.personio\.(?:de|com))"),
    ("teamtailor", "{0}", B + r"(?!www\.|app\.|api\.|assets|images|scripts|docs\.|support\.|tt\.)([a-z0-9][a-z0-9-]*(?:\.(?:na|eu|au))?)\.teamtailor\.com"),
    ("recruitee", "{0}", B + r"(?!www\.|app\.|api\.|docs\.|support\.|help\.|careers\.)" + T + r"\.recruitee\.com"),
    ("zoho", "{0}", B + r"([a-z0-9][a-z0-9-]*\.zohorecruit\.(?:in|com|eu))"),
    ("keka", "{0}", B + r"(?!www\.|cdn\.|help\.|app\.|login\.|developers\.|resources\.|academy\.)([a-z0-9][a-z0-9-]*\.keka\.com)"),
    # systems we only recognise: closed to us, refusing, or not built
    ("workday", "{0}", B + r"([a-z0-9][\w-]*\.wd\d+\.myworkdayjobs(?:-impl)?\.com(?:/[a-z]{2}-[A-Z]{2})?/[\w-]+)"),
    ("workday", "{0}", B + r"([a-z0-9][\w-]*\.wd\d+\.myworkday(?:jobs|site)\.com)"),
    ("smartrecruiters", "{0}", B + r"(?:careers|jobs)\.smartrecruiters\.com/(?!oneclick-ui|sr-jobs)" + S),
    ("smartrecruiters", "{0}", B + r"api\.smartrecruiters\.com/v1/companies/" + S),
    ("freshteam", "{0}", B + r"(?!www\.|assets)([a-z0-9][a-z0-9-]*\.freshteam\.com)"),
    ("darwinbox", "{0}", B + r"([a-z0-9][a-z0-9-]*\.darwinbox\.(?:in|com))"),
    ("bamboohr", "{0}", B + r"(?!www\.|app\.|help\.|documentation\.|resources\.)([a-z0-9][a-z0-9-]*\.bamboohr\.com)"),
    ("breezy", "{0}", B + r"(?!www\.|app\.|assets)([a-z0-9][a-z0-9-]*\.breezy\.hr)"),
    ("icims", "{0}", B + r"(?!www\.)([a-z0-9][\w-]*\.icims\.com)"),
    ("jobvite", "{0}", B + r"jobs\.jobvite\.com/(?:careers/)?" + S),
    ("oracle", "{0}", B + r"([a-z0-9][\w.-]*\.oraclecloud\.com/hcmUI/CandidateExperience(?:/[\w-]+/sites/[\w-]+)?)"),
    ("eightfold", "{0}", B + r"(?!www\.|static|app\.)([a-z0-9][a-z0-9-]*\.eightfold\.ai)"),
    ("successfactors", "{0}", B + r"((?:career|performancemanager)\w*\.(?:successfactors|sapsf)\.(?:com|eu|cn)[^\s\"'<>]{0,120})"),
    ("taleo", "{0}", B + r"([a-z0-9][\w-]*\.taleo\.net)"),
    ("pinpoint", "{0}", B + r"(?!www\.|app\.)([a-z0-9][a-z0-9-]*\.pinpointhq\.com)"),
    ("rippling", "{0}", B + r"ats\.rippling\.com/(?:[a-z]{2}-[A-Z]{2}/)?" + S),
    ("peoplestrong", "{0}", B + r"([a-z0-9][\w.-]*\.peoplestrong\.com)"),
    ("trakstar", "{0}", B + r"([a-z0-9][a-z0-9-]*\.(?:hire\.trakstar|recruiterbox)\.com)"),
    ("jazzhr", "{0}", B + r"(?!www\.|app\.)([a-z0-9][a-z0-9-]*\.applytojob\.com)"),
    ("ripplehire", "{0}", B + r"([a-z0-9][a-z0-9-]*\.ripplehire\.com)"),
    ("turbohire", "{0}", B + r"((?:careers|portal|[a-z0-9-]+)\.turbohire\.co[^\s\"'<>]{0,80})"),
    ("zwayam", "{0}", B + r"([a-z0-9][a-z0-9-]*\.zwayam\.com)"),
    ("avature", "{0}", B + r"([a-z0-9][a-z0-9-]*\.avature\.net)"),
    ("comeet", "{0}", B + r"((?:www\.)?comeet\.com?/jobs/[\w./-]+)"),
    ("gem", "{0}", B + r"jobs\.gem\.com/" + S), ("dover", "{0}", B + r"((?:app|jobs)\.dover\.(?:com|io)/[\w/-]+)"),
    ("polymer", "{0}", B + r"jobs\.polymer\.co/" + S), ("join", "{0}", B + r"join\.com/companies/" + S),
    ("paylocity", "{0}", B + r"(recruiting\.paylocity\.com/[\w./-]+)"), ("ultipro", "{0}", B + r"(recruiting\d*\.ultipro\.(?:com|ca)/\w+)"),
    ("adp", "{0}", B + r"((?:workforcenow|myjobs)\.adp\.com/[\w./?=&;-]{3,120})"), ("wellfound", "{0}", B + r"(wellfound\.com/company/[\w-]+)"),
    ("instahyre", "{0}", B + r"((?:www\.)?instahyre\.com/jobs-at-[\w-]+)"), ("cutshort", "{0}", B + r"(cutshort\.io/company/[\w-]+)"),
    ("notion", "{0}", B + r"([\w-]+\.notion\.site/[\w-]*(?:job|career|hiring|opening|role)[\w-]*)"),
]
TABLE = [(a, f, re.compile(p, re.I)) for a, f, p in _RAW]
READABLE = {"greenhouse", "lever", "ashby", "workable", "personio", "teamtailor", "recruitee", "zoho", "keka"}
BAD_SLUG = {"embed", "api", "v1", "js", "assets", "static", "jobs", "job", "careers", "j", "www", "images", "favicon.ico", "robots.txt", "search", "company", "undefined", "null", "oneclick-ui"}
# A system that serves the company's own careers host shows its asset names in the page.
OWN_HOST = [("teamtailor", re.compile(r"teamtailor-cdn\.com|assets-aws\.teamtailor", re.I)), ("recruitee", re.compile(r"recruitee(?:cdn|-main|\.com/assets)|d10zminp1cyta8\.cloudfront", re.I)),
            ("phenom", re.compile(r"phenompeople|phenompro", re.I)), ("eightfold", re.compile(r"static\.vscdn\.net/images/careers|eightfold", re.I)),
            ("successfactors", re.compile(r"rmkcdn\.successfactors|jobs2web", re.I)), ("darwinbox", re.compile(r"darwinbox", re.I))]


def _clean(text):
    t = _html.unescape(text.replace("\\/", "/").replace("\\u002F", "/").replace("\\u002f", "/").replace("\\u0026", "&"))
    return re.sub(r"%2F", "/", re.sub(r"%3A", ":", t, flags=re.I), flags=re.I)


def boards_in(text):
    """Every board address in a page or an address: [(system, board, times seen)], readable systems and embeds first."""
    t, seen = _clean(text), OrderedDict()
    for ats, shape, rx in TABLE:
        for m in rx.finditer(t):
            s = urllib.parse.unquote(m[1]).strip(".-&/")
            if ats in READABLE and ats not in ("greenhouse", "ashby", "lever", "workable"):
                s = s.lower()
            if not s or s.lower() in BAD_SLUG or (ats, s.lower()) == ("workday", ""):
                continue
            k = (ats, shape.format(s))
            seen[k] = seen.get(k, 0) + 1
    return [(a, s, n) for (a, s), n in seen.items()]


def system_of_page(html, url):
    """The system behind a careers page on the company's own host, or None: (system, host)."""
    h = host_of(url)
    for ats, rx in OWN_HOST:
        if rx.search(html):
            return ats, h
    return None


def looks_like(slug, domain):
    """How well a board name fits a company's domain, 0..1. Only used to choose between several boards on one page."""
    a = re.sub(r"[^a-z0-9]", "", re.sub(r"^eu:", "", slug.lower()).split(".")[0])
    b = re.sub(r"[^a-z0-9]", "", domain.split(".")[0])
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if len(b) > 3 and b in a or len(a) > 3 and a in b:
        return 0.7
    return 0.0


def own(url, domain):
    return owner_domain(host_of(url)) == domain and not on_never_list(url)
