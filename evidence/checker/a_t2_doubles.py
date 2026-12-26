import duckdb
c=duckdb.connect('cache/tmp/checka/t2.duckdb'); c.execute("set memory_limit='2GB'; set threads=4; set temp_directory='cache/duckdb'; set max_temp_directory_size='6GB'")
q=lambda s:c.execute(s).fetchall()
EN="(select id,entity from 'data/match/entity.parquet' where src='ov')"
print("mean confidence of contact rows", q("select avg(confidence),median(confidence) from o join r using(id)"))
print("dropped IN rows, datasets", q("select datasets,count(*) from read_parquet('data/overture/*/parts/*.parquet') where country='IN' and id not in (select id from 'data/match/entity.parquet' where src='ov') group by 1 order by 2 desc limit 6"))
print("name+phone+pin groups: rows beyond first, still in separate entities after matching", q(f"select sum(k-1), sum(e-1), count(*) filter(e>1) from (select count(*) k, count(distinct entity) e from r join {EN} using(id) where ph is not null and nn<>'' and pin is not null group by nn,ph,pin having count(*)>1)"))
print("examples still separate", *q(f"select any_value(o.name),list(o.address)[:3],any_value(ph),any_value(o.postcode),count(*),round(max(o.lat)-min(o.lat),4),round(max(o.lon)-min(o.lon),4) from r join {EN} using(id) join o using(id) where ph is not null and nn<>'' and pin is not null group by nn,ph,pin having count(distinct entity)>1 order by md5(nn) limit 12"),sep="\n")
for i in ["Ram Chandra School","AdbajaaR","Kharagpur Atulmoni Polytechnic High School","Dosa Factory","Auston Hygiene","Rachana Granites & Ceramics"]:
    print(i, q(f"select o.id,entity,address,phones,round(lat,4),round(lon,4) from o join {EN} using(id) where name='{i}' and postcode in ('110045','283204','721304','302020','685605','691306')"))
