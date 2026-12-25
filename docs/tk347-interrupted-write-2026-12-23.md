# TK-347: an interrupted write must never be committed half done (2026-12-23)

> **ACTIVE-PLAN** (2026-12-23), live until `TK-347` closes, then FROZEN. Home row: `TK-347`.
> Corrections are appended, dated, directly below this line; the body is provenance.
>
> **Correction 2026-12-25 (READ).** Two statements about `BitmapEngine` below are out of date: the census row "`BitmapEngine`
> writers (unreleased)", and "`BitmapEngine` (a prototype, not in the wheel) has no mark; its fingerprint check stands".
> - `BitmapEngine` no longer writes; it only reads (`b110c43`). `store/bitmap.py::BitmapStore` writes, and owns the
>   transaction: `add_tuple`, `remove_tuple`, `catch_up` and `rebuild` commit through `_interrupt.py::commit_owned`, so an
>   interrupt rolls back first, as in `Store`. `build_bitmap_view` does the same.
> - The view's own writers (`bitmapengine/storage.py::BitmapView`) carry the interrupt mark since `416f773`, so a caller who
>   drives the view himself cannot commit a half either.
> - No read or write compares a fingerprint any more. `BitmapStore.verify` compares the view with the tuples on request.
> - Both ship in the 0.1.4 wheel.

Labels: **READ** = first-hand reading of the code; **RUN** = first-hand run; **REASONED** = an
argument, not checked by a run. Paths are under `src/zanzibar/`. The census was written before
the first edit.

## The defect (RUN, `docs/evidence/tk347-interrupted-write-2026-12-23/norollback.py`)

A sync `Store` write cut off by `KeyboardInterrupt` inside `DeltaProcessor.run_cascade` leaves
its rows flushed in the session's open transaction. The next `Store` call commits them, with an
index that is only half updated: the blocked user is ALLOWED, live and after a reopen. RUN the
same day on the PyPI releases 0.1.0, 0.1.1 and 0.1.2: the same output.

## Census: who stages rows, and what catches (first-hand READ of `src/zanzibar` at 5884cdb)

Every place that ends a transaction catches `Exception` only, so an interrupt
(`KeyboardInterrupt`, `SystemExit`, `asyncio.CancelledError`, a signal handler's own
`BaseException`) skips the rollback.

| Place | Owns the commit | On `Exception` | On an interrupt (before) |
|---|---|---|---|
| `store/_store.py::Store.__init__` | yes | rollback | half bootstrap stays staged |
| `store/_store.py::Store.adopt` | yes, through `build_index` | rollback | schema row (and more) stays staged |
| `store/_store.py::Store._write` | yes | rollback + evaluator, three arms | tuple, log row and part of the index stay staged; a second one inside an arm leaves the evaluator unrepaired |
| `store/_store.py::Store._catch_up` | yes, per batch | rollback + `_record_stall` | part of a batch stays staged |
| `store/_store.py::Store._record_stall` | yes | rollback + note | the stall row stays staged |
| `store/_store.py::Store.refresh` | rollback only | nothing | evaluator and watermark can be from two moments |
| `store/build.py::build_index`, `::rebuild_index` | yes | rollback | an emptied or part-built index stays staged |
| `store/source.py::TupleSource.add`, `.remove` | caller | nothing | tuple without its log row, or the reverse |
| `setengine/engine.py::SetEngine.add_tuple`, `.remove_tuple` | caller | nothing | one row, but memory can be half changed |
| `graphindex/core.py::ReachabilityIndex` writers | caller | nothing | part of a closure update |
| `graphindex/wildcard.py::WildcardIndex` writers | caller | nothing | the same; `cascade_mark.py` refuses the commit only on boolean schemas |
| `graphindex/processor.py::DeltaProcessor` writers | caller | nothing | a part of the derived relations |
| `graphindex/bulk_build.py::bulk_build`, `graphindex/outbox.py::prune_outbox` | caller | nothing | part of a load; one statement |
| `store/apply.py::advance_index`, `::ensure_cursor`, `store/schema_io.py::save_schema`, `::ensure_schema`, `::open_graph_index` | caller | nothing | part of a batch; one row each |
| `bitmapengine/engine.py::BitmapEngine` writers (unreleased) | caller | nothing | the tuple without its bitmap rows |

State outside the database that an interrupt can tear:

