# test 6, step 1: count L2 companies and freeze 100 random ones (order md5(key||'checka-6')) before anything can change them
import sqlite3,json,hashlib,collections,os
C=sqlite3.connect("file:runs/big-1/crawl.sqlite?mode=ro",uri=True)
print("levels",C.execute("select level,count(*) from lead group by 1").fetchall(),"companies asked",C.execute("select count(*) from company").fetchone())
R=[(k,l,json.loads(d)) for k,l,d in C.execute("select key,level,data from lead where level in ('L2','L3')")]
ok=0; ph=em=both=0; dup=collections.Counter(); emtypes=collections.Counter()
for k,l,d in R:
    p=d.get('phones') or []; e=[x for x in d.get('emails') or [] if x['type'] in('role','brand')]
    ph+=bool(p); em+=bool(e); both+=bool(p and e); ok+=bool(p or e)
    if p: dup[p[0]['value']]+=1
    for x in d.get('emails') or []: emtypes[x['type']]+=1
print("L2 or better",len(R),"with a phone or a role/brand email of their own",ok,"| phone",ph,"| email role/brand",em,"| both",both)
print("field without url or date:",sum(1 for k,l,d in R for x in (d.get('phones') or [])+(d.get('emails') or []) if not x.get('url') or not x.get('at')))
print("distinct names",len({d['name'].lower() for k,l,d in R}),"| companies sharing their main phone with another L2 company:",sum(n for n in dup.values() if n>1),"email types",emtypes)
print("main phone type",collections.Counter(d['phones'][0].get('type') for k,l,d in R if d.get('phones')),"main phone also in the open data:",sum(d['phones'][0]['value'] in (d.get('l0_phones') or []) for k,l,d in R if d.get('phones')))
f='evidence/checker/a_private_t6_sample.json'
if os.path.exists(f): raise SystemExit('sample already frozen')
S=sorted(R,key=lambda r:hashlib.md5((r[0]+'checka-6').encode()).hexdigest())[:100]
json.dump([dict(d,_key=k,_level=l) for k,l,d in S],open(f,'w',encoding='utf-8'),ensure_ascii=False,indent=1); print("frozen",len(S))
