"""The app and the exports: only this computer may use it, a request cannot smuggle options, files are safe to open."""
import csv
import http.client
import json
import threading
import time

import openpyxl
import pyarrow.parquet as pq
import pytest
import uvicorn

from lead_engine.app import export, server
from lead_engine.app.understand import understand

OK = {"x-lead-engine": "1"}


class Web:
    def __init__(self, port):
        self.port = port

    def ask(self, method, path, headers=None, json_body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, json.dumps(json_body) if json_body is not None else None, headers or {})
        r = c.getresponse()
        r.data = r.read()
        c.close()
        return r

    def get(self, p, **h):
        return self.ask("GET", p, h.get("headers"))

    def post(self, p, json=None, headers=None):
        return self.ask("POST", p, {**(headers or {}), "content-type": "application/json"}, json)


@pytest.fixture(scope="module")
def web():
    s = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=0, log_level="error"))
    t = threading.Thread(target=s.run, daemon=True)
    t.start()
    while not s.started:
        time.sleep(.05)
    yield Web(s.servers[0].sockets[0].getsockname()[1])
    s.should_exit = True
    t.join(5)


def test_other_hosts_and_other_pages_are_refused(web):
    assert web.get("/", headers={"host": "evil.example"}).status == 403
    assert web.post("/api/runs", json={"mode": "find", "niche": "x"}).status == 403
    assert web.get("/").status == 200 and "default-src 'self'" in web.get("/").getheader("content-security-policy")


@pytest.mark.parametrize("p", ["/static/..%2f..%2fconfig.py", "/api/runs/..%2f..", "/api/runs/%2e%2e", "/static/nope.js", "/api/runs/no-such-run"])
def test_no_way_out_of_the_folders(web, p):
    assert web.get(p).status == 404


@pytest.mark.parametrize("b", [{"mode": "find", "niche": "--run"}, {"mode": "find", "niche": "x", "city": "-h"}, {"mode": "page", "url": "file:///c:/x"}, {"mode": "jobs", "url": "--run"},
                               {"mode": "find", "niche": ""}, {"mode": "delete", "niche": "x"}])
def test_bad_requests_start_nothing(web, b, monkeypatch):
    monkeypatch.setattr(server.subprocess, "Popen", lambda *a, **k: pytest.fail("a process was started"))
    assert web.post("/api/runs", json=b, headers=OK).status == 400


@pytest.mark.parametrize("t,want", [
    ("dentists in Kochi", ("find", "dentists", "Kochi", 100)), ("Find me 200 software companies in Pune with emails", ("find", "software", "Pune", 200)),
    ("5k restaurants in new delhi", ("find", "restaurants", "New Delhi", 5000)), ("gyms near Jaipur up to 50 as csv", ("find", "gyms", "Jaipur", 50)),
    ("grow a graph of IT companies in Kochi from https://technopark.org/x", ("grow", "it", "Kochi", 100)), ("razorpay.com careers", ("jobs", None, None, 100)), ("books.toscrape.com", ("page", None, None, 100))])
def test_request_reader(t, want):
    u = understand(t)
    assert (u["mode"], u["niche"], u["city"], u["limit"]) == want


def test_files_agree_and_formulas_stay_text(tmp_path):
    rows = [{"name": "=HYPERLINK(\"http://x\")", "phone": "+914842345678", "n": 1}, {"name": "@SUM(1)", "phone": "", "n": 2}, {"name": "Caf\u00e9 \u0915\u094b\u091a\u094d\u091a\u093f\u0928, \"A\"\nB", "phone": None, "n": 3}, {"name": "-2+3", "phone": "x", "n": 4}]
    files, n = export.write_rows(rows, "t", ["name", "phone", "n"], out=tmp_path)
    assert n == 4
    c = list(csv.reader(open(files["csv"], encoding="utf-8-sig", newline="")))
    assert len(c) == 5 and not any(r[0][:1] in "=@-" for r in c[1:]) and "+914842345678" in c[1][1]
    ws = openpyxl.load_workbook(files["xlsx"]).worksheets[0]
    assert ws.max_row == 5 and all(x.data_type != "f" for r in ws.iter_rows() for x in r)
    assert len(json.load(open(files["json"], encoding="utf-8"))) == 4 == pq.read_table(files["parquet"]).num_rows


