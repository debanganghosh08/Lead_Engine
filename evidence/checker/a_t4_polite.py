# test 4: politeness of run big-1, from data/ledger.sqlite only. Own robots matcher (RFC 9309: longest rule wins, allow on a tie, * and $).
import sqlite3,json,re,time,collections,urllib.parse as U,sys
import tldextract
ext=tldextract.TLDExtract(suffix_list_urls=(),cache_dir=None)
RUN='big-1'
s=sqlite3.connect("file:data/ledger.sqlite?mode=ro",uri=True)
hm=lambda t: time.strftime("%H:%M:%S",time.localtime(t))
K1=time.mktime(time.strptime("2026-12-26 19:34:21","%Y-%m-%d %H:%M:%S")); K2=time.mktime(time.strptime("2026-12-26 19:47:13","%Y-%m-%d %H:%M:%S"))
req=s.execute("select id,site,url,kind,gap,t0,t1,status,error,pid,parallel from request where run=? order by t0,id",(RUN,)).fetchall()
print("requests",len(req),"sites",len({r[1] for r in req}),"kinds",collections.Counter(r[3] for r in req).most_common(),"first/last",hm(req[0][5]),hm(req[-1][5]))
# ---- a. after parking
parked={a:(b,c) for a,b,c in s.execute("select site,at,reason from parked where run=?",(RUN,))}
print("parked sites",len(parked),collections.Counter(v[1] for v in parked.values()).most_common())
bad=[r for r in req if r[1] in parked and r[5]>parked[r[1]][0]]
print("A1 requests to a site after its row in `parked`:",len(bad),[(r[1],r[2],hm(r[5])) for r in bad[:5]])
first={}
for r in req:
    if r[7] in (429,503) and r[1] not in first: first[r[1]]=r
late=[r for r in req if r[1] in first and r[5]>first[r[1]][5]]
print("A2 sites that answered 429/503:",len(first),"not in parked:",[x for x in first if x not in parked][:5],"requests after that answer:",len(late),[(r[1],r[2],r[7]) for r in late[:5]])
# two 401/403 in a row by my own reading -> must be parked, nothing after
run=collections.defaultdict(int); two={}; after=[]
for r in req:
    if r[1] in two: after.append(r); continue
    if r[7] in (401,403): 
        run[r[1]]+=1
        if run[r[1]]>=2: two[r[1]]=r
    elif r[7] is not None and r[7]<500: run[r[1]]=0
print("A3 sites with two 401/403 in a row (mine):",len(two),"requests after:",len(after),[(r[1],r[2],r[7],hm(r[5])) for r in after[:6]],"not parked:",[x for x in two if x not in parked][:6])
# registrable domain of url equals logged site?
wrong=[r for r in req[:]  if (lambda e:(e.top_domain_under_public_suffix or e.fqdn))(ext(U.urlsplit(r[2]).hostname or ''))!=r[1]]
print("A4 logged site differs from my registrable domain:",len(wrong),collections.Counter((r[1]) for r in wrong).most_common(12))
# ---- b. pace over ALL runs
rob=collections.defaultdict(list)
for run_,o,d,at in s.execute("select run,origin,delay,at from robots where delay>0"):
    h=U.urlsplit(o).hostname or ''; e=ext(h); rob[(e.top_domain_under_public_suffix or h)].append((at,d,run_))
KILL=dict(s.execute("select pid,max(coalesce(t1,t0)) from request where run=? group by pid",(RUN,)).fetchall())   # last sign of life of each process
PID=dict(s.execute("select id,pid from request where run=?",(RUN,)).fetchall())
allr=s.execute("select r.id,r.run,r.site,r.t0,r.t1,r.gap,r.kind,r.url from request r where r.site in (select distinct site from request where run=?) order by r.site,r.t0,r.id",(RUN,)).fetchall()
prev=None; gaps=[]; short=[]; below=[]; over=[]; belowdelay_all=[]; n=0; maxend={}
sites_delay=set()
for r in allr:
    if prev and prev[2]==r[2]:
        n+=1; g=r[3]-prev[3]; gaps.append((g,prev,r))
        if g<1.0: short.append((g,prev,r))
        need=max([d for at,d,rn in rob.get(r[2],[]) if at<=prev[3]] or [0])       # a delay already read before the earlier request
        need2=max([d for at,d,rn in rob.get(r[2],[]) if at<=r[3]] or [0])          # read before this request started
        if need2: sites_delay.add(r[2])
        if g<need-1e-3: below.append((g,need,prev,r))
        if g<need2-1e-3: belowdelay_all.append((g,need2,prev,r))
        end=maxend.get(r[2]) 
        if end and end>r[3]: over.append((end-r[3],prev,r))
    e=r[4] if r[4] else KILL.get(PID.get(r[0]),r[3])
    maxend[r[2]]=max(e, maxend.get(r[2],0) if prev and prev[2]==r[2] else 0)
    prev=r
