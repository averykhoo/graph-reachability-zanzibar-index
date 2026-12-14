---
type: Task
id: TK-338
title: 'Gate: verify.sh reports every gate_lock acquire failure as "another run holds the lock"; tell a held lock from any other error'
pri: LATER
state: open
deps: []
source: session 2026-12-14b
created: 2026-12-14
moved: 2026-12-14b
updated: 2026-12-14b
---

Found in TK-336 (2026-12-14b). formal/verify.sh prints "FAIL: refusing to start <phase> while another gate run holds the <class> lock" for ANY non-zero exit of `scripts/gate_lock.py acquire` (a7b4542 line ~435), so on CI a "Permission denied" on a non-runnable ZANZIBAR_PY read as a lock collision and misdirected the diagnosis. Fix: distinguish a held lock (a dedicated exit code from gate_lock.py) from any other failure, and print the underlying error. Sabotage both paths. Evidence: docs/tk336-ci-gate-lock-red-2026-12-14.md. Also minor, same area: tests/test_gate_lock.py first heartbeat test accepts winpid "-" on MSYS too (verifier note .scratch/tk336/verify-ef03b0d.md); tighten to "-" only off MSYS.
