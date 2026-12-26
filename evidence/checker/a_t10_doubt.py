import duckdb,math
c=duckdb.connect(); c.execute("set memory_limit='2GB'; set threads=4")
A="'data/alltheplaces/*/parts/*.parquet'"
# doubtful pair 45: every PNB ATM row of AllThePlaces and Overture within 1.5 km of the ATP point in Mandi; also 6, 8, 49
for ref in ('NC031100','T8125300','N4648500'):
    la,lo=c.execute(f"select lat,lon from {A} where spider='punjab_national_bank_in' and ref='{ref}'").fetchone()
    print(ref,la,lo)
    for r in c.execute(f"select ref,address,category,round(sqrt(pow((lat-{la})*111320,2)+pow((lon-{lo})*100000,2))) m from {A} where spider='punjab_national_bank_in' and abs(lat-{la})<0.03 and abs(lon-{lo})<0.03 order by m limit 6").fetchall(): print('  atp',r)
    for r in c.execute(f"select id,name,address,websites,round(sqrt(pow((lat-{la})*111320,2)+pow((lon-{lo})*100000,2))) m from read_parquet('data/overture/*/parts/*.parquet') where country='IN' and name ilike '%punjab national%' and abs(lat-{la})<0.03 and abs(lon-{lo})<0.03 order by m limit 6").fetchall(): print('  ov',r)
print(c.execute("select name,address,postcode,registry_id from 'data/gleif/IN/*.parquet' where name ilike 'aditya birla capital%' or name ilike 'dbs corporate%'").fetchall())
print(c.execute("select name,address,phones,websites from read_parquet('data/overture/*/parts/*.parquet') where country='IN' and (name ilike 'palma beach%' or name ilike 'palm grove%' and postcode='403527' or name ilike '%dbs%raheja%' or name ilike 'dbs business%' or name ilike 'dbs corporate%' or name ilike '%titan%' and locality ilike 'bishnupur')").fetchall())
