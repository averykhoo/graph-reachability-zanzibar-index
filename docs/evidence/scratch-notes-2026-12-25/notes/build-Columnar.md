build-Columnar notes (TK-350). worktree wtcol branch wt/col
- RUN: Confluence world builds on the graph now: f=0.0002, 100 users, share .5: 28,870 pairs, 132 CPU s (bulk build), 75 MB peak
- design: key = way<<62 | k1<<31 | k2 ; blocks (store_id, first) ; changes hold ABSOLUTE state per direction, paths=0 = tombstone ; per-block merge ; reads in ONE statement
- RUN sizes B/pair: scoped-100i sqlite today 57.0 slim 22.9 blocks4096 .33 (random ids 1.18); PG today 122.0 slim 97.3 narrow 82.2 null 72.5 blocks .57 (random 1.26). PG today is 2x the doc's 62.8 (SQLite).
- tests green sqlite+PG (16). PG dir in build-Columnar/pgdir port 55911; worlds in /var/tmp/colw (DELETE at end)
- sabotage M1-M8 done (docstring). chain3.sh running (log chain3.log); then doc + results json into benchmarks/results/
- committed prototype+test; chain3 continues; confluence-100u measured; results in /var/tmp/colw/*/*.json
- RUN outbox B/pair 79.9 sqlite 150.2 PG (bigger than edge table 122); build peak 441-576 B/pair; owner gate (tasks/TK-350 log in main tree): O(1) reads first. wt/fable says stop storage engines; leaning: STOP
- measured scoped-1000i, team-m0.003; remaining: sizes 1000i, m0.01, confluence-300u (stop it at ~16:10 if not done). Then doc (rec: STOP), results json merge, commit, cleanup PG+/var/tmp/colw
- DONE: committed doc+results; PG stopped and deleted, worlds deleted
