FROZEN 2026-12-28 (session 2026-12-26a): TK-380, TK-387 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-27, rows TK-380 and TK-387. Freeze when they close.

# A read of the graph index answers from one moment, or refuses

**Correction 2026-12-28 (fix round after the independent check).** "Refused after `LOOKUP_TRIES`" below now holds only
where writers cannot be held off: after `TRIES_BEFORE_LOCK` (3) discarded tries one read is made under
`core.one_state`. See "The fix round" at the end; where the two differ, that section is right.

Labels: **RUN** (executed, literal output), **READ** (first-hand in the code), **REASONED** (argued, not run).

## The fault (READ)

PostgreSQL at `READ COMMITTED` gives every statement its own snapshot (SQLite outside a write transaction too). A check
read the node ids, then the pairs, then the residue. A rebuild renumbers every node, so a later statement asked about ids
that were gone: an exclusion was not found (wrong ALLOW), or nothing was (wrong DENY). An ordinary write could do a smaller
version: a subject with no node at the first statement was created AND banned before the residue was read, so it passed the
`user:*` grant that came with the ban. No moment allowed it (RUN, `tests/test_tk380_rebuild_span.py`).

## Design (READ)

- **A check is one statement** (`graphindex/checkreads.py`): the ids are scalar subqueries of the statement that reads the
  pairs and the residue. Plain and derived relations, both pair forms, `ReachabilityIndex.check_reachable` too. No build
  number, no column, no table: every existing database is read as before.
- **A person's lookup is one statement**: unfiltered `lookup` now takes the statement the filtered one already took
  (`wildcard.py::WildcardIndex._lookup_matching` with no kind).
- **Every read of several statements is compared and made again** (`::WildcardIndex._at_one_moment`): `lookup_reverse`,
  every lookup of a userset subject, and the one check that evaluates a plan (a userset the self-relation can move). The
  position is (newest outbox id, generation, and for a `Store` its cursor). After `LOOKUP_TRIES` (10) it raises
  `StaleLookupIds`. Nothing is returned unverified.
- **Bitmaps**: a person's grants are one statement. The numbering must be of the generation read before them
  (`::WildcardIndex._forward_ordinals`, `::WildcardIndex._of_one_build`); a node gone between, or a new generation, reads
  again and then refuses (before: the third try left the names out, silently).
- RUN: the strikes found this in the first form of the design too: `lookup_reverse_bitmap` of a person, one statement on
  pairs, then numbers the names by a later one; a rebuild with a revocation between gave `ValueError: excluded name 'al'
  has no id`, or a name of the old build listed in `unmapped`.
- A group's lookup of one type takes a statement for each relation (`::WildcardIndex._self_lookup`); the check of TK-382
  saw it torn by ordinary writes (1 in about 2,000 reads). It is under `_at_one_moment`; struck in the tests.

### Why not a build number carried by the existing statements

It covers rebuilds only: the ordinary-write fault above needs the statements to be one, or compared. It needs every
statement of the derived path to carry it. One statement needs neither, and is fewer round trips.
**Ids never reused** is not missing: a `Store` refuses a SQLite database whose node table has no `AUTOINCREMENT`
(`TablesOutdated`, RUN). It does not help by itself: an id that is never reused still goes missing.

## Guarantees under ordinary writes (REASONED, pinned by the tests)

| read | answer |
|---|---|
| check (all but the plan evaluation), person's `lookup` and filtered `lookup` | one statement: one moment, never refused |
| person's bitmaps, library integers | the grants of one moment; refused if a rebuild, or (forward) the end of a granted object's node, lands before the numbering, 3 times |
| `lookup_reverse`, userset lookups and bitmaps, plan-evaluating check | one moment, or `StaleLookupIds` after 10 tries |

Cost of the last row: under writes that never pause, a slow `lookup_reverse` or userset lookup is refused where it
returned a possibly mixed answer before. That is the trade.

## The work branch merged in (RUN, 2026-12-28)

`18e50b5` merges the work branch at `181dc74` (TK-356 group reads). The statement counts below were taken again on the
merged tree and did not change. A `check` after a write, inside the caller's transaction, is one statement too, so
`tests/test_tk347_interrupted_write.py::STATEMENTS` went down by two on both databases. Race again on the merged tree,
machine loaded: 6322 checks on rows and 8363 on sets, no wrong ALLOW, no wrong DENY. Red and not from this change:
`tests/test_tk365_pairstore.py::test_the_moved_tests_read_the_pairs_through_the_reader` (`test_tk382_ref_sets` is not in
`_MOVED`).

