# test 2: own counts over the raw open-data files. Own cleaning, own portal rule.
import duckdb,re,time
c=duckdb.connect(); c.execute("set memory_limit='2GB'; set threads=4; set temp_directory='cache/duckdb'; set max_temp_directory_size='6GB'")
q=lambda s:c.execute(s).fetchall()
OV="read_parquet('data/overture/*/parts/*.parquet')"
print("rows, distinct ids", q(f"select count(*),count(distinct id) from {OV}"))
print("country", q(f"select country,count(*) from {OV} group by 1 order by 2 desc limit 8"))
print("status", q(f"select status,count(*) from {OV} group by 1 order by 2 desc"))
print("dup id", q(f"select n,count(*) from (select id,count(*) n from {OV} group by 1) group by 1 order by 1"))
print("null name", q(f"select count(*) from {OV} where name is null or trim(name)=''"))
print("conf<0.3 / <0.5 / <0.77", q(f"select count(*) filter(confidence<0.3),count(*) filter(confidence<0.5),count(*) filter(confidence<0.77) from {OV}"))
print("entity by src", q("select src,count(*),count(distinct id),count(distinct entity) from 'data/match/entity.parquet' group by 1"))
print("lists filled raw", q(f"select count(*) filter(len(phones)>0), count(*) filter(len(websites)>0), count(*) filter(len(phones)>0 or len(websites)>0) from {OV}"))
print("ov ids not in entity, by country/status", q(f"select country,status,count(*) from {OV} o anti join (select id from 'data/match/entity.parquet' where src='ov') e on e.id=o.id group by 1,2 order by 3 desc limit 12"))
print("ov bbox IN vs others lat/lon", q(f"select country,min(lat),max(lat),min(lon),max(lon) from {OV} group by 1 order by count(*) desc limit 4"))
