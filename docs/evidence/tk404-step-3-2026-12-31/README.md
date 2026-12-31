# TK-404 step 3: the graph index's change log is removed

FROZEN 2026-12-31: evidence for commit `dfb60fd` (build) and the fix round committed with this file, on base
`339ef32`. Not edited afterwards. The optional-log build that was made first is kept as `5afef35`.

The log table is gone (DEC-50). On a schema with boolean relations a write call hands the pairs it changed to
the cascade's memory (`graphindex/overlay.py::Overlay._feed` into `graphindex/unheard.py`), dropped with the
transaction. The full paranoia tier compares what the writes changed with what the cascade was told
(`graphindex/invariants.py::check_changes_reported`). BUILDER is measured by the agent that built it, VERIFIER
by the independent verifier. The coordinator measured none of it.

## The verifier, on `dfb60fd` (VERIFIER): merge after fixes

- No missed change and no wrong answer in about 3.3 million oracle checks.
- 15 savepoint shapes, each with no fault, a lost flip back and a lost new flip, on both databases and both
  trees: the faults were caught in all 30. At `dfb60fd` and not at the base, four shapes refused a good
  commit: `close()` of a savepoint, `close()` after a cascade, a raw `SAVEPOINT`, and a
  `Connection.begin_nested` rollback.
- Its fuzz's red controls (a flip fed wrong, back or late; sync, async and bare) all went red.

## The fix round (BUILDER)

- A savepoint is settled when it ends: released keeps its reports; rolled back or closed takes them back. The
  two `close()` shapes pass now and failed before the fix.
- The two shapes below the Session still refuse a good commit. `ParanoiaGuard`'s docstring says to use
  `Session.begin_nested`.
- The guard's `after_soft_rollback` hook is deleted (the verifier's patch narrowed it): with it off, all 47
  tests of its modules passed, and the end of the savepoint or of the root transaction settles every case.
- `test_the_residue_tier_records_no_flip` ran a plain schema, where no write reports at any tier. It uses a
  boolean one: with reports collected at `residue` it now fails, and the plain one still passed.
- I10 is out of the docstrings and the docstring test, which failed first without that.

## Small writes (BUILDER, at `dfb60fd`)

Fan 1, 60 writes, 3 repeats. Statements and median milliseconds, `339ef32` to `dfb60fd`.

| write | SQLite statements | SQLite ms | PostgreSQL statements | PostgreSQL ms |
|---|---|---|---|---|
| plain grant | 27 to 25 | 12.10 to 9.80 | 27 to 25 | 28.04 to 20.98 |
| plain revoke | 30 to 28 | 10.97 to 10.03 | 30 to 28 | 31.18 to 22.70 |
| boolean grant | 31 to 30 | 13.67 to 11.83 | 31 to 30 | 33.22 to 26.39 |
| boolean revoke | 37 to 36 | 13.24 to 12.18 | 37 to 36 | 34.01 to 31.17 |

At a fan of 500, boolean: SQLite grant 246 to 156 ms, revoke 261 to 178 ms; PostgreSQL grant 407 to 396 ms,
revoke 446 to 445 ms. The machine was not idle by design; read the times as rough.

## Deleted tests (BUILDER): 126 ids went, 86 came

| went | ids | because, or where the guard is now |
|---|---|---|
| outbox retention | 6 | nothing to retain |
| outbox snapshot | 23 | build markers and old readers; 3 guards moved to `test_tk404_changes_reported.py` |
| `test_outbox.py`: rows, cursors, old verifier | part | row format; replaced by `test_changes_stream.py` |
| `prune_outbox` arguments (TK-179) | 13 | the function is gone |
| delta columns and I10 | part | no table, no clause |
| plain-schema pairs, `verify_all` and pure variants (TK-339) | part | a plain schema reports nothing |
| old index and pair reader following the log (TK-372) | 4 | the reader is gone |
| the pruning guide page, `test_the_outbox_drain` (TK-400), one TK-365 case | part | the thing tested is gone |

The TK-365 case (a broken `pairstore.iter_pairs` dropping a closure pair) was caught only by the old whole
verifier: a fault of the reader, not of what is stored.

