# recount of the 1,000 planted copies. links.parquet/entity.parquet hold no plant rows, so the matcher's own link table (cache/match/work.duckdb) is read instead.
import duckdb,csv,collections,random,math,re
w=duckdb.connect('cache/match/work.duckdb',read_only=True); w.execute("set memory_limit='1500MB'; set threads=3; set temp_directory='cache/duckdb'; set max_temp_directory_size='6GB'")
print([r[0] for r in w.execute("show tables").fetchall()])
key=list(csv.DictReader(open('evidence/match/plant_key.csv',encoding='utf-8')))
print("key rows",len(key),"distinct plants",len({k['plant_id'] for k in key}),"distinct originals",len({k['real_id'] for k in key}))
print("rec by src",w.execute("select src,count(*) from rec group by 1").fetchall())
links=w.execute("select p.id,q.id,q.src,band,score,reason from link join rec p on p.rid=a join rec q on q.rid=b where p.src='plant' or q.src='plant'").fetchall()
got=collections.defaultdict(list)
for a,b,bs,band,sc,why in links:
    if a.startswith('plant-'): got[a].append((b,band,sc,why))
    else: got[b].append((a,band,sc,why))
ent=dict(w.execute("select id,entity from read_parquet('data/match/entity.parquet') where src='ov' and id in (select unnest(?))",[list({x[0] for v in got.values() for x in v}|{k['real_id'] for k in key})]).fetchall())
print("plants with any link",len(got),"links",len(links))
found=direct=viaent=rev=miss=other=otherrev=0; lost=[]; oth=[]
size=dict(w.execute("select entity,count(*) from 'data/match/entity.parquet' group by 1 having count(*)>1").fetchall())
bigger=0
for k in key:
    v=got.get(k['plant_id'],[]); au=[x for x in v if x[1]=='auto']; o=k['real_id']; oe=ent.get(o)
    d=any(x[0]==o for x in au); e=any(ent.get(x[0])==oe for x in au)
    direct+=d; viaent+= (e and not d); found+= e
    if e and size.get(oe,1)>1: bigger+=1
    bad=[x for x in au if ent.get(x[0])!=oe]
    if bad: other+=1; oth.append((k,bad))
    if [x for x in v if x[1]=='review' and ent.get(x[0])!=oe]: otherrev+=1
    if not e:
        if any(ent.get(x[0])==oe for x in v): rev+=1
        else: miss+=1
        lost.append((k,[x for x in v][:2]))
print(dict(found=found,direct_auto_link_to_original=direct,only_to_another_row_of_same_entity=viaent,review_only=rev,missed=miss,auto_linked_to_a_different_entity=other,review_to_different_entity=otherrev,found_whose_entity_already_had_2plus=bigger))
for x in oth: print("OTHER",x)
nn=lambda s: re.sub(r'[^\w]','',s.lower())
same=sum(nn(k['real_name'])==nn(k['planted_name']) for k in key); print("name identical after lower case and dropping punctuation:",same)
tok=sum(sorted(re.findall(r'\w+',k['real_name'].lower()))==sorted(re.findall(r'\w+',k['planted_name'].lower())) for k in key); print("same words in any order:",tok)
ch=collections.Counter(c for k in key for c in k['changes'].split('+')); print(ch)
nk={'typo','abbrev','order','case','legal'}
print("name changes only 'case' or none:",sum(not (set(k['changes'].split('+'))&nk-{'case'}) for k in key),"none at all:",sum(not k['changes'] for k in key))
mv=sorted(int(k['moved_m']) for k in key); print("moved m min/med/max",mv[0],mv[500],mv[-1])
print("copy keeps phone",sum(k['copy_has_phone']=='True' for k in key),"original has phone",sum(k['real_has_phone']=='True' for k in key))
f={k['plant_id'] for k in key}-{k['plant_id'] for k,_ in lost}
hard=[k for k in key if k['copy_has_phone']!='True']; print("found among copies without phone",sum(k['plant_id'] in f for k in hard),len(hard))
hard2=[k for k in key if k['copy_has_phone']!='True' and 'typo' in k['changes']]; print(" .. and with a typo",sum(k['plant_id'] in f for k in hard2),len(hard2))
print("not found, first 25"); 
for k,v in lost[:25]: print(' ',k['real_name'],'|',k['planted_name'],'|',k['changes'],'|',[(x[0][:8],x[1],round(x[2],1),x[3][-90:]) for x in v])
# 20 pairs, full rows
random.seed('checka-10'); ids=random.sample(key,20)
p=duckdb.connect(); 
pr={r[0]:r[1:] for r in p.execute("select id,name,address,locality,postcode,phones,websites,lat,lon,cat from 'cache/match/plant.parquet'").fetchall()}
rl={r[0]:r[1:] for r in p.execute("select id,name,address,locality,postcode,phones,websites,lat,lon,category from read_parquet('data/overture/*/parts/*.parquet') where id in (select unnest(?))",[[k['real_id'] for k in ids]]).fetchall()}
for k in ids: print('REAL ',rl[k['real_id']]); print('PLANT',pr[k['plant_id']]); print()
