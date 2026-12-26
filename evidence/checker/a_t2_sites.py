import duckdb
c=duckdb.connect('cache/tmp/checka/t2.duckdb'); c.execute("set memory_limit='2GB'; set threads=4; set temp_directory='cache/duckdb'; set max_temp_directory_size='6GB'")
q=lambda s:c.execute(s).fetchall()
c.execute("""create or replace table domstat as select dom,count(distinct id) places,count(distinct regexp_replace(lower(name),'[^a-z0-9]','','g')) names, count(distinct split_part(regexp_replace(lower(name),'[^a-z0-9 ]','','g'),' ',1)) firsts, count(distinct host) hosts from wd join o using(id) where dom is not null group by 1""")
print("distinct domains", q("select count(*) from domstat"))
for r in q("select dom,places,names,firsts,hosts from domstat order by places desc limit 90"): print(r)
print("domains by places", q("select case when places=1 then '1' when places<=3 then '2-3' when places<=10 then '4-10' when places<=50 then '11-50' else '>50' end b,count(*),sum(places) from domstat group by 1"))
