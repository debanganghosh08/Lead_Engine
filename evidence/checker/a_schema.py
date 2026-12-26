import duckdb,sqlite3,glob
c=duckdb.connect(); c.execute("set memory_limit='2GB'; set temp_directory='cache/duckdb'; set max_temp_directory_size='6GB'")
for p in ["data/overture/*/parts/*.parquet","data/match/entity.parquet","data/match/links.parquet","data/match/place_company.parquet","data/companies.parquet"]:
    print("==",p, c.execute(f"select count(*) from read_parquet('{p}')").fetchone())
    for r in c.execute(f"describe select * from read_parquet('{p}')").fetchall(): print("  ",r[0],r[1])
for d in ["runs/big-1/crawl.sqlite","data/ledger.sqlite"]:
    s=sqlite3.connect(f"file:{d}?mode=ro",uri=True)
    print("==",d)
    for r in s.execute("select sql from sqlite_master where sql is not null"): print(r[0])
