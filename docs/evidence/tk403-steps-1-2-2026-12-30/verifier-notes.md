# TK-403 s1/s2 verification (started)

FROZEN 2026-12-30: raw notes of the independent verifier, not edited below.

- Overlay.create probes (create.py): duplicates, case/unicode/numeric names, 20000 keys, existing key, concurrent PG insert: identical outcome base/new, SQLite+PG.
- M1 (create a node for EVERY change, condition dropped): tests/test_tk403_bulk_steps.py 10 passed -> green. M2 held_directly: 1 failed. M3 recorded: 3 failed (incl. both history tests).
- Differential (drive.py general, hub.py object wildcards/wildcard usersets, hub2.py crossable shapes): SQLite 450/3001, 150/1203, 120/997 seeds/steps; PG 90/609, 20/170: 0 differences, 0 oracle/invariant/left-over.
- Collect: 8520 tests, 1297 conf, pg regex count with DSN 3007. Lints clean. anchor pin 699/699.
- hub.py PG 30/249: 0 different. cut.py: every statement cut (SQLite 1599 cuts, PG 849): 0 differences after retry, 0 traces.
- conc.py: 3 concurrent PG writers x2: 0 errors, 450 checks, 0 wrong. PG: 115 passed (savepoints, cut_after_send, cut_cascade, tk403).
- perf: first join of 8000 docs 40466 -> 511 statements; removal per doc 26.92/27.03/27.62 -> 26.88/26.84/26.83 (300/1200/4800).
- Mutants P1,P2,P4,P5 red on PG; P3/M1 green in test_tk403_bulk_steps, red in test_tk349_blocks.
VERDICT: merge. One low finding (M1 gap in their module).
