---
type: Task
id: TK-336
title: 'CI gate red at a7b4542: tests/test_gate_lock.py lock tests refused by the outer tests-tile lock on Linux CI (since 844afee)'
pri: NOW
state: closed
deps: []
source: session 2026-12-14a
created: 2026-12-14
moved: 2026-12-14b
updated: 2026-12-14b
status: deprecated
closed: 2026-12-14b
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

- 2026-12-14b (claude-code/claude-opus-5-5): Owner (2026-12-14b, verbatim): "get the ci green again, what happened to make it go red?"
- 2026-12-14b (claude-code/claude-sonnet-5-5): Doc: docs/tk336-ci-gate-lock-red-2026-12-14.md. LANDED (uncommitted at this comment): tests/test_gate_lock.py::_make_fake_py chmod 0o755 + test_the_fake_interpreter_is_runnable; verify.sh MIN_TESTS_ALL 4834; FINAL_REVIEW.md block regenerated (doc_counts --generate; the hand edit alone left doc_counts --check red). Verified: collect 4834; test_gate_lock.py 48 passed; lean PASSED, conf-tile 1/5 PASSED on this tree. Full gate in progress; verdicts follow in a later comment. UNVERIFIED: the new test cannot go red on Windows; only the pytest-free WSL mirror was seen red. Next: finish gate, commit, then owner decides push and CI watcher.
- 2026-12-14b (claude-code/claude-sonnet-5-5): Doc docs/tk336-ci-gate-lock-red-2026-12-14.md (REVISED design). LANDED: tests/test_gate_lock.py::_make_fake_py chmod 0o755 plus assert os.access X_OK; NO new test (first design added one test: it shifted the tile partition and tests-tile 2/4 and 3/4 each hit one read-scope-guard error on tests/test_tk185_lint_gate_versions.py, a latent partition/timing hazard, NOT fixed here). Count stays 4833, verify.sh and FINAL_REVIEW.md unchanged. Gate on final tree: lean, conf 1-5, tests 1,2,4 PASSED; tests-tile 3/4 red once from 0xC0000142 spawn failures under machine load, PASSED on lone rerun; records pending at this comment. UNVERIFIED: the new assert cannot fire on Windows; Linux half only seen via pytest-free WSL repro. Next: owner push, CI watcher. Follow-up to file: the read-scope guard vs importlib.metadata first-call listing of the repo root.
- 2026-12-14b (claude-code/claude-sonnet-5-5): Round 2 (2026-12-14b). 81aa562 fixed 23 of the 25 Linux CI failures (chmod). The other 2 were the heartbeat tests: _OWNER_SH read /proc/<pid>/winpid (MSYS only) and taskkill. Fix: _OWNER_SH prints '<pid> <winpid|->', new tests/test_gate_lock.py::_kill_owner (taskkill where a winpid exists, else os.kill 9), _stop takes the pid; assertions unchanged, nothing skipped, count 4833. scripts/gate_heartbeat.sh is portable, unchanged. Windows: test_gate_lock.py 47 passed. Linux pytest NOT run: WSL python3.14 has no pip/venv and the classifier refused get-pip and a pip wheel; instead a pytest-free WSL probe (.scratch/tk336/linux_owner_probe.py) showed old _OWNER_SH red (unpack error) and fixed one green (hb exit 0). UNVERIFIED until CI: the two tests on Linux. Doc: docs/tk336-ci-gate-lock-red-2026-12-14.md section Round 2. Latent read-scope-guard failure filed as its own LATER task. Next: owner push, CI watcher at the new sha.
- 2026-12-14b (claude-code/claude-opus-5-5): CI green on ef03b0d (pushed a7b4542..ef03b0d 2026-12-14b): gate 49318849148, docs 49318849193, fuzz 49318849260, canary 49318849540 all success (watcher .scratch/ci-watch/ef03b0d.md; coordinator re-read gh run list). Cause: 844afee tests - fake ZANZIBAR_PY without exec bit (23) + MSYS-only winpid/taskkill in heartbeat tests (2). Fixes 81aa562, ef03b0d. Doc docs/tk336-ci-gate-lock-red-2026-12-14.md.
- 2026-12-14b (claude-code/claude-opus-5-5): closed: CI green on ef03b0d; fixes 81aa562 + ef03b0d
  residual risk: none
