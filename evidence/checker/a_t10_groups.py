import duckdb
c=duckdb.connect(); c.execute("set memory_limit='2GB'; set threads=4; set temp_directory='cache/duckdb'")
for e,n,x in c.execute("""with g as (select entity,count(*) n from 'data/match/entity.parquet' group by 1 having count(*)>=5 order by md5(entity) limit 25)
 select g.entity,g.n,list(o.name||' | '||coalesce(o.address,'')||' | '||coalesce(o.phones::varchar,'')) from g join 'data/match/entity.parquet' e using(entity) join read_parquet('data/overture/*/parts/*.parquet') o on o.id=e.id and e.src='ov' group by 1,2""").fetchall():
    print(n); [print('    ',y[:170]) for y in x]
