# bench-fix notes (2026-12-25), worktree wtbench, branch wt/bench, base 5847319
- Plan: benchmarks/server_cpu.py (stdlib; own process per Meter, looks at the server's children every 50 ms) names ended processes; what ends unseen is 'ended', apart from serving.
- Meter raises Unreadable -> the cell stops before the seed. Data dir + pg_wal watched. Client reports pids at its end. Lookup counter of its own. Report: mean, first pass.
- RUN autovacuum repro (1.5M rows, select 1, 3x25 s, busy machine): serving 0.080/0.070/0.081 ms per op; autovacuum 0.169 and 0.118 s apart; ended <= 0.013 s. Watch: ~1.5% of a core, snapshot costs the client 0.017 ms.
- RUN parallel workers: 20 ms ones half unseen -> shown as "ended".
- done: 87633e8 + 9fab993703afeabdf93faef3a3a1be4ad09226c4; PG stopped, deleted
