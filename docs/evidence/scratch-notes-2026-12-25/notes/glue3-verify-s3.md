# glue3-verify-s3: worktree glue3v at 13ac403; PG port 55936 (not started); queue q1.sh -> queue.txt
- DEFECT (RUN, sp.py, sp2.py on PG): savepoint rolled back after a batch, Node objects still referenced (kept exception): set_committed_value counts are not expired by SQLAlchemy -> later one-edge write stores a wrong reference_count -> node collected under live edges: PG ForeignKeyViolation, SQLite dangling edges. Base 229a5d9 clean on PG.
- diff 0-14: 0 differences. conc 2-5 ok.
- PRE-EXISTING (RUN, sp4.py): SQLite only: savepoint rollback + kept exception: outbox ids reused, identity map serves old DeltaOutbox rows -> cascade misses the loss -> stale ALLOW, also on base 229a5d9
- tests/ 6 parts, seeds 31337 90210, claim_rot, conc, diffpg, big, pgleg all green; PG stopped+deleted; left: conf0-2, q2 (astore bound diff sab)
- minor (RUN s15.py): _change_edges_piece asks MAX_PATH_COUNT for losses too (one-edge path never refuses a removal); reachable only if a stored count is already over the limit
- bound 36 seeds OK (0 differ). SAB GREEN (repo tests): 'one path a target, whatever the count' (path counts of below lost) narrow+wide green -> checking consequence (w1.py) and wider suites
- direct.py: batch vs one by one on plain diamonds (paths up to 72): equal, refusals equal. mutants path multiplicity + direct-pair limit green in repo tests but unreachable today (below counts always 1) -> minor
DONE: FAIL, one major (savepoint, repro sp3.py). worktrees and PG removed.
