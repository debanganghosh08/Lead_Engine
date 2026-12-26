# test 3/4/5 follow-ups: repeated bodies, hidden challenge pages among the saved 200s, 409 answers, outcome by company, re-asked addresses
import sqlite3,zlib,time,collections,re
L=sqlite3.connect("file:data/ledger.sqlite?mode=ro",uri=True); C=sqlite3.connect("file:runs/big-1/crawl.sqlite?mode=ro",uri=True)
hm=lambda t: time.strftime("%H:%M:%S",time.localtime(t))
P={'humans_cookie':rb'humans_\d+=1','aes __test':rb'__test=|slowAES|/aes\.js','imunify':rb'imunify360|i360','sgcaptcha':rb'sgcaptcha','just a moment':rb'<title>just a moment|<title>one moment, please|cf-chl|challenge-platform/h','incapsula':rb'_Incapsula_Resource','ddos-guard':rb'ddos-guard|ddosguard','human check':rb'verify(ing)? (that )?you are (a )?human|are you a robot|checking your browser','wsidchk':rb'wsidchk','lander':rb'window\.location\.href="/lander"|window\.onload=function\(\)\{window\.location\.href','sucuri':rb'sucuri_cloudproxy','bot':rb'bot verification','cookie+reload':rb'document\.cookie\s*=[^<]{0,200}location\.reload','anubis':rb'anubis|within\.website'}
hit=collections.defaultdict(list); rep=collections.Counter(); repu={}; small=collections.defaultdict(set); sitepages=collections.Counter(); realsites=set(); real=0; finals=set()
for uid,url,fin,site,kind,s1,body in C.execute("select url_id,url,final_url,site,kind,sha1,body from page"):
    if not body: continue
    b=zlib.decompress(body); finals.add(fin); sitepages[site]+=1
    vis=re.sub(rb'<(script|style|noscript)[^>]*>.*?</\1>|<[^>]+>',b' ',b[:400000],flags=re.S|re.I); w=len(re.findall(rb'[A-Za-z]{2,}',vis))+len(re.findall(rb'[\xe0][\x80-\xff]{2}',vis))//4
    for k,p in P.items():
        if (len(b)<20000 or k in('lander',)) and w<120 and re.search(p,b[:20000],re.I): hit[k].append((site,url,len(b),w))
    if w>=30: real+=1; realsites.add(site)
    rep[s1]+=1; repu.setdefault(s1,[]).append((site,len(b),w))
print("distinct final addresses among saved pages",len(finals)); print("pages with 30 or more visible words",real,"from sites",len(realsites))
for s,n in rep.most_common(3): 
    b=zlib.decompress(C.execute("select body from page where sha1=? limit 1",(s,)).fetchone()[0]); print("repeated",n,"sites",len({x[0] for x in repu[s]}),b[:300])
for k,v in hit.items(): print("CHALLENGE-LIKE",k,"pages",len(v),"sites",len({x[0] for x in v}),v[:4])
print("== 409"); r=L.execute("select site,url,kind,t0,bytes from request where run='big-1' and status=409 order by t0").fetchall(); f={}
for s,u,k,t,b in r: f.setdefault(s,t)
aft=sum(L.execute("select count(*) from request where run='big-1' and site=? and t0>?",(s,t)).fetchone()[0] for s,t in f.items()); print("sites",len(f),"requests after the first 409",aft,"bytes",collections.Counter(x[4] for x in r).most_common(5)); print(r[:5])
print("== companies: outcome of the first address")
res=collections.Counter()
ps={s for s,in C.execute("select distinct ref from page")}
o=dict(C.execute("select ref,outcome from url where kind='home'")); keys=[k for k,in C.execute("select key from company")]
for k in keys: res['page saved' if k in ps else o.get(k,'not asked')]+=1
print(len(keys),res.most_common(30))
print("== asked again after a kill although it had answered 200")
lives=[p for p,in L.execute("select pid from request where run='big-1' group by pid order by min(t0)")]
for u in ('https://www.1wins-sport-india.io/','https://sgaindia.co.in/','https://solorex.in/','https://www.paulandshark.com/en'):
    print(u,[(lives.index(p)+1,k,hm(t),s) for p,k,t,s in L.execute("select pid,kind,t0,status from request where run='big-1' and url=? order by t0",(u,))], C.execute("select url,kind from page where final_url=?",(u,)).fetchall()[:4])
print("== 401/403 asked again, by life"); 
seen={};c=collections.Counter()
for u,k,t,s,p in L.execute("select url,kind,t0,status,pid from request where run='big-1' order by t0"):
    if u in seen: c[(lives.index(p)+1,k)]+=1
    if s in(401,403): seen.setdefault(u,t)
print(c)
print("200 with bytes but no page",[ (u,b) for u,b in L.execute("select url,bytes from request where run='big-1' and status=200 and kind<>'robots' and bytes>0 and error is null") if not C.execute("select 1 from page where url=? or final_url=? limit 1",(u,u)).fetchone()][:12])
