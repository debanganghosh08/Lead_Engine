"""Test 9: runs a command and watches, every 0.1 s, for new chrome.exe that has lead_engine in its command line, for any browser or driver below the
started process, and for new cache/tmp/chrome-* folders. Usage: adapt_watch.py control | adapt_watch.py <url> <pages>"""
import os, pathlib, subprocess, sys, time, psutil
TMP = pathlib.Path("cache/tmp").resolve()
def folders(): return {p.name for p in TMP.glob("chrome-*")}
def chromes():
    out = {}
    for p in psutil.process_iter(["pid", "name"]):
        if (p.info["name"] or "").lower() in ("chrome.exe", "msedge.exe", "chromium.exe", "firefox.exe", "chrome-headless-shell.exe"):
            try: out[p.info["pid"]] = " ".join(p.cmdline())
            except psutil.Error: out[p.info["pid"]] = "?"
    return out
if sys.argv[1] == "control":       # proves that this watcher does see a browser of the engine; opens about:blank only, no web request
    code = "import asyncio\nfrom lead_engine.fetch.browser import Chrome\nasync def m():\n async with Chrome() as c: await asyncio.sleep(1.5)\nasyncio.run(m())"
    cmd = [sys.executable, "-I", "-X", "utf8", "-c", code]
else: cmd = [sys.executable, "-I", "-X", "utf8", "-m", "lead_engine", "adapt", sys.argv[1], "--pages", sys.argv[2]]
before, dirs, new_b = set(chromes()), folders(), {}
t0 = time.time(); p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8"); me = psutil.Process(p.pid)
polls, mine, foreign, unread, kids, newdirs, gaps, last = 0, {}, {}, 0, set(), set(), 0, time.time()
known = {}; tree = {p.pid}            # the venv's python.exe starts the real python as a child: follow the whole tree
while p.poll() is None:
    try:
        for k in me.children(recursive=True): kids.add(k.name()); tree.add(k.pid)
    except psutil.Error: pass
    for q in psutil.pids():
        if q in before or q in known: continue
        try: n, c = psutil.Process(q).name(), None
        except psutil.Error: continue
        known[q] = n
        if n.lower() in ("chrome.exe", "msedge.exe", "chromium.exe", "firefox.exe", "chrome-headless-shell.exe"):
            try: c = " ".join(psutil.Process(q).cmdline())
            except psutil.Error: unread += 1; c = "?"
            new_b[q] = c[:300]
    newdirs |= folders() - dirs; polls += 1; gaps = max(gaps, time.time() - last); last = time.time(); time.sleep(.05)
for q, c in new_b.items(): (mine if q in tree or any(f'chrome-{t}-' in c for t in tree) else foreign)[q] = c
out = p.stdout.read(); print(out[-1500:])
print(f"--- pid {p.pid}, {time.time()-t0:.1f} s, {polls} polls, longest gap {gaps:.2f} s | exit {p.returncode}")
print("browsers started by this command (its pid is in the profile folder):", len(mine), list(mine.values())[:1])
print("other new browser processes on the computer meanwhile:", len(foreign), "of them with lead_engine in the command line:", sum("lead_engine" in x for x in foreign.values()), "| unreadable:", unread)
print("child processes of the command:", sorted(kids)); print("new cache/tmp/chrome-* folders:", sorted(newdirs), "| of this pid:", [d for d in newdirs if any(d.startswith(f"chrome-{t}-") for t in tree)])
