# rc1 running note (recheck 1 of block prototype, 1553839)
- RUN: spill.py/store.py/one.py (earlier witnesses) all 0 stale now on SQLite. g2.py own generator (bots, wildcard usersets, mutual recursion, 9 routes): 0-52 1.13M facts 0 wrong
- PG mine: port 56977 data /var/tmp/rc1-pg
- RUN skip probe (refused public call, no rollback, go on): rows differ rarely (bridge of a node), documented 'caller must roll back'
- RUN campaigns: SQLite 1000-6099 ~7.7M facts, PG 2.42M + Store 0.97M: 0 wrong, rows equal
- RUN bench 1000i SQLite: before 88/94 stmts 163-164(do,noisy)/244-247, site 261-264/298-303; now widest 110-150/93-130, site join 141-159/87-162. MODE=same: rows+outbox digests equal shipped after 10 states, routes write and public
- RUN witness.py all GREEN / sabotages RED; two_writers PG green at 50000 and 5; grow batch/site unchanged statements
- repo tests w/ plugin: 129/181 pass at 50000, reds are white-box tk349 tests (reference world reads tables behind overlay: guard proves); own direct comparison equal. guard on: 0 bypass, 0 wrong 1.47M
- many.py 1100/950 bans both DBs 0 wrong; one.py on PG default bound 0 stale. VERDICT PASS. Server and worktrees removed.
