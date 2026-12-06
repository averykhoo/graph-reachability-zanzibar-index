---
type: Task
id: TK-306
title: 'CORRESPONDENCE §7: declare the un-widened ttuStarFree a standing model-scope limit (split from TK-277)'
brief: docs-only HONEST entry; check ~line 1213 first; run verify.sh lean after (anchors)
pri: LATER
state: closed
deps: []
source: session 2026-11-20a
created: 2026-11-20
moved: 2026-12-05c
updated: 2026-12-05c
status: deprecated
closed: 2026-12-05c
---

CORRESPONDENCE §7: declare the un-widened ttuStarFree a standing model-scope limit (split from TK-277).

The owed small HONEST piece of TK-277, split out at the 2026-11-20a re-rank before TK-277 goes to SOMEDAY (it widens W4Fragment, against "not wider"; the owner parked it 2026-09-15d).

- Write a `formal/CORRESPONDENCE.md` §7 entry declaring the un-widened `W4Fragment.ttuStarFree` (part (iv)) as a standing model-scope limit: what the fragment leaves out, and that the Python serves the shape unproven.
- Check first whether it already says so. As of 2026-11-20, `formal/CORRESPONDENCE.md` (~line 1213) has "The `W4Fragment.ttuStarFree` widening (part (iv)) is a SEPARATE, still-owed step", which is close to but not a declared standing limit (re-rank proposal, UNVERIFIED first-hand).
- `verify.sh lean` checks every CORRESPONDENCE anchor, so run the `lean` phase after the edit.

## Traps

- none yet

## Read first

- formal/CORRESPONDENCE.md §7
- TK-277 (its body and Log)

## Log

- 2026-12-05c (claude-code/claude-opus-5-5): closed: CORRESPONDENCE section 7.6 states the un-widened ttuStarFree as a standing limit; 3 compiler anchors pinned (5bdd6f9)
  residual risk: RISK-12
