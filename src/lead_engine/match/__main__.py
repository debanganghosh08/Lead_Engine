import argparse
import sys


def main():
    ap = argparse.ArgumentParser(prog="lead_engine.match", description="Clean, match and group places of two sources.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="the full job from a cold start; prints counts, seconds and peak memory")
    p.add_argument("--plants", type=int, default=1000)
    p.add_argument("--seed", type=int, default=72026)
    p.add_argument("--tag", default="")
    sub.add_parser("companies", help="one row per company from the matched places -> data/companies.parquet")
    p = sub.add_parser("sample", help="100 random auto links across the two sources -> evidence/match/pairs100.csv")
    p.add_argument("--n", type=int, default=100)
    p.add_argument("--seed", type=int, default=20261226)
    p.add_argument("--within", action="store_true", help="links inside Overture instead")
    p.add_argument("--out")
    p = sub.add_parser("undo", help="take one SAME_AS link back for good")
    p.add_argument("a_id"); p.add_argument("b_id"); p.add_argument("why", nargs="?", default="")
    a = ap.parse_args()
    if a.cmd == "run":
        from .run import run
        run(a.plants, a.seed, tag=a.tag)
    elif a.cmd == "companies":
        from .companies import companies
        companies()
    elif a.cmd == "sample":
        from .sample import sample
        sample(a.n, a.seed, a.within, a.out)
    else:
        from .run import undo
        undo(a.a_id, a.b_id, a.why)
    return 0


if __name__ == "__main__":
    sys.exit(main())
