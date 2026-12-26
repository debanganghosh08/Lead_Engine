"""Step 2: which rows are worth comparing. A union of narrow keys, joined in slices, so memory stays flat.

A key never decides anything: it only puts two rows next to each other. Grid cells alone are never a key (one market square
can hold thousands of shops); a cell always comes with the start of a rare word of the name.
"""
CELL = 0.002            # degrees, about 220 m; half of the neighbours are added on one side, so rows up to 220 m apart always meet
SLICES = 8
PAIR_COLS = "a INTEGER, b INTEGER, how UTINYINT"
HOW = {1: "phone", 2: "domain", 4: "page", 8: "near+word", 16: "pin+name", 32: "pin+word"}


def keys(con):
    """key(k, rid, side, how): side 0 meets side 1; side 2 meets every other side-2 row with the same key."""
    # up to three rarest words of a name; very common words are only used when the name has nothing else
    con.execute("""CREATE OR REPLACE TABLE rare AS SELECT rid, t, df, row_number() OVER (PARTITION BY rid ORDER BY df, t) AS pos
                   FROM (SELECT rid, unnest(list_distinct(toks)) AS t FROM rec) JOIN word USING (t) QUALIFY pos <= 3""")
    con.execute("""INSERT INTO rare SELECT rid, t, 1, 1 FROM (SELECT rid, unnest(list_distinct(toks)) AS t, src FROM rec) x WHERE src = 'plant' AND NOT EXISTS (FROM word w WHERE w.t = x.t)""")
    con.execute("""CREATE OR REPLACE TABLE key2 AS
        SELECT hash('p', p) AS k, rid, 1::UTINYINT AS how FROM (SELECT rid, unnest(phones) AS p FROM rec) JOIN phone_use USING (p) WHERE NOT shared
        UNION ALL SELECT hash('d', dom), rid, 2 FROM rec JOIN dom_use USING (dom) WHERE NOT portal AND NOT chain
        UNION ALL SELECT hash('u', page), rid, 4 FROM rec JOIN page_use USING (page) WHERE n <= 6
        UNION ALL SELECT hash('n', pc, array_to_string(list_sort(toks), ' ')), rid, 16 FROM rec WHERE pc IS NOT NULL""")
    con.execute("DELETE FROM key2 WHERE k IN (SELECT k FROM key2 GROUP BY k HAVING count(*) > 40 OR count(*) = 1)")


def pairs(con, say=lambda *a: None):
    """pair(a, b, how) with a < b, every pair once; `how` says which keys brought it."""
    keys(con)
    con.execute(f"CREATE OR REPLACE TABLE pair0 ({PAIR_COLS})")
    con.execute("INSERT INTO pair0 SELECT x.rid, y.rid, x.how FROM key2 x JOIN key2 y ON x.k = y.k AND x.rid < y.rid")
    say("exact keys", con.execute("SELECT count(*) FROM pair0").fetchone()[0])
    # near + word: side 0 is a row in its own cell, side 1 the same row seen from half of the cells around it
    con.execute(f"""CREATE OR REPLACE TABLE grid AS SELECT rid, floor(lon / {CELL})::INTEGER AS cx, floor(lat / {CELL})::INTEGER AS cy, left(t, 4) AS w
                    FROM rare JOIN rec USING (rid) WHERE lon IS NOT NULL GROUP BY ALL""")
    for i in range(SLICES):
        con.execute(f"""INSERT INTO pair0
          WITH s0 AS (SELECT hash(cx, cy, w) AS k, rid FROM grid WHERE hash(cx, cy, w) % {SLICES} = {i}),
               s1 AS (SELECT hash(cx + dx, cy + dy, w) AS k, rid, dx, dy FROM grid, (VALUES (0, 0), (1, 0), (0, 1), (1, 1), (1, -1)) o(dx, dy) WHERE hash(cx + dx, cy + dy, w) % {SLICES} = {i}),
               big AS (SELECT k FROM s0 GROUP BY k HAVING count(*) > 150)
          SELECT DISTINCT least(s0.rid, s1.rid), greatest(s0.rid, s1.rid), 8 FROM s0 JOIN s1 USING (k)
          WHERE (dx <> 0 OR dy <> 0 OR s0.rid < s1.rid) AND s0.rid <> s1.rid AND k NOT IN (FROM big)""")
    # rows of the second source also meet by pin code + rare word: many of them have an address but no usable point
    con.execute("""INSERT INTO pair0
          WITH o AS (SELECT hash(pc, t) AS k, rid FROM rare JOIN rec USING (rid) WHERE src = 'ov' AND pc IS NOT NULL AND pos <= 2),
               s AS (SELECT hash(pc, t) AS k, rid FROM rare JOIN rec USING (rid) WHERE src <> 'ov' AND pc IS NOT NULL AND pos <= 2)
          SELECT DISTINCT least(o.rid, s.rid), greatest(o.rid, s.rid), 32 FROM o JOIN s USING (k)
          WHERE k NOT IN (SELECT k FROM o GROUP BY k HAVING count(*) > 300)""")
    say("near and pin keys added", con.execute("SELECT count(*) FROM pair0").fetchone()[0])
    # the same shop is only compared inside India's real distances and when the names have something in common, or a phone/page is shared
    con.execute("""CREATE OR REPLACE TABLE pair AS SELECT a, b, bit_or(how) AS how FROM pair0 GROUP BY a, b""")
    con.execute("DROP TABLE pair0; DROP TABLE grid")
    return con.execute("SELECT count(*) FROM pair").fetchone()[0]
