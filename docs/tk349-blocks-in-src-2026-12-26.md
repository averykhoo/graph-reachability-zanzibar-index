# Whole blocks in `src/`: the cascade evaluates each (relation, change) once (TK-349, part B)

> **ACTIVE-PLAN**, session 2026-12-26a. Freeze when the change is merged. The specification is section 13 of
> `docs/tk349-fastest-glue-plan-2026-12-25.md` with its Correction; the checked prototype is
> `docs/evidence/tk349-fastest-glue-2026-12-25/`. Corrections go on top, dated.
> Labels: **READ** (first-hand in the code at `85e5688`), **REASONED**, **RUN**.

## What is already in `src/` (READ)

| part of section 13 | state |
|---|---|
| A. reads in blocks | there: `src/zanzibar/graphindex/overlay.py::Overlay.read_block`, `::holding`, `::read_into`, `::read_records`, `::find` |
| A. writes in blocks | partly: several people to ONE object (`src/zanzibar/graphindex/wildcard.py::WildcardIndex._write_people`, `core.py::ReachabilityIndex._change_edges_from_unreached`) |
| C. declared reads are the only reads | there: `processor.py::DeltaProcessor._declare`, `overlay.py::Overlay.closed`, `::UndeclaredRead` |
| C. the change tables are checked at schema load | **owed** |
| B. one evaluation per relation and change | **owed**: `processor.py::DeltaProcessor._run_cascade` calls `reconcile` / `reconcile_subjects` once a key, each building a `_SetContext` and calling `check_fn` once a person |
| what flipped since, for both kinds of cursor | there: `overlay.py::Overlay._send_flips` puts every flip in the outbox, `::listen` / `::hear` read the sent ones from it. The prototype's spilt blocks do not exist here (READ) |
| an edge drops what a cascade of the same call kept | there by construction: `processor.py::DeltaProcessor._stored_cache_scope` ends with the cascade; stored grants are otherwise read from the overlay's own rows (READ) |
| piece sizes under `core.py::IDS_PER_STATEMENT` | the overlay cuts its own statements; a new evaluator must read through it only |

## Where the time goes today (RUN, profile of the widest join at 1,000 issues, SQLite, `run_cascade` = 100%)

About a third reads declared key by key (`_declare`, `_Reads`), a quarter evaluation (`_SetContext` and `check_fn`, once a
key), a third writes (`_write_derived_people`, `_gc_public_node`, once a key). One changed person, about 3,000 keys: the long
side is the objects. So the block has to cover the writes and the node clean-up too, not only the evaluation.

## Design

- **C.** `processor.py`: a check, when a `DeltaProcessor` is built, that every relation a plan reads hands its changes on to
  that plan (`dependents`, `tupleset_feeders`, `target_feeders`, the leaf families). A missing entry raises before any write.
  The by-reference form of section 13 is not in `src/`, so there is nothing to accept for it.
- **B.** New module `src/zanzibar/graphindex/blocks.py`. `_run_cascade` hands it all keys of one stratum at once.
  Keys are grouped by (type, relation, scope) and cut into pieces that read at most the overlay's bound. For each piece:
  state the reads, read them together, close the overlay, evaluate, then write.
  * Named bare people: set algebra over the plan's tree along the longer side (per person a set of objects, or per object a
    set of people).
  * Everyone, and usersets: object by object, with the compiled `check_fn` / `stars_fn` over a context that reads the piece's
    rows. No second set of star rules.
  * Writes of a piece: all records, then all edges, then the clean-up of nodes. A node that one key drops and another key of
    the piece records is so never collected in between.
- **Unchanged and independent of B:** `reconcile`, `reconcile_subjects`, `_SetContext`. The recursive components, the settle
  pass, the `fixpoint` tier, `backfill` and `audit_fixpoint` keep using them, so the old evaluator stays the judge of the new
  one. Moving the recursive component to blocks is section 13's item 4, not done here.
- **The twin** in `tests/` evaluates the cascade one key at a time.

## Kill rules

1. Any answer, row or acceptance that differs from the twin, `85e5688` or `tests/oracle.py`: fix, or do not ship.
2. Under 1.3 times less CPU on the widest joins (300 and 1,000 issues, SQLite): stop and report.
3. A read in the block evaluator that does not pass the closed overlay: do not ship.
