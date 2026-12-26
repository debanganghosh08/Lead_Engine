"""Checks 8 and 9, offline: made-up rows through the exporter, made-up addresses through the URL guard. Writes only to cache/tmp/rules.
   $PY -I -X utf8 evidence/rules/export_probe.py"""
import csv, json
from pathlib import Path
import openpyxl
from lead_engine.app import export as X
OUT = Path("cache/tmp/rules/export"); OUT.mkdir(parents=True, exist_ok=True)
evil = '=HYPERLINK("http://bad.example","x")'
files, n = X.write_rows([{evil: evil, "b": "@SUM(1)", "c": "+1+1", "d": "-2+3", "e": "\t=1+1", "f": "+919812345678"}], "probe", [evil, "b", "c", "d", "e", "f"], ("csv", "xlsx"), out=OUT, title=evil, extra=[("Notes", evil)])
for i, r in enumerate(csv.reader(open(files["csv"], encoding="utf-8-sig", newline=""))): print("csv", "header" if i == 0 else "row", r)
wb = openpyxl.load_workbook(files["xlsx"])
for ws in wb:
    print("xlsx", ws.title, [(c.coordinate, c.data_type, str(c.value)[:40]) for row in ws.iter_rows() for c in row if c.data_type == "f" or str(c.value or "").startswith(("=", "+", "-", "@"))])
P = lambda v, t="mobile": {"value": v, "type": t, "url": "http://x.example/c", "at": "2026-12-26"}
rec = {"key": "x.example", "name": "X", "level": "L2", "website": "http://x.example/", "phones": [P("+919812345678"), P("+914842345678", "fixed")], "social": {"whatsapp": "https://wa.me/919812345678"},
       "emails": [{"value": "info@x.example", "type": "role", "url": "u", "at": "t"}, {"value": "asha.nair@x.example", "type": "personal_name", "url": "u", "at": "t"}]}
show = lambda r: r and {k: r[k] for k in ("phone", "more_phones", "whatsapp", "email", "more_emails")}
print("default              ", show(X.flat(rec)))
print("mobiles off          ", show(X.flat(rec, mobiles=False)))
print("mobile suppressed    ", show(X.flat(rec, block={"+919812345678"})))
print("typed as 98123 45678 ", show(X.flat(rec, block={"98123 45678"})))
print("domain suppressed    ", show(X.flat(rec, block={"x.example"})))
orig = X.suppressed; X.suppressed = lambda: {"x.example", "info@x.example"}
f2, _ = X.write_rows([{"company": "X", "email": "info@x.example", "site": "x.example"}], "probe2", ["company", "email", "site"], ("json",), out=OUT)
print("page/jobs/adapter export with the same address suppressed:", json.loads(f2["json"].read_text("utf-8"))); X.suppressed = orig
from lead_engine.fetch.guard import check_url, forbidden_ip, Refused
for u in ("http://127.0.0.1/", "http://2130706433/", "http://0x7f.1/", "http://0177.0.0.1/", "http://127.1/", "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://[::ffff:7f00:1]/", "http://169.254.169.254/latest/", "http://[fd00:ec2::254]/",
          "http://100.100.100.200/", "http://192.168.1.1/", "http://10.0.0.1/", "http://localhost/", "http://localhost./", "http://a.localhost/", "http://metadata.google.internal/", "http://１２７.０.０.１/", "http://①②⑦.0.0.1/", "http://127。0。0。1/",
          "http://[64:ff9b::7f00:1]/", "http://[2002:7f00:1::]/", "http://0/", "http://0.0.0.0/", "http://user:pw@example.com/", "http://127.0.0.1.nip.io/", "file:///c:/x", "ftp://example.com/", "http://example.com:22/",
          "https://www.linkedin.com/x", "https://in.linkedin.com/x", "https://LINKEDIN.com./x", "https://www.google.co.in/maps/place/x", "https://google.com//maps", "https://google.com/%6daps/", "https://maps.app.goo.gl/x", "https://www.google.com/search?q=x", "https://threads.net/@x", "https://share.google/abc"):
    try: r = "ALLOWED " + check_url(u)
    except Refused as e: r = "refused " + e.why
    except Exception as e: r = "error " + type(e).__name__
    print(f"{ascii(u)[1:-1]:52} {r}")
