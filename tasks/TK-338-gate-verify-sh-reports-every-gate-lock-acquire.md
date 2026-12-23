---
type: Task
id: TK-338
title: 'Gate: verify.sh reports every gate_lock acquire failure as "another run holds the lock"; tell a held lock from any other error'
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

Found in TK-336 (2026-12-14b). formal/verify.sh prints "FAIL: refusing to start <phase> while another gate run holds the <class> lock" for ANY non-zero exit of `scripts/gate_lock.py acquire` (a7b4542 line ~435), so on CI a "Permission denied" on a non-runnable ZANZIBAR_PY read as a lock collision and misdirected the diagnosis. Fix: distinguish a held lock (a dedicated exit code from gate_lock.py) from any other failure, and print the underlying error. Sabotage both paths. Evidence: docs/tk336-ci-gate-lock-red-2026-12-14.md. Also minor, same area: tests/test_gate_lock.py first heartbeat test accepts winpid "-" on MSYS too (verifier note .scratch/tk336/verify-ef03b0d.md); tighten to "-" only off MSYS.

## Log

- 2026-12-22a (claude-code/claude-opus-5-6): Fixed and independently verified: a failed acquire is refused=lock-error with its rc, a held lock stays refused=lock-held, and the phase provably does not start. Minor, open: _OWNER_SH sleeps 120 s, equal to the new wait, so the heartbeat test can still flake under load; the gate-runbook lists a non-executable ZANZIBAR_PY under rc 4 but bash gives 126. Owed: the full gate.
- 2026-12-23a (claude-code/cloud): closed: Landed 3314895, pushed to master 2026-12-23. gate 51218709474, fuzz 51218709510, canary 51218709466, docs 51218709493 all success on master at 6f98ca9 (Linux CI; no local gate on that commit). Minor, left: _OWNER_SH sleeps 120 s, equal to the new wait; the runbook lists a non-executable ZANZIBAR_PY under rc 4 where bash gives 126.
