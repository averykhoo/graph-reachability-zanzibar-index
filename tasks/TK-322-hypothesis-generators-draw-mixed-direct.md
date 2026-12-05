---
type: Task
id: TK-322
title: 'Hypothesis generators: draw mixed Direct+Computed+TTU unions (shape gap from OpenFGA survey)'
pri: LATER
state: open
deps: []
source: session 2026-12-05b
created: 2026-12-05
moved: 2026-12-05b
updated: 2026-12-05b
---

The hypothesis generators (tests/test_hypothesis.py::_sweep_schema_asts, tests/genswarm.py::swarm_schema_asts) never draw a union mixing a Direct arm with a computed arm, or a userset-bearing Direct with a TTU arm. OpenFGA samples use `define editor: [user] or owner or editor from parent` (ecommerce, issue-tracking, superadmin, modeling-guide), which no fixture or draw has.

## Acceptance
- Generators draw D+C, D{u}+T and D+C+T unions; a census script over N draws shows each signature from docs/tk311-openfga-samples-survey-2026-12-05.md "never drawn" list now drawn, recorded in the doc.
- Sabotage: disable the new arm mix and the census shows it absent.
