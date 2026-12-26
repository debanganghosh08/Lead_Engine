# test 2 volume. IN rows only. Own cleaning rules.
import duckdb,re,collections,json
import tldextract
ext=tldextract.TLDExtract(suffix_list_urls=(),cache_dir=None)
c=duckdb.connect('cache/tmp/checka/t2.duckdb'); c.execute("set memory_limit='2GB'; set threads=4; set temp_directory='cache/duckdb'; set max_temp_directory_size='6GB'")
q=lambda s:c.execute(s).fetchall()
OV="read_parquet('data/overture/*/parts/*.parquet')"
c.execute(f"""create or replace table o as select id,name,category,phones,websites,address,locality,postcode,region,lat,lon,confidence,status,country from {OV} where country='IN'""")
# phones: digits only, strip 91/0; valid if 10 digits not all same and not 1234567890, or 8-11 digit toll free/landline
c.execute("""create or replace table ph as select id, regexp_replace(p,'[^0-9]','','g') d from (select id,unnest(phones) p from o)""")
c.execute("""create or replace table ph2 as select id, d, case when length(d)=12 and d like '91%' then substr(d,3) when length(d)=11 and d like '0%' then substr(d,2) else d end n from ph""")
print("phone length after cleaning", q("select length(n),count(*) from ph2 group by 1 order by 2 desc limit 15"))
c.execute("create or replace table phok as select distinct id,n from ph2 where length(n) between 8 and 13 and not regexp_matches(n,'^(.)\\1+$'.replace('\\\\1','\\1')) " if False else "create or replace table phok as select distinct id,n from ph2 where length(n) between 8 and 13 and length(replace(n,substr(n,1,1),''))>1 and n not in ('1234567890','9876543210','0123456789')")
print("bad phones", q("select count(*) from ph2 where not (length(n) between 8 and 13 and length(replace(n,substr(n,1,1),''))>1 and n not in ('1234567890','9876543210','0123456789'))"))
print("phones shared by most rows", q("select n,count(*) k from phok group by 1 order by 2 desc limit 15"))
c.execute("create or replace table w as select id, lower(trim(u)) u, regexp_replace(regexp_extract(lower(trim(u)),'^(?:[a-z]+://)?([^/?#]+)',1),'^www\\d*\\.|:\\d+$','','g') host from (select id,unnest(websites) u from o)")
hosts=q("select host,count(*) from w group by 1")
rows=[]
for h,n in hosts:
    e=ext(h or ''); d=e.top_domain_under_public_suffix if hasattr(e,'top_domain_under_public_suffix') else e.registered_domain
    rows.append((h,d or None))
import pyarrow as pa
t=pa.table({'host':[r[0] for r in rows],'dom':[r[1] for r in rows]}); c.register('t',t); c.execute("create or replace table hd as select * from t")
c.execute("create or replace table wd as select w.id,w.u,w.host,hd.dom from w join hd using(host)")
print("websites total / without a valid domain", q("select count(*),count(*) filter(dom is null) from wd"), q("select u from wd where dom is null limit 12"))
print("rows IN", q("select count(*) from o"))
print("phone or website after cleaning IN", q("select count(*) from o where id in (select id from phok) or id in (select id from wd where dom is not null)"))
print("phone; website; both", q("select count(*) filter(id in (select id from phok)), count(*) filter(id in (select id from wd where dom is not null)), count(*) filter(id in (select id from phok) and id in (select id from wd where dom is not null)) from o"))
