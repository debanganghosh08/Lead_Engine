"""The Chrome that is already installed, driven over its own debugging protocol. Plain: our own user agent, a throwaway
profile, no stealth of any kind. Used only to learn how a JavaScript page gets its data, after a plain request got 200."""
import asyncio
import base64
import itertools
import json
import os
import shutil
import subprocess
import time

import aiohttp
import psutil

from ..config import HOME, UA

PLACES = [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
          os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"), "/usr/bin/google-chrome", "/usr/bin/chromium"]
FLAGS = ["--headless=new", "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync", "--disable-background-networking",
         "--disable-component-update", "--disable-default-apps", "--mute-audio", "--disable-features=Translate,OptimizationHints,MediaRouter", "--password-store=basic"]


class NoChrome(Exception):
    pass


class Chrome:
    """async with Chrome() as c: tab = await c.tab(); await tab.call("Page.navigate", url=...)"""

    def __init__(self, flags=()):
        self.flags = list(flags)

    async def __aenter__(self):
        exe = next((p for p in PLACES if os.path.exists(p)), None)
        if not exe:
            raise NoChrome("Google Chrome was not found on this computer")
        self.dir = HOME / "cache" / "tmp" / f"chrome-{os.getpid()}-{time.time_ns() % 10**8}"
        self.dir.mkdir(parents=True)
        self.proc = subprocess.Popen([exe, *FLAGS, *self.flags, f"--user-agent={UA}", f"--user-data-dir={self.dir}", "--remote-debugging-port=0", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.http, self.ws, self.tabs, self.waits, self.ids = aiohttp.ClientSession(), None, {}, {}, itertools.count(1)
        try:
            f = self.dir / "DevToolsActivePort"
            got = []
            for _ in range(200):
                try:
                    got = f.read_text().split()
                except OSError:                                              # not there yet, or Chrome is still writing it
                    got = []
                if len(got) == 2:
                    break
                await asyncio.sleep(.1)
            if len(got) != 2:
                raise NoChrome("Chrome did not start")
            port, path = got
            self.ws = await self.http.ws_connect(f"ws://127.0.0.1:{port}{path}", max_msg_size=64 << 20)
        except BaseException:
            await self.__aexit__()
            raise
        self.pump = asyncio.create_task(self._pump())
        return self

    async def _pump(self):
        async for m in self.ws:
            d = json.loads(m.data)
            if "id" in d:
                w = self.waits.pop(d["id"], None)
                if w and not w.done():
                    w.set_exception(RuntimeError(d["error"].get("message", "browser error"))) if "error" in d else w.set_result(d.get("result") or {})
            else:
                t = self.tabs.get(d.get("sessionId"))
                if t:
                    t._event(d["method"], d.get("params") or {})

    async def call(self, method, session=None, wait=30, **params):
        i = next(self.ids)
        w = self.waits[i] = asyncio.get_running_loop().create_future()
        await self.ws.send_str(json.dumps({"id": i, "method": method, "params": params, **({"sessionId": session} if session else {})}))
        return await asyncio.wait_for(w, wait)

    async def tab(self, width=1280, height=900, scale=1, mobile=False):
        t = await self.call("Target.createTarget", url="about:blank")
        s = (await self.call("Target.attachToTarget", targetId=t["targetId"], flatten=True))["sessionId"]
        tab = self.tabs[s] = Tab(self, s)
        for m in ("Page.enable", "Runtime.enable", "Network.enable"):
            await tab.call(m)
        await tab.size(width, height, scale, mobile)
        return tab

    async def __aexit__(self, *_):
        for x in (self.ws, self.http):
            if x:
                await x.close()
        try:
            me = psutil.Process(self.proc.pid)
            kids = me.children(recursive=True)
            for p in kids + [me]:
                try:
                    p.kill()
                except psutil.Error:
                    pass
            psutil.wait_procs(kids + [me], 5)
        except psutil.Error:
            pass
        for _ in range(10):
            shutil.rmtree(self.dir, ignore_errors=True)
            if not self.dir.exists():
                break
            await asyncio.sleep(.3)


class Tab:
    def __init__(self, chrome, session):
        self.c, self.s, self.on = chrome, session, {}

    def _event(self, name, p):
        for f in self.on.get(name, []):
            r = f(p)
            if asyncio.iscoroutine(r):
                asyncio.create_task(r)

    def listen(self, name, f):
        self.on.setdefault(name, []).append(f)

    async def call(self, method, wait=30, **params):
        return await self.c.call(method, self.s, wait, **params)

    async def size(self, width, height, scale=1, mobile=False):
        await self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale, mobile=mobile)

    async def go(self, url, settle=1.0, wait=45):
        done = asyncio.Event()
        self.listen("Page.loadEventFired", lambda p: done.set())
        r = await self.call("Page.navigate", url=url)
        if r.get("errorText"):
            raise RuntimeError(r["errorText"])
        try:
            await asyncio.wait_for(done.wait(), wait)
        except asyncio.TimeoutError:
            pass
        await asyncio.sleep(settle)

    async def js(self, code):
        r = await self.call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        if r.get("exceptionDetails"):
            raise RuntimeError(str(r["exceptionDetails"].get("exception", {}).get("description") or r["exceptionDetails"].get("text"))[:400])
        return r.get("result", {}).get("value")

    async def shot(self, path, full=False):
        r = await self.call("Page.captureScreenshot", format="png", captureBeyondViewport=full)
        with open(path, "wb") as f:
            f.write(base64.b64decode(r["data"]))
