---
type: Task
id: TK-411
title: The full-scale test modules fail to collect on Windows (import fcntl)
brief: fcntl is Linux-only; do not fix with a silent skip
pri: LATER
state: open
deps: []
source: session 2026-12-28a
created: 2026-12-28
moved: 2026-12-28a
updated: 2026-12-28a
---

Seen 2026-12-28 on `ce72a8a`: on Windows `pytest tests/ --collect-only` gives 4 collection errors (test_tk334_full_scale, test_tk362_oracle_referee, test_tk363_full_scale_run, test_tk363_last_look). `benchmarks/full_scale.py` and `benchmarks/full_scale_run.py` import `fcntl` at module level, which Windows lacks. One traceback was read; that all four share the cause is REASONED. `doc_counts --check` is red there for the same reason. CI (Linux) is green.

Done when: a Windows checkout collects the same tests as Linux, or the modules are left out on Windows by a rule that a count floor still sees.

## Traps

- A silent skip on Windows is how coverage leaks out of a gate (CLAUDE.md, the PostgreSQL leg).

## Read first

- benchmarks/full_scale.py; benchmarks/full_scale_run.py; tests/test_tk334_full_scale.py

## Log