def test_leave_out_mobiles_and_suppressed():
    rec = {"key": "a.in", "name": "A", "level": "L2", "website": "https://a.in", "phones": [{"value": "+919809090917", "type": "mobile", "url": "u", "at": 1}, {"value": "+914842345678", "type": "landline", "url": "u", "at": 1}], "emails": []}
    assert export.flat(rec, mobiles=True)["phone"]
    x = export.flat(rec, mobiles=False)
    assert "9809090917" not in json.dumps(x, default=str)
    assert not export.flat(rec, block=frozenset({"a.in"}))


# --- what the rule keeper found on 26 December 2026 -------------------------------------------------------------------
P = lambda v, t="mobile": {"value": v, "type": t, "how": "tel_link", "url": "https://x.example/contact", "at": "2026-12-26T10:00:00Z"}  # noqa: E731
REC = {"key": "x.example", "name": "X", "level": "L2", "website": "https://x.example/", "phones": [P("+919812345678"), P("+914842345678", "fixed")],
       "social": {"whatsapp": "https://wa.me/919812345678"}, "social_from": {"whatsapp": {"url": "https://x.example/", "at": "2026-12-26T10:00:00Z"}},
       "emails": [{"value": "info@x.example", "type": "role", "how": "mailto_link", "url": "u", "at": "t"}, {"value": "asha.nair@x.example", "type": "personal_name", "url": "u", "at": "t"}]}


@pytest.mark.parametrize("typed", ["+919812345678", "98123 45678", "098123-45678", "+91 98123 45678  # asked on 3 January"])
def test_a_removed_phone_is_gone_everywhere(typed):
    r = export.flat(REC, block=export.Block([typed]))
    assert r["phone"] == "+914842345678" and "9812345678" not in json.dumps(r)


@pytest.mark.parametrize("typed", ["x.example", "https://www.x.example/about", "X.EXAMPLE", "@x.example"])
def test_a_removed_company_is_gone(typed):
    assert export.flat(REC, block=export.Block([typed])) is None


def test_the_removal_list_covers_every_kind_of_file(tmp_path, monkeypatch):
    f = tmp_path / "suppression.txt"
    f.write_text("info@gone.example\n98123 45678\nleft.example\n", encoding="utf-8")
    monkeypatch.setattr(export, "SUPPRESS", f)
    rows = [{"a": "write to info@gone.example"}, {"a": "call +91 98123-45678 now"}, {"a": "https://shop.left.example/x"}, {"a": {"deep": "info@gone.example"}}, {"a": "stays: info@here.example, 98123 45679"}]
    files, n = export.write_rows(rows, "t", ["a"], out=tmp_path)
    assert n == 1 and "stays" in files["json"].read_text(encoding="utf-8")


def test_every_value_has_its_source():
    r = export.flat(REC)
    assert (r["phone_method"], r["phone_source"], r["phone_seen"]) == ("phone link on the page", "https://x.example/contact", "2026-12-26T10:00:00Z")
    assert "+914842345678 (fixed)" == r["more_phones"] and "https://x.example/contact gave +914842345678, phone link on the page, 2026-12-26" in r["more_sources"]
    assert "https://x.example/ gave whatsapp" in r["more_sources"] and r["licence"] and "asha" not in json.dumps(r)


def test_no_formula_in_headers_or_the_about_sheet(tmp_path):
    evil = "=1+1"
    files, _ = export.write_rows([{evil: evil}], "t", [evil], out=tmp_path, title=evil, extra=[("Notes", evil), (evil, 1)])
    assert all(c.data_type != "f" for ws in openpyxl.load_workbook(files["xlsx"]) for row in ws.iter_rows() for c in row)
    assert all(not x.startswith("=") for r in csv.reader(open(files["csv"], encoding="utf-8-sig", newline="")) for x in r)


def test_personal_addresses_and_numbers_in_long_texts_are_left_out():
    long = "The event starts at ten. " * 12 + "Write to asha.nair@gmail.com or call Asha on 98123 45678, or info@college.example"
    r = export.tidy([{"text": long, "short": "Office: 98123 45678"}], block=export.Block())[0]
    assert "asha.nair" not in r["text"] and "98123" not in r["text"] and "info@college.example" in r["text"] and r["short"] == "Office: 98123 45678"
