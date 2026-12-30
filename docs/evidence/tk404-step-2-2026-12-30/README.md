# TK-404 step 2: a change counter in place of the newest log row

FROZEN 2026-12-30: evidence for commits `d7dbb7a` (build) and `a223ec9` (fix round), on base `eaccd81`.
Not edited afterwards.

`IndexStore`'s table has `change_seq`. The statement that takes the store's lock steps it, and a lookup of
several statements compares it (`graphindex/wildcard.py::WildcardIndex._position`). REPORTED is from the
builder or the independent verifier; RUN was run by the coordinator on the tree that was merged.

## The verifier, on `d7dbb7a` (REPORTED): merge after fixes

- Fuzz (`fuzz.py`: another connection commits between any two statements of a read; the answer must equal the
  oracle's before or after): 0 bad in about 9,900 queries, both databases, sync and async, log kept and
  deleted. With the step removed: 8 torn of 721 on SQLite, 6 of 518 on PostgreSQL.
- Four concurrent writers on PostgreSQL (`two_writers.py`): no error, no wrong answer. No new deadlock.
- 22 calls traced on SQLite (`trace.py`): the same statements and the same lock refusals as the base.
- Cost on PostgreSQL (`cost.py`, 5,000 small writes): 4,682 B of WAL a write against 4,528 B; every update of
  the row was HOT. An old open snapshot keeps the dead versions (256 kB for 5,000).
- Found, and fixed in `a223ec9`: `session.merge(IndexStore(...))` set the counter back (13 torn of 718); a direct
  `bulk_build` did not step it; SQLite with foreign keys on made a missing store; `one_state` failed at
  REPEATABLE READ on PostgreSQL.
- Documented, not closed: a raw `SAVEPOINT` rolled back around the first write, then another write; a reader
  that shares the writer's connection.

## After the fixes

- REPORTED: the same fuzz, log deleted, 0 bad (SQLite 3,840 queries, PostgreSQL 1,240, `session.merge` before each
  commit among them). Statements of a small write and of a lookup are unchanged.
- RUN, `tests/test_tk404_change_seq.py` with one fix taken out at a time; the full tree passes on both:

| taken out | SQLite | PostgreSQL |
|---|---|---|
| the column is not mapped | 4 failed | 2 failed |
| `bulk_build` takes the lock | 2 failed | 2 failed |
| the row is made only without foreign keys | 2 failed | not run |
| `one_state` takes no lock on one snapshot | not run | 4 failed |
