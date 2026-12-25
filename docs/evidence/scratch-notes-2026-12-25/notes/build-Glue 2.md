# build-Glue 2 (TK-349 step 2), worktree wtglue, port 55851
- design: _SetContext(_EvalContext) in processor.py prefetches every operand of one object (nodes, residues, edges: 1 stmt each), then the COMPILED check_fn/stars_fn run in memory (one statement of and/or/but-not). _reconcile = whole mode, reconcile_subjects = named (>3 names). SCOPE_LIMIT dropped. Reference (old one-at-a-time _reconcile) goes to tests/cascade_world.py. Edge writes still one by one (step 3 not asked).
- RUN (count.py, open-200i, SQLite): set path beats the per-subject path even for ONE name: team add 1: 238 -> 100, widest 2: 6003 -> 4581, row digests equal. So no small-scope branch: `_reconcile_subject` is removed from the product (lives in tests/one_at_a_time.py), reconcile_subject delegates.
- tests/test_tk349_set_evaluation.py + tests/one_at_a_time.py (twin = shipped 35fc5cb reconcile): witnesses, fuzz, 10 sabotages all red. Remaining: pin sabotages, chunk constant test, counts, suite, PG 55851, conformance, CORRESPONDENCE + claim_rot --generate, evidence json, plan header, commit.
- suite.sh running in background -> suite.log; counts done open (digests equal shipped), scoped running
- eval cost: issue 31/34493 statements, widest team 1071/4582 (rest writes). chunk sabotages red (15 folders)
- final: suite.log, pgsuite.log, suite4.log; then PG stop, commit
- COMMITTED; PG stopped
