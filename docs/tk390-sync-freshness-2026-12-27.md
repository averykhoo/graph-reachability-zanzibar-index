# TK-390: a sync read must not answer from an index behind its log

FROZEN 2026-12-28 (session 2026-12-26a): TK-390 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-27, row TK-390. Freeze when it closes.

Labels: **RUN** (executed, literal numbers), **READ** (first-hand in the code), **REASONED** (argued, not run).
4 cores shared with other agents; load average 5 to 6.5 during every timing below.

## The fault (RUN)

`store/_store.py::Store._fresh_enough` answered "fresh" on a `sync=True` store unless the cursor had a stall or
was under the token. A writer that appends to the log and leaves this index alone was not seen: a revoke still
allowed, a grant was not seen. `check`, `check_many`, `lookup` (all filters), `lookup_reverse` and both bitmap
lookups were affected. `expand` was not (it always catches the set engine up).

## The design (READ)

- `::_AT_LOG_HEAD` / `::Store._at_log_head`: one statement, asked of the database, run on the session's connection
  so nothing of the caller's is flushed. True when the first log row after `(source, cursor)` in `(store_id, id)`
  order is not this source's. No cursor row reads as behind.
- `::Store._fresh_enough` asks it first when `sync`. `check` / `check_many` then fall back through
  `::Store._catch_up_for_fallback`, which on a sync store catches the set engine up whatever the token says.
- `::Store._require_index_freshness` raises `LookupNotFresh`, or `IndexStalled` when the index is also stalled.
- A `sync=False` store asks nothing: its untokened reads are bounded-stale by contract.
- Needs no new table or column, so it can go into 0.1.4 (REASONED; not applied to a 0.1.4 tree).

## What is guaranteed at READ COMMITTED (REASONED; order pinned by RUN)

The question comes before the index read. Every committed state of an index is a prefix of its log (log ids
commit in id order per store). So when the question says "at the head", the state read afterwards is the log at
some moment between the question and the read. A write committed in between, and not applied, is not seen: the
answer is that of a moment during the call. Asked after the read, a catch-up landing between the two would vouch
for an older read. A read made of several statements beside a concurrent applier is TK-318 / TK-380, unchanged.
Under an open transaction that pins a snapshot (SQLite with a `BEGIN` listener) question and read see the same
snapshot, the caller's.

## The statement (RUN, PostgreSQL 16, 500,000 log rows of several stores)

The obvious form, `NOT EXISTS (... store_id = c.source_store_id AND id > c.applied_log_id)`, is planned on the
primary key with `store_id` as a filter: for a store whose last write is older than 200,000 rows of another store
it walked all of them, 40 ms. The row comparison `(store_id, id) > (source, cursor) ORDER BY store_id, id LIMIT 1`
is an index-only seek on `ix_zanzibar_tuple_log_store_id_id`: 0.02 to 0.07 ms in every case tried.

SQLite does the opposite: for a row comparison it seeks the store alone and walks the store's whole log (33 us with
one row, 14 ms with 200,000: verifier, RUN). `graphindex/core.py::rows_past` picks the form by database; on SQLite
the plain one, about 55 us at every size up to 200,000 rows (RUN twice).

## A write of this session's that is rolled back (RUN, verifier)

The fallback tails uncommitted rows of a bare `TupleSource` on the same session. After a rollback they stayed in the set
engine: a false ALLOW at the next fallback, and a retried write taken for a duplicate, a lost block included.
`store/source.py::TupleSource._drop_undone_tail` looks the newest tailed row up once the transaction or savepoint has
changed, and rebuilds if it is gone. A listener that reads during the store's own write is answered from the engine as is.

**The reader's pass over that guard (2026-12-28, RUN, SQLite default and `BEGIN` listener, PostgreSQL).** No wrong
answer with one noted row in: several foreign rows of which some committed; nested savepoints; a released savepoint
whose outer transaction rolls back; an id reissued by the same or another writer (`created_at` differs); another
writer's commit after a rollback; own and foreign rows mixed; two sources on one session; a session closed and
reused; `sync=False` and `sync=True`; a store write failing after admission. `add` / `remove` look before their
duplicate and revoke decisions (through `catch_up_evaluator`, under the source lock). A lookup from a listener in
the middle of a store write raises `LookupNotFresh`; `check` and `expand` answer. Committed writes of others never
cost a rebuild; each rollback of tailed rows costs one. A rebuild on SQLite, loaded machine: 11 ms at 1,000
tuples, 218 ms at 10,000, 1.8 s at 100,000.

One hole was left and is closed: a `TupleSource` opened in the middle of the other writer's transaction read the
row in its first load, which nothing noted. `source.py::TupleSource._watch_newest` notes it after every full load.

**A bare check that found no transaction open leaves none open (2026-12-28, RUN).** The lookup above first left a
bare source's session in a transaction: `with session.begin():` then raised `InvalidRequestError`, and on SQLite WAL
with a `BEGIN` listener a later write after another writer's commit gave `database is locked` (second reader, RUN).
`source.py::TupleSource._no_transaction_left` begins the transaction itself and CLOSES it. Why close: a commit would
run the caller's commit listeners, a rollback its rollback listeners. Nothing of the caller's can be lost: adding,
changing or deleting an object begins a session transaction (RUN, SQLAlchemy 2.1), so "no transaction" means
nothing is pending, and with a transaction open the check ends nothing.
**A tokened check is left as it was before TK-390:** it leaves its transaction open, and a caller pins a snapshot with
it (`tests/test_tk315_check_many.py::test_check_many_stale_read_on_a_pinned_snapshot_both_surfaces`, red when tokened
checks closed theirs). Where ending the transaction would reach further than what the check began, it is left open:
- A shared connection (`StaticPool`, and `SingletonThreadPool`, the in-memory SQLite default) that is busy: closing
  rolled back another session's flushed row. Asked of the bind of the log table, through its engine, so a session
  bound to a `Connection` is covered (third reader).
