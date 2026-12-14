# TK-336: CI gate red at a7b4542 (tests/test_gate_lock.py) -- 2026-12-14

Status: ACTIVE-PLAN (docs/README.md section 3). Owner of the work: session 2026-12-14b.
Labels: READ = first-hand; REASONED; UNVERIFIED.

## Root cause (READ, `.scratch/ci-watch/a7b4542-49191420303-failed.log`, 2026-12-14)

The CI log's own lines name it, and the earlier REASONED hypothesis (inner verify.sh refused by
the outer tile's lock) is WRONG:

    formal/verify.sh: line 298: /tmp/pytest-of-runner/.../fakepy.sh: Permission denied
    formal/verify.sh: line 435: /tmp/pytest-of-runner/.../fakepy.sh: Permission denied
    FAIL: refusing to start 'tests-tile:1/4' while another gate run holds the 'tests' lock.

- `tests/test_gate_lock.py::_verify_with_held_lock` made the fake `ZANZIBAR_PY` with
  `Path.write_bytes` (mode 0644). Windows has no exec bits, so it ran locally; on Linux CI bash
  cannot exec it.
- `formal/verify.sh::gate_tree_id` runs `$PY gate_status.py --tree-id` (line ~298, READ): it
  failed, so `tree=unknown` (the WARN). Not a shallow-checkout or git problem; the WARN's own
  "Reason:" is the Permission denied. `tree=unknown` does not affect lock keying (locks are per
  class under `ZANZIBAR_GATE_RUNS_DIR`, a per-test tmp dir, so the outer tile's lock is never seen).
- The lock acquire (`$PY scripts/gate_lock.py acquire`, line ~435) failed for the same reason, and
  verify.sh reports ANY acquire failure as "another gate run holds the lock" (misleading message,
  not changed here). Every allowed-run case then lacked the FAKEPY line; refused cases still passed.
  That is why exactly the allowed cases failed (matrix False rows, guard tests, armed-fact test).

Why it passed locally: Windows; exec bit is not enforced (READ: 48 passed locally).

## Reproduction (READ, 2026-12-14, WSL Ubuntu, no pytest there)

`.scratch/tk336/repro.py` (pytest-free copy of the fixture; run in WSL on `tests-tile:1/4` with a
held `lake` lock): without chmod -> `rc 1`, "Permission denied" present, "holds the 'tests' lock"
present, no FAKEPY. With `chmod 0o755` -> neither string, run reaches the preflight (it then stops
at WSL's missing pytest, an unrelated limit of that box).

## Fix (REVISED 2026-12-14b: no new test)

`_make_fake_py` helper in tests/test_gate_lock.py: `fake.chmod(0o755)` then
`assert os.access(fake, os.X_OK)`. The first design added `test_the_fake_interpreter_is_runnable`
(one more collected test, so a raised floor). It was DROPPED: adding one test shifts the index-mod-K tile partition, and
in the new partition `tests/test_tk185_lint_gate_versions.py` landed in tiles 2 and 3 where its
first `importlib.metadata` call re-listed the repo root (the root directory's mtime had moved, which
invalidates importlib.metadata's per-mtime path cache) and the read-scope guard
(`scripts/read_scope_guard.py::_Guard.hook`) failed it with `list ./ (holds an excluded file)`: tests-tile:2/4 and 3/4,
1 error each (all other tests passed). That is a LATENT hazard, partition- and timing-dependent and
unrelated to TK-336: any change of the collected count can trip it. Not fixed here; see the task comment.
The count stays 4833, so verify.sh and FINAL_REVIEW.md are unchanged by this task.

## Sabotage (READ, honest)

- `.scratch/tk336/sab.py` in WSL (2026-12-14, earlier in the session): fake without chmod ->
  `rc 126, Permission denied, no FAKEPY`; with chmod -> `rc 0, FAKEPY`. That is the CI failure itself.
- The assert in the helper cannot go red on Windows: `.scratch/tk336/sab2.py` shows
  `os.access(f, os.X_OK) == True` for a 0644 file here. WSL would not start again late in the
  session (CreateVm timeout, loaded box), so the Linux half of the new assert was NOT re-observed;
  it is UNVERIFIED until CI. The fixture's own fix (the chmod) is the verified part.

## Gate state (session 2026-12-14b, first-hand READ from the ledger and logs)

Final tree: tests/test_gate_lock.py edited only (verify.sh and FINAL_REVIEW.md back to HEAD; count 4833).
- test_gate_lock.py alone: 48 passed (that was with the first, 4834 design; the helper assert was added after).
- lean PASSED, conf-tile 1/5..5/5 PASSED (`.gate-runs/20261214-14*..15*`), tests-tile 1/4, 2/4, 4/4 PASSED
  first time; tests-tile:3/4 was RED once (40 failed) with every failure an exit status 3221225794
  (0xC0000142, STATUS_DLL_INIT_FAILED: process spawn failed on a box running several other sessions'
  suites) and PASSED on a lone re-run (`.gate-runs/20261214-172300-tests-tile-3of4.log`).
- records: see the TK-336 comment.
- Earlier 4834-design runs: tests tiles 2 and 3 each failed with ONE read-scope-guard error (see Fix). Not repeated.
Next: owner pushes, then watch CI at the pushed SHA; the new assert's Linux side is UNVERIFIED until then.

## Round 2 (2026-12-14b, after 81aa562 and the CI run on it): the other 2 of 25 failures

81aa562's chmod cleared 23 of the 25 Linux failures. The other 2 were
`tests/test_gate_lock.py::test_the_heartbeat_keeps_a_live_lock_and_dies_with_its_owner` and
`::test_the_heartbeat_stops_once_the_lock_is_no_longer_its_own`: `ValueError: not enough values to
unpack (expected 2, got 1)` with `cat: /proc/<pid>/winpid: No such file or directory`.

- Cause (READ): `_OWNER_SH` printed `"$! $(cat /proc/$!/winpid)"`; `/proc/<pid>/winpid` exists
  only under MSYS/Git Bash. `_stop` and the first test also called `taskkill`, a Windows tool.
- Fix (READ): `_OWNER_SH` prints `<pid> <winpid or ->`; new `tests/test_gate_lock.py::_kill_owner`
  uses `taskkill /PID <winpid>` where a winpid exists, else `os.kill(pid, 9)`; `_stop` takes the pid
  too. The assertions are unchanged (owner killed hard, heartbeat exits 0 by itself, lock stolen
  afterwards). `scripts/gate_heartbeat.sh` itself is portable (`kill -0`, `touch -c`, `tr`, `grep`):
  no Windows assumption, no change. The tests still run on both shells (none skipped); count 4833.
- Windows (READ, 2026-12-14): `tests/test_gate_lock.py` 47 passed, rc 0 (`.scratch/tk336/win_gate_lock_round2.log`).
- Linux (READ, honest limits): pytest could NOT be installed in WSL. The distro python3 (3.14)
  has no pip or ensurepip, python3-venv is missing, and the two ways around that (running
  get-pip.py, or a downloaded pip wheel) were refused by the session's permission classifier. So
  no Linux pytest run exists, before or after. What WAS run on real Linux (WSL, no installs): the
  pytest-free `.scratch/tk336/linux_owner_probe.py`, which takes `_OWNER_SH` out of a given test
  file, spawns it, starts the real `scripts/gate_heartbeat.sh`, SIGKILLs the owner and waits for
  the heartbeat (`.scratch/tk336/linux_probe.log`, output interleaved by stderr):
  a7b4542/81aa562 `_OWNER_SH` -> owner line `'693 \n'`, `RED unpack: not enough values to unpack`
  (the CI failure, reproduced); fixed `_OWNER_SH` -> `'697 -\n'`, SIGKILL by pid, `hb exit: 0`.
  UNVERIFIED until CI: the two pytest tests themselves on Linux.
