# TK-390: a sync read must not answer from an index behind its log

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

## Cost (RUN, medians; a store of 600 tuples beside another of 600 log rows)

Statements on a current index: direct `check` 2 to 3, derived `check` 3 to 4, filtered `lookup` 1 to 2.
The same store object, blocks of 50 reads alternating with the question stubbed out:

| read | SQLite, without to with | PostgreSQL, without to with |
| --- | --- | --- |
| direct `check` | 320 to 424 us | 1327 to 1765 us |
| derived `check` | 1201 to 1557 us | 1895 to 2460 us |
| filtered `lookup` | 1441 to 1605 us | 4619 to 4965 us |

The statement alone, called 2000 times on PostgreSQL: 154 to 171 us (`select 1` on the same connection: 60 us).
The load makes the table's differences larger and noisy; treat them as an upper bound of roughly +10% to +35%.

**Folding it into a statement `check` already makes: not done.** The first statement of a check is the node
lookup in `graphindex/`, behind the overlay seam, in files TK-380 is changing. It is not a small change.

## Not covered

- A bare `TupleSource` on the SAME session as the store, with an uncommitted write: a fallback tails that row
  into the set engine, and a rollback does not take it out (`store/source.py::TupleSource.catch_up_evaluator`
  states this limit; `expand` already had it). Call `refresh()` after such a rollback.
- Writes that skip the log (a standalone `SetEngine` on the store's id) are invisible to this question.
- `result_keys` / `excluded_keys` translate ids of a result already obtained and do not ask.
- Direct use of `WildcardIndex` / `open_graph_index`, without a `Store`, does not ask.
- A published release reading its own index after a new writer: nothing here reaches it (TK-372, section 2.3).
- Timings on an unloaded machine, and on a large store, were not taken.
