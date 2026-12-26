# Whole blocks in `src/`: the cascade evaluates each (relation, change) once (TK-349, part B)

FROZEN 2026-12-26 (session 2026-12-26a): TK-349 closed; below, the plan as it stood

> **ACTIVE-PLAN**, session 2026-12-26a. Freeze when the change is merged. The specification is section 13 of
> `docs/tk349-fastest-glue-plan-2026-12-25.md` with its Correction; the checked prototype is
> `docs/evidence/tk349-fastest-glue-2026-12-25/`. Corrections go on top, dated.
> Labels: **READ** (first-hand in the code at `85e5688`), **REASONED**, **RUN**.

## 2026-12-26, after the independent check (RUN unless marked)

- **The rows and outbox are unchanged, but not every refusal.** All additions of a piece go before all removals, so at
  the path-count bound a move that one object at a time accepts can be refused (`docs/spec-deviations.md` 2026-12-26b).
- **Additions before removals is required, not a precaution**, and a person without a node IS written (and removed in
  the next round, both in the outbox). Both claims below are wrong; the worlds are in `tests/test_tk349_blocks.py::SMALL`.
  Only "collection last" is a precaution (REASONED).
- **With TK-357 the block writer was not counted**, so a cascade cut in `blocks.py` could be committed (a stale ALLOW).
  The count is now kept by the overlay's change methods: `docs/tk357-cut-cascade-2026-12-26.md`.

## 2026-12-26, built: results and corrections (RUN unless marked)

**State.** C and B are on `wt/blocks`. Answers, rows and outbox are unchanged. The gain is **smaller than hoped and
at the kill line on the widest joins**: 1.33 to 1.44 on SQLite, 1.21 to 1.29 on PostgreSQL. No independent check
has been made (the session that built it could not start an agent). Both are the next session's to act on.

**Against the design below.**
- The writes are NOT blocks: `blocks.py::_write` still writes one object at a time (`_write_derived_people`), and the
  clean-up is one call a key. That is where the rest of the time is (profile of the widest join after B: writes about
  half, node reads most of the other half). A write of one subject to many objects, the mirror of
  `core.py::ReachabilityIndex._change_edges_from_unreached`, is the obvious next step; REASONED to be worth about
  another 1.3 on the widest joins.
- A key that gains an edge skips the node clean-up (it cannot find anything).
- `_declare_pieces` is gone; `_declare` stays for `reconcile`, the settle pass and the recursive component.
- The dead-node barrier can fire only across pieces (a piece collects nodes after all of it).
- Two orders in `_write` (additions before removals, collection last) are precautions no world needs, and a person
  without a node is never written (REASONED); see `tests/test_tk349_blocks.py::NOT_SEEN`.
- A separate fault, found outside this work: a failure caught inside an open write call was forgotten by the next
  change, and half an edge was committed. Repaired (`overlay.py::Overlay.one_change`, `::_tearing`;
  `tests/test_tk349_caught_failure.py`).
- Lean: no modelled definition changes; the note is in `formal/CORRESPONDENCE.md` (part B entry), and the anchor
  content pin was regenerated.

**CPU of one write, ms, `85e5688` -> B**, median of 3 alternating rounds, scaled by a spin loop, on a 4-core machine
shared with other sessions (load 5 to 10): read the ratios. Do / undo. PostgreSQL counts client and server CPU.

| write | SQLite | PostgreSQL | statements (SQLite) |
|---|---|---|---|
| widest join, 300 issues | 163 -> 115 (1.41) / 160 -> 120 (1.33) | 233 -> 180 (1.29) / 203 -> 162 (1.25) | 44 -> 41 / 44 -> 44 |
| widest join, 1,000 | 550 -> 413 (1.33) / 603 -> 417 (1.44) | 724 -> 570 (1.27) / 664 -> 550 (1.21) | 78 -> 69 / 78 -> 78 |
| site join, 300 | 176 -> 156 (1.13) / 202 -> 131 (1.55) | 234 -> 177 (1.32) / 226 -> 208 (1.09) | 38 -> 37 / 44 -> 43 |
| site join, 1,000 | 633 -> 485 (1.30) / 672 -> 520 (1.29) | 814 -> 677 (1.20) / 747 -> 628 (1.19) | 71 -> 70 / 81 -> 80 |
| narrow join, 1,000 | 92 -> 63 (1.46) / 84 -> 61 (1.37) | 138 -> 111 (1.24) / 129 -> 107 (1.21) | 39 -> 36 / 39 -> 38 |
| new issue, 1,000 | 132 -> 110 (1.19) / 140 -> 125 (1.12) | 237 -> 227 (1.05) / 187 -> 177 (1.06) | 55 -> 53 / 57 -> 55 |
| level change, 1,000 | 38 -> 35 (1.07) / 42 -> 39 (1.08) | 59 -> 58 (1.02) / 78 -> 73 (1.07) | 41 -> 41 / 47 -> 44 |
| Confluence restriction | 208 -> 164 (1.27) / 212 -> 161 (1.31) | 294 -> 253 (1.16) / 399 -> 347 (1.15) | 57 -> 57 / 56 -> 54 |
| Confluence site join | 106 -> 98 (1.07) / 116 -> 102 (1.14) | 160 -> 152 (1.05) / 154 -> 147 (1.04) | 63 -> 61 / 66 -> 65 |
| Confluence new page | 37 -> 35 (1.04) / 36 -> 33 (1.10) | 79 -> 75 (1.05) / 65 -> 68 (0.95) | 60 -> 60 / 46 -> 45 |
| Confluence page move | 13 -> 13 (1.00) / 12 -> 12 (1.04) | 26 -> 28 (0.95) / 26 -> 26 (1.02) | 30 -> 30 / 28 -> 28 |

900 people leaving a group granted on 500 documents, and joining it (900,000 derived pairs, SQLite in memory, one
run): 92 -> 72 s and 89 -> 67 s; answers checked by count.

**`PAIRS_IN_MEMORY` kept at 50,000.** SQLite, one run each. The 900 by 500 write: 5,000 takes 75 / 74 s, 50,000 68 /
66 s, 500,000 55 / 59 and 54 / 54 s; peak resident memory 2,343 / 2,346 / 2,385 MB (nearly all of it the database in
memory). The 1,000-issue widest and site joins: 50,000 and 500,000 are equal within the noise, 5,000 is slower for the
site join. No measured write of a real world gains from a larger bound, and what may wait in an open call is four
times the bound.

**Checked.** `tests/` on SQLite (one run, on the blocks commit; its failures repaired and rerun: overlay sabotages,
the anchor pin, one from-chain test; `test_tasktool` needs a commit a shallow clone does not have); the
later commits (the caught failure, the clean-up skip, the lint fixes) reran only the modules they touch. The
server-backed modules on PostgreSQL 16: 1,778 passed, 4 skipped. Random histories against `85e5688`, rows and outbox
after every write: 2,687 writes on SQLite and 399 on PostgreSQL identical. Rules broken: `tests/blocks_mutants.py`,
15 red with literal verdicts in `tests/test_tk349_blocks.py::CAUGHT`. NOT run: `formal/` conformance and the Lean
phase (no toolchain here); anything under two writers; 1,000,000 issues.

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
