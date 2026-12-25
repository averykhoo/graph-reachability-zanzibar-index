E6: wt wtE6 branch wt/e6. Plan: ensure_cursor re-reads after lock & runs BEFORE open_graph_index in Store.__init__ and _build_index (order: source lock, cursor, index row); verify() loops until watermark==head; tests/test_bitmap_ha.py; dbengine registers bm tables + second_engine
- src+tests written, both green; sabotage running notes/build-E6/sab.py -> sab-{pg,lite}.out; PG via pg.sh start|stop (STOP AT END). then lint, touched modules, docstring evidence (@EVIDENCE@), claim_rot, commit
- t5 stress new 300 rounds 0 errors, old 4 deadlock-errs+2 IntegrityError; sab lite then pg running (all muts)
COMMITTED, PG stopped
