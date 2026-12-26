"""runs/<id>/run.json: what a run is and which process does the work. Written by the app and by the command line."""
import json
import os
import time

import psutil

from ..config import RUNS


def register(rid, mode, niche="", city="", url="", limit=None, pid=None):
    d = RUNS / rid
    d.mkdir(parents=True, exist_ok=True)
    pid = pid or os.getpid()
    old = read(d) or {}
    i = {"id": rid, "mode": mode, "niche": niche or "", "city": city or "", "url": url or "", "limit": limit, "at": old.get("at") or time.time(),
         "pid": pid, "pid_at": psutil.Process(pid).create_time()}
    tmp = d / f"run.json.{os.getpid()}"
    tmp.write_text(json.dumps(i, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, d / "run.json")
    return i


def read(d):
    try:
        return json.loads((d / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def alive(i):
    try:
        return bool(i.get("pid")) and abs(psutil.Process(i["pid"]).create_time() - i["pid_at"]) < 5
    except psutil.Error:
        return False
