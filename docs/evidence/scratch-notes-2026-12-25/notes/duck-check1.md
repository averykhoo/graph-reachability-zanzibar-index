duck-check1, commit 03129223. PASS, minors only.
RUN: sizes identical; 1000i churn duckdb 25.7 MB settled/3,932,163 pairs (6.5 B); turns 5 rounds same picture; 4 own Jira histories x50 writes (duckdb, sqlite, lake, ch) 0 differ both directions
RUN: kills duckdb 31, lake 40, ch 15: 0 wrong; race 10/10 unguarded, 0/10 guarded; replicas 40/40, 3/40 at 20 ms, 0/40 at 100 ms
READ: pg_lake README claims heap+Iceberg writes in one transaction; doc does not name it