- `SetEngine`: the containers of `engine.py::_STATE_ATTRS` (membership, refcounts, flow graph),
  changed step by step by `_apply_add`, `_apply_remove`, `_ensure_flow_graph`, `rebuild`; and the
  `write_journal.py` hook, which an interrupt inside `session.rollback()` can skip.
- `TupleSource.evaluator_watermark`, against the engine it describes.
- Scoped switches put back in a `finally`, which a SECOND signal can skip:
  `ReachabilityIndex._node_cache`, `._outbox_buffer`, `.fanout_cap_suspended`,
  `WildcardIndex.processor_writes`, `._residue_cache`, `DeltaProcessor._stored_cache`.
- SQLAlchemy's own `SessionTransaction`: cut off between the driver's COMMIT and its bookkeeping
  it is `COMMITTED`, and `rollback()` then raises (READ of `SessionTransaction.commit`, 2.1.10).

## Decision (PROVISIONAL, an agent's call)

**A mark, not a handler.** `except BaseException: rollback` alone leaves the hole open for a second
signal. `_interrupt.py` marks the session BEFORE the first staged row and unmarks it after the
last; while the mark stands, `before_commit` refuses. The dangerous state is therefore the one that
needs no code to run.

- Our transaction (`run_owned`: `Store`, `Store.adopt`, `build_index`, `rebuild_index`): roll back
  at once; if that is cut off, the next call does it. `Store` keeps the mark in `_unfinished` until
  the commit or the rollback AND its own bookkeeping are done, and `_settle`, the first line of every
  public method, finishes the job: `_recover` rolls back what is still open, then reads the set
  engine and the cursor back from the database. That also answers whether an interrupted commit landed.
- The caller's transaction (`run_marked`, through `own_autoflush`, whose population is census-tested
  by `tests/test_tk342_autoflush_off.py`): never rolled back by us. The commit and further writes
  raise `InterruptedWrite` until the caller rolls back.
- `SetEngine` memory: `_changing` is set for the length of each change. Found set, or with a journal
  whose transaction is over (`write_journal.py::missed_the_end`), the state is dropped and the
  engine refuses (`SetEngineStateLost`).

Rejected: doing the recovery inside the interrupt (an O(store) rebuild during Ctrl-C, and still
interruptible); blocking signals (main thread only, and `CancelledError` is not a signal); a rollback
of the caller's transaction by us (it can hold their rows).

Found while building it, all RUN:

- An interrupt inside a flush can come out as SQLAlchemy's own `ResourceClosedError`, an ordinary
  `Exception`. `_hidden_interrupt` raises the interrupt it replaced.
- An interrupt between the driver's COMMIT and SQLAlchemy's bookkeeping leaves a session on which
  `rollback()` raises; `abandon` then closes it, and `_recover` selects the cursor row again.
- SQLite keeps the write lock of a connection closed in the middle of a statement until its cursor
  is freed, and that sits in a reference cycle of the traceback: "database is locked" for up to
  80 s in 0.1.3 too. `settle` collects garbage, only after an interrupt.

## What is not covered

- A commit sent on the `Connection`, or an outer transaction (`TK-346`).
- A standalone `SetEngine` after an interrupt inside the caller's own `session.commit()` that came
  after the database committed: `session.rollback()` reports a rollback, and the engine believes it
  until it is rebuilt. A `TupleSource` reads the write back from the log. Pinned.
- The per-batch caches of the graph index classes after a SECOND interrupt, for someone who drives
  the classes by hand. A `Store` resets them. REASONED.
- `BitmapEngine` (a prototype, not in the wheel) has no mark; its fingerprint check stands. READ.
- On SQLite, another connection can see "database is locked" until the cut-off statement is freed.
- Speed: no extra SQL (72 statements on SQLite, 70 on PostgreSQL, before and after). The time per
  write was within the noise of one small run; it was not benchmarked.

## Evidence

RUN 2026-12-23. `tests/test_tk347_interrupted_write.py` (47 tests) holds the mutants' literal output in
its docstring; 28 mutants, all red.

- SQLite, complete product (`ZANZIBAR_TK347_FULL=1`, 45 of the 47 tests, same `src/`): 19,060
  interrupted runs (13,663 at a SQL / flush / transaction boundary, 5,397 at a line of ours), all
  green. One sync write has about 215 boundaries.
- SQLite and PostgreSQL 16.16, the gate's product (every boundary, follow-ups in turn): green. The
  whole `verify.sh pg` phase: 488 passed, 4 skipped, 15 minutes with one other suite beside it; the
  CI job's limit is 30.
