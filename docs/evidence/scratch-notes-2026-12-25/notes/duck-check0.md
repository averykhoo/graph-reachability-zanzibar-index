duck-check0, commit e71a271. FAIL on one major finding (DuckLake left out); numbers reproduce.
RUN sizes own loader: today SQLite 62.2/62.8/63.6 B/pair, PG 123.2 (300i); DuckDB 4.58/4.32/4.30; ClickHouse 0.61-0.62 (team), prototype load 2,876,569 B; sqlite set rows 27.9-28.3
RUN interleaved 5x, 1000i CPU s: team join sqlite .077 duck .372 pg .465 ch .867; issue .145/.429/.307/1.187; level .070/.289/.145/.562
RUN own histories 7 (4 databases) and Jira open-u40 49 writes, scoped-100i 5 writes: 0 differ; oracle 500 checks equal
RUN duck lock same; 25 + 15 kills 0 bad; CH 14 kills 0 bad; replicas 30/30 stale at once, 0/30 after 100 ms, 0/30 quorum 2; cut-off replica old rows no error
RUN DuckLake with PG catalog, 2 writer processes, 40 two-table tx, 0 torn, 20 ms, 2.63 B/pair
RUN today team join 300i: 229,169 stmts 44.3 CPU s
