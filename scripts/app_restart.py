"""Stop the app that listens on 127.0.0.1:8799 (only ours) and start it again."""
import subprocess
import sys
import time

import psutil

for c in psutil.net_connections("tcp"):
    if c.laddr and c.laddr.port == 8799 and c.status == "LISTEN" and c.pid:
        p = psutil.Process(c.pid)
        if "lead_engine" in " ".join(p.cmdline()):
            p.kill(); p.wait(5); print("stopped", c.pid)
if "--stop" not in sys.argv:
    log = open("logs/app.log", "w")
    subprocess.Popen([sys.executable, "-I", "-X", "utf8", "-m", "lead_engine", "app", "--no-browser"], stdout=log, stderr=log, creationflags=0x08000000)
    time.sleep(4)
    print(open("logs/app.log").read())
