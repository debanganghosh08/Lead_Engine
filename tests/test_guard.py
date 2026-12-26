"""Rule 4: private, local and cloud-metadata addresses and the never-list, in every spelling and through every door."""
import asyncio
import socket

import pytest

from lead_engine.fetch import guard
from lead_engine.fetch.client import Fetcher
from lead_engine.fetch.guard import DNSDead, DNSTimeout, Refused, check_url, host_of, on_never_list, site_of, wire_url
from lead_engine.fetch.ledger import Ledger

PRIVATE = """http://127.0.0.1/ http://127.1/ http://2130706433/ http://0x7f000001/ http://0x7f.0.0.1/ http://0177.0.0.1/ http://017700000001/ http://0/
http://0.0.0.0/ http://10.1.2.3/ http://172.16.0.1/ http://192.168.1.1/ http://100.64.0.1/ http://100.100.100.200/ http://169.254.169.254/latest/meta-data/
http://192.0.0.192/ http://198.18.0.1/ http://224.0.0.1/ http://255.255.255.255/ http://[::1]/ http://[::]/ http://[::ffff:127.0.0.1]/ http://[::ffff:7f00:1]/
http://[::ffff:169.254.169.254]/ http://[::127.0.0.1]/ http://[fe80::1]/ http://[fe80::1%25eth0]/ http://[fc00::1]/ http://[fd00:ec2::254]/ http://[2002:7f00:1::]/
http://[64:ff9b::7f00:1]/ http://[2001:0:7f00:1::]/ http://localhost/ http://LOCALHOST./ http://x.localhost/ http://printer.local/ http://metadata.google.internal/
http://127.0.0.1./ http://１２７.0.0.1/ http://127。0。0。1/ http://①②⑦.0.0.1/ http://0X7F.1/ http://foo.123/ http://1.2.3.4.5/""".split()
NEVER = """https://www.linkedin.com/company/x https://linkedin.com. https://ｌinkedin.com/ https://in.linkedin.com/ https://lnkd.in/a https://x.com/a https://twitter.com/a
https://t.co/a https://www.instagram.com/a https://m.facebook.com/a https://fb.me/a https://fb.watch/a https://www.threads.net/@a https://threads.com/a
https://media.licdn.com/a https://www.google.com/maps/place/x https://www.google.co.in/maps https://google.com//maps/x https://www.google.com/%6Daps/x https://maps.google.com/?q=a
https://maps.app.goo.gl/x https://goo.gl/maps/x https://g.page/x https://maps.googleapis.com/maps/api/place""".split()
BAD = ["ftp://a.com/", "file:///c:/x", "http://", "http://[bad/", "http://a.com:99999/", "http://user:pw@a.com/", "http://a.com\\@127.0.0.1/", "http://linkedin%2ecom/",
       "http://a b.com/", "javascript:alert(1)", "", "//a.com/x", "http://\ud800.com/", "http://a.com/" + "x" * 9000]


def why(u):
    with pytest.raises(Refused) as e:
        check_url(u)
    return e.value.why


@pytest.mark.parametrize("u", PRIVATE)
def test_private(u):
    assert why(u) == "private_address"


@pytest.mark.parametrize("u", NEVER)
def test_never(u):
    assert why(u) == "never_list"


@pytest.mark.parametrize("u", BAD)
def test_broken(u):
    assert why(u) in ("bad_url", "bad_scheme", "credentials_in_url", "private_address")


def test_good_ones():
    for u in ("http://8.8.8.8/", "https://netflix.com/", "https://www.google.com/search", "http://dropbox.com/", "http://192.0.0.9/", "https://firstx.com/"):
        check_url(u)
    assert not on_never_list("https://notlinkedin.com/") and check_url("http://B\u00fccher.de/") == "xn--bcher-kva.de" == host_of("http://b\u00fccher.de/x")
    assert site_of("a.b.co.in") == "b.co.in" and site_of("site00001.example-a.test") != site_of("site00002.example-a.test")
    assert wire_url("http://a.com/caf\udce9?q=1#frag") == "http://a.com/caf%E9?q=1"


