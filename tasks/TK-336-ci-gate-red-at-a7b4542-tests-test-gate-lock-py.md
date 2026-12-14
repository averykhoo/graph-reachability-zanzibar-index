---
type: Task
id: TK-336
title: 'CI gate red at a7b4542: tests/test_gate_lock.py lock tests refused by the outer tests-tile lock on Linux CI (since 844afee)'
pri: LATER
state: open
deps: []
source: session 2026-12-14a
created: 2026-12-14
moved: 2026-12-14a
updated: 2026-12-14a
---

CI gate red on master at a7b4542 (pushed 2026-12-14a): tests/test_gate_lock.py fails on all four Linux tests tiles

First pushed with 844afee (TK-319 + TK-329: class locks with heartbeat, read-scope guard). The previous pushed commit, c0d5555, was green on gate.yml. Locally the full gate covered a7b4542 (gate_status.py, 2026-12-14). So this is red in CI only.

## Evidence (first-hand from gh, watch-only watcher, 2026-12-14)
- gate.yml run 49191420303: FAILURE. fuzz 49191420278, canary 49191420252 and docs 49191420263: success.
- tests (1): 5 failed, 1204 passed. tests (4): 6 failed, 1202 passed. tests (2)/(3): failed, counts not read.
- First error: `tests/test_gate_lock.py::test_the_lock_matrix_end_to_end[lake-lean-tests-tile:1/4-False]` expects `FAKEPY: preflight stopped after the lock`; output is instead `WARN: cannot identify the working tree, so this run's ledger row will record tree=unknown` then `FAIL: refusing to start 'tests-tile:1/4' while another gate run holds the 'tests' lock.`
- Also failing: `test_verify_sh_refuses_a_disarmed_guard[...]`, `test_verify_sh_and_the_guard_agree_on_the_off_switch[...]`, `test_an_armed_run_records_the_guard_fact`, other `test_the_lock_matrix_end_to_end[...]` cases; tests (4) shows `refused=lock-held:lake` rows where a test expects its own.

## Hypothesis (REASONED, not verified)
The inner verify.sh these tests spawn is refused by the lock held by the OUTER verify.sh tests-tile run in the same CI job (the tests lock), probably because on the CI checkout the tree cannot be identified ("tree=unknown"), so the tests' isolated lock/ledger dir is not used or not keyed apart. Locally the same tests pass, so look for what differs on the Actions runner (git safe.directory / shallow checkout / env var the tests set to isolate the lock dir). Fix the test isolation or verify.sh, not the expectations.

## Traps

## Read first
- tests/test_gate_lock.py, scripts/gate_lock.py, formal/verify.sh (lock + tree id), .github/workflows/gate.yml

## Log
