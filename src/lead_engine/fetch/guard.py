"""URL rules that hold before any packet leaves: scheme, never-list, private addresses, and what counts as one site.

The SSRF address check runs three times: here for literal IPs, in `GuardedResolver` on every DNS answer, and once more on
the exact address when the socket is made (client.py), so a host that changes its DNS answer in between gains nothing.
Every rule looks at the address as it will be SENT (yarl's spelling, the one aiohttp uses), not as it was written:
full-width digits can spell 127.0.0.1, and "/a/../private" is /private.
Address tables are from this repo's _tools/webkit/polite.py.
"""
import asyncio
import ctypes
import ipaddress
import re
import socket
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import tldextract
from aiohttp.abc import AbstractResolver
from yarl import URL

from ..config import CACHE, NEVER, NEVER_PATHS

_V4 = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.0.2.0/24",
    "192.88.99.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4")]
_V6 = [ipaddress.ip_network(n) for n in (
    "::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8", "100::/64", "64:ff9b:1::/48", "2001:db8::/32", "3fff::/20")]
_IETF = ipaddress.ip_network("192.0.0.0/24")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class Refused(Exception):
    """We chose not to send this request. `why` is a short machine word. `soft` = nobody refused us, the answer did not
    arrive: worth another try some minutes later."""

    def __init__(self, why, detail="", soft=False):
        super().__init__(f"{why}: {detail}" if detail else why)
        self.why, self.soft = why, soft


def forbidden_ip(ip):
    ip = ipaddress.ip_address(ip)
    if ip.version == 4:
        if ip in _IETF and str(ip) not in ("192.0.0.9", "192.0.0.10"):
            return True
        return any(ip in n for n in _V4)
    if any(ip in n for n in _V6):
        return True
    if ip.ipv4_mapped:
        return forbidden_ip(ip.ipv4_mapped)
    if int(ip) >> 32 == 0:
        return forbidden_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    if ip in _NAT64:
        return forbidden_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    if ip.sixtofour:
        return forbidden_ip(ip.sixtofour)
    if ip.teredo:
        return forbidden_ip(ip.teredo[0]) or forbidden_ip(ip.teredo[1])
    return False


# Bundled public-suffix snapshot only: no list is downloaded at run time.
_icann = tldextract.TLDExtract(cache_dir=str(CACHE / "tld"), suffix_list_urls=(), include_psl_private_domains=False)
_private = tldextract.TLDExtract(cache_dir=str(CACHE / "tld"), suffix_list_urls=(), include_psl_private_domains=True)


@lru_cache(maxsize=50_000)
def site_of(host):
    """The pacing unit: registrable domain, so every *.recruitee.com or *.wixsite.com shares one limit."""
    host = (host or "").lower().rstrip(".")
    r = _icann(host)
    return f"{r.domain}.{r.suffix}" if r.domain and r.suffix else host


@lru_cache(maxsize=50_000)
def owner_domain(host):
    """The identity unit: like site_of, but foo.wixsite.com and bar.wixsite.com are different owners."""
    host = (host or "").lower().rstrip(".")
    r = _private(host)
    if r.suffix == "in" and r.domain in ("bank", "fin") and r.subdomain:     # every Indian bank gets name.bank.in from the central bank's registrar
        return f"{r.subdomain.rsplit('.', 1)[-1]}.{r.domain}.in"
    return f"{r.domain}.{r.suffix}" if r.domain and r.suffix else host


def host_of(url):
    """Lower-case host in the spelling DNS uses (umlauts as xn--...), or "" for a broken address."""
    try:
        h = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
        return h if h.isascii() else (URL(url).raw_host or "").lower().rstrip(".")
    except (ValueError, TypeError):
        return ""


def wire_url(url):
    """The address exactly as aiohttp will send it, without fragment. Refused("bad_url") if it can't be sent at all."""
    try:
        if not url.isascii():                                       # raw bytes from a Location header: percent-encode them
            url = re.sub("[\udc80-\udcff]", lambda m: f"%{ord(m[0]) - 0xDC00:02X}", url)
            url.encode("utf-8")
        u = URL(url)
        return str(u.with_fragment(None) if "#" in url else u)
    except (ValueError, TypeError) as e:                            # UnicodeEncodeError is a ValueError
        raise Refused("bad_url", ascii(e)[:120]) from None


def same_page(url):
    """One key for all spellings of one address: escapes, host in capitals, default port, no path at all, fragment."""
    from .robots import _norm
    u = urllib.parse.urlsplit(wire_url(url[:2000]))
    return f"{u.scheme}://{u.netloc.lower()}{_norm(u.path or '/')}" + (f"?{_norm(u.query)}" if u.query else "")