## Guards (BUILDER)

| was | is |
|---|---|
| `verify_outbox_deltas` (TK-339, TK-371, TK-349 edge batches) | `check_changes_reported`, pinned by `test_tk339_*` and `test_tk404_changes_reported.py` |
| `test_outbox.py` | `test_changes_stream.py` |
| outbox snapshot: a build passes the full tier, the guard after a rebuild, a cascade after a build | `test_tk404_changes_reported.py` |
| replica tests (TK-79, I14 crossing middles) | `test_tk79_changes_replica.py`, the same windows |
| tests that read the log rows | `tests/changes.py` records what reaches the cascade |

The closure search of TK-405 is deleted: over the 33 planted faults of `test_tk371`, the verdicts at
`residue`, `full` and `fixpoint` were the same with it on and off. Planted faults on derived schemas were
caught at least as often as at the base (a lost feed: 30 of 30, base 0 of 30 at `full`). A skipped chunk
border and a missing give-back are still missed by the full tier, as at the base. A plain schema's faults of
this kind are not caught, since nothing there depends on a report.

Each guard taken out fails tests (after the fix round, `test_tk404_changes_reported.py` with
`test_tk339_paranoia_worklist.py`, SQLite):

| taken out | failed |
|---|---|
| the check is never called | 10 |
| an unreported pair is accepted | 8 |
| the last report's direction is not compared | 2 |
| reports kept past the transaction | 9 |
| touched pairs kept past the transaction | 29 |
| a rolled back or closed savepoint keeps its reports | 5 |
| a savepoint forgets every direction | 1 |
| a release is taken for a rollback | 1 |
| no `note_built` | 1 |
| no forgetting at a build in one step | 1 |
| no report is collected | 28 |

## Checks (BUILDER)

- At `dfb60fd`: all of `tests/` on SQLite, 8552 passed; red only `test_tasktool.py` (5, red before) and
  `test_tk394` (no SQLite test). The PostgreSQL 16 leg, 88 modules: 3068 passed, 4 skipped. Conformance
  without the Lean binary: 558 passed, 739 skipped. Fuzz clean on both databases.
- Fix round, touched modules (with `test_tk122*`, `test_tk123*`, `test_claim_rot_gate`, `test_tk343_pg_phase`):
  639 passed on SQLite; on PostgreSQL the 7 of them that the leg runs, 315 passed. The five lints exit 0. The
  whole suite was not run again.
- Floors by collection: `MIN_TESTS_ALL` 8597 to 8559, `MIN_PG_ALL` 3084 to 3074, `MIN_PG_ON_SERVER` 2472 to
  2463 against `339ef32`; conformance unchanged.

## Recheck of the fix round (VERIFIER)

The recheck found one more shape at `dfb60fd`: a savepoint whose own commit fails in its flush and is then
closed let lost reports through at `full` and `fixpoint`. The base caught it, and the fix round catches it. 30
transaction shapes with planted faults, both tiers, both databases: none got through at the fix round.

## Not checked

- Nobody ran the Lean build or conformance against the Lean binary (739 conformance tests skip without it),
  the gate tiles as CI runs them, the multi-seed `fuzz.yml`, or a full-size benchmark.
- The verifier did not run the whole suite or the whole PostgreSQL leg. On `dfb60fd` it ran 78 changed and
  neighbouring modules on SQLite (2801 passed, 27 skipped for want of the Lean binary) and the 34 of them that
  use the server on PostgreSQL 16 (1273 passed). On the fix round it ran only the touched test modules and its
  own savepoint scripts.
- It did not test several writers at once on PostgreSQL, did not build the userdocs site or check its links,
  and did not re-measure `MIN_PG_ON_SERVER`.
- A savepoint opened below the Session (a raw `SAVEPOINT`, `Connection.begin_nested`) can still make the full
  tier refuse a good commit.
- The full tier has an older false refusal, also at `339ef32`: `keeps rows for dead node ids`, when a savepoint
  opens or is released between a write and its cascade (TK-408). It is not fixed here.
- `formal/probes/tk77` still passes a position to `run_cascade` and was not run.
