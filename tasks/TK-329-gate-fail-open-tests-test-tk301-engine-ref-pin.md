---
type: Task
id: TK-329
title: 'Gate fail-open: tests/test_tk301_engine_ref_pin.py reads CLAUDE.md live but CLAUDE.md is outside t2c, and the md-survey test regex misses single-quoted ROOT / paths'
pri: NEXT
state: closed
deps: []
source: session 2026-12-11a
created: 2026-12-11
moved: 2026-12-11a
updated: 2026-12-11a
status: deprecated
closed: 2026-12-11a
---

Gate fail-open: tests/test_tk301_engine_ref_pin.py reads CLAUDE.md live but CLAUDE.md is outside t2c, and the md-survey test regex misses single-quoted ROOT / paths.

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-11a (claude-code/claude-opus-5-5): closed: Fixed in 844afee: survey regex catches single-quoted ROOT / paths and finds tk301; tk301 is a records reader (CLAUDE.md stays out of t2c). Sabotage red. Gate COVERED.
  residual risk: none
