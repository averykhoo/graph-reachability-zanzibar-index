verify-E6: PG 55736 via verify-E6/pg.sh; storm.py = own harness; first round clean for bitmap; graph Store.check_many mixes 2 states (READ COMMITTED, pre-existing, not judged now)
storm 4x4 rounds clean (24k answers), opens.py 200 rounds clean vs base many deadlocks, intr.py clean both dbs, pg1.log 157 passed; next sabotage sab.py; lite-{a,b,c}.log
DONE: PASS, minors: probe order untested (revoke.py), read-only open of missing id = raw error (ro.py). Lite 2884 passed, pg 204 passed. PG stopped, worktree removed.
