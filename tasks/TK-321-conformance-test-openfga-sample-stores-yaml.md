---
type: Task
id: TK-321
title: 'Conformance test: OpenFGA sample-stores yaml assertions vs oracle, set engine, graph'
pri: NEXT
state: closed
deps: []
source: session 2026-12-05b
created: 2026-12-05
moved: 2026-12-09b
updated: 2026-12-09b
status: deprecated
closed: 2026-12-09b
---

Run OpenFGA's own sample-store assertions (openfga/sample-stores store.fga.yaml: check, list_objects, list_users) against the oracle, SetEngine and the graph-served Store as a permanent test: an external expected-value source neither backend's authors wrote.

## Acceptance
- Pinned copy or pinned subset of sample-stores at a recorded commit (survey used 6802b4d859d2773eea72c2315b3a9f027a2893a0); LICENSE read first-hand and redistribution allowed, else fetch-at-test-time is refused (no network in the gate) and a subset is hand-transcribed with attribution.
- Every skipped store/assertion counted by reason (conditions, modules) and printed; the counts are pinned so a silently growing skip set is red.
- list_users compared in OpenFGA's form (a wildcard result reported as `user:*` alone).
- Permanent sabotage case: inverted expectations go red (survey control: 1418 mismatches).

## Read first
docs/tk311-openfga-samples-survey-2026-12-05.md (36/50 models accepted by all four paths; 1417 check + 220 list_objects 0 mismatches; 1 list_users converter artefact).

## Log

- 2026-12-05b (claude-code/claude-opus-5-5): DEC-30 (owner 2026-12-05): conditions stay refused by both backends, so the 14 condition stores are a permanent, counted skip. Coordinator: the refusal message itself should say why (request-time context cannot be precomputed into the closure) and what to do instead (evaluate the condition in the app before/after check, or model the attribute as a relation, e.g. an ip_range/time-window group the app maintains); carry that into the parser messages as part of this task.
- 2026-12-09b (claude-code/claude-sonnet-5-5): Verify-round-3 fixes applied, UNCOMMITTED: src/zanzibar/schema/parser.py (CONDITION_WHY_INSTEAD, condition-head branch, with-message reworded), json_frontend.py, tests/oracle.py, tests/test_tk321_openfga_sample_stores.py (+3 pins), docs/tk321-openfga-conformance-2026-12-09.md. BUILDS: tk321/tk137/refused_shape_comments/p23 modules green, lint_gate and ruff+mypy clean; sabotage (blank suffixes) made 2 new pins red. RED, not mine: handoff_lint (TK-324 freezes), test_userdocs_refused_shapes (sphinx; TK-320/228 fingerprints). Integrator owes MIN_TESTS_ALL / FINAL_REVIEW counts. Next: gate + commit by path (parser.py/oracle.py/json_frontend.py also carry TK-320 edits).
- 2026-12-09b (claude-code/claude-sonnet-5-5): Committed c144dbf (fast-checked, not gated). Docs: docs/tk321-openfga-conformance-2026-12-09.md, docs/tk-321-verify-2026-12-09.md. LANDED: sample-store conformance test and fixtures; the condition WHY/INSTEAD source hunks landed in bfba9aa (TK-320 commit, shared files). BUILDS: tk321 module and reader modules rc=0. RED: none known. Next: full gate (coordinator).
- 2026-12-09b (claude-code/claude-opus-5-5): closed: done in c144dbf (its condition WHY/INSTEAD hunks in parser.py, oracle.py, json_frontend.py rode in bfba9aa); full gate + fuzz green 2026-12-10. Vendored sample-stores pinned at 6802b4d with LICENSE/NOTICE; skips pinned by reason.
  residual risk: none
