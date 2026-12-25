# bench-recheck (RUN 2026-12-25 on 9fab993)
- all 7 earlier findings closed by my own runs (autovacuum, pid namespace, killed backends, lookups people count, report).
- Meter vs rusage and /proc stat in the same stretch: equal to 1% (roaring, PG). SQLite throughput and CPU agree with my own clients.
- doc commands at f=0.001: rc 0 / 3 as said. 33 tests on both databases.
- minors: throughput check list is kind by kind; repeats cut by the time box unsaid; WAL disk unwatched silently for a non-root user.
