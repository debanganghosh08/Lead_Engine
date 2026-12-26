"""Check 9: exports and lead records. Read-only, nothing imported from lead_engine. Prints counts; personal addresses are masked.
   $PY -I -X utf8 evidence/rules/data_check.py"""
import collections, csv, glob, json, os, re, sqlite3, time
mask = lambda e: re.sub(r"(?<=^..)[^@]*", "***", e)
PERS = re.compile(r"^[a-z]{2,}[._][a-z]{2,}\d*@")
FREE = re.compile(r"@(gmail|yahoo|hotmail|outlook|rediffmail|live|icloud|ymail|aol)\.")
print("suppression list file exists:", os.path.exists("data/suppression.txt"))
for f in sorted(glob.glob("exports/**/*.json", recursive=True), key=os.path.getmtime):
    rows = json.load(open(f, encoding="utf-8"))
    if not rows: print(os.path.basename(f), "0 rows"); continue
    c = collections.Counter(); cols = list(rows[0])
    for r in rows:
        if "phone_source" in r:
            if r.get("phone"): c["phone"] += 1; c["phone without link/date/type"] += not (r.get("phone_source") and r.get("phone_seen") and r.get("phone_type"))
            if r.get("email"): c["email"] += 1; c["email without link/date/type"] += not (r.get("email_source") and r.get("email_seen") and r.get("email_type"))
            c["more_phones filled"] += bool(r.get("more_phones")); c["more_emails filled"] += bool(r.get("more_emails"))
            c["whatsapp filled"] += bool(r.get("whatsapp")); c["no licence"] += not r.get("licence"); c["no source"] += not r.get("source")
            c["type " + str(r.get("phone_type"))] += bool(r.get("phone")); c["email type " + str(r.get("email_type"))] += bool(r.get("email"))
            for e in [r.get("email") or ""] + (r.get("more_emails") or "").split(", "):
                if e: c["emails in all"] += 1; c["name-shaped emails"] += bool(PERS.match(e)); c["freemail emails"] += bool(FREE.search(e))
        else:
            c["rows"] += 1; c["has source_url"] += bool(r.get("source_url")); c["has read_at"] += bool(r.get("read_at"))
            c["cells with an email"] += sum(isinstance(v, str) and bool(re.search(r"[\w.+-]+@[\w-]+\.\w", v)) for v in r.values())
        for k, v in r.items(): c["OpenStreetMap mentioned"] += isinstance(v, str) and bool(re.search(r"openstreetmap|\bODbL\b", v, re.I))
    print(time.strftime("%H:%M", time.localtime(os.path.getmtime(f))), f.replace("\\", "/"), len(rows), "rows", {k: v for k, v in c.items() if v}, "" if "phone_source" in cols else "columns " + str(cols[:14]))
print("--- formula starts in CSV files (first character of the cell, phones in +digits form left out)")
for f in glob.glob("exports/**/*.csv", recursive=True):
    n = [x for r in csv.reader(open(f, encoding="utf-8-sig", newline="")) for x in r if re.match(r"\s*[=+\-@\t\r]", x) and not re.fullmatch(r"\+\d{6,15}(, \+\d{6,15})*", x)]
    if n: print("  ", f, len(n), [x[:40] for x in n[:3]])
print("--- runs/big-1 lead table")
db = sqlite3.connect("file:runs/big-1/crawl.sqlite?mode=ro", uri=True); c = collections.Counter(); ex = collections.defaultdict(list); lic = collections.Counter()
for (d,) in db.execute("SELECT data FROM lead"):
    r = json.loads(d); c["records"] += 1; c["level " + r["level"]] += 1; lic[r.get("licence")] += 1
    c["datasets/source mention OSM"] += bool(re.search(r"openstreetmap|odbl", d, re.I))
    for p in r["phones"]:
        c["phones"] += 1; c["phones without url/at/how/type"] += not all(p.get(k) for k in ("url", "at", "how", "type")); c["phone " + str(p.get("type"))] += 1
    for e in r["emails"]:
        c["emails"] += 1; c["emails without url/at/how/type"] += not all(e.get(k) for k in ("url", "at", "how", "type")); c["email " + e["type"]] += 1
        if e["type"] in ("role", "brand"):
            if PERS.match(e["value"]): c["exported by default and name-shaped"] += 1; ex["name-shaped, typed " + e["type"]].append(mask(e["value"]))
            if FREE.search(e["value"]): c["exported by default, freemail, typed " + e["type"]] += 1
print(dict(c)); print("licences:", lic.most_common(8))
for k, v in ex.items(): print("  ", k, len(v), v[:12])
print("companies whose datasets name OpenStreetMap:", db.execute("SELECT count(*) FROM company WHERE l0 LIKE '%openstreetmap%' OR l0 LIKE '%odbl%'").fetchone()[0], "of", db.execute("SELECT count(*) FROM company").fetchone()[0])
