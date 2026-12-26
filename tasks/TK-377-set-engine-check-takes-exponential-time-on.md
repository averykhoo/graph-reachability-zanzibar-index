---
type: Task
id: TK-377
title: 'Set engine: check takes exponential time on dense circles of parent pages'
brief: 'Not reached by the benchmark: its pages form trees'
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
---

Set engine `check` grows exponentially when pages are parents of each other in a dense circle, for persons too: 1.5 s at 9 pages. RUN by one agent on small stores, not reproduced by a second. The graph index has the same shape of fault on group subjects (TK-356).

## Traps

## Read first
- src/zanzibar/setengine/engine.py; docs/tk334-breakdown-2026-12-26.md section 7

## Log
