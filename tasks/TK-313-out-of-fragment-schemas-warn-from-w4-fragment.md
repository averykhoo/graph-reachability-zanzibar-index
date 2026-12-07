---
type: Task
id: TK-313
title: Out-of-fragment schemas warn from w4_fragment_report; opt-in strict raise
pri: NEXT
state: closed
deps: []
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-05c
updated: 2026-12-07b
status: deprecated
closed: 2026-12-05c
---

Out-of-fragment schemas warn from w4_fragment_report, plus an opt-in strict raise (size S).

## What
Today seven of ten W4Fragment fields are silent on construction (only wildcard extensions warn, src/zanzibar/schema/compiler.py::derive_schema_info -> UnprovenExtensionWarning). Make every construction path warn when src/zanzibar/schema/reports.py::w4_fragment_report says in_fragment=False, naming the failing fields; add an opt-in strict mode that raises instead. Narrows nothing.

## Why
Honesty (the current goal): an app can only make a conscious per-schema choice if the library says so. DEC-24.

## Acceptance
- Warning on every construction path for an out-of-fragment schema; none for an in-fragment one (positive pins both ways); strict raise tested.
- Sabotage: silence the warning, watch the pin go red; literal output recorded.
- Existing tests/test_unproven_extension_warning.py still green; formal/conformance/test_conformance_fragment.py differential pin untouched.

## Deps
None (disjoint files from B; may run in parallel).

## Read first
docs/atlassian-integration-plan-2026-12-03.md §3 row C; docs/atlassian-integration-verify-2026-12-03.md.

## Traps
- Warnings in the validation matrix/hypothesis runs could flood or turn into errors under pytest filterwarnings; check pytest.ini.

## Log

- 2026-12-05c (claude-code/claude-opus-5-5): escalated: planner->fable, 6 calls. PROVISIONAL rulings (ruled_by fable arbiter, recorded by claude-code/claude-opus-5-5): witness store yes (+converse control); quickstart keeps schema, one prose sentence; strict = env var ZANZIBAR_STRICT_SCOPE only (per process, not per store); strict preempting CyclicDerivedDependency accepted (pin non-strict order); AC-3 reword is an OWNER question, AC-3 NOT set tested meanwhile; one commit per AC. Plan: .scratch/2026-12-05c/batch4-lead/plan.md
- 2026-12-05c (claude-code/claude-opus-5-5): closed: Out-of-fragment schemas warn on all construction paths; opt-in strict raise (817f69d); verifier PASS .scratch/2026-12-05c/batch4-lead/verdict-313.md
  residual risk: RISK-17
- 2026-12-07b (claude-code/claude-opus-5-5): DEC-37 (owner): the PROVISIONAL arbiter rulings 1-4 (witness store warns; quickstart keeps schema plus one sentence; strict = ZANZIBAR_STRICT_SCOPE env var, per process; strict preempts CyclicDerivedDependency) are accepted.
