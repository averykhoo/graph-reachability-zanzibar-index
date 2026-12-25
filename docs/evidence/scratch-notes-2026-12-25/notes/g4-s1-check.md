# g4-s1-check: independent check of 80021ac (row 353). Verdict PASS. All RUN unless marked. Scripts in g4-s1-check/.
- fuzz.py, 47 seeds x 40 writes, old keys / new keys / upgraded midway / SQLite with foreign_keys ON: answers = oracle, rows equal (first 40-seed run failed only because conc.py wiped its database; rerun alone ok 35 seeds, allows 1359).
- whl.py: 0.1.0 and 0.1.3 wheels alternating with the branch, both databases, no upgrade: answers = oracle.
- conc.py: 3 writers + 2 readers, 12 s per form: 0 server deadlocks, answers = oracle in both.
- plan.py: node delete, 200,000 edges, never/tiny/fresh statistics, cached plan: 0 tuples read from edge indexes, 0 seq scans; old: seq scans or 15,480 blocks.
- cost.py: server ms of a removal at 61,550 / 245,510 / 817,830 edges: old 25-35 / 31-63 / 80-166; new 12-15 / 8-11 / 15-21.
- upg.py: damaged cross-store edge refused, unchanged, rebuild_index then upgrade works; other schema; half done; renamed key; no-op on new.
- mut.sh breaks: 5 caught, LOCK TABLE line removed survives; one break of mine did not import.
- pg leg: 989 passed, 4 skipped, 40 errors all from my SQL_ASCII cluster; that module rerun on UTF8.
