import sqlite3, json, re, time, collections
c=sqlite3.connect("file:runs/grow-uk-eng-3/graph.sqlite?mode=ro",uri=True,timeout=60); c.row_factory=sqlite3.Row
L=sqlite3.connect("file:data/ledger.sqlite?mode=ro",uri=True,timeout=60)
rows=c.execute("select * from company where level='L3' and seed=0 and dup_of is null").fetchall()
print("new L3:",len(rows),"| with dup_of set:",c.execute("select count(*) from company where level='L3' and seed=0 and dup_of is not null").fetchone()[0])
import tldextract; ex=tldextract.TLDExtract(suffix_list_urls=(),cache_dir=None)
own=lambda h: ex(h).registered_domain
doms=collections.Counter(own(r["key"]) for r in rows); print("distinct owner domains:",len(doms),"double:",[d for d,n in doms.items() if n>1][:10])
final=collections.Counter()
for r in rows: final[own(json.loads(r["data"]).get("final_url") or r["website"])]+=1
print("distinct domains after redirects:",len(final),[d for d,n in final.items() if n>1][:15])
hubs=collections.Counter(r["hub"] for r in rows if r["src_kind"]=="hub"); print("L3 from hubs",sum(hubs.values()),"through",len(hubs),"hub sites; from partner pages of companies",sum(r["src_kind"]=="company" for r in rows))
print("hubs giving at least 10:",sum(n>=10 for n in hubs.values()),hubs.most_common(30))
start={json.loads(r["path"])[0][1] for r in rows}; print("paths start at",start)
print("found_url on seed site:",sum("btma.org" in (r["found_url"] or "") for r in rows))
seedkeys={r[0] for r in c.execute("select key from company where seed=1")}; print("seed flagged companies",len(seedkeys))
# own test of the seed list: which new L3 domains are linked on any saved page of the seed site?
import zlib
def body(b):
    for f in (lambda x:zlib.decompress(x),lambda x:zlib.decompress(x,31),lambda x:x):
        try: return f(b).decode("utf-8","replace")
        except Exception: pass
sp=c.execute("select url,body from page where url like '%btma.org%' or final_url like '%btma.org%'").fetchall(); txt=" ".join(body(p["body"]) or "" for p in sp).lower()
print("saved seed pages",len(sp),"| new L3 whose domain is named on a seed page:",[d for d in doms if re.search(r"[/@.]"+re.escape(d),txt)])
names=[r["name"] for r in rows if len(r["name"] or "")>6 and r["name"].lower() in txt]; print("new L3 whose name is on a seed page:",names[:20])
print("page kinds",[tuple(r) for r in c.execute("select kind,count(*) from page group by 1")])
print("source fields filled (would be bulk data):",sum(bool(json.loads(r["data"]).get("source") or json.loads(r["data"]).get("l0_phones") or json.loads(r["data"]).get("licence")) for r in rows))
s=[r for r in L.execute("select site,count(*) from request where run='grow-uk-eng-3' and (site like 'google.%' or site like 'bing.%' or site like 'duckduckgo%' or site like 'serp%' or site like 'brave.%' or site like '%overture%' or site like '%tavily%' or site like 'exa.ai' or site like '%yandex%') group by site")]; print("search engines asked in the run:",s)
print("without phone and email:",sum(not json.loads(r["data"])["phones"] and not json.loads(r["data"])["emails"] for r in rows))
print("requests in ledger",L.execute("select count(*) from request where run='grow-uk-eng-3'").fetchone()[0])
sc=[r[0] for r in L.execute("select distinct site from request where run='scout-hubs'")]; print("scouted before the plan:",len(sc),"sites; of them hubs that gave L3:",[h for h in hubs if h in sc], sum(hubs[h] for h in hubs if h in sc))