def test_nothing_is_sent(web, fetch):
    """Through the front door, and after a redirect of a page or of robots.txt."""
    targets = [f"http://127.0.0.1:{web.port}/secret", "http://169.254.169.254/", f"http://１２７.0.0.1:{web.port}/secret", "https://www.linkedin.com/in/x",
               "https://www.google.com/maps/x", "http://inner.com/secret", "file:///c:/windows/win.ini", "http://[bad/"]
    for i, t in enumerate(targets):
        web.on(f"page{i}.com", "/go", (302, {"Location": t}, ""))
        web.on(f"robots{i}.com", "/robots.txt", (302, {"Location": t}, ""))
    dns = {"answers": {"inner.com": "10.0.0.5"}}
    rs = fetch(targets + [f"http://page{i}.com/go" for i in range(len(targets))], dns=dns)
    assert all(r.outcome.startswith("refused:") for r in rs), [r.outcome for r in rs]
    rb = fetch([f"http://robots{i}.com/x" for i in range(len(targets))], dns=dns, run="r2")
    assert all(r.outcome in ("refused:private_address", "refused:robots_closed") for r in rb), [r.outcome for r in rb]
    assert not [x for x in web.log if x[3] not in ("/robots.txt", "/go")] and {x[2] for x in web.log} == {f"{k}{i}.com" for k in ("page", "robots") for i in range(len(targets))}


def real_dns(monkeypatch, answer):
    def getaddrinfo(host, port, **_):
        if isinstance(answer, Exception):
            raise answer
        return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in answer]
    monkeypatch.setattr(guard.socket, "getaddrinfo", getaddrinfo)


@pytest.mark.parametrize("ips", [["10.0.0.1"], ["169.254.169.254"], ["8.8.8.8", "192.168.0.1"], ["::1"], ["::ffff:10.0.0.1"], ["fd00::1"], ["127.0.0.1"]])
def test_real_resolver_refuses_private_answers(monkeypatch, tmp_path, ips):
    """The production resolver, the production connector. No socket may be made."""
    real_dns(monkeypatch, ips)
    made = []

    async def run():
        async with Fetcher("t", ledger=Ledger("t", path=tmp_path / "l.sqlite")) as f:
            f._socket = made.append
            return await f.get("http://rebind.example.com/")
    assert asyncio.run(run()).outcome == "refused:private_address" and not made


def test_the_socket_itself_refuses(monkeypatch, tmp_path):
    """Even a resolver answer that nobody checked does not reach the address."""
    async def run():
        async with Fetcher("t", ledger=Ledger("t", path=tmp_path / "l.sqlite")) as f:
            async def resolve(host, port=0, family=0):
                return [{"hostname": host, "host": "127.0.0.1", "port": port, "family": socket.AF_INET, "proto": 0, "flags": 0}]
            f.resolver.resolve = resolve
            return await f.get("http://unchecked.example.com/")
    assert asyncio.run(run()).outcome in ("refused:private_address", "refused:robots_closed")


@pytest.mark.parametrize("code, error", [(9003, DNSDead), (9501, DNSDead), (1460, DNSTimeout), (9002, DNSTimeout), (9852, DNSTimeout), (0, DNSTimeout)])
def test_windows_says_11001_for_both(monkeypatch, code, error):
    """getaddrinfo gives 11001 for a dead name AND for a dead line; the system resolver's own code tells which."""
    real_dns(monkeypatch, socket.gaierror(11001, "getaddrinfo failed"))
    monkeypatch.setattr(guard.sys, "platform", "win32")

    class Api:
        @staticmethod
        def DnsQuery_W(*_):
            return code
    monkeypatch.setattr(guard.ctypes, "WinDLL", lambda _: Api, raising=False)
    with pytest.raises(error):
        guard.GuardedResolver().lookup("x.com", 80)


def test_disguises_are_refused(make):
    for h in ("User-Agent", "Cookie", "Referer", "Origin", "Host", "X-Forwarded-For", "Sec-CH-UA", "Proxy-Authorization"):
        with pytest.raises(ValueError):
            asyncio.run(make().get("http://a.com/", headers={h: "x"}))


def test_every_bank_in_bank_in_is_its_own_company():
    from lead_engine.fetch.guard import owner_domain, site_of
    assert owner_domain("www.kotak.bank.in") == "kotak.bank.in" != owner_domain("netbanking.hdfc.bank.in")
    assert site_of("www.kotak.bank.in") == site_of("hdfc.bank.in")           # one shared second stays: the careful side
    assert owner_domain("bank.in") == "bank.in" and owner_domain("www.mybank.in") == "mybank.in"
