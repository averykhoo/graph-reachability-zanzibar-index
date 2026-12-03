---
type: Task
id: TK-311
title: Reference Jira + Confluence fixtures through matrix, lookup oracle, hypothesis (3-way)
pri: NOW
state: open
deps: []
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-03a
updated: 2026-12-03a
---

Reference Jira + Confluence fixtures through matrix, lookup oracle and hypothesis (size M).

## What
Add the owner's reference schemas as fixtures in tests/fga_schemas/: Jira (flat) and Confluence in BOTH encodings (every-level intersection, and the perm_parent split). Record w4_fragment_report for each (expect in_fragment=False for the recursive one: twoStrata, computedOrDirect, computedOnlyOperands). Run them 3-way (set engine + oracle + handwritten expectations) through tests/test_matrix.py and the ParityEngine (graph_drop_reason set, tests/parity.py), through tests/test_lookup_oracle.py (absorbs candidate K: differential lookup / lookup_reverse with imported tuples), and add them to the tests/test_hypothesis.py pools.

## Why
DEC-24 (owner): the app's real schemas must answer identically on both backends. Today the graph index refuses the recursive shape (CyclicDerivedDependency, schema/boolean.py::_stratify); this row measures that gap in a tracked test instead of a triage doc.

## Acceptance
- Fixtures land 3-way green. A POSITIVE pin (never an xfail) that the graph index refuses the recursive Confluence shape with CyclicDerivedDependency today.
- Sabotage seen red (docs/sabotage-procedure.md): drop one expected grant in a fixture, watch the matrix/oracle comparison fail; literal output recorded in the test docstring.
- Row A flips the pin into a 4-way run; that flip is A's acceptance evidence.

## Deps
None. Blocks A and D.

## Read first
docs/atlassian-integration-plan-2026-12-03.md (§3 row B, §4 "How equivalence is pinned"); docs/atlassian-integration-verify-2026-12-03.md; docs/atlassian-integration-triage-2026-12-03.md; src/zanzibar/schema/reports.py::w4_fragment_report; tests/parity.py; tests/test_lookup_oracle.py.

## Traps
- tests/test_hypothesis.py::_SCOPE_REJECTION_FAMILIES tolerates 'cycle' graph drops today; do not widen it.
- Never edit a golden/oracle result to make a fixture pass.

## Log

- 2026-12-03a (claude-code/claude-opus-5-5): Owner 2026-12-03 (DEC-26): Atlassian permissions already exist in tests/fga_schemas/ but are too simplistic (confluence.fga is restriction-free). Extend/replace those fixtures rather than adding parallel ones. Testing a new shape is correctness coverage, not a feature.
