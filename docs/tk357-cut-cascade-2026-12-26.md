# TK-357: an exception part way through a cascade is never committed (2026-12-26)

FROZEN 2026-12-26 (session 2026-12-26a): TK-357 closed; below, the plan as it stood

> **ACTIVE-PLAN** (2026-12-26), live until `TK-357` closes, then FROZEN. Home row: `TK-357`.
> Corrections are appended, dated, directly below this line; the body is provenance.

> **2026-12-26, at the join with `TK-349` part B** (RUN). "Changed" is no longer `DeltaProcessor._changes`, which the
> block writer (`graphindex/blocks.py`) did not raise: a cascade refused in it was committed. The counter is gone; the
> overlay counts every change of a row where the change is made (`overlay.py::Overlay._changing`, read by
> `::rows_changed`), and a census test fails a method that changes a row without it. So a cut before the first row
> changed now commits (and is right) where it was refused. Also: a savepoint rolled back inside an open write call, a
> fault older than both branches, refuses the commit (`overlay.py::refuse_open`, private API only).
> Evidence: `tests/test_tk357_cut_cascade.py`.
>
> **2026-12-26, after the independent check** (RUN unless marked). The check found the claims below short in five places.
>
> 1. **The "Not covered" entry on a direct `reconcile` was a live stale ALLOW through public calls**, not a corner: a
>    `reconcile`, `reconcile_subject`, `reconcile_subjects` or raising `audit_fixpoint`, then `run_cascade` on another
>    processor; or a `reconcile`, then a cascade inside a savepoint that is rolled back (also a cascade refused with
>    `ClosureFanoutExceeded`, the way out this doc recommends, or a `backfill`). Fixed, not refused:
>    `graphindex/cascade_mark.py::keep_bumps` keeps the bumps made outside a cascade or `backfill`, per store, in
>    `session.info` until the root transaction ends; every `run_cascade` merges them. A savepoint rollback drops none (too
>    many is harmless). `DeltaProcessor._covered` tells the two apart by the write call (`_bump`). SQLite and PostgreSQL.
>    Still not covered: a `reconcile` committed with no cascade, on a store that owed none, forgets them at the commit.
> 2. **A savepoint around each EDGE commits half a tuple.** For `add_tuple` the savepoint goes before the tuple's FIRST
>    edge. The changelog and `InterruptedWrite` now say so.
> 3. **`backfill` after a refused cascade was never wrong** (the changelog said it was).
> 4. **A refused edge of a raw index write leaves its new node rows** (`_interrupt.py` said "staged nothing").
> 5. **"Taken bumps count as a change" is gone** (the mutant S2 of the first round). It only mattered for bumps made
>    outside a cascade, which are now kept.
>
> **The cycle refusal stays a documented limit, and it is a wrong ALLOW for a caller who commits it** (pinned by
> `test_the_limit_a_cycle_refusal_is_the_callers_to_undo`). Reproduction: `member: [user, doc#viewer]`,
> `editor: [group#member]`, `viewer: [group#member] or editor`; store `alice member group:g` and
> `doc:1#viewer member group:g`; `WildcardIndex.add_tuple` the edges of `group:g#member editor doc:1`: `editor` is
> written, `viewer` is refused for the cycle; commit: alice is an `editor`, though the tuple was refused. The idea of
> refusing the commit only when an earlier raw write exists in the same innermost transaction was not built: it cannot
> tell the edges of one tuple from two tuples, so it would refuse a caller who writes tuple A, has tuple B refused for a
> cycle, skips B and commits, which is legal today (REASONED). `Store` and `TupleSource` are not exposed.
>
> Evidence of this round (RUN): the seven by-hand routes failed before the fix (`z` still allowed) and pass after. The
> module has 46 tests (17 more); 22 mutants red, first lines in its docstring. PostgreSQL 16: the TK-357, TK-347 and
> TK-342 modules passed. The checker's `directed.py`: 450 of 450 right; its `fuzz.py` with by-hand reconciles and
> savepoints allowed: 1,810 histories, no wrong stored answer (4 histories refused with "inside an open write call",
> from its cut in the middle of `overlay.py`).

Labels: **RUN** = first-hand run; **READ** = first-hand reading of the code; **REASONED** = an argument not checked by a
run. Paths are under `src/zanzibar/`.

## The fault (RUN)

`DeltaProcessor.run_cascade` raises an ordinary exception part way (`ClosureFanoutExceeded`, a public refusal), the caller
catches it, runs the cascade again and commits: a revoked permission is still allowed (the world of
`tests/test_tk357_cut_cascade.py`: `z` stays True after `exempt` is removed, `e` stays False). RUN on the branch before
the fix, and by the adjudication of the same day on the 0.1.0 and 0.1.3 wheels (0.1.1 and 0.1.2: not run). `Store` is not
affected: it rolls back.

## Mechanism (READ, RUN)

A change to a residue only writes no outbox row. Its dependents are known from `graphindex/processor.py::DeltaProcessor._bumped`,
in memory, and `_fan_out_bumped` empties it before they are reconciled. After the exception the second cascade hears the
outbox again and reconciles the lower key, which now equals what is stored: nothing changed, so nobody is told.

`store/apply.py::advance_index` has a second form: the rows applied before the failure are in the transaction and the
cursor has not moved, so the next call applies them again. On a schema with no boolean relation, where no cascade is owed,
the commit then stores an edge with a reference count of 2, and removing the tuple leaves it allowed.

