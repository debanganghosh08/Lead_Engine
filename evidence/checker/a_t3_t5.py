# tests 3 and 5: big-1, from runs/big-1/crawl.sqlite and data/ledger.sqlite, both opened read-only
import sqlite3,zlib,time,collections,hashlib,re,json,csv,urllib.parse as U
import tldextract
ext=tldextract.TLDExtract(suffix_list_urls=(),cache_dir=None)
dom=lambda u:(lambda e:e.top_domain_under_public_suffix or e.fqdn)(ext(U.urlsplit(u).hostname or ''))
RUN='big-1'
L=sqlite3.connect("file:data/ledger.sqlite?mode=ro",uri=True); C=sqlite3.connect("file:runs/big-1/crawl.sqlite?mode=ro",uri=True)
hm=lambda t: time.strftime("%H:%M:%S",time.localtime(t))
req=L.execute("select id,site,url,kind,t0,t1,status,error,pid,parallel,bytes from request where run=? order by t0,id",(RUN,)).fetchall()
lives=[]
for p,a,b,n in L.execute("select pid,min(t0),max(coalesce(t1,t0)),count(*) from request where run=? group by pid order by 2",(RUN,)): lives.append((p,a,b,n)); print("life pid",p,hm(a),hm(b),f"{(b-a)/60:.1f} min",n,"requests")
print("== TEST 3"); bad=empty=0; sites=collections.Counter(); fsites=collections.Counter(); at=[]; sha=collections.Counter(); shau={}; mism=0; hash_bad=0; ctype=collections.Counter(); tot=0; nb=0; trunc=0; tiny=0; words=[]; parkedp=0; soft404=0; nohtml=0
stat=dict(C.execute("select id,status from url").fetchall()); kinds=collections.Counter(); not200=0; other=0
pagerows=0
for uid,url,fin,site,kind,t,ct,nbytes,tr,s1,body in C.execute("select url_id,url,final_url,site,kind,at,ctype,nbytes,truncated,sha1,body from page"):
    pagerows+=1; kinds[kind]+=1; ctype[ct]+=1; trunc+=bool(tr)
    if stat.get(uid)!=200: not200+=1; continue
    if not body: empty+=1; continue
    try: b=zlib.decompress(body)
    except zlib.error: bad+=1; continue
    if not b.strip(): empty+=1; continue
    if hashlib.sha1(b).hexdigest()!=s1 or len(b)!=nbytes: hash_bad+=1
    tot+=1; nb+=len(b); d=dom(url); fd=dom(fin or url); sites[d]+=1; fsites[fd]+=1; mism+= d!=fd; sha[s1]+=1; shau.setdefault(s1,fin or url); at.append(t)
    low=b[:200000].lower()
    txt=re.sub(rb'<(script|style)[^>]*>.*?</\1>|<[^>]+>',b' ',low,flags=re.S); n=len(re.findall(rb'[a-z]{2,}',txt)); words.append(n)
    if n<15: tiny+=1
    if re.search(rb'domain (is|may be) for sale|buy this domain|domain has expired|this domain is parked|account (has been )?suspended|index of /|default web page|website coming soon|parkingcrew|sedoparking|hugedomains',low): parkedp+=1
