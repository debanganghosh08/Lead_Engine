# draw: order by md5(a_id||b_id||seed). 100 auto links across sources (seed checka-10x), 50 auto links inside Overture (seed checka-10o)
import duckdb,csv,math
c=duckdb.connect('cache/tmp/checka/t10.duckdb'); c.execute("set memory_limit='2GB'; set threads=4; set temp_directory='cache/duckdb'; set max_temp_directory_size='6GB'")
L="'data/match/links.parquet'"
c.execute(f"""create or replace table s as (select 'X' k,* from {L} where band='auto' and a_src<>b_src order by md5(a_id||b_id||'checka-10x') limit 100) union all (select 'O' k,* from {L} where band='auto' and a_src='ov' and b_src='ov' order by md5(a_id||b_id||'checka-10o') limit 50)""")
c.execute("""create or replace table ids as select a_src src,a_id id from s union select b_src,b_id from s""")
rows={}
for r in c.execute("select 'ov',id,name,null,category,address,locality,postcode,phones,websites,lat,lon,datasets::varchar,null from read_parquet('data/overture/*/parts/*.parquet') where id in (select id from ids where src='ov')").fetchall(): rows[r[0],r[1]]=r[2:]
for r in c.execute("select 'atp',id,name,branch,category,address,locality,postcode,phones,websites,lat,lon,spider,ref from 'data/alltheplaces/*/parts/*.parquet' where id in (select id from ids where src='atp')").fetchall(): rows[r[0],r[1]]=r[2:]
for r in c.execute("select 'lei',id,name,other_names::varchar,legal_form,address,locality,postcode,null,null,null,null,status,registry_id from 'data/gleif/IN/*.parquet' where id in (select id from ids where src='lei')").fetchall(): rows[r[0],r[1]]=r[2:]
def m(a,b):
    if None in (a[8],a[9],b[8],b[9]): return None
    return round(math.hypot((a[8]-b[8])*111320,(a[9]-b[9])*111320*math.cos(math.radians(a[8]))))
i=0
for k,as_,ai,bs,bi,sc,why in c.execute("select k,a_src,a_id,b_src,b_id,score,reason from s order by k desc, md5(a_id||b_id||'checka-10x')").fetchall():
    i+=1; a,b=rows[as_,ai],rows[bs,bi]
    f=lambda r: " | ".join(str(x) for x in (r[0],r[1],r[2],r[3],r[4],r[5],r[6],r[7]) if x not in (None,'',[]))
    print(f"{i}{k} {sc:.1f} {m(a,b)}m :: {why[:230]}\n   {as_}: {f(a)}\n   {bs}: {f(b)}" + (f" [{b[10]} {b[11]}]" if bs=='atp' else ''))
