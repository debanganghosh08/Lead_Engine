"""python -m lead_engine.extract <address> [--pages N] [--out name] [--want name,price]: rows from any public page, shown and saved."""
import argparse
import asyncio
import re
import sys
import time

from .ladder import read_url


def preview(rows, columns, n=8, width=150):
    """A small table for the terminal: the first rows and as many columns as fit"""
    cols, left = [], width
    cell = lambda v: re.sub(r"\s+", " ", "" if v is None else str(v))  # noqa: E731
    for c in [c for c in columns if not c.startswith("_")]:
        w = min(38, max(len(c), *(len(cell(r.get(c))) for r in rows[:n])))
        if cols and w + 3 > left:
            break
        cols.append((c, w))
        left -= w + 3
    line = lambda f: " | ".join(f(c)[:w].ljust(w) for c, w in cols)  # noqa: E731
    out = [line(lambda c: c), "-+-".join("-" * w for _, w in cols), *(line(lambda c: cell(r.get(c))) for r in rows[:n])]
    more = [c for c in columns if not c.startswith("_") and c not in {x for x, _ in cols}]
    if len(rows) > n:
        out.append(f"... and {len(rows) - n} more rows")
    if more:
        out.append("more columns in the files: " + ", ".join(more))
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m lead_engine.extract", description="Read one public page and save its rows.")
    p.add_argument("url")
    p.add_argument("--pages", type=int, default=1, help="how many pages of the same list to read (same site only)")
    p.add_argument("--out", help="name of the files in exports/")
    p.add_argument("--want", default="", help="columns you need, separated by commas")
    p.add_argument("--run", default="", help="run folder to keep the pages in")
    a = p.parse_args(argv)
    name = a.out or re.sub(r"[^\w]+", "-", a.url.split("//")[-1]).strip("-")[:60]
    r = asyncio.run(read_url(a.url, a.run or f"page-{name[:40]}-{time.strftime('%m%d-%H%M%S')}", max_pages=max(1, a.pages), want=[x.strip() for x in a.want.split(",") if x.strip()] or None))
    if not r["rows"]:
        print("No rows: " + (r["notes"] or "nothing was found on this page"))
        return 1
    print(f"\n{r['title'] or a.url}\nFound by: {r['method']}, {len(r['rows'])} rows\n")
    print(preview(r["rows"], r["columns"]))
    if r["notes"]:
        print("\nNote: " + r["notes"])
    from ..app.export import write_rows
    files, n = write_rows(r["rows"], name, r["columns"], title=r["title"] or a.url, extra=[("Address", a.url), ("Found by", r["method"]), ("Notes", r["notes"])])
    print(f"\n{n} rows saved:")
    for f in files.values():
        print("  " + str(f))
    return 0


if __name__ == "__main__":
    sys.exit(main())
