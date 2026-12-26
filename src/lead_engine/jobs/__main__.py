import argparse
import asyncio


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lead_engine.jobs", description="Public job boards -> clean, dated job records.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="ask the known job boards for their open jobs (resumable: the same command goes on)")
    p.add_argument("--ats", help="only these systems, comma separated"); p.add_argument("--limit", type=int, help="at most this many boards per system")
    p.add_argument("--minutes", type=float); p.add_argument("--run", help="name of the run; the same name resumes")
    p.add_argument("--parallel", type=int, default=12)
    p = sub.add_parser("find", help="company website or board address -> its live jobs")
    p.add_argument("url"); p.add_argument("--run")
    p = sub.add_parser("report", help="counts by state and system"); p.add_argument("--sql", action="store_true", help="show the SQL of each count")
    sub.add_parser("relabel", help="apply the current India and tech rules to the stored jobs again (no requests)")
    a = ap.parse_args(argv)
    say = lambda s: print(s, flush=True)  # noqa: E731
    if a.cmd == "check":
        from .check import check_boards
        asyncio.run(check_boards(a.ats, a.limit, a.minutes, run=a.run, parallel=min(a.parallel, 12), say=say))
    elif a.cmd == "find":
        from .find import show
        asyncio.run(show(a.url, a.run, say))
    elif a.cmd == "relabel":
        from .store import Store
        say("%d jobs changed on %d boards" % Store().relabel())
    else:
        from .report import report
        report(say, a.sql)


if __name__ == "__main__":
    main()
