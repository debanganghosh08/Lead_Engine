"""A made-up web on 127.0.0.1: four trade bodies and their members. Hosts are invented; nothing leaves the machine."""
import socket

from aiohttp import web

from lead_engine.fetch.client import Fetcher
from lead_engine.fetch.ledger import Ledger


class Local:
    """Sends every made-up host to this machine and remembers who was asked for."""
    stats = {}

    async def resolve(self, host, port=0, family=socket.AF_INET):
        return [{"hostname": host, "host": "127.0.0.1", "port": port, "family": socket.AF_INET, "proto": 0, "flags": socket.AI_NUMERICHOST}]

    async def close(self):
        pass

    def check(self, ip):                       # the fetcher asks this on the socket; only a test may say yes to 127.0.0.1
        assert ip == "127.0.0.1"


def page(title, body, foot="", desc=""):
    return f"""<html><head><title>{title}</title><meta name="description" content="{desc}"></head><body><nav class="menu"><a href="/">Home</a><a href="/contact">Contact</a></nav>
    <main><h1>{title}</h1>{body}</main><footer>{foot}<a href="http://pixelshop-studio.co.uk:PORT/">Website by PixelShop</a></footer></body></html>"""


def company(name, i, extra="", uk=True):
    where = f"<p>{name}<br>Unit {i}, Forge Road<br>Leeds, LS{1 + i % 9} 4AP</p><p>Tel: 0113 320 0{100 + i}</p>" if uk else "<p>Musterstrasse 1, 70173 Stuttgart</p><p>Tel: +49 711 2222 555</p>"
    return page(f"{name} | Precision engineering", f"<p>We manufacture machined components, valves, pumps and gears. CNC machining and fabrication.</p>{where}<a href='mailto:sales@{{host}}'>Email</a>{extra}")


