FROZEN 2026-12-25 (session 2026-12-23a): raw figures and scripts, not kept up to date.

Scripts and raw figures of `docs/tk349-seam-in-src-2026-12-25.md`. They ran from a scratch directory; `$S` is that directory,
`$S/base` a checkout of 706bcea, `$S/wtseam` the branch.

- `eq.py FIRST N OUT`, run in each tree, then `cmp.py A B`: random schemas and histories, one line a write with digests of all rows,
  the ordered outbox and the oracle's differences. Environment: `BOUND`, `CAP`, `PATHS`, `PARANOIA`, `DSN`; needs `PYTHONHASHSEED=0`.
- `again.py FIRST N OUT`, the same for batches in which tuples go and come back, through `WildcardIndex` or `Store` (`MODE`). It needs
  `eq.py` beside it and `tk332-check-2026-12-23` one folder up.
- `bench_store.py now WORLD DB REPS`: the nine writes through the steps of `advance_index`. Its worlds and its clock are
  `docs/evidence/tk349-fastest-glue-2026-12-25/bench.py` of branch `wt/fastglue`. `load.py` copies a world into PostgreSQL.
- `alt.sh OUT ROUNDS`: both trees in the order before, after, after, before. `results.jsonl` is what it wrote, `table.py` the tables.
- `mut.py`: one rule at a time taken out of a copy of the package, the overlay tests run on it.
- `lim.py BOUND N`: statements, pairs read, waiting and held for six large edges. `lockleft.py`: after which interrupts SQLite
  stays locked until the garbage is collected.
- `large_group.py BOUND`: a group that opens 300 documents loses its person through `Store`, and below it several cascades from one old
  watermark in one transaction. `equal-postgresql.txt`: what `cmp.py` said for the three PostgreSQL runs.
