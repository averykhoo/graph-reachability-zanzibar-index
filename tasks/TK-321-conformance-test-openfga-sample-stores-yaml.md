---
type: Task
id: TK-321
title: 'Conformance test: OpenFGA sample-stores yaml assertions vs oracle, set engine, graph'
pri: LATER
state: open
deps: []
source: session 2026-12-05b
created: 2026-12-05
moved: 2026-12-05b
updated: 2026-12-05b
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
