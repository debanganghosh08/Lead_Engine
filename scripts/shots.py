"""Screenshots of the local app for a person (or a checker) to look at. python scripts/shots.py <run id> [out folder]"""
import asyncio
import sys
from pathlib import Path

from lead_engine.fetch.browser import Chrome


async def main(rid, out):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    async with Chrome() as c:
        for name, w, h, s, m in (("desktop", 1440, 900, 1, False), ("phone", 390, 844, 2, True)):
            t = await c.tab(w, h, s, m)
            errs = []
            t.listen("Runtime.exceptionThrown", lambda p: errs.append(str(p["exceptionDetails"].get("exception", {}).get("description") or p["exceptionDetails"]["text"])[:300]))
            t.listen("Runtime.consoleAPICalled", lambda p: errs.append(str(p["args"])[:300]) if p["type"] == "error" else None)
            await t.go(f"http://127.0.0.1:8799/#{rid}" if rid else "http://127.0.0.1:8799/", settle=3.5)
            await t.shot(out / f"{name}.png")
            wide = await t.js("document.documentElement.scrollWidth - innerWidth")
            await t.js("document.querySelector('#results').scrollIntoView()")
            await asyncio.sleep(.4)
            await t.shot(out / f"{name}-table.png")
            print(name, "sideways overflow px:", wide, "| script errors:", errs or "none")

asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2] if len(sys.argv) > 2 else "evidence/app"))
