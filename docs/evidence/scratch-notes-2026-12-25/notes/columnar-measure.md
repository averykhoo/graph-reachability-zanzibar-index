# columnar measure notes (persisted as it goes)
- RUN script /tmp/claude-0/s/625499367457/scratchpad/columnar/measure.py (build | pack), run.sh, show.py, roarz.py; results <world>/build.json, pack.json
- Cross checks: open-u40 = 9,901 rows, 565,248 B, add issue 225/305/301 rows, same as tk345 doc; scoped 100 issues = 429,629 rows, same as tk314 doc.
- By hand open-u40: dbstat 50+47+41 = 138 pages x 4096 = 565,248 / 9,901 = 57.09 B/row = script.
- team-1000u-m0.01 (5,737,787 rows, 2,408 issues): B/row SQLite 63.57; DuckDB both orders 4.44; Parquet zstd dict 1.97, delta 0.18 (rg 122,880); roaring payload 0.61, in SQLite table 1.71.
  add issue: 2,057 rows, 1,014 subjects; (s,o) touches 561 of 561 groups of 10,240 and 47 of 47 of 122,880; (o,s) 1 group.
- churn.py = control with shuffled ids; roarz.py = zlib over roaring
- All worlds done. scoped 1000 users, 100/300/1000 issues (429,629 / 1,146,632 / 3,642,500 rows), both orders, B/row: SQLite 61.94/62.25/62.83; DuckDB 5.55/4.82/4.47; Parquet dict 0.88/0.82/1.80 (dictionary fallback); Parquet delta 0.44/0.39/0.33; roaring in SQLite table 2.83/2.70/2.84.
- zlib over roaring payload: scoped-1000i 1.83 -> 0.217, team m0.01 0.611 -> 0.094 (keys not included).
- shuffled ids: delta 1.75 (scoped), 1.44 (team); 10% shuffled 0.73 / 0.52.
- add issue scoped: 3,999 rows, 1,015 subjects, 356 of 356 groups in (s,o), 1 in (o,s). add member 38/123/432 rows.
- WRITER (06:4x): RUN colrec/rec.py (same closure, ids only) and colrec/via.py (185 full keys: 93 computed, 92 ttu); written up in wtcol docs/graph-columnar-2026-12-24.md
FIX ROUND: RUN reads scoped-200i (colfix2/w/reads-scoped-200i.json): team t0 114,609 point closure reads, 147 about the changed person, 128 distinct objects; min side <=21 keys, <=2,463 bytes roaring
FIX ROUND done: commit 01efd47f2cf90c2b312bc756f5f264668b3c5983; raw reads runs in colfix2/w, colfix2/wo; doc 129 lines; open-200i widest team add: 606,853 point reads, 882 about the joiner, 1,047 distinct objects
