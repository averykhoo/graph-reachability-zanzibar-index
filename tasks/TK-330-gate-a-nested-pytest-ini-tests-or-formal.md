---
type: Task
id: TK-330
title: 'Gate: a nested pytest.ini (tests/ or formal/conformance/) would move rootdir and silently skip the root conftest (read-scope guard + TK120 check); pass -c/--rootdir in verify.sh'
pri: NOW
state: closed
deps: []
source: session 2026-12-11a
created: 2026-12-11
moved: 2026-12-23a
updated: 2026-12-23a
status: deprecated
closed: 2026-12-23a
---

Gate: a nested pytest.ini (tests/ or formal/conformance/) would move rootdir and silently skip the root conftest (read-scope guard + TK120 check); pass -c/--rootdir in verify.sh.

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-11a (claude-code/claude-opus-5-5): Owner picked this as NOW, 2026-12-12 (chat answer to the NOW question after TK-319 closed).
- 2026-12-14b (claude-code/claude-opus-5-5): Demoted NOW->LATER 2026-12-14b only to make room: owner asked for CI green first (TK-336). Restore to NOW when TK-336 closes.
- 2026-12-22a (claude-code/claude-sonnet-5-5): LANDED c0d16e7: -c root pytest.ini at all 3 verify.sh pytest calls + doc_counts._collect; tests/test_tk330_nested_pytest_config.py (4 tests, MIN_TESTS_ALL 4833->4837, counts block regenerated); gate-runbook bullet. Measured: nested config becomes inifile; --rootdir alone does not restore root conftest; -c does. Verifier PASS. OWED: full gate (tests tiles, lean, conf) at integration with TK-331, then close. Gap: fuzz.yml pytest call lacks -c (tree test covers). Next: run gate, close.
- 2026-12-22a (claude-code/claude-opus-5-6): Code done and fast-checked; owed: the full gate, then close.
- 2026-12-23a (claude-code/cloud): closed: Landed c0d16e7, pushed to master 2026-12-23. gate 51218709474, fuzz 51218709510, canary 51218709466, docs 51218709493 all success on master at 6f98ca9 (Linux CI; no local gate on that commit). Left: fuzz.yml pytest call has no -c (owner question).
