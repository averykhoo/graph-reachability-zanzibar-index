2026-12-25 15:24:48 start stream-build; worktree wtstream (first made inside the main checkout by a relative path, moved at once)
- base copy of a0832ad (src, benchmarks, tests) in notes/stream-build/base, for "before" figures.
- DECISIONS: closure_stream.py (pure, no SQL) + bulk_build.py (rows) ; bulk_backfill.py deleted (referee = incremental builder bulk=False + oracle).
  dialect code only in core.py next to is_sqlite (reserve_node_ids, load_rows). Pairs wait in a temp file as sets (not rows), nodes first (foreign keys), then pairs.
  version on data cycles: simulate the processor's worklist; needs part order canonical (sorted) in processor._solve_cycle.
  late from-chain nodes of a bridged shape: run again with them known. pyroaring is a REQUIRED dep in pyproject; setops guards ImportError -> builder takes SetOps.
- 1st version written (closure_stream.py, bulk_build.py, core.reserve_node_ids/load_rows, invariants.note_bulk_load); old bulk tests green but the 2 that pin the recursive refusal. runner notes/stream-build/py.sh. NEXT: tests/test_tk28_streaming_build.py campaign, PG
- campaign 25 seeds x 7 families (late rerun path reached 79x in 'mixed parents'): all equal incl. versions, PySets every 5th
- tests/test_tk28_streaming_build.py written (120 tests; 4 to fix), campaign running (notes/stream-build/camp.log)
- PG started: /var/tmp/stream-build port 56377 (stop: su postgres -c 'pg_ctl -D /var/tmp/stream-build/d -m fast stop', rm -rf dir)
- MISTAKE, repaired: my server did not start (port 56377 was taken by chk-lookup-pg-z9W8Hx, another agent's) and the chained createdb + about 2 min of tests went to THAT server, in databases z and bench which my command created there. Its own database chk was not touched. Both dropped 15:4x after checking creation times. It got some load for ~2 min. Tell the caller.
- PG: MY server is /var/tmp/stream-build port 57913 (data_directory checked)
- FOUND (pre-existing, not builder): I7 false alarm under paranoia full on SQLite, data cycles with residues: notes/stream-build/i7.py 7/20 seeds with BOTH constructors; report, not fixed
- new test file complete w/ 17 sabotages all caught; 2 dead guards removed; PG 120 pass. NEXT re-aim test_tk312 (2), test_reg_tk92, mentions; then commit; measure; docs
- docs/formal edits applied (edits*.py), claim_rot pinned, lint clean, suite part 0 green; suite running (suite.done). TODO: measure (meas.py), main doc + evidence, floors, doc_counts, conformance, pg leg
- suite SQLite: 5 parts green, tasktool + tk342 fixed. bench running: allbench.sh -> bench.out. NEXT main doc, evidence, conformance, pg leg, floors (MIN_TESTS_ALL, MIN_PG_*), doc_counts, records
- pg leg killed by an outside SIGTERM at 82% (all green so far); rerunning the rest -> pgleg2.log
- DONE: committed 86a508b, PG stopped and deleted
