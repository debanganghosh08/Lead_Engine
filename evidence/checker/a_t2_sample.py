# 50 random rows with a phone or a website; seed 'checka-2' ; order md5(id||seed)
import duckdb
c=duckdb.connect('cache/tmp/checka/t2.duckdb'); c.execute("set memory_limit='2GB'; set threads=4")
for i,r in enumerate(c.execute("select o.name,o.category,o.phones,o.websites,o.address,o.locality,o.postcode,round(o.confidence,2),(select count(*) from r r2 where r2.ph=r.ph and r2.ph is not null) same_phone,(select count(*) from r r3 where r3.nn=r.nn and r3.pin=r.pin) same_name_pin, o.id from o join r using(id) order by md5(o.id||'checka-2') limit 50").fetchall(),1): print(i,r)
