"""Accuracy test: altered copies of real rows, planted before matching. The matcher sees them as a third source called `plant`
with fresh ids; which row each one came from is written to a file the matcher never opens (evidence/match/plant_key.csv)."""
import csv
import math
import random
import re

import pyarrow as pa
import pyarrow.parquet as pq

SHORT = {"private": "Pvt", "limited": "Ltd", "company": "Co", "centre": "Center", "center": "Centre", "hospital": "Hosp", "services": "Service", "enterprises": "Enterprise",
         "engineering": "Engg", "brothers": "Bros", "international": "Intl", "government": "Govt", "and": "&", "&": "and", "school": "Sch", "technologies": "Technology",
         "pvt": "Private", "ltd": "Limited", "jewellers": "Jewelers", "shri": "Sri", "shree": "Shri", "sri": "Shree", "road": "Rd", "college": "Clg"}
ADDR = {"road": "Rd", "rd": "Road", "near": "Nr.", "opposite": "Opp.", "opp": "Opposite", "floor": "Flr", "street": "St", "nagar": "Ngr", "building": "Bldg", "ground": "Gr", "sector": "Sec"}


def typo(w, r):
    i, k = r.randrange(1, len(w) - 1), r.choice("sdrd")
    if k == "s":
        return w[:i] + w[i + 1] + w[i] + w[i + 2:]
    return w[:i] + (r.choice("aeiourstnl") if k == "r" else "") + w[i + 1:]


def alter_name(name, r):
    """One or two changes a second list would really have."""
    ws, done = name.split(), []
    ways = ["typo", "typo", "abbrev", "order", "case", "legal"]
    r.shuffle(ways)
    for k in ways:
        if len(done) >= r.choice((1, 1, 2)):
            break
        long = [i for i, w in enumerate(ws) if len(w) >= 5 and w.isalpha()]
        ab = [i for i, w in enumerate(ws) if w.lower().strip(".,") in SHORT]
        legal = [i for i, w in enumerate(ws) if w.lower().strip(".,") in ("private", "pvt", "limited", "ltd", "llp")]
        if k == "typo" and long and "typo" not in done:
            i = r.choice(long)
            ws[i] = typo(ws[i], r)
        elif k == "abbrev" and ab:
            for i in ab:
                ws[i] = SHORT[ws[i].lower().strip(".,")]
        elif k == "order" and 2 <= len(ws) <= 5:
            ws = ws[1:] + ws[:1] if r.random() < 0.5 else ws[-1:] + ws[:-1]
        elif k == "legal" and legal and len(ws) - len(legal) >= 1:
            ws = [w for i, w in enumerate(ws) if i not in legal]
        elif k == "case":
            ws = [w.upper() for w in ws]
        else:
            continue
        done.append(k)
    return " ".join(ws), done


def alter_phone(p, r):
    m = re.fullmatch(r"\+91(\d{10})", p)
    if not m:
        return p
    n = m.group(1)
    return r.choice([f"0{n}", f"{n[:5]} {n[5:]}", f"+91-{n[:5]}-{n[5:]}", f"(+91) {n[:3]} {n[3:6]} {n[6:]}", n, f"0091 {n}"])


def make(con, n, seed, out, key):
    """Take n random Overture rows from `raw`, write altered copies to `out` (Parquet) and the answer to `key` (CSV)."""
    cur = con.execute("SELECT * FROM raw WHERE src = 'ov' ORDER BY hash(id || ?) LIMIT ?", [str(seed), n])
    cols = [d[0] for d in cur.description]
    r, rows, ans = random.Random(seed), [], []
    for i, t in enumerate(cur.fetchall()):
        o = dict(zip(cols, t))
        c, did = dict(o), []
        c["src"], c["id"] = "plant", f"plant-{r.getrandbits(48):012x}"
        c["name"], did = alter_name(o["name"], r)
        d, ang = r.uniform(20, 150), r.uniform(0, 2 * math.pi)
        c["lat"] = o["lat"] + d * math.sin(ang) / 111_320
        c["lon"] = o["lon"] + d * math.cos(ang) / (111_320 * math.cos(math.radians(o["lat"])))
        if o["phones"]:
            if r.random() < 0.4:
                c["phones"], did = None, did + ["no phone"]
            else:
                c["phones"], did = [alter_phone(p, r) for p in o["phones"]], did + ["phone format"]
        if o["websites"] and r.random() < 0.5:
            c["websites"], did = None, did + ["no website"]
        if o["address"]:
            x = r.random()
            if x < 0.2:
                c["address"], did = None, did + ["no address"]
            elif x < 0.7:
                c["address"] = " ".join(ADDR.get(w.lower().strip(".,"), w) for w in o["address"].split())
                did = did + ["address spelling"]
        if o["postcode"] and r.random() < 0.2:
            c["postcode"], did = None, did + ["no pin"]
        c["emails"], c["datasets"], c["cat"] = None, ["plant"], o["cat"] if r.random() < 0.7 else None
        rows.append(c)
        ans.append([c["id"], o["id"], round(d), "+".join(did), o["name"], c["name"], bool(o["phones"]), bool(c["phones"]), bool(o["websites"])])
    r.shuffle(rows)
    lst = pa.list_(pa.string())
    sch = pa.schema([(k, lst if k in ("phones", "websites", "emails", "datasets") else pa.float64() if k in ("lon", "lat", "confidence") else pa.string()) for k in cols])
    out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, sch), out)
    with open(key, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["plant_id", "real_id", "moved_m", "changes", "real_name", "planted_name", "real_has_phone", "copy_has_phone", "real_has_website"])
        w.writerows(ans)
    return len(rows)
