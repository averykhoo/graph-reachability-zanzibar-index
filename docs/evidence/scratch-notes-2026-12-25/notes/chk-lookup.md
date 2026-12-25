RUN gen seeds 100-170 SQLite new vs base done; see g1.log
RUN strike sqlite 1000-1060 clean (2164 struck). PG mine: port 56377, dir in chk-lookup/pgdir (in /var/tmp; postgres cannot enter /tmp/claude-0); stop with pg.sh stop
RUN gen STARRY 300-370 sqlite, 400-425 PG: same as base, oracle clean. next gen2 (stars with exceptions), sab.py, counts
RUN gen2 0-40 same as base (201 answers with exceptions). RUN counts: identical to author's (6072->236, 2502->140, 14141->704, 47873->7335), digests equal.
RUN sab.py in progress, sab.log. IF KILLED: git checkout -- src in chk-lookup.
RUN sabotage: repo tests notice position/last attempt/star/marker/from; green: first_chunk_only, parents_plain_lost (my gen sees it), object_star_lost, some_known, leaf_filter (last 3 look equivalent).
strike.py is TOO WEAK (did not see position sabotage) -> strike2.py searches adversarial commit pairs. big.py (1100 parents) correct, base same.
RUN strike2: shipped 0 stale/0 mixed in 2,400 strikes (sqlite + PG); sabotaged 46/38 stale; BASE itself 11 stale ALLOW of 619 (third attempt = base way, so a lookup hit in all 3 attempts should show it: third.py)
RUN third attempt: strike3 stale ALLOW on both DBs when all 3 attempts hit (same way of reading as base). PG counts 6072->236. Now final suites then cleanup
DONE. Verdict PASS, no major. Server stopped + deleted, both worktrees removed. Scripts stay in chk-lookup/.
Minors: third attempt can show a stale ALLOW (as 80021ac does); first_chunk_only and parents_plain_lost not noticed by the repo tests I ran.
