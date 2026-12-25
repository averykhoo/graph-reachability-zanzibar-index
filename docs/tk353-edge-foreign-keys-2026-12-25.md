# The edge table's foreign keys on PostgreSQL (row 353, step 1 of the fastest-glue plan)

> **ACTIVE-PLAN**, session 2026-12-23a, freeze at the merge. Row 353 is on the main branch and not on this one, so its
> id is written as a bare number here, in `src/`, in `tests/` and in the evidence (the id form fails
> `scripts/handoff_lint.py` on this branch); restore it at the merge.
> Labels: **RUN** (executed for this note, 2026-12-25), **READ**, **REASONED**. Corrections go on top, dated.
> Plan: `docs/tk349-fastest-glue-plan-2026-12-25.md` on branch `wt/fastglue`, section 4, step 1.
> Scripts and one log: `docs/evidence/tk353-edge-foreign-keys-2026-12-25/`.

## What changed

`src/zanzibar/graphindex/models.py`: the two foreign keys of `Edge` to `Node` are on `(store_id, subject_id)` and
`(store_id, object_id)`, named `zanzibar_edge_store_subject_fkey` and `zanzibar_edge_store_object_fkey`. They point at the new
unique index `ix_zanzibar_node_store_id_id`, which replaces `ix_zanzibar_node_store_id`. No row, answer or statement of the
library changes. A unique index was taken, not a unique constraint: the server accepts either as the target of a key, and an index
has `IF NOT EXISTS`, which makes the upgrade shorter.

Why it is fast: when a node is deleted the server asks, once per key, "does an edge still name it?". With `store_id` in the key the
question is served by `zanzibar_edge_unique_constraint` and `ix_zanzibar_edge_store_object`, which exist anyway. On `subject_id`
alone nothing serves it.

## Before and after (RUN)

PostgreSQL 16, `fsync=off`, 1,000 people, one code (this branch) on two copies of one database, the old keys and the upgraded ones, in
turn; medians of 5 (300 issues) and 3 (1,000 issues) rounds. CPU is client plus server. Four other agents used the machine, so
**wall times and small differences are noise**; the rows were equal after every step.

| write | 300 issues: CPU ms (server) | wall ms | 1,000 issues: CPU ms (server) | wall ms |
|---|---|---|---|---|
| new issue | 842 (299) to 830 (259) | 1,313 to 1,469 | 830 (275) to 626 (226) | 1,555 to 1,034 |
| **new issue removed** | **2,145 (1,513) to 583 (185)** | 3,384 to 917 | **4,360 (3,947) to 508 (154)** | 8,920 to 523 |
| level change | 250 (56) to 141 (36) | 279 to 229 | 495 (323) to 170 (46) | 960 to 306 |
| **level change undone** | **804 (607) to 182 (55)** | 1,137 to 256 | **2,268 (2,058) to 158 (51)** | 4,490 to 286 |

Alone, server CPU, 1,000 issues, 3,642,500 edges, three runs each: 21 nodes deleted 3,308 to 4,185 ms, now 1.0 to 1.3 ms. 4,000 edges
inserted, keys checked: 51 to 55 ms, now 57 to 69 ms. Indexes of the two tables: 229.8 to 230.3 MB.

## Does an existing 0.1.x database keep working without the upgrade? Yes (RUN)

The 0.1.0 and 0.1.3 wheels were taken from PyPI, a store was made with each on SQLite and on PostgreSQL, and this branch then opened it and
wrote to it (`old_store.sh`, `old_store.txt`):

- Nothing refuses or misreads the old keys. `src/zanzibar/store/schema_io.py` looks at two things only: whether each table exists
  (`missing_tables`) and, on SQLite, `AUTOINCREMENT` on `zanzibar_node` (`refuse_reusable_node_ids`) (READ). No other code asks the database for keys or indexes (READ, grep `inspect(`, `has_table`, `sqlite_master`).
- `create_all` on such a database adds the missing tables and leaves the two old ones alone, on both databases.
- ⚠ Not from this step: such a database must run `create_all` once, because this branch has two tables more
  (`zanzibar_index_entity`, `zanzibar_index_generation`). Until then `Store` raises `TablesNotCreated`, which says so.
