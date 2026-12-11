---
type: Task
id: TK-328
title: 'Engine record writes (ledger, HANDOFF, tasks/) stale the lean gate phase: find what lean reads from them and deconflict'
pri: NEXT
state: open
deps: []
source: session 2026-12-11a
created: 2026-12-11
moved: 2026-12-11a
updated: 2026-12-11a
---

Engine record writes (ledger, HANDOFF, tasks/) stale the lean gate phase: find what lean reads from them and deconflict.

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-11a (claude-code/claude-opus-5-5): Owner, 2026-12-11, verbatim: "And we should figure out how to deconflict engine records and lean, and also add this to the engine feedback if it's not in there". Observed 2026-12-11: session close commit c0d5555 (records only) staled the lean phase (gate_status: lean missing) and forced a lean re-run before push. Related: TK-319 (NOW).
