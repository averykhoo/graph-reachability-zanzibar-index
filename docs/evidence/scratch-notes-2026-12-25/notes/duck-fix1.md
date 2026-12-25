duck-fix1: plan: DuckLake class in the probe + lake.py; in-turn timing; like-for-like bytes; rerun and record safety runs. work /var/tmp/duckf
RUN: Lake history 1542 facts equal; unguarded race: 10/10 closures wrong AND u0 still allowed (stale ALLOW), guard row (turn) 0/10; another process stale 0/40; PG source + lake in one tx REFUSED by DuckDB; busy 2 writers 40 writes 22 retries 2.4-3.1 s wall/write 0 of 28596 differ. logs /var/tmp/duckf/lake*.txt. PG 55931 dir in /var/tmp/duckf/pgdir, CH 55951/55961(ports 55961 r1, 55971 r2) dir /var/tmp/duckf/ch
BUG found+fixed: first turns run wrote 6 adds in a row then undo; writes there invalid (turns_v1)
turns.txt (fixed), bytes.txt, lake2.txt, sizes.txt, safety.txt, lake*.txt in /var/tmp/duckf all done; next: copy to evidence, rewrite doc, tests, commit, stop PG+CH
committed 03129223b226e65be297a68065d0eb8ae1d6bf4d; servers stopped, /var/tmp/duckf removed
