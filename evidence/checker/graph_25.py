import sqlite3, json, re, random, zlib, html, collections, urllib.parse as U, sys
c=sqlite3.connect("file:runs/grow-uk-eng-3/graph.sqlite?mode=ro",uri=True,timeout=60); c.row_factory=sqlite3.Row
def body(b):
    if b is None: return ""
    for f in (lambda x:zlib.decompress(x),lambda x:zlib.decompress(x,31),lambda x:x):
        try: return f(b).decode("utf-8","replace")
        except Exception: pass
    return ""
def tx(s): return re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>"," ",s)))).strip()
pages=collections.defaultdict(list)
for p in c.execute("select id,url,final_url,kind from page"): 
    for u in {p["url"],p["final_url"]}: pages[(u or "").split("#")[0].rstrip("/")].append(p["id"])
def page(u):
    ids=pages.get((u or "").split("#")[0].rstrip("/"));  
    return body(c.execute("select body from page where id=?",(ids[-1],)).fetchone()[0]) if ids else None
def cf(h):  # Cloudflare address protection, public scheme: first byte is the key
    k=int(h[:2],16); return "".join(chr(int(h[i:i+2],16)^k) for i in range(2,len(h),2))
rows=c.execute("select * from company where level='L3' and seed=0 and dup_of is null order by key").fetchall()
SEED=8251; pick=random.Random(SEED).sample(rows,25)
hub={h["site"]:h for h in c.execute("select * from hub")}
def hop(a,b,url):
    """does the saved page `url` of site a name site b?"""
    p=page(url); 
    return None if p is None else (b.lower() in p.lower())
links={}
for n,r in enumerate(pick,1):
    d=json.loads(r["data"]); path=json.loads(r["path"])
    print(f"\n[{n}] {r['key']} | {r['name']} | hub {r['hub']} ({r['src_kind']}) | score {r['score']}")
    chain=[]
    for a,b in zip(path,path[1:]):
        kind,k=b[0],b[1]
        if kind=="hub": u=hub[k]["found_url"] if k in hub else None
        else:
            q=c.execute("select found_url from company where key=?",(k,)).fetchone(); u=q[0] if q else None
        ok=hop(a[1],k,u); chain.append((a[1],k,u,ok)); links[(a[1],k)]=(u,ok)
    print("   path:"," > ".join(x[1] for x in path)); print("   hops not proven from saved pages:",[x for x in chain if not x[3]])
    fp=page(r["found_url"]); nm=(r["name"] or "")
    print("   found on",r["found_url"],"| saved",fp is not None,"| domain on it",bool(fp and r["key"] in fp.lower()),"| name on it",bool(fp and nm.lower() in tx(fp).lower()))
    for kind,L in (("phone",d["phones"][:1]),("email",d["emails"][:1])):
        for x in L:
            p=page(x["url"]); hit=None
            if p is not None:
                if kind=="phone":
                    dig=re.sub(r"\D","",x["value"]); nat=dig[2:] if dig.startswith("44") else dig
                    flat=re.sub(r"[^\d]","",re.sub(r"\(0\)","",html.unescape(p))); hit=nat in flat
                else: hit=x["value"].lower() in html.unescape(U.unquote(p)).lower() or x["value"].lower() in [cf(h).lower() for h in re.findall(r'data-cfemail="([0-9a-f]+)"',p)+re.findall(r'email-protection#([0-9a-f]+)',p)]
            print(f"   {kind} {x['value']} ({x.get('type')}) on {x['url']} | page saved {p is not None} | there {hit}")
    print("   address:",d.get("address"),"|",d.get("country"),"| about:",(d.get("about") or "")[:260])
    h=page(d.get("final_url")) or page(r["website"]); t=tx(h)[:420] if h else None
    print("   title:",d.get("title"),"\n   text:",t)
