"""Compares every engine row with my own reading of the saved page. No engine code used."""
import json, re, urllib.parse as U, html
T="cache/tmp/checkb/truth/"; E="evidence/checker/t11/checkb-t11-"
J=lambda p: json.load(open(p,encoding="utf-8"))
def n(u,base): 
    u=U.urljoin(base,html.unescape(u)); return U.unquote(u.split("#")[0]).rstrip("/").lower()
def t(s): return re.sub(r"[\s\u2060\xa0]+"," ",(s or "").replace("’","'")).strip().lower()
def cmp(i,base,tk,ek,extra=()):
    tr=J(f"{T}{i}.json"); er=J(f"{E}{i}.json")
    tm={n(r["link"],base):r for r in tr}; em={}
    for r in er: em.setdefault(n(r.get("url") or r.get("topic_url") or "",base),r)
    miss=[u for u in tm if u not in em]; more=[u for u in em if u not in tm]
    bad=[(tm[u][tk],em[u].get(ek)) for u in tm if u in em and t(tm[u][tk])!=t(em[u].get(ek))]
    print(f"#{i}: truth {len(tm)} links, engine {len(er)} rows/{len(em)} links, missing {len(miss)}, not in my list {len(more)}, title differs {len(bad)}")
    print("    missing:",miss[:14]); print("    more:",more[:5]); print("    differs:",bad[:4])
cmp("02","https://zealong.com/","name","title")
tr={n(r["link"],""):r for r in J(T+"02.json")}
for r in J(E+"02.json"):
    a,b=tr[n(r["url"],"")]["price"],(r["price"],r.get("price_range")); print("    price",a,"|",b)
cmp("05","https://news.err.ee/k/business","title","title")
print("    rows with a date in the text:",sum(bool(re.match(r"\d\d\.\d\d\.\d\d",r["summary"] or "")) for r in J(E+"05.json")), "| separate date field:", sum("date" in r for r in J(E+"05.json")))
cmp("07","https://nordcham.com.ph/membership-directory/corporate","name","title")
cmp("09","https://nginx.org/en/docs/","title","title")
tr=J(T+"06.json"); er=J(E+"06.json")
ids={r["topic_url"].split("id=")[1]:r for r in er}
print("#06: truth",len(tr),"found",sum(x["id"] in ids for x in tr),"title inside the topic cell",sum(t(x["title"]) in t(ids[x["id"]]["topic"]) for x in tr if x["id"] in ids),"title exact",sum(t(x["title"])==t(ids[x["id"]]["topic"]) for x in tr if x["id"] in ids))
print("#10:",json.dumps(J(E+"10.json")[0],ensure_ascii=False))
