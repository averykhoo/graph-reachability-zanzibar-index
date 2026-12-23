---
type: Task
id: TK-337
title: Read-scope guard fails tests-tile when the partition shifts (importlib.metadata root listing)
brief: latent; any collected-count change can trip it; do not relax the guard
pri: LATER
state: closed
deps: []
source: session 2026-12-14b
created: 2026-12-14
moved: 2026-12-23a
updated: 2026-12-23a
status: deprecated
closed: 2026-12-23a
---

Latent failure found 2026-12-14b during TK-336: when the tests-tile partition shifts (a collected-count change), `tests-tile:2/4` and `3/4` each failed one test with `list ./ (holds an excluded file)` raised by `scripts/read_scope_guard.py::_Guard.hook` while running `tests/test_tk185_lint_gate_versions.py` (`test_environment_line_names_python_and_each_installed_version`, the first `importlib.metadata` caller in that tile).

Cause (REASONED, partly observed): the first importlib.metadata call in a tile re-lists the repo root when the root directory's mtime changed (importlib.metadata caches per path mtime), and the guard treats a listing of a directory that holds an excluded file as a read. All other tests passed. Partition- and timing-dependent, so any change of the collected count can trip it.

Evidence: docs/tk336-ci-gate-lock-red-2026-12-14.md section Fix; .scratch/tk336/ (gitignored; the doc holds the finding).

Fix direction: make the guard ignore (or the test pre-warm) the importlib.metadata root listing, with a sabotage test; do not edit the expectation.

## Traps

## Read first
- scripts/read_scope_guard.py::_Guard.hook, tests/test_tk185_lint_gate_versions.py, docs/tk336-ci-gate-lock-red-2026-12-14.md

## Log

- 2026-12-22a (claude-code/claude-opus-5-6): Fixed and independently verified in a scratch clone (guard ignores only importlib.metadata own root listing; both halves of that exemption checked by mutation). Landed on local master with TK-338; owed: the full gate. Next: gate, then close.
- 2026-12-23a (claude-code/cloud): closed: Landed 3314895, pushed to master 2026-12-23. gate 51218709474, fuzz 51218709510, canary 51218709466, docs 51218709493 all success on master at 6f98ca9 (Linux CI; no local gate on that commit).
