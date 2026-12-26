"""The command line: a table on the screen and files with the source columns in them. The network is a dict."""
import csv

from lead_engine.extract import __main__ as cli




def test_preview_is_a_table():
    t = cli.preview([{"title": "Copper kettle", "url": "https://a.example/1", "note": "x" * 300}, {"title": "Oak table", "url": None, "note": "short"}], ["title", "url", "note"])
    assert "Copper kettle" in t and "Oak table" in t and max(map(len, t.splitlines())) < 260


def test_main_writes_the_files(monkeypatch, tmp_path, capsys):
    from lead_engine.app import export
    monkeypatch.setattr(export, "EXPORTS", tmp_path)
    row = {"title": "Oak table", "price": 300, "_source_url": "https://a.example/l", "_seen_at": "2026-12-26T10:00:00Z", "_method": "repeated blocks"}

    async def fake(url, run, say=print, **k):
        return {"columns": list(row), "rows": [row], "method": "repeated blocks", "title": "Things", "notes": ""}
    monkeypatch.setattr(cli, "read_url", fake)
    assert cli.main(["https://a.example/l", "--out", "t1"]) == 0
    assert "Oak table" in capsys.readouterr().out
    f = next(tmp_path.rglob("*.csv"))
    got = next(csv.DictReader(f.open(encoding="utf-8-sig")))
    assert got["_source_url"] == "https://a.example/l" and got["_method"] == "repeated blocks" and got["_seen_at"].startswith("2026-12-26")


def test_main_says_why_when_there_is_nothing(monkeypatch, capsys):
    async def fake(url, run, say=print, **k):
        return {"columns": [], "rows": [], "method": "", "title": "", "notes": "this is a login page; pages behind a login are not read"}
    monkeypatch.setattr(cli, "read_url", fake)
    assert cli.main(["https://a.example/login"]) == 1 and "login page" in capsys.readouterr().out
