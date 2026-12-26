import duckdb
c=duckdb.connect('cache/tmp/checka/t10.duckdb'); c.execute("set memory_limit='2GB'; set threads=4; set temp_directory='cache/duckdb'; set max_temp_directory_size='6GB'")
q=lambda s:c.execute(s).fetchall()
L="'data/match/links.parquet'"; E="'data/match/entity.parquet'"
print("sources rows in raw files: ov IN", q("select count(*) from read_parquet('data/overture/*/parts/*.parquet') where country='IN'"), "gleif", q("select count(*) from 'data/gleif/IN/*.parquet'"), "atp", q("select count(*) from 'data/alltheplaces/*/parts/*.parquet'"))
print("gleif cols", [r[0] for r in q("describe select * from 'data/gleif/IN/*.parquet'")])
print("atp cols", [r[0] for r in q("describe select * from 'data/alltheplaces/*/parts/*.parquet'")])
print("plants in entity", q(f"select count(*) from {E} where id like 'plant%' or entity like '%plant%'"), "in links", q(f"select band,count(*) from {L} where a_id like 'plant%' or b_id like 'plant%' group by 1"))
print("links by src/band/rel/found_by/run", *q(f"select a_src,b_src,band,rel,found_by,run,count(*) from {L} group by all order by 7 desc"),sep="\n")
print("entity sizes", q(f"select n,count(*) from (select entity,count(*) n from {E} group by 1) group by 1 order by 1"))
print("top entities", *q(f"select entity,count(*) n,count(distinct src) from {E} group by 1 order by 2 desc limit 20"),sep="\n")
print("score by band", q(f"select band,min(score),median(score),max(score) from {L} group by 1"))
