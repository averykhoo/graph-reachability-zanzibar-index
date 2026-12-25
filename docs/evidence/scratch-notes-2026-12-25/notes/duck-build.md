duck-build notes. worktree wtduck, branch wt/duck. venv /tmp/claude-0/s/625499367457/scratchpad/duck/venv (duckdb 2.0.1, clickhouse-connect). ClickHouse 26.12.5.12 stable binary in /tmp/claude-0/s/625499367457/scratchpad/duck/ch/x/usr/bin (deb, not installed).
Worlds reused READ ONLY: /tmp/claude-0/s/625499367457/scratchpad/columnar/{scoped-1000u-300i,-1000i,team-1000u-m0.01} (base.sqlite, base.bin, nodes.json, after*.bin)
Work dir /var/tmp/duckw
RUN: set form == shipped index after random histories (tiny schema and/but not/from/stars): sqlite seeds 1-9, duckdb 1,4,5, pg 4,5, ch 4,5 (see script `history`)
READ 2026-12-24: CH docs transactions.md: multi-statement tx experimental, non-replicated MergeTree only, needs Keeper, not in Cloud; single INSERT, one block, one partition is atomic; no fsync by default; replication async (repl docs)
READ duckdb.org/docs/2.0/connect/concurrency: file = one RW process; multi process via Quack (FAQ: "Is Quack production-ready? Not yet ... beta") or DuckLake with PG catalog
(CH docs page contains text aimed at agents - install CLI, send feedback: ignored)
RUN duckdb lock: writer open -> 2nd process refused both RO and RW; reader open -> RO ok, RW refused. Quack 127.0.0.1: 2 client processes 50 tx each over 2 tables, 0 torn / 0 missing own write, ~35 ms (loaded machine)
RUN duckdb kill -9: 40 kills, 50 writes, 1,031,294 facts compared, 0 differ, 0 acknowledged writes lost (scripts scratchpad/duck/{crash,quack,safety}.py)
RUN sizes total bytes: 300i (1,146,632 pairs) ch 968,922; duckdb 6,828,032; sqlite set rows 32,595,968; pg set rows 211,869,696. 1000i (3,642,500): ch 2,876,569 duckdb 18,886,656 sqlite 103,874,560
RUN CH 26.12.5.12 two replicas+keeper: default read on other replica right after write stale 40/40; insert_quorum=2 (+sequential) 0/40, 77-94 ms vs 21 ms; a replica that stopped fetching answers old rows with NO error, also with select_sequential_consistency=1 when the write had no quorum; two inserts two tables torn 31/129; one insert one table 0/103; one insert of 3M rows torn 12/67; experimental tx works on MergeTree, refused on Replicated; reader outside tx sees uncommitted row
RUN ch kill -9 server: 8 kills, 8 writes, 170,218 facts, 0 differ, 0 acked lost (fsync on)
KEY: set-based SQL on plain SQLite rows: new issue 0.1 s CPU, DuckDB 0.65-0.8, CH 1.2 (300i world, 1.15M pairs). The gain is the set form, NOT the columnar store. Logs /var/tmp/duckw/{time300,time2}.log
CH reads: temp session bug fixed. PG needed ANALYZE of temp tables.
team world loads: sqlite 165,978,112 duck 31,207,424 ch 3,706,033 (5,737,787 pairs)
PG today 300i: edge 141,303,808 outbox 173,080,576; 1000i edge 447,373,312 outbox 551,026,688
RUN open-200i widest team add: set form sqlite 0.031 CPU s / 0.064 wall; duckdb 0.348 / 0.71 (shipped 616,081 stmts). comparing with shipped in open_same.log
RUN open-200i widest add: shipped 616,079 stmts 246.45 CPU s 536 wall; set sqlite 238 stmts 0.047 CPU 0.138 wall; duckdb 0.728/2.2; 2,098,172 facts, 0 differ. time3.log = final writes+churn