## Routes

"Before" is the branch before the fix. All RUN on SQLite, pinned in `tests/test_tk357_cut_cascade.py`.

| Route after the exception | Before | Now |
|---|---|---|
| `run_cascade` again (cap unchanged, raised, or a new processor), commit | committed, stale ALLOW | refused |
| offending grants removed first, `run_cascade`, commit | committed, stale ALLOW | refused (the removal itself) |
| `backfill`, commit | correct | refused |
| commit without a second cascade | refused, `CascadeNotRun` | refused |
| savepoint before the write, or between write and cascade, rolled back | correct | correct |
| direct `reconcile` / `reconcile_subjects` / `backfill` cut, then a cascade by a new processor | wrong index at some cuts | refused at those cuts |
| `advance_index` again, the failing row an ADD (boolean) | committed, stale ALLOW and wrong deny | refused |
| the same, a schema with no boolean | committed, stale ALLOW after the later removal | refused |
| `advance_index` again, the failing row a REMOVE | refused, `InvariantViolation` "corruption" | refused, `InterruptedWrite` |
| one tuple of several edges, a later edge refused for size, cascade, commit | half the tuple stored: an editor who keeps `can` | refused |
| the same, a later edge refused for a cycle (`AdmissionRejected`) | half stored | **not refused** (below) |
| `Store` sync (refused fan-out), `Store` async (cap suspended) | correct | unchanged |

## What is refused now

The mark of `_interrupt.py` (TK-347) is put on the session when an exception leaves

- `run_cascade` (the fixpoint tier's check included), `reconcile`, `reconcile_subject`, `reconcile_subjects`, `backfill` or
  `_solve_scc`, **after the call changed something**: `DeltaProcessor._changes` goes up before the first write of an answer,
  before a recursive key is emptied, and when pending bumps are taken;
- `advance_index`, once it has begun to make nodes and write edges;
- `WildcardIndex.add_tuple` (and the trusted entry it shares with the apply step), for `IndexResourceLimit` only.

Not refused (RUN): a bad argument (`KeyError` for a relation that is not derived), a cascade that raises before it wrote or
took anything (cut at every line: those commit and are right), any refusal in a `Store`, whose transaction is its own and is
rolled back by it (`poison_unless_owned`).

Commit and further writes raise `InterruptedWrite` (the existing class; its message now says "did not finish") until a
rollback. A rollback to a savepoint taken before the call clears it.

## Decisions (PROVISIONAL, an agent's calls)

- **Refuse, do not repair** (decided before this work). Rejected: restoring `_bumped` on failure. It misses a new processor,
  a new process, the parked keys of a recursive SCC and the `advance_index` re-apply.
- **A size refusal of one `add_tuple` is refused at commit, even for a tuple of one edge.** The call cannot see the tuple it
  belongs to. This changes what a by-hand caller could do (catch the refusal, go on, commit): now they need a savepoint
  around each tuple, which a tuple of several edges needed anyway. To undo: the `try` in
  `graphindex/wildcard.py::WildcardIndex._add_tuple_trusted`.
- **A cycle refusal on a later edge is not refused.** `AdmissionRejected` is the ordinary answer that callers handle and go
  on after ("this edge does not exist", "this would make a cycle"); refusing the commit after every one would take that
  away. The earlier edges of the tuple stay staged; userdocs/how-to/backends-direct.md says to roll back. Pinned by
  `test_the_limit_a_cycle_refusal_is_the_callers_to_undo`. A `Store` and `TupleSource` are not exposed.
- **`backfill` after a refused cascade is refused too**, although its result would be right: the rule is one rule.

## Not covered

- **A direct `reconcile` that returns normally leaves its bumps in the processor** (RUN as the sweep's setup; the loss
  REASONED and already true before): `run_cascade` must then be run by the same processor, or the dependents are not told.
  Nothing raises, so nothing is refused. The same memory is lost if a savepoint rolls back a cascade that had taken bumps
  from a `reconcile` made before the savepoint (REASONED).
- `audit_fixpoint` raises after a repair it made and leaves it to the caller, as documented (READ).
- `WildcardIndex.backfill` cut part way leaves some bridges made: no worse than before the call (REASONED).
- A refusal through bare `ReachabilityIndex` calls has no tuple and no derived relation (READ).
- A commit sent on the `Connection` (TK-346).

## Evidence

RUN 2026-12-26, Python 3.13.18, PostgreSQL 16.

- The module's docstring holds the mutants' first failing lines (12 mutants, all red). 29 tests; about 23 s on SQLite and
  27 s on PostgreSQL, where the sweeps cut every eighth line. With `ZANZIBAR_TK357_FULL=1` (SQLite): passed.
- All of `tests/` on SQLite, in two halves: 7,162 passed, 25 skipped, 15 failed. Of those, 8 were the anchor content pin
  (re-read and regenerated) and 1 the autoflush census (two new names listed); both rerun green. 5 are
  `tests/test_tasktool.py` reading commit `4826a01`, which this clone does not have. 1 is the record lint: the `TK-357`
  task record is not on this file's branch point.
- PostgreSQL, 32 server-backed modules that reach the graph index: 1,106 passed, 4 skipped (the SQLite-only pins). The
  bitmap modules were not run.
- Not run: `formal/conformance/`, the Lean phase.
