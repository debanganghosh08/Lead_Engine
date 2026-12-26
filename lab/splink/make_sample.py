"""One city box (Pune) of the loaded data as a small home folder for a like-for-like test. Run from lead_engine/."""
import duckdb
from pathlib import Path
con = duckdb.connect()
H = Path("lab/splink/home")
for d in ("data/overture/pune/parts", "data/alltheplaces/pune/parts", "data/gleif/IN"):
    (H / d).mkdir(parents=True, exist_ok=True)
box = "lon BETWEEN 73.55 AND 74.15 AND lat BETWEEN 18.3 AND 18.85"
con.execute(f"COPY (SELECT * FROM read_parquet('data/overture/*/parts/*.parquet') WHERE {box}) TO '{H}/data/overture/pune/parts/a.parquet'".replace("\\", "/"))
con.execute(f"COPY (SELECT * FROM read_parquet('data/alltheplaces/*/parts/IN-*.parquet', union_by_name=true) WHERE {box} OR lon IS NULL AND lower(coalesce(locality, '') || coalesce(address, '')) LIKE '%pune%') TO '{H}/data/alltheplaces/pune/parts/IN-a.parquet'".replace("\\", "/"))
con.execute(f"COPY (SELECT * FROM read_parquet('data/gleif/IN/part-*.parquet') WHERE lower(address) LIKE '%pune%') TO '{H}/data/gleif/IN/part-0001.parquet'".replace("\\", "/"))
for g in ("overture/pune/parts/a", "alltheplaces/pune/parts/IN-a", "gleif/IN/part-0001"):
    print(g, con.execute(f"SELECT count(*) FROM '{H.as_posix()}/data/{g}.parquet'").fetchone())
