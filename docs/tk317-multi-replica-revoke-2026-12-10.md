# TK-317 / TK-160: multi-replica revoke test and the lock-discipline observer (2026-12-10)

FROZEN 2026-12-11 (session 2026-12-10a): TK-317, TK-160 closed; below, the plan as it stood

ACTIVE-PLAN (becomes FROZEN when TK-317 and TK-160 close). Provenance: every figure here is
first-hand READ from a run in session 2026-12-10a unless labelled otherwise.

## TK-317: the test

`tests/test_tk317_multi_replica_revoke.py::test_multi_replica_revoke_then_tokened_read_never_stale`
(seeds 1 and 2). Three threads, each with its own writer `Store` and a separate reader `Store`
(its own Session, the "replica"). Each thread owns subject `u<t>` and random-walks grants and
revokes of `editor` / `blocked` on it, and toggles the SHARED `public` wildcard so writers
contend. After every write the replica reads with `at_least=<that write's token>`: `editor` and
`blocked` must equal the thread's own truth (a revoke never reads as a stale ALLOW), and
`viewer` must be True with editor present, False with blocked and no editor. At the end every
replica, caught up to the highest token, must equal `tests/oracle.py::Oracle` over the final
tuples. SQLite retry: `OperationalError` / `IntegrityError` are retried as in
`tests/test_connectedstore_concurrency.py::_write_retry`. Instances are opened before the first
write (the constructor race is pinned by
`tests/test_postgres_ha.py::test_open_instance_races_a_concurrent_commit`).

### Sabotage (catch-up-under-lock removed), READ

Instrument: a throwaway pytest plugin (`.scratch/2026-12-10a/sab/nocatchup.py`, untracked) wraps
`TupleSource.add` / `remove` so `self.catch_up_evaluator` is a no-op for the duration of the
call, i.e. `source.py::TupleSource.add`'s `self._lock_source(); self.catch_up_evaluator()` loses
its second line. Control: the same command without the plugin is green.

    PYTHONPATH=<sab dir>;<src> pytest -p nocatchup tests/test_tk317_multi_replica_revoke.py -q -x
    FAILED ...[1]
    AssertionError: WatermarkGap("set engine watermark 1 -> 3 would skip committed log row 2
    for store 's': this session's read snapshot p... see it. Roll back to start a fresh snapshot,
    call refresh() (Store) or refresh_evaluator() (TupleSource), and retry.")
    1 failed in 109.68s   (rc=1)

Re-observed on the CURRENT module (verifier 2, 2026-12-10, both `catch_up_evaluator` calls inside
`TupleSource.add/remove` disabled): rc=1, 4 failed (every sync and lag leg), each
`WatermarkGap("set engine watermark 0 -> 2 would skip committed log row 1 ...` and one
`... 1 -> 3 would skip committed log row 2 ...`. The `-x` line above is the first-version run.

Note: the guard that goes red first is `source.py::TupleSource._advance_watermark`'s `WatermarkGap`
(defence in depth), not the stale-ALLOW assertion itself; with the catch-up removed the write
path refuses rather than answering stale.

### Sabotage (token check removed), READ, added in fix round 1

The first version (writers `sync=True`) stayed green with `Store._fresh_enough` replaced by
`return True` (rc=0, 2 passed): the sync leg never lags, so `at_least` decides nothing there.
Fix: a `lag` leg (writers `sync=False`; the replica calls `catch_up()` after each GRANT only, so
after a revoke its index still holds the grant). Clean: `4 passed` (rc=0, SQLite). Sabotage
`_fresh_enough` -> `return True` (restored, sha1 verified):

    pytest tests/test_tk317_multi_replica_revoke.py -q   -> rc=1, 2 failed, 2 passed
    AssertionError: AssertionError("(1, 1, 'editor', True, (1, 1, 'editor', 'revoke', 4))
    assert True is False

i.e. a stale ALLOW on a REVOKE step, the sync legs staying green (they guard the catch-up leg
above). An intermediate variant that caught up at random points failed first on a grant
(stale DENY), which is why the replica catches up after grants only.

### Runs

- SQLite, 2 seeds x {sync, lag} (4 tests, 2026-12-10, fix round 1): rc=0, `4 passed in 33.56s`.
- SQLite, earlier, 2 seeds: `pytest tests/test_tk317_multi_replica_revoke.py tests/test_postgres_ha.py -q` rc=0, `2 passed, 19 skipped` (the HA module skips without a DSN). Runtime about 16 s for the two seeds on an idle-ish machine (about 28 s earlier with 3 seeds at 14 steps; trimmed to 2 seeds x 10 steps).
- PostgreSQL, CURRENT module (4 tests incl. the lag leg; run first-hand by verifier 2 on 2026-12-10,
  `ZANZIBAR_PG_REQUIRED=1`, port 55432): `pytest tests/test_tk317_multi_replica_revoke.py -v` rc=0,
  `4 passed in 27.90s`; `tests/test_postgres_ha.py` rc=0, `19 passed in 32.64s`. With
  `Store._fresh_enough` forced to `return True`: `[1-lag]` failed with
  `AssertionError("(1, 1, 'editor', True, (1, 1, 'editor', 'revoke', 4))` / `assert True is False`,
  rc=1. (Not rerun by the fix-2 agent: it ran SQLite only; the PG numbers are the verifier's.)
- Test hygiene (fix round 2): the sessions are now closed in a `try/finally`, so a genuine failure
  on PG no longer leaves transactions open and sets off a `QueryCanceled` on the next test's
  `DROP SCHEMA public CASCADE`.
- PostgreSQL, superseded (first version, no lag leg) (`scripts/pg_local.sh start`, `ZANZIBAR_TEST_DSN`, `ZANZIBAR_PG_REQUIRED=1`):
  local cluster on port 55432 (`bash scripts/pg_local.sh start`, 2026-12-10): `pytest tests/test_tk317_multi_replica_revoke.py -q` rc=0, `2 passed in 16.18s`; the whole `tests/test_postgres_ha.py` rc=0, `19 passed in 32.30s`. Cluster stopped afterwards (`pg_local.sh stop` rc=0, 0 postgres processes).

## TK-160: lock-discipline observer made deterministic

`tests/test_postgres_ha.py::test_lock_discipline_keeps_log_commits_in_id_order`: the writers now
wait (`await_sample`, bounded 30 s) for the observer to take a new sample before the first write
and after every commit, so the observer samples at least once per commit (>= 25 samples) by
construction. The `>= 5` floor and the other non-vacuity asserts are untouched; no retry, no
flaky mark.

### Sabotage (observer scheduled late), READ

Instrument: both the HEAD version and the new version of the test, copied and given
`time.sleep(1.0)` at the top of `observer()` (observer first scheduled after 1 s), run on PG:

- HEAD test + late observer: `AssertionError: observer only sampled 0 times`, rc=1 (the original
  flake, forced).
- new test + late observer: rc=0 (the writers waited for it).
- new test + late observer + `await_sample` a no-op (verifier 2, 2026-12-10, copy in
  `.scratch/2026-12-10a/v2sab/`): rc=1, `AssertionError: observer only sampled 0 times` /
  `assert 0 >= 5`. This is the sabotage the test docstring cites; with `await_sample` left in
  place and the observer late: rc=0, `1 passed, 18 deselected in 14.16s`.

### Runs

20 consecutive solo runs on PG, `pytest tests/test_postgres_ha.py -q -k lock_discipline`, each `1 passed, 18 deselected` (4.5 to 16 s each), 20/20 green, 2026-12-10, on a heavily loaded machine. Then the full module on PG: `19 passed`.