def build(port):
    """host -> {path: html | (status, headers)}"""
    w = {}
    co = lambda dom, name, i, **k: w.setdefault(dom, {"/": company(name, i, **k)})  # noqa: E731
    seedm = [("abel-turning.co.uk", "Abel Turning Ltd"), ("bryant-parts.co.uk", "Bryant Parts Ltd"), ("corby-screws.co.uk", "Corby Screws Ltd"), ("dalton-pins.co.uk", "Dalton Pins Ltd")]
    w["turnedparts.org.uk"] = {"/": page("Turned Parts Association", "<p>Welcome</p><a href='/members'>Member directory</a><a href='/join'>Become a member</a>",
                                         "<a href='http://metal-alliance.org.uk:PORT/'><img alt='Metal Trades Alliance member'></a>"),
                               "/members": page("Member directory", "<ul>" + "".join(f"<li><a href='/profile.php?id={i}'>{n}</a></li>" for i, (_, n) in enumerate(seedm)) + "</ul>")}
    for i, (d, n) in enumerate(seedm):
        w["turnedparts.org.uk"][f"/profile.php?id={i}"] = page(n, f"<p>Website: <a href='http://www.{d}:PORT/'>www.{d}</a></p>")
        co(d, n, i)
    w["metal-alliance.org.uk"] = {"/": page("Metal Trades Alliance", "<a href='/our-members'>Our members</a><p>membership</p>"),
                                  "/our-members": page("Our members", "<div>" + "".join(f"<p><a href='http://{d}:PORT/'><img alt='{n}'></a></p>" for d, n in (
                                      ("valvemakers.org.uk", "Valve Makers Association"), ("pumpfederation.org.uk", "Pump Federation"), ("turnedparts.org.uk", "Turned Parts Association"),
                                      ("quietguild.org.uk", "Quiet Trade Association"), ("longhorns.org.uk", "Longhorn Cattle Breeders Association"))) + "</div>")}
    valves = [(f"valve{c}works.co.uk", f"Valve{c} Works Ltd") for c in "abcdefghijkl"]
    row = lambda d, n: f"<tr><td><b>{n}</b></td><td><a href='http://{d}:PORT/'>Visit website</a></td></tr>"  # noqa: E731
    w["valvemakers.org.uk"] = {"/": page("Valve Makers Association", "<a href='/member-directory?page=1'>Member directory</a><p>membership</p>"),
                               "/member-directory?page=1": page("Member directory", "<table>" + "".join(row(*x) for x in valves[:8]) + row("facebook.com/valve", "Face Only Ltd").replace(":PORT", "") +
                                                                "</table><a href='/member-directory?page=2'>2</a>"),
                               "/member-directory?page=2": page("Member directory", "<table>" + "".join(row(*x) for x in valves[8:]) + row("stuttgart-ventile.de", "Stuttgart Ventile GmbH") + "</table>")}
    for i, (d, n) in enumerate(valves):
        co(d, n, 20 + i, extra="<p>We are a <a href='http://gearguild.co.uk:PORT/'>member of the Gear Guild</a></p>" if i == 0 else "")
    co("stuttgart-ventile.de", "Stuttgart Ventile GmbH", 1, uk=False)
    w["valvelworks.co.uk"] = {"/": (301, {"Location": f"http://valvekworks.co.uk:{port}/"})}           # l was bought by k
    w["pumpfederation.org.uk"] = {"/": page("Pump Federation", "<a href='/members'>Members</a><p>membership</p>"), "/members": (429, {})}
    w["quietguild.org.uk"] = {"/robots.txt": "User-agent: *\nDisallow: /members\n", "/": page("Quiet Trade Association", "<a href='/members'>Members directory</a><p>membership</p>"),
                              "/members": page("Members", "never to be read")}
    gears = [(f"gear{c}co.uk", f"Gear{c} Company Ltd") for c in "mnopqrstu"]
    gears = [(d.replace("co.uk", "-gears.co.uk"), n) for d, n in gears]
    w["gearguild.co.uk"] = {"/": page("The Gear Guild", "<a href='/find-a-supplier'>Find a supplier</a><p>membership of the guild</p>"),
                            "/find-a-supplier": page("Find a supplier", "".join(f"<div><h3>{n}</h3><p><a href='/click.asp?id=1&url=http://{d}:PORT/'>{d}</a></p></div>" for d, n in gears))}
    for i, (d, n) in enumerate(gears):
        co(d, n, 60 + i)
    herds = [(f"herd{c}-farm.co.uk", f"Herd {c.upper()} Farm") for c in "abcdef"]      # a real hub of another trade
    w["longhorns.org.uk"] = {"/": page("Longhorn Cattle Breeders Association", "<p>" + "Pedigree cows, bulls and calves graze the hills. " * 9 + "</p><a href='/members'>Members</a><p>membership</p>",
                                       "<a href='http://sheepsociety.org.uk:PORT/'>Sheep Breeders Association</a>"),
                             "/members": page("Members", "<ul>" + "".join(f"<li><a href='http://{d}:PORT/'>{n}</a></li>" for d, n in herds) + "</ul>")}
    for d, n in herds:
        w[d] = {"/": page(n, "<p>Beef from our own herd.</p>")}
    w["sheepsociety.org.uk"] = {"/": page("Sheep Breeders Association", "<a href='/members'>Members</a>")}
    w["pixelshop-studio.co.uk"] = {"/": page("PixelShop", "web design")}
    return w


async def serve():
    """-> (runner, port, log of (host, path))"""
    log, sites = [], {}

    async def handle(req):
        host = req.host.split(":")[0]
        host = host[4:] if host.startswith("www.") else host
        path = req.path_qs
        log.append((host, path))
        got = sites.get(host, {}).get(path)
        if got is None:
            return web.Response(status=404, text="no")
        if isinstance(got, tuple):
            return web.Response(status=got[0], headers=got[1])
        return web.Response(text=got.replace("PORT", str(port)).replace("{host}", host), content_type="text/plain" if path == "/robots.txt" else "text/html")

    app = web.Application()
    app.router.add_route("*", "/{p:.*}", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    sites.update(build(port))
    return runner, port, log


def fetcher(run, tmp):
    return Fetcher(run, 12, ledger=Ledger(run, path=tmp / "ledger.sqlite"), resolver=Local(), timeout=10)
