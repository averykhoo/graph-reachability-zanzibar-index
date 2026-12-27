# TK-389: the `residue` paranoia tier checks what the write touched

> **ACTIVE-PLAN**, 2026-12-27, row TK-389. Freeze when it closes.

Labels: **RUN** (executed), **READ** (code read), **REASONED**.

## What changed (READ)

`graphindex/invariants.py::ParanoiaGuard.before_commit` at level `residue` runs
`graphindex/residuecheck.py::check_residue_touched` instead of `check_residue_hygiene`, which read every
residue, every node and (set form) every row of the two set tables at every commit. What it looks at is
collected on the guard (`invariants.py::Touched`) from the overlay's send hooks and from flushes of ORM
objects. A bulk load passes those hooks, so its commit (a build, `rebuild_index`) reads the whole store as
before. `full`, `fixpoint` and a call by hand are unchanged. Both pair forms.

It reads: the residue rows of the objects written; of objects the reverse index says record a node that was
deleted, or a userset that became implicit; the `residue_ref` rows of those objects (rows form); and in the
set form the stored bit of every `(subject or star shape, object)` recorded before or after, and every bit
the writer was to change.

## What the tier no longer catches at commit (REASONED; the pinned ones RUN)

1. **Damage stored before the transaction, in rows it does not touch**: a dead id in another object's
   residue (the `ZT-P0-1` shape, found after the fact), a residue on a missing node, an empty residue row,
   an implicit userset recorded, a star of a shape the schema does not declare, an id in both `neg` and
   `upos`, `residue_ref` rows that disagree with an untouched residue or have none, and in the set form any
   wrong bit, empty row or undecodable body under a key the write did not read, or rows kept for a node
   deleted earlier.
2. **Changes past the library's write path**: SQL by hand, a restore, another process writing with checks
   off. The same clauses as 1.
3. **Set form: a wrong bit of a subject or shape that the write neither recorded nor was to change**, even
   on an object it rewrote. The check is by key, not by scanning a row's bits.
4. **Writes made in the transaction before the guard was installed** on the session.

So the tier now says "this write broke nothing it touched", not "the store is sound". The second needs
`check_residue_hygiene(session, store_id)` or `full`, on a copy or in a quiet hour. `CLAUDE.md` § Operational
knobs calls `residue` "the runtime detector for the `ZT-P0-1` escalation class": it still detects it on the
write that causes it, no longer on a later unrelated write. That sentence is the owner's to change.

## The dead id of TK-382 (RUN)

With the defect put back (`residuesets._not_foreign` keeping only live ids), the scoped check refuses the
catch-up: `residue sets: rows are kept for the deleted nodes [4]`
(`tests/test_tk389_scoped_residue_check.py::test_a_cascade_that_leaves_a_dead_id_behind_is_refused`, and the
census probes `p3`/`p5` with the forcing plugin).

## Full Jira (RUN 2026-12-27, shared machine, load about 5, one run)

`docs/evidence/tk389-scoped-residue-check-2026-12-27/measure.py` on a converted copy of TK-367's
`jira.sets`. Time and statements of the tier's check at commit, then of the whole write.

| write | check at commit | the whole write |
| --- | --- | --- |
| new issue, its `project` link | 30 ms, 11 statements | 0.90 s, 91 |
| new issue, reporter and assignee (each) | 2 ms, 4 | 0.05 s, 39 to 49 |
| taking the three back (each) | 4 to 10 ms, 9 to 13 | 0.03 to 1.1 s |
| one person added to one project group (26 members) | 453 ms, 49 | 40 s, 3194 |
| and taken out again | 341 ms, 49 | 34 s, 3429 |
| that group put on a project | 63 ms, 21 | 3.2 s, 265 |

The whole check took about 170 s per commit on the same store (the independent check of TK-382).

## Tests

`tests/test_tk389_scoped_residue_check.py`. In `tests/test_tk382_ref_sets.py`, seven planted faults stay at
`residue` with a write that touches the damaged object; all sixteen are refused by `full` and by hand.

## Run (RUN 2026-12-27)

On SQLite, the modules that name the tier, the residues or paranoia, and those of TK-356 and TK-366 to TK-386 that
were touched: all pass. On PostgreSQL: `test_tk389`, `tk382`, `tk371`, `tk170`, `tk339`, `tk370`. Sabotage runs are in
the test docstrings. The counts block of `formal/FINAL_REVIEW.md` was not regenerated here.