# Short links and file servers of the never-list companies.
_ALSO_NEVER = ("instagr.am", "ig.me", "m.me", "fb.watch", "facebook.net", "fbcdn.net", "cdninstagram.com", "licdn.com", "twimg.com")
_MAPS_API = ("maps.googleapis.com", "maps.gstatic.com")


def on_never_list(url):
    host = host_of(url)
    if not host:
        return True
    if any(host == b or host.endswith("." + b) for b in NEVER + _ALSO_NEVER) or host in _MAPS_API:
        return True
    path = re.sub("/+", "/", urllib.parse.unquote(urllib.parse.urlsplit(url).path or "/")).lower()
    return any((host.startswith(h) or ("." + h) in host) and path.startswith(p) for h, p in NEVER_PATHS)


def check_url(url):
    """Raise Refused if this URL may never be requested. Returns the lower-case host."""
    url = wire_url(url)
    u = URL(url)
    host = (u.raw_host or "").lower().rstrip(".")
    if u.scheme not in ("http", "https"):
        raise Refused("bad_scheme", u.scheme)
    if not host or len(url) > 8000:
        raise Refused("bad_url", "too long" if host else "no host")
    if u.raw_user is not None or u.raw_password is not None:
        raise Refused("credentials_in_url")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".localdomain")):
        raise Refused("private_address", host)
    try:
        lit = ipaddress.ip_address(host.split("%")[0])
    except ValueError:                                              # any name ending in a number is read as an IPv4 address by some parser
        if re.fullmatch(r"\d+|0x[0-9a-f]*", host.split(".")[-1]):
            raise Refused("private_address", f"numeric host form {host}") from None
        if not re.fullmatch(r"[a-z0-9_.-]+", host):
            raise Refused("bad_url", f"host {host!r}") from None
    else:
        check_ip(lit)
    if on_never_list(url):
        raise Refused("never_list", host)
    return host


def check_ip(ip, host=""):
    if forbidden_ip(ip):
        raise Refused("private_address", f"{host} -> {ip}" if host else str(ip))


class DNSDead(OSError):
    """The name does not exist (an answer, not a failure of ours)."""


class DNSTimeout(OSError):
    """The resolver gave no answer. Counts against the parallel ladder."""


_DEAD = {11001, 11004, getattr(socket, "EAI_NONAME", -2), getattr(socket, "EAI_NODATA", -5)}


def _name_is_dead(host):
    """Windows gives 11001 both for "this name does not exist" and for "no DNS server answered". Ask the system resolver
    which one it was: 9003 = NXDOMAIN, 9501 = the name has no address, 123 = not a possible name. Anything else is silence."""
    if sys.platform != "win32":
        return True
    try:
        found = ctypes.c_void_p()
        code = ctypes.WinDLL("dnsapi").DnsQuery_W(ctypes.c_wchar_p(host), ctypes.c_ushort(1), ctypes.c_ulong(0), None, ctypes.byref(found), None)
        if found:
            ctypes.WinDLL("dnsapi").DnsFree(found, ctypes.c_int(1))
        return code in (9003, 9501, 123)
    except OSError:
        return True


class GuardedResolver(AbstractResolver):
    """System DNS in our own thread pool; refuses any private address before the socket is opened."""

    def __init__(self, threads=64):
        self.threads, self.pool = threads, None
        self.stats = {"ok": 0, "dead": 0, "timeout": 0}

    def lookup(self, host, port):
        """Runs in a worker thread. DNSDead = the name does not exist; DNSTimeout = nobody answered."""
        try:
            return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, family=socket.AF_UNSPEC)
        except UnicodeError:
            raise DNSDead(0, "not a possible name") from None
        except socket.gaierror as e:
            if e.errno in _DEAD and _name_is_dead(host):
                raise DNSDead(e.errno, "name does not exist") from None
            raise DNSTimeout(e.errno, "no DNS answer") from None

    def check(self, ip, host=""):
        """Called for every DNS answer, and again by the connector for the address each socket is really opened to."""
        check_ip(ip, host)

    async def resolve(self, host, port=0, family=socket.AF_INET):
        self.pool = self.pool or ThreadPoolExecutor(self.threads, thread_name_prefix="dns")
        try:
            infos = await asyncio.get_running_loop().run_in_executor(self.pool, self.lookup, host, port)
            if not infos:
                raise DNSDead(0, "empty answer")
        except DNSDead:
            self.stats["dead"] += 1
            raise
        except DNSTimeout:
            self.stats["timeout"] += 1
            raise
        self.stats["ok"] += 1
        out = []
        for fam, _, proto, _, addr in infos:
            ip = addr[0].split("%")[0]
            self.check(ip, host)
            out.append({"hostname": host, "host": ip, "port": addr[1], "family": fam, "proto": proto,
                        "flags": socket.AI_NUMERICHOST})
        out.sort(key=lambda r: r["family"] != socket.AF_INET)      # IPv4 first
        return out[:4]

    async def close(self):
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)
            self.pool = None
