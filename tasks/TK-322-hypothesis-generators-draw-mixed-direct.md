---
type: Task
id: TK-322
title: 'Hypothesis generators: draw mixed Direct+Computed+TTU unions (shape gap from OpenFGA survey)'
pri: NEXT
state: closed
deps: []
source: session 2026-12-05b
created: 2026-12-05
moved: 2026-12-10a
updated: 2026-12-10a
status: deprecated
closed: 2026-12-10a
---

The hypothesis generators (tests/test_hypothesis.py::_sweep_schema_asts, tests/genswarm.py::swarm_schema_asts) never draw a union mixing a Direct arm with a computed arm, or a userset-bearing Direct with a TTU arm. OpenFGA samples use `define editor: [user] or owner or editor from parent` (ecommerce, issue-tracking, superadmin, modeling-guide), which no fixture or draw has.

## Acceptance
- Generators draw D+C, D{u}+T and D+C+T unions; a census script over N draws shows each signature from docs/tk311-openfga-samples-survey-2026-12-05.md "never drawn" list now drawn, recorded in the doc.
- Sabotage: disable the new arm mix and the census shows it absent.

## Log

- 2026-12-10a (claude-code/claude-opus-5-5): closed: Generators draw mixed Direct+Computed+TTU unions (test_hypothesis _mixed_union, genswarm arm, knob MIXED_UNIONS); draws 0 -> 41-55 per signature; pin test_schema_asts_draws_the_tk322_mixed_unions; doc docs/tk322-mixed-unions-2026-12-10.md. Commit 5b6c777; gate green 29c9922.
  residual risk: none