## Time of one check (RUN, 2026-12-28, PostgreSQL 16 on this host, about 2,000 extra tuples, machine loaded)

| check | before (b16f0f8) | after |
|---|---|---|
| plain, rows / sets | 1.21 / 1.31 ms | 0.55 / 0.59 ms |
| derived, rows / sets | 4.49 / 2.47 ms | 0.64 / 0.55 ms |

## Statements per read (RUN, 2026-12-27, the schema of the new test module, edge rows; pair sets within one)

| read | before (b16f0f8) | after |
|---|---|---|
| check of a person or `*`, plain | 2 | 1 |
| check of a person, derived | 3 to 5 | 1 |
| check of a userset, stored answer; `check_reachable` | 1 to 3 | 1 |
| person's `lookup` | 4 to 5 | 1 |
| person's filtered or one-type `lookup` | 1 | 1 |
| userset `lookup`, filtered or one-type | 5, 3 | 5, 3 |
| person's `lookup_bitmap` | 2 | 3 |
| userset `lookup_bitmap` | 6 | 5 |
| `lookup_reverse` | 5 to 9 | 7 to 9 |
| `lookup_reverse_bitmap` of persons | 2 (sets: 2 to 4) | 3 (sets: 3 to 5) |
| `lookup_reverse_bitmap` of groups | 8 to 13 | 9 to 12 |

## Race (RUN, `docs/evidence/rebuild-race-2026-12-26/race.py <form> 60`, PostgreSQL 16, READ COMMITTED, machine loaded)

Rebuilds and writes (of a tuple no checked answer depends on) run beside four readers, groups among the subjects. One run each.

| run | form | checks | wrong ALLOW | wrong DENY: check, lookup, reverse, reverse by name |
|---|---|---|---|---|
| before (b16f0f8) | rows | 3429 | 1 | 28, 12, 41, 4 |
| after | rows | 3639 | 0 | 0 |
| guard off (`RACE_OFF=1`) | rows | 4234 | 1 | 20, 39, 63, 7 |
| before | sets | 3980 | 0 | 14, 5, 18, 0 |
| after | sets | 3904 | 0 | 0 |
| guard off | sets | 3869 | 1 | 10, 24, 42, 1 |
| after | flip (form changes each rebuild) | 3152 | 0 | 0 |

The after runs counted loud refusals: `result_keys` over ids a later rebuild took (19 to 34 per run; the caller's second
call), and the by-name reads under `lookup_bitmap` refusing for the same reason (6 to 13). No run hit the refusal after
`LOOKUP_TRIES`. The race does not call the library-integer bitmaps.

## Sabotage (RUN)

Listed with the literal output in the docstring of `tests/test_tk380_rebuild_span.py`.

## Not covered

- `Store.result_keys` / `excluded_keys` / `WildcardIndex.filter_result` are later calls by the caller: an id whose node is
  gone raises `StaleLookupIds`.
- Low-level `ReachabilityIndex.lookup_reachable` / `lookup_reverse` take ids from an earlier statement of the caller.
- The deterministic strikes commit once per read attempt; commits during every attempt are pinned only as the refusal.
- A read inside the caller's own `REPEATABLE`-like transaction is not a case: a `Store` refuses that level.

## The fix round (2026-12-28)

The independent check found no wrong answer, and refusals under steady writes: a 48 ms group lookup was refused 20 of 20
times at the highest write rate (its run, not repeated here).

- **After 3 discarded tries, one read that cannot be torn** (`graphindex/core.py::one_state`, READ). PostgreSQL:
  `SAVEPOINT`, the store row `FOR SHARE`, the read, `ROLLBACK TO` (only that gives the lock back; `RELEASE` keeps it),
  `RELEASE`. Plain statements on the connection, under `no_autoflush`: `session.begin_nested()` flushes the caller's
  pending objects, and a flush inside would be rolled back while the session took the row for stored (RUN, sabotage).
  Writers take the same row `FOR UPDATE` after the source row, and a reader takes only the store row, so no new lock order.
  A caller that already holds the lock keeps it. SQLite: the savepoint alone is one state.
