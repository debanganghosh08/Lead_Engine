"""What an answer means, decided before anyone parses it. A refusal is final: we record it and leave.

Marker list adapted from an earlier project of the same owner (itself ported from Scrapling, BSD-3, and
Agent-Reach, MIT).
"""
import re

PARK_NOW = {429, 503}
DROP_URL = {401, 403, 407, 444, 451, 999}

_CF = re.compile(r"cType:\s*'(non-interactive|managed|interactive)'")
_TURNSTILE = re.compile(r"<script[^>]+src=[\"'][^\"']*challenges\.cloudflare\.com/turnstile/v", re.I)
_MARKERS = ("<title>just a moment...</title>", "<title>attention required! | cloudflare</title>", "cf-browser-verification",
            "performing security verification", "checking your browser before accessing", "px-captcha",
            "geo.captcha-delivery.com", "<title>ddos-guard</title>", "sgcaptcha", "<title>access denied</title>",
            "<title>bot verification</title>", "/_incapsula_resource?swudnsai", "<title>one moment, please...</title>",
            "<title>robot challenge screen</title>")


def challenge(body: bytes, status=200, headers=None):
    """Name of the anti-bot page, or None."""
    for name in ("cf-mitigated", "x-vercel-mitigated", "x-amzn-waf-action"):
        if headers and headers.get(name, "").lower() in ("challenge", "captcha", "deny"):
            return name
    s = body[:20_000].decode("utf-8", "replace")
    m = _CF.search(s)
    if m:
        return "cloudflare-" + m.group(1)
    if _TURNSTILE.search(s) and (status >= 400 or len(body) < 6_000):
        return "turnstile"
    low = s.lower()
    if len(body) < 60_000:
        for k in _MARKERS:
            if k in low:
                return k.strip("<>/")[:40]
    return None
