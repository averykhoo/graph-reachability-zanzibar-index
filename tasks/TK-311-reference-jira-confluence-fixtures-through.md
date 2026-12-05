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
updated: 2026-12-05b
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
- 2026-12-05a (claude-code/claude-opus-5-5): Owner words 2026-12-05 (verbatim, relayed by coordinator): How do you know what the actual confluence permission schema is? How would you know if it's correct? Let's try to get something as close as possible to the real thing -- Coordinator: TK-311 now starts with a cited semantics spec + doc-derived scenario table (docs/tk311-atlassian-semantics-2026-12-05.md) before any fixture is written.
- 2026-12-05a (claude-code/claude-opus-5-5): 2026-12-05a coordinator, PROVISIONAL calls (agent's, owner may overturn): (1) the real Confluence model REPLACES tests/fga_schemas/confluence.fga in place; until TK-312 the graph-index refusal (CyclicDerivedDependency on page.can_view) is a positive pin in each glob consumer, which TK-312 flips; project/ticket move to tests/fga_schemas/jira.fga with names kept. (2) Restrictions use the marker/`and` form (view_open/edit_open written at page create), per DEC-25; fails closed on create-without-marker only; restricting an existing page must be one atomic app write (doc §5.2). (3) REASONED-backed rows (C3, C24, C25, C41, J7, J19, J25, J33) ship as tests, flagged REASONED; J27 (JRACLOUD-71397 bug behaviour) excluded by default. (4) Cloud-shaped until the owner answers Cloud vs DC (asked 2026-12-05). LANDED (uncommitted->this commit): docs/tk311-atlassian-semantics-2026-12-05.md (44 rules, 83 rows, drafts v2 §5.3/§5.4) + docs/tk311-atlassian-semantics-verify-2026-12-05.md (SOUND-WITH-FIXES, D1-D8 all applied). Evidence: scen.py 41/41+41(1 excluded) 0 mismatches rc=0, 4 sabotages rc=1. NEXT ACTION: build fixtures + doc-derived expected-value tests from §6.3 into tests/ (glob consumers listed in doc), 3-way on jira, oracle+set engine with graph refusal pinned on confluence.
- 2026-12-05b (claude-code/claude-opus-5-5): DEC-28/DEC-29 (owner 2026-12-05): keep the HEAD toy confluence.fga under a shape-descriptive name (it is the only boolean-free three-hop TTU chain page->space->organization, census Q3), e.g. tests/fga_schemas/ttu_chain_three_hop.fga; the real model takes confluence.fga. Golden tests/snapshots confluence.fga.txt moves with it (regenerate deliberately). OpenFGA sample-stores survey running; new shapes it finds feed TK-311/TK-320.
