"""One SQLite file per run: runs/<run>/graph.sqlite. WAL, one writer (the engine), many readers (app, show, exports).

node/edge hold the graph. Every edge keeps where the fact was read (url), when, which kind of step found it and what that
step cost in requests. company/hub/task/arm are the working tables. A first path is written once and never rewritten.
"""
import json
import sqlite3
import time

from ..config import RUNS
from ..fetch.ledger import connect

NODES = ("Company", "Place", "Hub", "Page", "JobBoard", "Job", "Contact", "RegistryRecord", "Query")
EDGES = ("LISTED_ON", "LINKS_TO", "PARTNER_OF", "LOCATED_AT", "HIRES_ON", "OWNED_BY", "HAS_CONTACT", "SAME_AS")
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS node(id INTEGER PRIMARY KEY, kind TEXT, key TEXT, label TEXT, data TEXT, at REAL, UNIQUE(kind, key));
CREATE TABLE IF NOT EXISTS edge(src INT, dst INT, kind TEXT, url TEXT, at REAL, step TEXT, cost REAL, score REAL DEFAULT 1, active INT DEFAULT 1, why TEXT,
  PRIMARY KEY(src, dst, kind)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS edge_dst ON edge(dst, kind);
CREATE TABLE IF NOT EXISTS company(key TEXT PRIMARY KEY, name TEXT, website TEXT, hub TEXT, src_kind TEXT, arm TEXT, found_url TEXT, path TEXT, seed INT DEFAULT 0, prio REAL DEFAULT 0,
  state TEXT DEFAULT 'waiting', level TEXT, score REAL, dup_of TEXT, found_at REAL, found_req INT, done_at REAL, done_req INT, cost INT DEFAULT 0, data TEXT);
CREATE TABLE IF NOT EXISTS hub(site TEXT PRIMARY KEY, name TEXT, parent TEXT, found_url TEXT, arm TEXT, path TEXT, state TEXT DEFAULT 'waiting', topic TEXT, why TEXT, at REAL, companies INT DEFAULT 0, frame TEXT, off INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS alias(domain TEXT PRIMARY KEY, key TEXT);
CREATE TABLE IF NOT EXISTS task(id INTEGER PRIMARY KEY, url TEXT, kind TEXT, arm TEXT, ref TEXT, prio REAL, depth INT, name TEXT, state TEXT DEFAULT 'queued', outcome TEXT, status INT, cost INT, new INT, at REAL,
  UNIQUE(url, kind));
CREATE INDEX IF NOT EXISTS task_state ON task(state);
CREATE TABLE IF NOT EXISTS page(id INTEGER PRIMARY KEY, url TEXT, final_url TEXT, ref TEXT, kind TEXT, at REAL, ctype TEXT, body BLOB);
CREATE INDEX IF NOT EXISTS page_ref ON page(ref);
CREATE TABLE IF NOT EXISTS arm(name TEXT PRIMARY KEY, n REAL, reward REAL, found INT, recent TEXT, state TEXT, why TEXT);
CREATE TABLE IF NOT EXISTS word(w TEXT PRIMARY KEY, good INT DEFAULT 0, bad INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS outlink(domain TEXT, company TEXT, url TEXT, words TEXT, PRIMARY KEY(domain, company)) WITHOUT ROWID;
"""


def path_of(run, root=RUNS):
    return root / run / "graph.sqlite"


def reader(run, root=RUNS):
    p = path_of(run, root)
    if not p.exists():
        raise FileNotFoundError(p)
    db = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, timeout=2)
    db.row_factory = sqlite3.Row
    return db


class Store:
    def __init__(self, run, root=RUNS):
        self.dir = root / run
        self.dir.mkdir(parents=True, exist_ok=True)
        self.db = connect(path_of(run, root), SCHEMA)
        if "off" not in {r[1] for r in self.db.execute("PRAGMA table_info(hub)")}:      # a run started before 26 Dec, 18:15
            self.db.execute("ALTER TABLE hub ADD COLUMN off INT DEFAULT 0")
        self.ids = {(k, x): i for i, k, x in self.db.execute("SELECT id, kind, key FROM node")}
        self.db.execute("BEGIN IMMEDIATE")

    def commit(self):
        self.db.execute("COMMIT")
        self.db.execute("BEGIN IMMEDIATE")

    def close(self):
        self.db.execute("COMMIT")
        self.db.close()

    def meta(self, k, v=None):
        if v is not None:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, json.dumps(v, ensure_ascii=False)))
            return v
        r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return json.loads(r[0]) if r else None

    def node(self, kind, key, label=None, **data):
        assert kind in NODES, kind
        i = self.ids.get((kind, key))
        if i is None:
            i = self.db.execute("INSERT INTO node(kind,key,label,data,at) VALUES(?,?,?,?,?)", (kind, key, label or key, json.dumps(data, ensure_ascii=False) if data else None, time.time())).lastrowid
            self.ids[(kind, key)] = i
        elif label:
            self.db.execute("UPDATE node SET label=? WHERE id=?", (label, i))
        return i

    def edge(self, src, kind, dst, url, step, cost=0, score=1.0, why=None):
        assert kind in EDGES, kind
        self.db.execute("INSERT OR IGNORE INTO edge VALUES(?,?,?,?,?,?,?,?,1,?)", (src, dst, kind, url, time.time(), step, cost, score, why))


def undo_same_as(run, a, b, root=RUNS):
    """Take back a SAME_AS link: both companies stand on their own again. Nothing was merged, so nothing is lost."""
    db = connect(path_of(run, root), SCHEMA)
    ids = [r[0] for k in (a, b) for r in db.execute("SELECT id FROM node WHERE kind='Company' AND key=?", (k,))]
    n = db.execute("UPDATE edge SET active=0 WHERE kind='SAME_AS' AND src IN (?,?) AND dst IN (?,?)", (*ids, *ids)).rowcount if len(ids) == 2 else 0
    db.execute("UPDATE company SET dup_of=NULL WHERE (key=? AND dup_of=?) OR (key=? AND dup_of=?)", (a, b, b, a))
    db.close()
    return n
