# TK-392: an untokened read served a stalled index from a held cursor row

FROZEN 2026-12-28 (session 2026-12-26a): TK-392 closed; below, the plan as it stood

**ACTIVE-PLAN** (see `docs/README.md` §3). Row: `TK-392`. Labels: **RUN** (executed), **READ** (in the code),
**REASONED** (argued, not run). 2026-12-28, PostgreSQL 16 and SQLite, base `164a6da`.

## Cause

`Store` read the cursor's position and stall from the `IndexCursor` object its session held. A session
returns a held row with its old values. Another instance's stall therefore went unseen until the
session's next commit (`expire_on_commit=True`), rollback or `refresh()`.

## Before and after (RUN)

Another instance removes the grant, its `catch_up` fails, the reader holds the cursor row. Columns:
`sync` of the reader and `expire_on_commit`. Both settings of `expire_on_commit` gave the same cells,
and SQLite (no `BEGIN` before a write) and PostgreSQL gave the same table. `old` is a token the index
covers, `new` is the removal's token. "served" means the index answered that the grant is there.

| read | token | `sync=True` before | `sync=False` before | `sync=True` after | `sync=False` after |
|---|---|---|---|---|---|
| `check`, `check_many` | none | False | **True** | False | False |
| | old | False | served | False | served |
| | new | False | False | False | False |
| 4 lookups (`lookup`, `lookup_reverse`, both bitmap) | none | `IndexStalled` | **True** | `IndexStalled` | `IndexStalled` |
| | old | `IndexStalled` | served | `IndexStalled` | served |
| | new | `LookupNotFresh` | `LookupNotFresh` | `LookupNotFresh` | `LookupNotFresh` |
| `expand` | any | False | False | False | False |
| `index_stalled` | | **False** | **False** | True | True |
| `stall_error` | | **None** | **None** | the error | the error |
| `lag()` | | 1 | 1 | 1 | 1 |

"served" under `old` is the contract: a token at or below the cursor is reflected, stalled or not.

What TK-390 had closed: for `sync=True`, `check`, `check_many` and the lookups (the log question sends
them to the fallback, and the lookups then read the row again). Open there: `index_stalled` and
`stall_error`. For `sync=False` everything above in bold.

**0.1.3** (the PyPI wheel, RUN with the reproducer, both databases): the same fault. `index_stalled`
False and `check` True; after a commit correct only with `expire_on_commit=True`; correct after
`refresh()`. Its lookups were not run.

## Other reads through the identity map (READ)

| Site | What it reads | Verdict |
|---|---|---|
| the bitmap lookups' `watermark` | held `applied_log_id` | stale (RUN): fixed |
| `check`, `check_many`, lookups: `session.refresh(cursor)` retry | | discarded the caller's unsaved change of the row, flushed, and failed on a detached row: removed |
| `lag()` | column subquery; `self.cursor.id` | correct |
| `_record_stall`, `advance_index`, `rebuild_index` | `session.refresh` before use | correct (write paths) |
| `_catch_up`'s idle-stall clear | the row `advance_index` just refreshed | correct |
| `_reread` | `populate_existing` | correct |
| `ensure_cursor`, `build_index`'s exists check | `source_store_id` (never changes); a position in a message | harmless |
| `BitmapStore`, `_at_one_moment` | columns | correct |

## Decision

`Store._stored_cursor` selects the columns on the session's connection: no flush, no expiry, the
caller's object untouched. A `sync=True` store takes them from TK-390's statement; a `sync=False` store
sends one small select. Not `populate_existing`, which overwrites the held object.

* The session's own flushed or executed, uncommitted change of the row counts. An assignment to
  `store.cursor` that was never flushed no longer does (`tests/test_tk111_stall_aware_freshness.py` now
  flushes its two planted values).
* Cost: a `sync=False` read that found the row loaded paid nothing and now pays one statement. A read
  after a commit paid a reload, so a `sync=True` write followed by a check is one statement cheaper
  (`STATEMENTS` in `tests/test_tk347_interrupted_write.py`, 30/27 to 29/26, measured).
* No cursor row now reads as behind: `check` falls back, lookups raise `LookupNotFresh`.
* `tests/test_tk121_stall_recovery.py` asserted that a replica still sees the old stall before
  `refresh()`; it now sees the rebuild at once.

## Runs

All RUN, on the final source unless said. Module files: `tk111` (both), `tk121`, `tk165`, `tk172`, `tk315`,
`tk342`, `tk347`, `tk390`, `tk391`, `tk392`, `connectedstore*`.

* SQLite, those modules: `310 passed`.
* PostgreSQL (`ZANZIBAR_PG_REQUIRED=1`, the eight of them that reach a server): `241 passed, 4 skipped` (the four
  skips are older tests of SQLite-only snapshot behaviour). `tk392` again after its last edit: `19 passed`,
  19 on the server by `scripts/pg_leg.py`'s evidence.
* Red before (module against `164a6da`'s `_store.py`): 14 failed, 5 passed on each database. The planted
  faults are listed in the test module's docstring.
* The other test files that name `Store` (bitmap and postgres ones left out), SQLite: the first run was cut off
  by its time limit at about 90% with five failures, all `tests/test_tasktool.py` (it reads commit `4826a01`,
  which this shallow clone lacks); the rest, run again, `460 passed`.
* `claim_rot --generate` (no change), `doc_counts --generate` (`MIN_TESTS_ALL` 8457), `lint_gate.py`,
  `handoff_lint.py`: clean. `MIN_PG_ALL` / `MIN_PG_ON_SERVER` not touched.

Not run: the full gate, `verify.sh` phases, the other PostgreSQL tiles, `context-engine lint`.
