---
type: Task
id: TK-331
title: 'Gate iteration speed: profile the gate, then tiers of gates and how often each runs'
brief: A lighter tier must never report the full gate COVERED; no floor lowered
pri: NEXT
state: open
deps: []
source: session 2026-12-12a
created: 2026-12-12
moved: 2026-12-12a
updated: 2026-12-12a
---

Gate iteration speed: tiers of gates and how often each runs

Owner (DEC-41, 2026-12-12, verbatim): "Yes let's do scale and let's also improve iteration speed, changing up the gates or running it less often or having tiers of gates might help"

The full gate took 7247 s on 2026-12-11a (two-lane, after TK-319). Scope: (1) measure where today's gate time goes, per phase and per tile, top modules/tests by wall time (the open "gate-profiling row" question from 2026-12-11a's close, folded in here); (2) propose gate tiers (e.g. a fast per-commit tier, an integration tier, the full pre-push tier) and when each is owed, building on DEC-33/DEC-34 and `scripts/gate_status.py` scoping; (3) land the tiering in `formal/verify.sh` / `gate_status.py` / CLAUDE.md without lowering any floor or letting a phase pass by skipping (sabotage each new tier). R6 triple TK-233/TK-234/TK-238 (paranoia cost) is the code-side half of the same milestone.

## Traps
- A tier that runs fewer tests must never report the full gate as covered (gate_status COVERED stays full-gate only).
- Floors MIN_CONF_ALL / MIN_TESTS_ALL have zero headroom; a tier must not change them.

## Read first
- docs/gate-runbook.md; formal/verify.sh; scripts/gate_status.py; docs/tk319-records-phase-2026-12-11.md

## Log
