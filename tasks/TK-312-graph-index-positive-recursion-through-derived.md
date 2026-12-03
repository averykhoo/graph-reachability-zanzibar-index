---
type: Task
id: TK-312
title: 'Graph index: positive recursion through derived relations (SCC fixpoint cascade)'
pri: NEXT
state: open
deps: [TK-311]
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-03a
updated: 2026-12-03a
---

Graph index: positive recursion through derived relations (size L; XL if Lean modelled).

## What
Let a derived (boolean) relation depend positively on itself or its SCC (Confluence "view from parent" with and/but-not): SCC least-fixpoint cascade; over-delete + re-derive (DRed without counting) on revoke; data cycles (page:a parent page:b, page:b parent page:a) stay legal; oracle-pinned. Design: plan §4 and the PROVISIONAL decision linked to this row.
- src/zanzibar/schema/boolean.py::_stratify: Tarjan SCCs instead of Kahn; refuse only SCCs with a negative edge (second line behind parser.py::_validate_stratified_negation); reword the REFUSED SHAPE block.
- src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade: per-SCC fixpoint, frontier-bounded; backfill and audit_fixpoint walk SCCs.
- Revoke: clear the downstream region, recompute as least fixpoint from base facts plus region boundary.
- Lean gap: add an entry to formal/CORRESPONDENCE.md §7.1 (cascade-model gaps); keep modelled symbol names so the lean phase anchors still resolve. Modelling it in Lean is a separate SOMEDAY row/note on TK-258.

## Why
The one shape where the backends disagree on the owner's schema; equivalence is the primary consideration (CLAUDE.md Who decides; DEC-24).

## Acceptance
- Row B's refusal pin flips to a 4-way matrix run (both SetOps, I9-audited per op).
- tests/test_hypothesis.py::_SCOPE_REJECTION_FAMILIES loses 'cycle'; generator produces positive-recursive schemas; stateful ParityEngine machine includes from-parent recursion with data cycles.
- Sabotage: skip the region clear -> data-cycle test red; one-pass cascade -> two-level restriction red; re-add a _stratify refusal -> _assert_recorded_scope_rejection red. Literal output in docstrings.
- Full gate green incl. fuzz sweep (algorithm change).

## Deps
B.

## Read first
docs/atlassian-integration-plan-2026-12-03.md §4 (design), §5-6; docs/atlassian-integration-verify-2026-12-03.md; docs/sabotage-procedure.md.

## Traps
- Recomputing from persisted sibling state is unsound on cyclic data without the over-delete step.
- Do not edit CLAUDE.md or amend DEC-8 as part of this row (owner's call).

## Log