print("page rows",pagerows,"| status not 200:",not200,"| empty:",empty,"| not readable:",bad,"| sha1 or length differs:",hash_bad,"| cut at the size limit:",trunc)
print("PAGES status 200, saved, readable:",tot,"MB",round(nb/1e6),"| sites by asked address:",len(sites),"| by final address:",len(fsites),"| page ended on another site:",mism)
print("kinds",kinds.most_common(),"types",ctype.most_common(8))
print("distinct contents",len(sha),"most repeated",[(n,shau[k]) for k,n in sha.most_common(12)])
print("pages with fewer than 15 words:",tiny,"| parked, suspended, for-sale or default pages by phrase:",parkedp,"| median words",sorted(words)[len(words)//2])
print("url outcomes",C.execute("select state,outcome,count(*) from url group by 1,2 order by 3 desc limit 40").fetchall())
print("site states",C.execute("select state,count(*) from site group by 1").fetchall())
print("status codes, all requests",collections.Counter(r[6] for r in req).most_common(25)); print("errors",collections.Counter(r[7] for r in req if r[7]).most_common(15))
print("status codes, without robots.txt",collections.Counter(r[6] for r in req if r[3]!='robots').most_common(12))
at.sort(); act=sum((b-a) for p,a,b,n in lives)/60; print(f"active minutes {act:.1f}, first to last {(lives[-1][2]-lives[0][1])/60:.1f}; pages per active minute {tot/act:.0f}")
best=0;j=0
for i,t in enumerate(at):
    while at[j]<t-300: j+=1
    if i-j+1>best: best=i-j+1; bt=(at[j],t)
print("best 5 minutes:",best,"pages =",round(best/5),"a minute, from",hm(bt[0]))
print("pages by life",[sum(a<=t<=b+1 for t in at) for p,a,b,n in lives])
print("parallel setting used, requests",sorted(collections.Counter(r[9] for r in req).items()))
for r in C.execute("select parallel,count(*),round(sum(secs)),sum(requests),sum(pages),max(rss_gb),min(free_gb),max(cpu) from step group by 1"): print("  step",r)
m=[(a,int(n),int(x)) for a,n,x in csv.reader(open('evidence/crawl/big-1.memory.csv'))]; pk=max(m,key=lambda x:x[2]); print("memory.csv samples",len(m),"from",m[0][0],"to",m[-1][0],"peak",pk)
nopage=[r for r in req if r[6]==200 and r[3]!='robots']; print("200 answers without robots.txt",len(nopage))
print("== TEST 5")
pageat={u:t for u,t in C.execute("select url,at from page")}; fin={u:t for u,t in C.execute("select final_url,at from page")}
urls={u:(s,o,st,t) for u,s,o,st,t in C.execute("select url,state,outcome,status,at from url")}
parked={s:(a,w) for s,a,w in L.execute("select site,at,reason from parked where run=?",(RUN,))}
key=lambda u:u.rstrip('/').lower()
pk_={key(u) for u in list(pageat)+list(fin) if u}
for i in range(len(lives)-1):
    kill=lives[i][2]; nxt=lives[i+1][1]; pid=lives[i][0]
    before=[r for r in req if r[4]<=kill and r[8] in [l[0] for l in lives[:i+1]]]; after=[r for r in req if r[8] in [l[0] for l in lives[i+1:]]]
    openr=[r for r in before if r[8]==pid and r[5] is None]
    b200={r[2]:r for r in before if r[6]==200 and r[3]!='robots'}; bdone={r[2]:r for r in before if r[6] is not None and r[3]!='robots'}
    a200=[r for r in after if r[2] in b200]; adone=[r for r in after if r[2] in bdone]
    rob200={r[2] for r in before if r[3]=='robots' and r[6]==200}; arob=[r for r in after if r[3]=='robots' and r[2] in rob200]
    lost=[u for u in b200 if key(u) not in pk_]
    print(f"kill {i+1}: last sign of life {hm(kill)}, back {hm(nxt)}; requests open at the kill {len(openr)}; 200s before {len(b200)}; asked again after it {len(a200)} {[(r[2],r[3]) for r in a200[:4]]}; any answered address asked again {len(adone)} {collections.Counter((bdone[r[2]][6],r[3]) for r in adone).most_common(6)}; robots.txt with 200 asked again {len(arob)}")
    print("   200 answers without a saved page:",len(lost),collections.Counter((b200[u][3],b200[u][7],(b200[u][10] or 0)>0) for u in lost).most_common(6),[(u,b200[u][10],urls.get(u,('?',))[:3]) for u in lost[-6:]])
    print("   of these answered in the last 60 s before the kill:",[(u,hm(b200[u][4]),b200[u][10]) for u in lost if b200[u][4]>kill-60][:6])
    pb=[s for s,(a,w) in parked.items() if a<=kill+1]; print("   parked before",len(pb),"asked after the restart",sum(r[1] in set(pb) for r in after))
    ou={r[2] for r in openr}; print("   the open requests: asked again",sum(1 for u in ou if any(r[2]==u for r in after)),"of",len(ou))
import os
sn=json.load(open('evidence/crawl/big-1.before.json',encoding='utf-8')); now=dict(C.execute("select url,sha1 from page"))
print("builder's snapshot of kill 2:",len(sn['pages']),"pages; missing now",sum(u not in now for u in sn['pages']),"changed",sum(u in now and now[u]!=h for u,h in sn['pages'].items()),"addresses missing",sum(u not in urls for u in sn['states']),"done then, open now",sum(s[0]=='done' and urls.get(u,('',))[0]!='done' for u,s in sn['states'].items()))
print("pages whose time is before the snapshot:",sum(t<=sn['at'] for t in pageat.values()),"integrity",C.execute("pragma quick_check").fetchone())
