# TK-389: the `residue` paranoia tier checks what the write touched

FROZEN 2026-12-28 (session 2026-12-26a): TK-389 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-27, row TK-389. Freeze when it closes.

**2026-12-28, the independent check (verdict: fix) and what was changed.**

- RUN. A replayed build or rebuild (`bulk=False`) was checked scoped, though its deletes pass no write hook; a
  rebuild that lost one delete committed. A set store's check asked only about what the writer SAID it wrote, so
  a row that came out otherwise, a wrong family, or bits of other objects moved in a written row passed. Both are
  fixed: the stored recordings of a written object are looked at under its own family, and no bit of a written
  set row may move outside the writer's mask (`residuecheck.py::_others_unmoved`). The guard keeps, until the
  commit, each written set row's mask and earlier bodies (at most about 0.5 KB each); a bulk build notes none,
  and a build or rebuild, replayed ones included, notes nothing at all (`build.py::_whole_check_due`).
- RUN. `build_index`, `rebuild_index` and `Store.adopt` make one whole residue check before their commit when the
  level (`paranoia=` where the call has it, else `ZANZIBAR_PARANOIA`) is `residue` or higher, with or without a
  `Store` on the session; with a guard there, the guard's own commit makes it. Before, a script with no `Store`
  committed a faulty bulk build unchecked, and the old tier then refused every later write; the scoped one none.
- RUN, found while attacking the patch (random worlds with savepoints, two stores): two FALSE refusals, both
  there since `fea3f89`, both set form. SQLite gives the ids of a rolled back savepoint out again, to any store:
  (a) an id this store had deleted, held by another store at the commit, was called dead; (b) a key or object a
  taken-back write had noted, another store's by the commit, was compared with this store's rows. Now an id is
  dead only if no node has it, and another store's ids are not judged.
- **Not fixed (the checker's findings 4 and 5):**
  4. A faulty writer that changes rows it never names (another object's `residue` or `residue_ref` row, set rows
     under other keys) passes: the check reads only what the transaction named.
  5. A writer that misreads the stored residue it is changing passes where the check's note comes from the same
     read.
  `full` sees both where the stored rows then disagree. RUN: a writer that misreads its own record
  (`Overlay.read_records` losing one `neg` id) stores a consistent wrong residue, which `full` passes (16 fired, 0 refused, 1 wrong answer) and `fixpoint` refuses (8).
- RUN, the second check, 2026-12-28. A build with no guard ran the residue clauses but not I14, which a guard
  runs after a bulk load: a rebuild that lost a crossing middle's bridge was refused with a `Store` on the
  session and committed without one. Fixed (`build.py::_check_built`). Two of the misreads of finding 5 now
  are refused: a stale star bit (M28b; every declared shape is looked up for a written object) and a stored
  row taken for new (M28c; `Overlay._note_residues` compares its two reads). The table below is the run on the
  final code.

Labels: **RUN** (executed), **READ** (code read), **REASONED**.

## What changed (READ)

`graphindex/invariants.py::ParanoiaGuard.before_commit` at level `residue` runs
`graphindex/residuecheck.py::check_residue_touched` instead of `check_residue_hygiene`, which read every
residue, every node and (set form) every row of the two set tables at every commit. What it looks at is
collected on the guard (`invariants.py::Touched`) from the overlay's send hooks and from flushes of ORM
objects. A build or `rebuild_index` reads the whole store as before (above). `full`, `fixpoint` and a call by hand are unchanged. Both pair forms.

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
   on an object it rewrote. A bit that MOVED in a row it wrote is refused (`_others_unmoved`); one
   that was wrong before is not.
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

## What the whole check refuses and the scoped one passes (RUN 2026-12-28, final code, after the second check)

The independent check's injector (`scratchpad` scripts `vtier/`, not kept in the tree): 49 writer faults, both
forms where they apply, 8 random worlds each, both checks at the same commit, 4,977 firings. Run again in full on
the merged tree with the fixes of the second check: 49 faults, 75 fault and form runs, no crash or other error. Every commit that the
whole check refused and the scoped one passed is in this table; the other faults were refused by both, by the
scoped one too, or by neither. "Commits" are counts of commits.

| writer fault | form | refused by both | only by the whole check | only by the scoped one | why it passes |
| --- | --- | --- | --- | --- | --- |
| M13 refs drop a neighbours row | rows | 6 | 19 | 0 | 4: another object's ref row |
| M14b deletes a neighbours residue | rows | 6 | 14 | 0 | 4: another object's residue row |
| M14b deletes a neighbours residue | sets | 7 | 21 | 0 | 4: another object's residue row |
| M16 update writes to a neighbour | rows | 18 | 2 | 0 | 4: another object's residue row |
| M24 deletes too many keys | sets | 10 | 7 | 0 | 4: set rows under other keys |
| M28 stored neg misread | sets | 1 | 2 | 1 | 5: stored residue misread |
| M29 family wrong | sets | 31 | 2 | 5 | wrong family for the writer's own keys: what it should have cleared is not named |
| M37 implicit on the row of another node | rows | 17 | 23 | 0 | 4: other node rows set implicit |
| M37 implicit on the row of another node | sets | 17 | 23 | 0 | 4: other node rows set implicit |
| M38 node row deleted unseen | rows | 1 | 6 | 0 | 4: a node row deleted past the writer |
| M38 node row deleted unseen | sets | 1 | 6 | 0 | 4: a node row deleted past the writer |

Two faults left the table with those fixes. M28b (a stored star misread): all 8 commits the whole check refused are
now refused by both. M28c (a stored residue not found): 41 commits are refused while the write is being sent, before
either check runs, and no commit is refused by the whole check alone (it was 21).

A misread lost `neg` id is seen by `fixpoint` only, not by `full`. RUN on the final code (`Overlay.read_records`
losing one `neg` id, set form, 6 worlds of 60 writes, 1,728 oracle queries), literal output:

```
residue sets {'q': 1728, 'fired': 16, 'WRONG DENY': 1}
full sets {'q': 1728, 'fired': 16, 'WRONG DENY': 1}
fixpoint sets {'q': 1728, 'fired': 21, 'refused': 8}
residue sets {'q': 1728}                                   # control: the fault switched off
```

Healthy worlds on the final code, both checks at each commit, with savepoints (released and taken back), two stores
and batched catch-up: 100 worlds on SQLite (33,247 checks) and 10 on PostgreSQL (3,228), no refusal.

Cost of looking up every declared star shape (RUN 2026-12-28, the full Jira sample in the set form, 2 declared star
shapes, `measure.py` with the line on and off, two runs each on a loaded machine): a new issue's project link and its
removal ask for 8 more star rows in 1 more statement (14 to 15, 16 to 17); the other writes of a new issue and a
group on a project keep the same statement count (that one already asked for 12 rows). The times of the two versions
overlap (project link 10 to 19 ms without, 8 to 17 ms with; group on project 56 to 100 ms without, 57 to 166 ms
with).