- **SQLite, probed (RUN, Python 3.13.18).** Two reads with a commit between them, outside and inside a savepoint: in
  rollback-journal mode without a `BEGIN` listener the plain pair sees the commit and the pair in the savepoint does not
  (the writer gets `database is locked`); in WAL the writer commits and the pair in the savepoint still reads one state;
  with a `BEGIN` listener both are one state already.
- **Where the lock cannot be had** (SQLSTATE 42501 no `UPDATE` privilege, 25006 hot standby or read-only transaction,
  55P03 `lock_timeout`; autocommit, not tried at all) the ten tries remain and `StaleLookupIds` says why. Another error,
  a deadlock included, is raised as it is.
- **`Store.check` / `check_many` answer from the set engine** when the index refuses for this
  (`setengine/engine.py::_KeptMoving`).
- **`Store` no longer wraps its bitmap lookups itself**: `WildcardIndex.lookup_bitmap` / `lookup_reverse_bitmap` wrap
  every case of several statements (RUN: removing either of theirs turns the caller's-ids reads red).
- **`Store`'s cursor stays in the position.** An outbox row is written for every change of who reaches what; a write that
  only adds a second path writes none. The cursor moves for it, and comparing it saves arguing that no read can see such
  a write (RUN, `test_a_write_with_no_outbox_row_moves_a_stores_position`).
- **A subject's node is asked by name**, `name IN (name, '*')`: without it SQLite walked every node of the subject's type
  (the plan pin in `tests/test_tk380_rebuild_span.py`).

Starvation (REASONED, not run): a shared row lock can keep a `FOR UPDATE` waiting while new readers keep taking it. A
reader takes it only after three discards, and discards stop while the writers wait, so new readers stop asking.

### Refusals before and after (RUN, 2026-12-28, PostgreSQL 16, READ COMMITTED, machine loaded)

`Store.lookup` of a group (`member`, one group, unfiltered) while one other process writes a tuple it does not depend on,
60 s a case, one run each, `before` = 4ca7514. The "25 ms" and "50 ms" groups take about that long with no writes on an
idle machine (25 and 40 ms at 1 write/s, load 1.6); other agents' load rose during the runs and was not the same for the
two versions, so compare the refusals, not the times.

| case | writes | before: refused | before: median / mean | after: refused | after: median / mean |
|---|---|---|---|---|---|
| 25 ms | 20/s | 0 of 1153 | 44 / 41 ms (load 2.6) | 0 of 815 | 48 / 62 ms (load 6.6) |
| 50 ms | 20/s | 13 of 320 (4%) | 129 / 178 ms (load 4.2) | 0 of 273 | 208 / 208 ms (load 6.9) |
| 25 ms | maximum | 28 of 381 (7%) | 99 / 146 ms (load 6.1) | 0 of 454 | 106 / 121 ms (load 7.2) |
| 50 ms | maximum | 79 of 135 (59%) | 427 / 432 ms (load 6.6) | 0 of 218 | 278 / 263 ms (load 6.5) |

The writer at its maximum, over both cases of a run: 29.8 commits/s before, 22.8 after (the second run was also under more
load, so the two causes are not separated). At 20/s it held 20.0 in both.

### TK-390 merged in (2026-12-28)

`Store` now asks the database whether the index is at the log head before it reads the index. It asks before the first
attempt; repeats and the locked read come after, and the index only moves forward, so the answer finally given is of a
state at least as fresh as that question (REASONED). `check` and `check_many` ask once when the answer is yes: the first
form of the merge asked twice (RUN, `tests/test_tk347_interrupted_write.py`: 29 statements on SQLite, 28 after).
The question is one statement more on every `Store` read than the table of statement counts below says.

### The fallback of a refused read (2026-12-28, independent check of f285bad)

A stale ALLOW: an async store asked with a token skipped the set engine's catch-up when the engine already covered the
token, although the index, refused for moving writers, had applied a later revoke. `_catch_up_for_fallback` now catches
up whenever the index was fresh enough but unreadable (RUN, `tests/test_tk387_writers_held_off.py`).

Not covered: the lock on a hot standby was not run (read-only transactions stand in for it, same SQLSTATE).