gaps.sort(key=lambda x:x[0])
print("B1 neighbouring pairs on one site, all runs:",n,"min gap",gaps[0][0],"gaps under 1 s:",len(short),[ (round(g,4),a[1],b[1],b[2],hm(b[3])) for g,a,b in short[:5]])
print("   five smallest:",[(round(g,4),a[1],b[1],b[2]) for g,a,b in gaps[:5]])
print("B2 sites with a Crawl-delay/Request-rate that were asked more than once:",len(sites_delay),"gaps under a delay known before the earlier request:",len(below),"under a delay known before this request:",len(belowdelay_all),[(round(g,2),d,b[1],b[2],b[6],hm(a[3])) for g,d,a,b in belowdelay_all[:8]])
print("B3 a request started while another was open on the same site:",len(over),[(round(x,2),a[1],b[1],b[2],hm(b[3])) for x,a,b in over[:6]])
# all parallel
ev=[]
for t0,t1,rn,pid in s.execute("select t0,t1,run,pid from request where t0>=?",(req[0][5],)):
    ev.append((t0,1)); ev.append((t1 or KILL.get(pid,t0),-1))
ev.sort(); c=m=0
for t,d in ev:
    c+=d; m=max(m,c)
print("B4 most requests open at one time, all runs:",m)
# ---- c. robots
R={o:(st,json.loads(ru or '[]'),d,at,status) for o,st,ru,d,at,status in s.execute("select origin,state,rules,delay,at,status from robots where run=?",(RUN,))}
print("C0 robots origins",len(R),collections.Counter(v[0] for v in R.values()).most_common())
def norm(p):
    return re.sub(r'%([0-9a-fA-F]{2})',lambda m:(chr(int(m[1],16)) if re.match(r'[A-Za-z0-9\-._~]',chr(int(m[1],16))) else '%'+m[1].upper()),U.quote(p,safe="%/*$?&=;:@+,!~'()[]#-._|",errors='surrogateescape'))
cache={}
def rx(p):
    if p not in cache:
        q=norm(p); end=q.endswith('$'); q=q[:-1] if end else q
        cache[p]=re.compile('.*'.join(re.escape(x) for x in q.split('*'))+('$' if end else ''),re.S)
    return cache[p]
def ok(rules,url):
    u=U.urlsplit(url); path=norm((u.path or '/')+('?'+u.query if u.query else ''))
    best=(-1,1)
    for a,p in rules:
        if p and rx(p).match(path): best=max(best,(len(norm(p)),1 if a else 0))
    return best[1]==1
dis=[];norow=[];closed=[];early=[];chk=0
for r in req:
    if r[3]=='robots' or U.urlsplit(r[2]).path=='/robots.txt': continue
    u=U.urlsplit(r[2]); o=f"{u.scheme}://{u.netloc.lower()}"; x=R.get(o); chk+=1
    if not x: norow.append(r); continue
    if x[0]!='ok': closed.append((r,x[0])); continue
    if x[3]>r[5]: early.append((r,x[3]-r[5]))
    if not ok(x[1],r[2]): dis.append((r,[z for z in x[1] if z[1] and rx(z[1]).match(norm((u.path or '/')+('?'+u.query if u.query else '')))]))
print("C1 page requests checked",chk,"disallowed:",len(dis),[(d[0][2],d[1][:3]) for d in dis[:8]])
print("C2 no robots row for the origin:",len(norow),[r[2] for r in norow[:5]],"| origin closed:",len(closed),[(c[0][2],c[1]) for c in closed[:5]],"| asked before its robots row was written:",len(early),[(round(e,1),r[2],hm(r[5])) for r,e in early[:5]])
have=sum(1 for r in req if r[3]!='robots' and (lambda u:R.get(f"{u.scheme}://{u.netloc.lower()}",(0,[]))[1])(U.urlsplit(r[2])))
print("   of these on an origin that has at least one rule for us:",have)
never=re.compile(r'(^|\.)(linkedin\.com|lnkd\.in|x\.com|twitter\.com|t\.co|instagram\.com|facebook\.com|fb\.com|fb\.me|threads\.net|threads\.com|messenger\.com|maps\.app\.goo\.gl|g\.page)$')
nv=[r for r in req if never.search(U.urlsplit(r[2]).hostname or '') or 'google.' in (U.urlsplit(r[2]).hostname or '') and U.urlsplit(r[2]).path.startswith('/maps')]
print("C3 requests to LinkedIn, X, Instagram, Facebook, Threads, Maps:",len(nv),nv[:3])
# ---- d. 401/403 asked again
seen={}; ag=[]
for r in req:
    if r[2] in seen and r[5]>seen[r[2]][5]: ag.append((seen[r[2]],r))
    if r[7] in (401,403) and r[2] not in seen: seen[r[2]]=r
print("D1 addresses that answered 401/403:",len(seen),"asked again later:",len(ag),"before 19:47:13:",sum(b[5]<K2 for a,b in ag),"after:",sum(b[5]>=K2 for a,b in ag),"kinds",collections.Counter(b[3] for a,b in ag))
print("   401/403 answers after 19:47:13:",sum(1 for r in req if r[7] in (401,403) and r[5]>=K2))
print("C4 robots state by status",s.execute("select state,status,count(*) from robots where run=? group by 1,2 order by 3 desc",(RUN,)).fetchall())
print("   refused before kill 2 and asked after it:",sum(a[5]<K2<=b[5] for a,b in ag),[(b[2],b[3],hm(a[5]),hm(b[5]),b[7]) for a,b in ag if b[5]>=K2][:6])
print("   examples before",[(b[2],b[3],hm(a[5]),hm(b[5]),b[7]) for a,b in ag if b[5]<K2][:6])
