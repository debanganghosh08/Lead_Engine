"""Rule 5: nobody can switch the manners off. Read from the source of every product file, so a new file is covered at once."""
import ast
import re
from pathlib import Path

import pytest

import lead_engine
from lead_engine import config
from lead_engine.fetch import client

SRC = Path(lead_engine.__file__).parent
FILES = sorted(SRC.rglob("*.py"))
DOOR = {"fetch/client.py"}                                    # the one file that opens connections to the web
# fetch/line.py: opens and closes a TCP connection to three public DNS servers, sends nothing.
# fetch/browser.py: talks to the local Chrome over its debugging port; see test_the_browser_keeps_the_rules.
OTHER_SOCKETS = {"fetch/line.py", "fetch/browser.py"}
WEB_LIBS = {"requests", "httpx", "urllib3", "http.client", "urllib.request", "pycurl", "curl_cffi", "aiohttp", "playwright", "selenium", "websockets",
            "scrapy", "scrapling", "ftplib", "telnetlib", "primp", "tls_client", "cloudscraper", "undetected_chromedriver", "nodriver"}


def rel(p):
    return p.relative_to(SRC).as_posix()


def tree(p):
    return ast.parse(p.read_text("utf-8"), str(p))


def calls(p):
    for n in ast.walk(tree(p)):
        if isinstance(n, ast.Call):
            yield (n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")), n


def strings(p):
    docs = {id(n.body[0].value) for n in ast.walk(tree(p)) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and n.body and isinstance(n.body[0], ast.Expr)}
    return [n.value for n in ast.walk(tree(p)) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def test_there_is_something_to_check():
    assert len(FILES) > 15 and SRC / "fetch/client.py" in FILES


@pytest.mark.parametrize("p", FILES, ids=rel)
def test_no_resolver_switch(p):
    """The made-up DNS of the test suite can't be reached from the product."""
    for name, n in calls(p):
        kw = {k.arg: k.value for k in n.keywords}
        if name == "Fetcher":
            assert "resolver" not in kw and len(n.args) < 4, f"{rel(p)}:{n.lineno} passes a resolver"
            assert None not in kw, f"{rel(p)}:{n.lineno} passes **something to Fetcher"
        elif "resolver" in kw:
            assert rel(p) in DOOR and name == "TCPConnector" and ast.unparse(kw["resolver"]) == "self.resolver", f"{rel(p)}:{n.lineno}"
    if rel(p) not in DOOR:
        for n in ast.walk(tree(p)):
            if isinstance(n, (ast.Assign, ast.AugAssign)):
                for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                    assert not re.search(r"\.(resolver|_socket|_session|stopping|min_gap|_retry_connection)$", ast.unparse(t)) or rel(p) == "frontier/crawl.py" \
                        and ast.unparse(t).endswith(".stopping") or rel(p).startswith("fetch/"), f"{rel(p)}:{n.lineno} changes {ast.unparse(t)}"


@pytest.mark.parametrize("p", FILES, ids=rel)
def test_one_door_to_the_web(p):
    for n in ast.walk(tree(p)):
        mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) and not n.level else []
        for m in mods:
            assert not any(m == w or m.startswith(w + ".") for w in WEB_LIBS) or rel(p) in DOOR | OTHER_SOCKETS or (rel(p) == "fetch/guard.py" and m.startswith("aiohttp")), \
                f"{rel(p)}:{n.lineno} imports {m}: every request goes through fetch/client.py"
    for name, n in calls(p):
        assert name not in ("urlopen", "urlretrieve", "create_connection", "open_connection") or rel(p) in OTHER_SOCKETS, f"{rel(p)}:{n.lineno} {name}"
        if name in ("run", "Popen", "check_output", "check_call", "system", "create_subprocess_exec", "create_subprocess_shell"):
            assert not re.search(r"\b(curl|wget|Invoke-WebRequest|bitsadmin)\b", ast.unparse(n)), f"{rel(p)}:{n.lineno} shells out to a downloader"


@pytest.mark.parametrize("p", FILES, ids=rel)
def test_no_disguise(p):
    """No browser-like name, no proxy, no referer, no cookies, no switched-off certificate check."""
    src = p.read_text("utf-8")
    for s in strings(p):
        assert not re.search(r"Mozilla/\d|AppleWebKit|Chrome/\d|Safari/\d|Gecko/\d", s), f"{rel(p)}: browser-like text {s[:60]!r}"
        assert not re.fullmatch(r"(?i)referr?er|cookie|user-agent|proxy-authorization|x-forwarded-for", s) or rel(p) in DOOR | {"fetch/robots.py"}, f"{rel(p)}: header {s!r}"
        assert not re.search(r"--(proxy-server|ignore-certificate-errors|disable-blink-features)", s), f"{rel(p)}: {s!r}"
    for name, n in calls(p):
        kw = {k.arg: ast.unparse(k.value) for k in n.keywords}
        for k, v in kw.items():
            where = f"{rel(p)}:{n.lineno} {k}={v}"
            assert k not in ("proxy", "proxies", "proxy_auth", "impersonate", "cookies", "stealth"), where
            assert k != "cookie_jar" or v == "aiohttp.DummyCookieJar()", where
            assert k != "trust_env" or v == "False", where
            assert k not in ("ssl", "verify", "verify_ssl", "check_hostname") or v not in ("False", "None", "0"), where
            assert k not in ("allow_redirects", "follow_redirects") or v == "False", where
        assert name not in ("CookieJar", "_create_unverified_context"), f"{rel(p)}:{n.lineno} {name}"
    assert "CERT_NONE" not in src and "verify_mode" not in src


def test_the_name_we_give(web, fetch):
    fetch(["http://a.com/x"])
    assert {x[5] for x in web.log} == {config.UA} == {"LeadEngineBot/0.1"}


def test_politeness_comes_from_constants_only():
    """config.py may read one thing from outside: where the folder is."""
    t = tree(SRC / "config.py")
    env = [ast.unparse(n) for n in ast.walk(t) if isinstance(n, ast.Call) and "environ" in ast.unparse(n.func)]
    assert env == ["os.environ.get('LEAD_ENGINE_HOME')"]
    assert config.MIN_GAP >= 1.0 and config.MAX_PARALLEL <= 50 and max(config.STEPS) <= 50
    for p in FILES:
        if rel(p).startswith(("fetch/", "frontier/")):
            assert not re.search(r"os\.environ|getenv|argparse", p.read_text("utf-8")), rel(p)


def test_no_command_line_switch():
    for p in FILES:
        for name, n in calls(p):
            if name == "add_argument":
                flags = " ".join(ast.unparse(a) for a in n.args)
                assert not re.search(r"robots|resolver|proxy|user-?agent|cookie|insecure|gap|delay|ignore|force|unsafe", flags, re.I), f"{rel(p)}:{n.lineno} {flags}"


def test_the_browser_is_cut_off():
    """Chrome may only draw. Wherever it is started, every host name is unknown to it and every request is caught and sent
    through the Fetcher, so robots.txt, the pace, the ledger and the address guard hold for it too."""
    for p in FILES:
        for name, n in calls(p):
            if name == "Chrome":
                src = p.read_text("utf-8")
                assert "--host-resolver-rules=MAP * ~NOTFOUND" in ast.unparse(n), f"{rel(p)}:{n.lineno} starts Chrome with internet access"
                assert "Fetch.enable" in src and "Fetch.fulfillRequest" in src and "Fetcher" in src, rel(p)
    b = SRC / "fetch/browser.py"
    assert not b.exists() or "--user-agent={UA}" in b.read_text("utf-8")


def test_the_door_is_shut_from_inside():
    s = (SRC / "fetch/client.py").read_text("utf-8")
    assert "_retry_connection = False" in s and "allow_redirects=False" in s and "socket_factory=self._socket" in s
    assert client.BANNED_HEADERS.match("User-Agent") and not client.BANNED_HEADERS.match("Range") and not client.BANNED_HEADERS.match("Accept")
