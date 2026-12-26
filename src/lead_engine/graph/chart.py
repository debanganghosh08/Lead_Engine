"""The yield curve as CSV and SVG: new fitting companies per 100 requests. Plain Python, no chart library."""
import html

from ..config import RUNS
from .api import curve_csv, summary

INK, INK2, GRID, BASE, BAR = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#257de0"


def _tick(top):
    for t in (1, 2, 5, 10, 20, 25, 50, 100, 200):
        if top / t <= 5:
            return t
    return 500


def svg(curve, title, sub, note):
    W, H, L, R, T, B = 960, 420, 56, 20, 74, 72
    top = max([b for _, b, _ in curve] or [1]) or 1
    st = _tick(top)
    ymax = st * (top // st + 1)
    n = max(1, len(curve))
    slot = (W - L - R) / n
    bw = max(1.5, min(24, slot - 2))
    y = lambda v: T + (H - T - B) * (1 - v / ymax)  # noqa: E731
    e = lambda s: html.escape(str(s))  # noqa: E731
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="system-ui, Segoe UI, sans-serif" role="img" aria-label="{e(title)}">',
         f'<rect width="{W}" height="{H}" fill="#ffffff"/>', f'<text x="{L}" y="28" font-size="17" font-weight="600" fill="{INK}">{e(title)}</text>',
         f'<text x="{L}" y="48" font-size="12.5" fill="{INK2}">{e(sub)}</text>']
    for v in range(0, ymax + 1, st):
        o.append(f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{BASE if v == 0 else GRID}" stroke-width="1"/>'
                 f'<text x="{L - 8}" y="{y(v) + 4:.1f}" font-size="11.5" text-anchor="end" fill="{INK2}">{v}</text>')
    every = max(1, round(n / 10))
    peak = max(range(len(curve)), key=lambda i: curve[i][1]) if curve else -1
    for i, (req, v, _) in enumerate(curve):
        x, yy = L + i * slot + (slot - bw) / 2, y(v)
        h, rr = y(0) - yy, min(4, bw / 2, max(0, y(0) - yy))
        if v:
            o.append(f'<path d="M{x:.1f},{y(0):.1f} v{-(h - rr):.1f} q0,{-rr:.1f} {rr:.1f},{-rr:.1f} h{bw - 2 * rr:.1f} q{rr:.1f},0 {rr:.1f},{rr:.1f} v{h - rr:.1f} z" fill="{BAR}"><title>up to request {req}: {v} new companies</title></path>')
        if i == peak and v:
            o.append(f'<text x="{x + bw / 2:.1f}" y="{yy - 6:.1f}" font-size="12" font-weight="600" text-anchor="middle" fill="{INK}">{v}</text>')
        if (i + 1) % every == 0 or n < 6:
            o.append(f'<text x="{x + bw / 2:.1f}" y="{H - B + 18}" font-size="11.5" text-anchor="middle" fill="{INK2}">{req:,}</text>')
    o.append(f'<text x="{(W + L - R) / 2}" y="{H - B + 38}" font-size="12" text-anchor="middle" fill="{INK2}">requests sent so far (robots.txt and redirects included)</text>')
    o.append(f'<text x="{L}" y="{H - 10}" font-size="12" fill="{INK}">{e(note if len(note) < 150 else note[:147] + "...")}</text></svg>')
    return "\n".join(o)


def draw(run, root=RUNS, out=None):
    d = out or root / run
    c, s = curve_csv(run, d / "yield.csv", root), summary(run, root)
    tot = sum(b for _, b, _ in c)
    (d / "yield.svg").write_text(svg(c, f"New fitting companies found per 100 requests ({tot} in total)",
                                     f"{s['niche'] or 'any niche'}, {s['place'] or 'any place'}. Seed: {', '.join(s['seeds'] or [])}. Companies on the seed's own list are not counted.",
                                     "Stopped: " + (s["stop_reason"] or "still running")), encoding="utf-8")
    return d / "yield.svg"
