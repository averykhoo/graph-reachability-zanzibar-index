# TK-403 steps 1 and 2: verification and measurement

FROZEN 2026-12-30: evidence for commits `c8cd2d0` and `1f40011`, compared with their base `7ca35e7`.

- `verifier-notes.md` and the scripts beside it: the independent verifier's differential (random schemas and writes,
  savepoints, cuts at each statement, retries) on SQLite and PostgreSQL. Verdict: merge, no difference found.
- `measure.log`: the builder's before and after on the 0.2 sites, SQLite, one unprofiled run each.
- One open gap, LOW: `tests/test_tk403_bulk_steps.py` alone does not catch a node created for every change;
  `tests/test_tk349_blocks.py::test_the_small_worlds` does.

The verifier's totals (from its report, REPORTED, not re-run by the coordinator), base against new, 0 differences in all:

| run | SQLite seeds / steps | PostgreSQL 16 seeds / steps |
|---|---|---|
| general (of these 87 and 16 seeds were schemas the compiler refused) | 450 / 3001 | 90 / 609 |
| object wildcards, wildcard usersets | 150 / 1203 | 30 / 249 |
| crossable shapes | 120 / 997 | 20 / 170 |
| writes cut before the k-th statement, then retried | 1,599 cuts | 849 cuts |
