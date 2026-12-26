"""Rule 6: a crawl that is killed hard at any moment goes on where it was. Five kills, one run name."""
import json
import random
import sqlite3
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import psutil
from fakeweb import FakeWeb, manners

from lead_engine.fetch.guard import site_of

HERE = Path(__file__).parent
HOSTS = [f"r429-{i}.com" for i in range(12)] + [f"chal-{i}.com" for i in range(6)] + [f"r403-{i}.com" for i in range(6)] + [f"fast-{i}.com" for i in range(150)] + \
        [f"site-{i}.com" for i in range(30)] + [f"dead-{i}.com" for i in range(4)] + [f"shut-{i}.com" for i in range(4)]


PAGES = 18                  # one a second per site: the crawl can't be done before the fifth kill


def start(web, tmp_path):
    p = subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(HERE / "worker.py"), "crawl", str(web.port), str(tmp_path), "big", str(tmp_path / "hosts.json")], stdout=subprocess.PIPE, text=True)
    return p, int(p.stdout.readline())


def look(path, sql):
    db = sqlite3.connect(path, timeout=30)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


def test_five_hard_kills(tmp_path):
    seed = random.randrange(10 ** 6)
    rnd = random.Random(seed)
    (tmp_path / "hosts.json").write_text(json.dumps(HOSTS))
    run, ledger = tmp_path / "runs" / "big" / "crawl.sqlite", tmp_path / "ledger.sqlite"
    pages, urls, parked, kills, notes = {}, set(), {}, [], []
    with FakeWeb(latency=(0.05, 0.4), pages=PAGES) as web:
        for k in range(5):
            p, pid = start(web, tmp_path)
            assert p.stdout.readline().strip() == "ready"
            time.sleep(rnd.uniform(0.2, 3.5))
            assert p.poll() is None, f"finished before kill {k + 1} (seed {seed})"
            psutil.Process(pid).kill()                                               # TerminateProcess: no clean-up of any kind
            p.wait()
            kills.append(time.perf_counter())
            assert look(run, "PRAGMA integrity_check") == look(ledger, "PRAGMA integrity_check") == [("ok",)]
            now = dict(look(run, "SELECT url, sha1 FROM page"))
            assert pages.items() <= now.items(), f"a saved page is gone (seed {seed})"
            known = {u for u, in look(run, "SELECT url FROM url")}
            assert urls <= known and {f"http://{h}/" for h in HOSTS} <= known, f"a URL is gone (seed {seed})"
            pages, urls = now, known
            for s, in look(ledger, "SELECT site FROM parked WHERE run='big'"):
                parked.setdefault(s, kills[-1])
            notes.append(len(pages))
        p, pid = start(web, tmp_path)
        out = p.communicate(timeout=300)[0].splitlines()
        assert json.loads(out[-1])[0] == "queue empty", out
        asked = [x for x in web.log if x[3] != "/robots.txt"]
    print(f"seed {seed}, pages saved at each kill {notes}, sites parked before the last kill {len(parked)}")

    assert pages.items() <= dict(look(run, "SELECT url, sha1 FROM page")).items()
    assert not look(run, "SELECT url FROM url WHERE state='queued' LIMIT 5") and not look(run, "SELECT site FROM site WHERE state IN ('active','queued','waiting') LIMIT 5")
    # every page the fake web has within reach was read, except where the site refused
    ok = Counter(site_of(u.split("/")[2]) for u, in look(run, "SELECT url FROM page"))
    assert all(ok[h] == PAGES for h in HOSTS if h.startswith(("fast", "site"))), {h: ok[h] for h in HOSTS if h.startswith(("fast", "site")) and ok[h] != PAGES}
    # fetched twice: at most what was in the air at a kill
    twice = [u for u, n in Counter((x[2], x[3]) for x in asked).items() if n > 1 and not u[0].startswith(("dead", "shut"))]
    n_twice = sum(n - 1 for u, n in Counter((x[2], x[3]) for x in asked).items() if u in set(twice))
    assert n_twice <= 50 * 5, n_twice
    per_kill = defaultdict(set)
    for u in twice:
        first = min(x[0] for x in asked if (x[2], x[3]) == u)
        per_kill[next((i for i, t in enumerate(kills) if t > first), 9)].add(u)
    assert all(len(v) <= 50 for v in per_kill.values()), {k: len(v) for k, v in per_kill.items()}
    # who refused is never asked again, in no later life of the run
    assert parked, f"nothing was parked yet, the test proves less than it should (seed {seed})"
    for s, t in parked.items():
        assert not [x for x in web.log if site_of(x[2]) == s and x[0] > t], f"{s} was asked after it was parked (seed {seed})"
    refused = {s for s, in look(ledger, "SELECT site FROM parked WHERE run='big'")}
    assert {h for h in HOSTS if h.startswith(("r429", "chal"))} <= refused
    # An answer that this side has read is never asked for again. One that was still on its way at a kill is unknown to us, so
    # that page may be asked once more in the next life. The ledger says which it was: t1 is empty when the kill came first.
    read = Counter(s for s, in look(ledger, "SELECT site FROM request WHERE run='big' AND url LIKE '%/p%' AND t1 IS NOT NULL AND status IS NOT NULL"))
    for h in HOSTS:
        if h.startswith(("r429", "chal")):
            assert read[h] == 1, f"{h}: {read[h]} refusals read (seed {seed})"
            no = [x for x in asked if x[2] == h and x[3] != "/"]
            assert all(any(a[0] < t < b[0] for t in kills) for a, b in zip(no, no[1:])), f"{h} was asked again in the same life (seed {seed})"
    gap, most = manners(web.log, site_of)
    assert gap >= 1.0 and most == 1, (gap, most)
