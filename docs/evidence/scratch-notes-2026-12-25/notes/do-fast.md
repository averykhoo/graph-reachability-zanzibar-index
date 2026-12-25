do-fast started. Design: BitmapView reads one object's rows in one cached text statement; Cone follows Computed inside a layer; big batches keep one stmt per relation; parent chain = recursive statement over raw tuples used only as a HINT of which rows to prefetch (walk still decides from bitmap rows).
PG 56111: notes/do-fast-pg.sh start|stop. Worlds in /var/tmp/do-fast-worlds (delete at end); evidence dir docs/evidence/roaring-faster-check-2026-12-24
RUN (sqlite, conf 0.1, one page's 6 relations): shipped 6 stmts 1.15 ms; one text stmt 0.03; one CACHED Core stmt w/ bindparams 0.06 -> use cached Core (no dialect text). Raw tuple table has no object-side index -> parent chain must decode single-parent roaring blobs (18 bytes) in SQL, used as prefetch hint only; joined form slow on sqlite (13 ms), ordinals-only form 0.02-0.11 ms.
Implemented: cached Core statements, obj_many (one stmt per object step), ancestors climb hint + keys walked ahead (not in hit mode). sqlite full conf: level 8 15.8->3.4 ms, level 40 66->5.8 (8 stmts at any depth); base tree copy ../fast-base; timings.py asks both trees in turn. NEXT: PG numbers, _FEW rule, early-stop prototype, tests, doc
early_stop.py (prototype in evidence dir) RUN sqlite full: slower in every cell (saves <=1 of 8 stmts, costs 0.3-1.8 ms) -> not built. PG worlds built.
PG full RUN: level1 10.6->3.0, level8 25->4.5, level40 106->7.4, many200 265->189. Arms: >_FEW(50) objects = own statement, never UNION ALL. Next: run suites, write tests+sabotage, doc
tests/test_bitmap_one_statement.py written; test_bitmap_objects + read_isolation adjusted; sabotage running: notes/do-fast-sab.py -> do-fast-sab-{lite,pg}.out
sabotage done both dbs; timings running -> evidence timings.jsonl; then PG modules, bitmap lite rerun, doc, commit
timings done incl nostat; running PG modules (do-fast-pgmods.log) and lite (do-fast-lite.log)
all modules green; remaining: jira sqlite many rerun, lint, commit, cleanup
DONE: committed c96abc5, PG stopped, worlds deleted