- `join_transaction_mode='control_fully'` on a `Connection` in a transaction: the close rolled the caller's back
  (third reader).
A session bound to a `Connection` inside the caller's transaction also keeps the note: what the session committed can
still be rolled back (a ghost row, RUN). The lookup names the log table, so a session with a bind per table reads the
right database; before, `TupleSource()` raised "no such table" there (third reader). `Store` does not support a
bind per table, on 141d64a either (RUN: `WriteLockUnsafe`).

**Known leftovers (RUN, not fixed).**
- SQLite gives a rolled-back id out again. If two or more noted rows are rolled back and the newest is then written
  again with the same id, content AND `created_at`, an earlier differing row stays in memory. Reproduced only with
  `created_at` frozen by hand (second reader).
- `source.engine.rebuild()` called directly in the middle of another writer's transaction reads its row and nothing
  notes it; after the rollback a ban added again is lost. `refresh_evaluator()` is the documented call, and notes it.
- A shared connection AND a `BEGIN` listener AND a second session mid-write: a check that owes a lookup is refused
  (`OperationalError`, "cannot start a transaction within a transaction"), and the refusal also ROLLS BACK the other
  session's write, whose `commit()` then reports success. A tokened check did that before TK-390; a bare check is
  new in doing it (it answered from memory). Not reachable from the documented setups (third reader).
- A pool of one connection, already lent out: a bare check that owes a lookup gets `TimeoutError`.
- An own write of a bare `TupleSource`, committed into an outer `Connection` transaction that is then rolled back,
  still answers ALLOW. As before TK-390.
- Two sessions on ONE shared connection (`StaticPool`; REASONED also for `create_engine("sqlite://")` in one thread):
  A reads B's uncommitted grant through a tokened check or `refresh_evaluator()`, B rolls back, and A's bare check
  says ALLOW until A's own transaction ends (`_drop_undone_tail` returns early). Before TK-390 it never healed.

**The fallback does not newly flush the caller's pending rows (RUN, 181dc74 against this tree).** `check`, tokened
`check` and `expand`, sync and async, behind and not: each flushed a pending object before the change and does now.

## Released 0.1.3 (RUN, a clone of tag v0.1.3 = 6560444)

It has the fault through `expand` and through the fallback of a `sync=False` store: after the rollback a grant never
committed reads as allowed and granting it again stores nothing; a ban added again returns a token and stores
nothing; a removal made again raises `AdmissionRejected` and the grant stays. A fresh `Store` confirms each. The
CHANGELOG says so.

## Cost (RUN, medians; a store of 600 tuples beside another of 600 log rows)

Statements on a current index: direct `check` 2 to 3, derived `check` 3 to 4, filtered `lookup` 1 to 2.
The same store object, blocks of 50 reads alternating with the question stubbed out:

| read | SQLite, without to with | PostgreSQL, without to with |
| --- | --- | --- |
| direct `check` | 320 to 424 us | 1327 to 1765 us |
| derived `check` | 1201 to 1557 us | 1895 to 2460 us |
| filtered `lookup` | 1441 to 1605 us | 4619 to 4965 us |

The statement alone, called 2000 times on PostgreSQL: 154 to 171 us (`select 1` on the same connection: 60 us).
A second run at load 5, after the TK-356 merge: SQLite +104, +109 and +123 us (304, 998 and 809 us without);
PostgreSQL +242, +300 and +266 us (1117, 1581 and 4003 us without). So on a loaded machine the question costs about
0.1 ms a read on SQLite and 0.25 ms on PostgreSQL: +7% to +34% on these small reads.

**Folding it into a statement `check` already makes: not done.** The first statement of a check is the node
lookup in `graphindex/`, behind the overlay seam, in files TK-380 is changing. It is not a small change.

## What changed for callers, and in existing tests (RUN)

A default (`sync=True`) reader beside a `sync=False` writer used to serve the index as it was. It now falls back
or refuses, and a read-only process of this shape that needs lookups must open with `sync=False`. Four tests
expected the old answers and were changed, none of them a golden or oracle result:

- `tests/test_connectedstore_concurrency.py`, two readers now opened `sync=False` (they pin the async contract).
- `tests/test_tk123_pypi_page.py::test_sync_is_per_instance_and_a_reopen_does_not_apply_the_backlog`, and the same
  claim in `userdocs/how-to/async-tokens.md`: now the fresh answer and `LookupNotFresh`.
- `tests/test_tk347_interrupted_write.py`: the reopened store takes the live store's `sync`, and `STATEMENTS`
  rises by one on each database.

## Not covered

- A write from a session listener in the middle of the source's own write: SQLAlchemy refuses its flush, and the
  mid-write flag is cleared early (REASONED).
- Writes that skip the log (a standalone `SetEngine` on the store's id) are invisible to this question.
- `result_keys` / `excluded_keys` translate ids of a result already obtained and do not ask.
- Direct use of `WildcardIndex` / `open_graph_index`, without a `Store`, does not ask.
- A published release reading its own index after a new writer: nothing here reaches it (TK-372, section 2.3).
- Timings on an unloaded machine, and on a large store, were not taken.
