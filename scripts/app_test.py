"""Uses the app like a person: types a request, presses Start, watches it grow, filters, exports. Screenshots + a log in evidence/app."""
import asyncio
import json
import sys
import time
import urllib.request
from pathlib import Path

from lead_engine.fetch.browser import Chrome

OUT = Path("evidence/app"); OUT.mkdir(parents=True, exist_ok=True)


async def main(text, seconds):
    log, errs = [], []
    say = lambda *a: (log.append(" ".join(map(str, a))), print(*a, flush=True))
    async with Chrome() as c:
        t = await c.tab(1440, 900)
        t.listen("Runtime.exceptionThrown", lambda p: errs.append(str(p["exceptionDetails"])[:300]))
        await t.go("http://127.0.0.1:8799/", settle=1)
        await t.js("document.querySelector('#text').focus()")
        for ch in text:
            await t.call("Input.dispatchKeyEvent", type="char", text=ch)
        await asyncio.sleep(1.2)
        await t.shot(OUT / "1-typed.png")
        say("typed:", text, "| read as:", await t.js("[...document.querySelectorAll('#reading > *')].filter(e=>!e.hidden).map(e=>e.querySelector?.('input')?.value ?? (e.tagName=='SELECT'?'':e.textContent)).join(' ')"))
        await t.js("document.querySelector('#go').click()")
        t0, shot, prev, grew = time.time(), 2, None, 0
        while time.time() - t0 < seconds:
            await asyncio.sleep(3)
            s = json.loads(await t.js("JSON.stringify({st:document.querySelector('#status').textContent,n:[...document.querySelectorAll('#ladder b')].map(b=>b.textContent),nodes:T.nodes.size,lit:[...T.nodes.values()].filter(n=>n.v).length,rows:document.querySelectorAll('#tbody tr').length})"))
            if s != prev:
                say(f"{time.time() - t0:5.0f}s", s)
                grew += 1
                if grew in (4, 12):
                    await t.shot(OUT / f"{shot}-growing.png"); shot += 1
            prev = s
            if s["st"].startswith(("Finished", "Stopped")) and time.time() - t0 > 15:
                break
        await t.shot(OUT / "4-done.png")
        rid = (await t.js("location.hash")).lstrip("#")
        before = await t.js("document.querySelector('#count').textContent")
        await t.js("document.querySelector('#femail').click()")
        await asyncio.sleep(1)
        say("filter:", before, "->", await t.js("document.querySelector('#count').textContent"), "with an email")
        for ext in ("xlsx", "csv", "json", "txt", "parquet"):
            b = urllib.request.urlopen(f"http://127.0.0.1:8799/api/runs/{rid}/export.{ext}?email=true").read()
            say("export", ext, len(b), "bytes")
        await t.js("document.querySelector('#tbody tr')?.click()")
        await asyncio.sleep(.5)
        await t.shot(OUT / "5-card.png")
        say("script errors:", errs or "none", "| run:", rid)
    (OUT / "app_test.txt").write_text("\n".join(log), encoding="utf-8")

asyncio.run(main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 300))