- After the upgrade the tables are identical to fresh ones (`pg_dump -s`, `diff` empty, both versions), and the old
  wheels still open, write and answer on them. So going back is possible.

Pinned on both databases by `tests/test_tk353_edge_foreign_keys.py::test_a_database_with_the_0_1_keys_keeps_working_without_the_upgrade`.

## The upgrade step

**The exact SQL is in `userdocs/how-to/postgresql.md`, "Speed up removals on a database made by an earlier version"**, its one home;
`tests/test_postgres_ha.py::test_tk353_the_upgrade_step_of_the_docs` reads it from that page and runs it. In short:

- **How long:** 0.40 s for 1,146,632 edges, 1.10 s for 3,642,500 (RUN, data in memory, `fsync=off`). In proportion for more; slower when the
  table must come from disk (REASONED).
- **What it locks:** `zanzibar_edge` and `zanzibar_node`, `ACCESS EXCLUSIVE`, for that whole time, taken first. Dropping a key needs that lock anyway,
  and taking it first means no lock is raised halfway, which is where two sessions deadlock (REASONED).
- **A `Store` that has only read holds it up**: its session stays in a transaction (RUN,
  `test_tk353_the_upgrade_step_changes_nothing_when_a_store_is_in_use`). It gives up after 10 s, all undone. So: stop every process first.
- **Safe to repeat:** the second run changes nothing (RUN, 0.00 s).
- **Skipped:** same answers, slow removals. Nothing else.
- The old keys are found by shape, not by name, so a database whose metadata had a naming convention is covered (REASONED).
- SQLite cannot alter a key and needs nothing: with its default (`foreign_keys` off) it never looks. A fresh SQLite file has the new keys.

## Locks: does anybody wait who did not wait before? No (RUN)

`tests/test_postgres_ha.py::test_tk353_the_new_keys_make_nobody_wait_who_did_not_wait_before` holds each of nine steps open (edge inserted in either store, node
deleted, node count changed, edge changed, edge deleted, read, the store row's write lock in either store) and tries each of the nine from a second
connection. The same 18 of 81 pairs wait with both forms. No reader waits. No write of one store waits for another store.

- Inserting an edge takes `FOR KEY SHARE` on its two nodes and on its store row, as before; the key only finds the row by another index.
- A changed `reference_count` does not touch a key column, so it still does not conflict with that lock. It would if the count were
  ever put in a unique index: that is the test's sabotage.
- Two writers of one store never meet on these rows: the store row's lock is taken first
  (`src/zanzibar/graphindex/core.py::take_row_write_lock`) (READ).
- A removal holds that store lock for far less time, so the next writer waits less.

## New by this step

An edge can no longer name a node of another store: the database refuses it (on SQLite with `foreign_keys` ON). The library never wrote one.
One test did, on purpose:
`tests/test_tk158_cheap_refusal.py::test_region_counts_are_scoped_to_the_store` now drops the keys first on a server.
If the upgrade ever fails with a foreign key violation, the index was damaged; `rebuild_index` repairs it.

## Tests (RUN)

`tests/` on SQLite in 8 parts and `formal/conformance` (344 and 947) green; the PostgreSQL leg green. The first full run had three causes of red,
each fixed and its module run again whole: the two body pins below, the test above, and a comment in `models.py` with a word that the census of
`tests/test_tk342_autoflush_off.py` looks for. Each new test's break is quoted in its docstring.

`old_store.sh` and `measure.py` read `upgrade.sql`: that is the SQL block of the user page, saved to a file.

## At the merge

`formal/verify.sh` floors: `MIN_TESTS_ALL` may rise by 5 (`tests/test_tk353_edge_foreign_keys.py`); the `pg` leg gains those 5 and 5 in `tests/test_postgres_ha.py`. The counts block of
`formal/FINAL_REVIEW.md` must be regenerated. No golden and no Lean
definition changes. The body pins of `Node` and `Edge` in `formal/correspondence_anchor_pin.txt` were regenerated after re-reading their row of
`formal/CORRESPONDENCE.md` (section 3): it speaks of the nodes, the edges and how they are keyed, which stay as they were (READ).
The user page says "versions up to 0.1.3"; if 0.1.4 is released without this change, that must become 0.1.4.
