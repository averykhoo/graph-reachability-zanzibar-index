"""The gate run lock: `scripts/gate_lock.py`, and its wiring into `formal/verify.sh`.

PROPERTY GUARDED, in one sentence: two `formal/verify.sh` runs cannot be in flight at
once, and a run that collides with another CANNOT report success.

WHY THIS EXISTS. On 2026-09-10 a `conf-tile:1/5` phase reported ``EXIT=0`` to its caller
under a log whose last line was ``FAIL: conf (pytest rc=1)``. It was filed as a hole in
`verify.sh`'s own exit-code guard; it was not. Two runs overlapped by ~2.5 minutes and
both redirected into the runbook's then-fixed ``/tmp/p.log``, so the caller got the
PASSING run's honest ``rc`` next to the FAILING run's tail. The full reconstruction, the
ledger arithmetic that proves the overlap, and why staleness is age-based rather than
liveness-based are in the ``scripts/gate_lock.py`` module docstring.

THE END-TO-END SABOTAGE, run 2026-09-10 against the real `verify.sh` before this module
was written -- `lean` backgrounded, then a second `lean` started 8 s later::

    ===== SECOND (colliding) RUN: rc=1 =====
    REFUSED: another gate run holds the lock, so this run has done nothing.
             wanted phase: lean
             held by phase: lean (pid 16744, started 2026-09-10T19:16:28, 7 s ago)
             lock file:     .../.gate-runs/gate.lock
    FAIL: refusing to start 'lean' while another gate run holds the lock.
    ===== FIRST RUN: rc=0 =====
    === lean phase (steps 1-4) PASSED (holes=0, audits=587, pinned=587) ===

and the two ledger rows it produced, which is where a later session will look::

    ...T19:16:35  0    lean  FAILED  t2a:1be126f52276  rc=1 refused=lock-held
    ...T19:16:27  171  lean  PASSED  t2a:1be126f52276  rc=0 holes=0 audits=587 ...

The instrument was controlled: the lock file was confirmed GONE after the incumbent
finished (so the pass was not an artefact of a leaked lock), and the incumbent's own
verdict was unaffected.

THE MUTATION SWEEP over `scripts/gate_lock.py` (the 2026-09-08 rule: a sabotage certifies
ONE case, so weaken the check one plausible way at a time and require a NAMED test to
redden for each). Table in ``test_the_mutation_sweep_table_is_recorded`` below.

WHAT THIS MODULE CANNOT DO. The wiring test reads `verify.sh`'s source rather than running
it -- a mirror instrument in the sense of `docs/sabotage-procedure.md`, and it would stay
green if the lock were wired in a way that parses but does not work. That is exactly what
the end-to-end sabotage above covers, and why its literal output is recorded here rather
than in a throwaway log. Running two real gate phases concurrently inside pytest would
cost several minutes per run and is not in the tile budget.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GATE_LOCK = REPO / "scripts" / "gate_lock.py"
VERIFY_SH = REPO / "formal" / "verify.sh"

REFUSED = 3


def run(*args):
    """Invoke the tool exactly as `verify.sh` does: as a subprocess, on its exit code."""
    return subprocess.run(
        [sys.executable, str(GATE_LOCK), *args],
        capture_output=True, text=True, cwd=str(REPO),
    )


def acquire(lock, owner, phase="lean", stale_after=None):
    args = ["acquire", str(lock), "--phase", phase, "--owner", owner]
    if stale_after is not None:
        args += ["--stale-after", str(stale_after)]
    return run(*args)


def release(lock, owner):
    return run("release", str(lock), "--owner", owner)


def age_the_lock(lock: Path, seconds: float) -> None:
    """Backdate a held lock by rewriting its `started` field AND its mtime.

    Both, because `_read_holder` takes the NEWER of `started` and the mtime (the heartbeat,
    TK-319) -- ageing only one of them would leave a lock that is still fresh.
    """
    body = lock.read_text(encoding="utf-8")
    out = []
    for line in body.splitlines():
        if line.startswith("started="):
            out.append("started=%.3f" % (time.time() - seconds))
        else:
            out.append(line)
    lock.write_text("\n".join(out) + "\n", encoding="utf-8")
    old = time.time() - seconds
    os.utime(lock, (old, old))


# --------------------------------------------------------------------------- #
# 1. The core exclusion
# --------------------------------------------------------------------------- #

def test_acquire_on_a_clean_dir_creates_the_lock_and_records_who_holds_it(tmp_path):
    lock = tmp_path / "sub" / "gate.lock"          # parent does not exist yet
    done = acquire(lock, "owner-A", phase="conf-tile:1/5")
    assert done.returncode == 0, done.stderr
    assert lock.exists()
    body = lock.read_text(encoding="utf-8")
    assert "owner=owner-A" in body
    assert "phase=conf-tile:1/5" in body
    assert "started=" in body


def test_a_second_acquire_while_held_is_refused_and_exits_nonzero(tmp_path):
    """THE headline property. If this test ever passes with returncode 0, the gate can
    run two phases at once and a shared caller-side log can again produce EXIT=0 over
    another run's failure."""
    lock = tmp_path / "gate.lock"
    assert acquire(lock, "owner-A").returncode == 0
    second = acquire(lock, "owner-B", phase="tests-tile:2/4")
    assert second.returncode == REFUSED, second.stdout + second.stderr
    assert "REFUSED" in second.stderr


def test_the_refusal_names_the_incumbent_and_the_lock_path(tmp_path):
    """A refusal that does not say WHO holds it or WHERE the file is turns into a
    deleted lock file or a re-run loop. Actionability is part of the mechanism."""
    lock = tmp_path / "gate.lock"
    assert acquire(lock, "owner-A", phase="lean").returncode == 0
    err = acquire(lock, "owner-B", phase="conf-tile:3/5").stderr
    assert "lean" in err                      # the incumbent phase
    assert "conf-tile:3/5" in err             # the phase that was refused
    assert str(lock) in err or lock.name in err
    assert "delete the lock file" in err      # the escape hatch, stated


def test_a_refusal_is_a_refusal_and_not_a_crash(tmp_path):
    """Nonzero is not enough: a traceback is also nonzero, and would mean the operator
    is reading a bug report instead of an instruction."""
    lock = tmp_path / "gate.lock"
    assert acquire(lock, "owner-A").returncode == 0
    second = acquire(lock, "owner-B")
    assert second.returncode == REFUSED
    assert "Traceback" not in second.stderr


# --------------------------------------------------------------------------- #
# 2. Release, and the one way release could hand the gate to two runs
# --------------------------------------------------------------------------- #

def test_release_by_the_owner_frees_the_lock_for_the_next_run(tmp_path):
    lock = tmp_path / "gate.lock"
    assert acquire(lock, "owner-A").returncode == 0
    assert release(lock, "owner-A").returncode == 0
    assert not lock.exists()
    assert acquire(lock, "owner-B").returncode == 0


def test_release_by_a_different_owner_refuses_and_leaves_the_lock_in_place(tmp_path):
    """The steal-safety property. A run whose lock was stolen while it was merely slow
    (not dead) must not, on its way out, unlink the lock now held by a LIVE run --
    that would start a second run alongside it via the mechanism meant to prevent
    exactly that."""
    lock = tmp_path / "gate.lock"
    assert acquire(lock, "owner-A").returncode == 0
    done = release(lock, "owner-B")
    assert done.returncode == REFUSED, done.stdout
    assert lock.exists(), "a foreign release removed the incumbent's lock"
    assert "owner-A" in done.stderr


def test_releasing_a_lock_that_is_already_gone_succeeds_quietly(tmp_path):
    """`verify.sh` releases from its EXIT trap, which runs on every path including ones
    where the lock was never taken or was stolen. The ledger rule applies: bookkeeping
    must never change a verdict, so this is a success, not an error."""
    lock = tmp_path / "gate.lock"
    assert release(lock, "owner-A").returncode == 0


# --------------------------------------------------------------------------- #
# 3. Staleness -- recovery from a SIGKILLed run, and its boundary
# --------------------------------------------------------------------------- #

def test_a_stale_lock_is_stolen_so_a_killed_run_cannot_brick_the_gate(tmp_path):
    lock = tmp_path / "gate.lock"
    assert acquire(lock, "owner-A", phase="lean").returncode == 0
    age_the_lock(lock, 7200)                   # older than the 3600 s default
    done = acquire(lock, "owner-B", phase="conf-tile:1/5")
    assert done.returncode == 0, done.stderr
    assert "owner=owner-B" in lock.read_text(encoding="utf-8")


def test_a_steal_is_announced_and_never_silent(tmp_path):
    """A silent steal is this repo's house failure mode wearing a different hat: the one
    case where the lock hands the gate to two live runs is a wrong staleness call, and
    the operator can only catch it if it is printed."""
    lock = tmp_path / "gate.lock"
    assert acquire(lock, "owner-A", phase="lean").returncode == 0
    age_the_lock(lock, 7200)
    out = acquire(lock, "owner-B").stdout
    assert "STALE LOCK STOLEN" in out
    assert "lean" in out                       # who it was taken from
    assert "STOP" in out                       # what to do if that run is alive


def test_a_lock_just_under_the_threshold_is_NOT_stolen(tmp_path):
    """The negative control for the test above. Without it, a mutation that steals
    unconditionally passes the steal tests and disables the whole lock."""
    lock = tmp_path / "gate.lock"
    assert acquire(lock, "owner-A").returncode == 0
    age_the_lock(lock, 60)
    done = acquire(lock, "owner-B", stale_after=3600)
    assert done.returncode == REFUSED, done.stdout
    assert "STALE LOCK STOLEN" not in done.stdout


def test_the_staleness_threshold_is_many_heartbeats_long(tmp_path):
    """Provenance floor (durability rank 3). Since TK-319 (2026-12-11) the age judged is the
    heartbeat's, not the run's (live tiles ran 3046-5120 s that day, past the old 3600 s
    run-age threshold), so the floor is a number of MISSED BEATS: at least 10, so scheduling
    slack on a loaded box can never look like death. verify.sh's default interval must be
    the module's HEARTBEAT_S, or the two numbers drift apart silently."""
    sys.path.insert(0, str(REPO / "scripts"))
    try:
        import gate_lock
    finally:
        sys.path.pop(0)
    assert gate_lock.DEFAULT_STALE_AFTER_S >= 10 * gate_lock.HEARTBEAT_S
    src = VERIFY_SH.read_text(encoding="utf-8")
    assert f'GATE_HEARTBEAT_S="${{ZANZIBAR_GATE_HEARTBEAT_S:-{gate_lock.HEARTBEAT_S}}}"' in src


# --------------------------------------------------------------------------- #
# 4. A damaged lock file -- fail closed while fresh, recoverable when old
# --------------------------------------------------------------------------- #

def test_a_corrupt_but_fresh_lock_is_refused_rather_than_overwritten(tmp_path):
    """Fail-closed. A lock whose body is garbage may still belong to a live run, so
    "I cannot read it" must not become "therefore it is mine"."""
    lock = tmp_path / "gate.lock"
    lock.write_text("this is not a lock body\n", encoding="utf-8")
    done = acquire(lock, "owner-B")
    assert done.returncode == REFUSED, done.stdout
    assert lock.read_text(encoding="utf-8").startswith("this is not")


def test_a_corrupt_and_old_lock_is_recoverable_by_age(tmp_path):
    """The other side of the same coin: a garbled lock must not jam the gate forever."""
    lock = tmp_path / "gate.lock"
    lock.write_text("this is not a lock body\n", encoding="utf-8")
    old = time.time() - 7200
    os.utime(lock, (old, old))
    done = acquire(lock, "owner-B")
    assert done.returncode == 0, done.stderr
    assert "owner=owner-B" in lock.read_text(encoding="utf-8")


def test_an_empty_owner_token_is_refused(tmp_path):
    """Every lock would otherwise share the owner ``''`` and any run could release any
    other run's lock."""
    lock = tmp_path / "gate.lock"
    done = run("acquire", str(lock), "--phase", "lean", "--owner", "   ")
    assert done.returncode != 0


# --------------------------------------------------------------------------- #
# 5. The wiring -- a lock nothing calls guards nothing
# --------------------------------------------------------------------------- #

def test_verify_sh_acquires_the_lock_before_doing_any_phase_work():
    """Scope assertion, per `docs/sabotage-procedure.md` "assert the SCOPE it claims".
    The tool can be perfect and unwired; that is a silently-passing gate, which is the
    class of defect this whole file belongs to."""
    src = VERIFY_SH.read_text(encoding="utf-8")
    assert "scripts/gate_lock.py" in src, "verify.sh no longer calls the lock at all"
    assert "gate_lock.py\" acquire" in src or "gate_lock.py' acquire" in src
    acq = src.index('acquire "$(gate_lock_file "$_cls")"')   # one per class (TK-319)
    # It must be taken BEFORE the phase dispatch, or a colliding run does its work and
    # only then discovers it was not allowed to.
    dispatch = src.index('case "$PHASE" in\n  lean)')
    assert acq < dispatch, "the lock is taken after the phase dispatch"


def test_verify_sh_releases_the_lock_from_its_exit_trap():
    """Released anywhere else and the lock leaks on the ~30 `exit 1` paths -- which are
    precisely the runs after which someone immediately re-runs the phase."""
    src = VERIFY_SH.read_text(encoding="utf-8")
    trap_at = src.index("gate_on_exit() {")
    trap_end = src.index("trap 'gate_on_exit $?' EXIT")
    body = src[trap_at:trap_end]
    assert "gate_lock.py" in body and "release" in body


def test_verify_sh_only_releases_a_lock_it_actually_holds():
    """`GATE_LOCKS_HELD` is what stops a REFUSED run from releasing the incumbent's lock
    on its way out -- the same defect as the foreign-release test above, one layer up.
    Since TK-319 (2026-12-11) a run may hold several class locks, so it is a LIST of the
    classes this run acquired, appended only after a successful acquire, and the trap
    releases exactly those (a run refused on its 2nd class releases its 1st)."""
    src = VERIFY_SH.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert 'GATE_LOCKS_HELD=""' in src
    trap_at = src.index("gate_on_exit() {")
    loop = src.index('for _cls in $GATE_LOCKS_HELD; do', trap_at)
    rel = src.index('gate_lock.py" release "$_lf"', loop)
    assert trap_at < loop < rel
    acq = src.index('acquire "$(gate_lock_file "$_cls")"')
    held = src.index('GATE_LOCKS_HELD="${GATE_LOCKS_HELD:+$GATE_LOCKS_HELD }$_cls"', acq)
    assert src.index("exit 1", acq) < held, "a class is recorded as held before its acquire succeeded"


def test_the_lock_lives_beside_the_run_ledger_and_is_therefore_gitignored():
    """`.gate-runs/` is gitignored for reasons that are load-bearing for the tree id (a
    tracked lock file would sit inside its own hash). A lock written anywhere tracked
    would move `t2c` on every run and stale every tile."""
    src = VERIFY_SH.read_text(encoding="utf-8")
    assert """gate_lock_file() { printf '%s/gate-%s.lock' "$GATE_RUNS_DIR" "$1"; }""" in src
    ignored = (REPO / ".gitignore").read_text(encoding="utf-8")
    assert ".gate-runs/" in ignored


def test_the_steal_claims_a_stale_lock_by_RENAME_rather_than_UNLINK():
    """The one property the sweep below found UNPINNED, now pinned as well as it can be.

    Two processes that both judge a lock stale must not both proceed. Stealing by
    ``unlink`` then ``create`` allows exactly that -- and worse, the loser's unlink can
    remove the WINNER's fresh lock, handing the gate to two runs via the mechanism that
    exists to prevent it. Claiming by ``os.rename`` means only the process whose rename
    succeeds continues.

    ⚠ THIS IS A MIRROR INSTRUMENT (`docs/sabotage-procedure.md`): it reads the subject's
    own source, so it pins the SHAPE of the steal and not its behaviour under a real
    race. It exists because the sweep showed the behavioural tests do not notice --
    mutation 10 below is INERT -- and because a genuinely concurrent two-stealer test
    would be timing-dependent, i.e. a flaky test inside the gate, which is a worse
    trade. What is NOT claimed: that the rename path was observed to win a real race.
    """
    src = GATE_LOCK.read_text(encoding="utf-8")
    steal = src[src.index("    grave = "):src.index("def release")]
    assert "os.rename(path, grave)" in steal
    assert "os.unlink(path)" not in steal, "the steal no longer claims the lock atomically"


def test_the_mutation_sweep_table_is_recorded():
    """The sweep is evidence, so it is tracked, not left in a gitignored log (CLAUDE.md:
    "if a run is evidence, it goes in a tracked file the same hour").

    Eleven plausible weakenings of `scripts/gate_lock.py`, applied one at a time, the
    whole module run against each (2026-09-10, ``pytest -x``, so the name is the FIRST
    test to redden, not the only one). Control: unmutated, ``19 passed``::

      1  acquire: steal regardless of age           -> a_second_acquire_while_held...
      2  acquire: never steal (drop the stale path) -> a_stale_lock_is_stolen...
      3  _create: O_CREAT without O_EXCL            -> a_second_acquire_while_held...
      4  acquire: steal silently (drop the notice)  -> a_steal_is_announced...
      5  release: unlink without the owner check    -> release_by_a_different_owner...
      6  release: report an absent lock as an error -> releasing_a_lock_that_is_already_gone...
      7  DEFAULT_STALE_AFTER_S = 60                 -> the_staleness_threshold_is_longer...
                                                       (since TK-319: ..._is_many_heartbeats_long)
      8  _read_holder: unparsable body -> absent    -> a_corrupt_and_old_lock_is_recoverable...
      9  refusal message drops the incumbent phase  -> the_refusal_names_the_incumbent...
     10  steal by unlink instead of atomic rename   -> INERT at sweep time; now
                                                       the_steal_claims_a_stale_lock_by_RENAME...
     11  drop the empty-owner check                 -> an_empty_owner_token_is_refused

    TEN of eleven reddened a named test. **Mutation 10 reddened nothing**, and that is
    the finding rather than a gap to round off (`docs/sabotage-procedure.md`, "The INERT
    change"): no behavioural test in this module can see the difference between an atomic
    and a non-atomic steal, because the difference only appears when two runs steal at
    once. ``test_the_steal_claims_a_stale_lock_by_RENAME_rather_than_UNLINK`` above is
    the structural pin added in response, with its limits stated.

    ⚠ Mutation 10 also caught the INSTRUMENT first. Written as
    ``os.unlink(path); grave = None`` it appeared to redden a named test -- but only
    because the later ``os.unlink(grave)`` then raised ``TypeError``, which is not the
    ``OSError`` that path catches. A crash is not a property. Rewritten as the weakening a
    contributor would actually make (plain ``os.unlink(path)``), it went inert. A sweep
    row can be green for the wrong reason exactly as easily as a test can.

    Mutation 3 is the one to keep in mind: dropping ``O_EXCL`` leaves a tool that behaves
    normally in every single-run test and fails only under the race it exists to prevent.
    """


# --------------------------------------------------------------------------- #
# 6. The lock SPLIT (TK-319, 2026-12-11) -- end to end against the real verify.sh
# --------------------------------------------------------------------------- #
# Owner, 2026-12-11: "Can you run the python gate concurrently to the lean test?". The
# lock is now one file per CLASS: `lake` (lean + every conf phase: lean's step 3 rebuilds
# zcli, the conf tiles spawn it -- the 0xC0000142 race in scripts/gate_lock.py's
# docstring), `tests` (the tests tiles: no zcli, no .lake), `records`; `all` takes all three.
# These run the real verify.sh against a lock a fake incumbent holds (a fresh lock file in a
# temporary ZANZIBAR_GATE_RUNS_DIR, so the real ledger is untouched). An ALLOWED run is
# stopped right after the lock by a ZANZIBAR_PY wrapper that fails the preflight's
# dependency import, so the test proves "got past the lock" without running a phase.
# SABOTAGE 2026-12-11 (each restored, sha256-checked), literal output:
#   tests tiles put back in the lake class -> 2 failed, 7 passed:
#     FAILED ...[lake-lean-tests-tile:1/4-False]  (assert 'REFUSED' not in "...ake' lock.")
#     FAILED ...[tests-tests-tile:2/4-tests-tile:1/4-True]
#       (assert 'REFUSED: another gate run holds the lock' in "...")
#   conf tiles moved to the tests class    -> 3 failed, 6 passed:
#     FAILED ...[lake-lean-conf-tile:1/5-True], ...[lake-conf-tile:2/5-conf-tile:1/5-True]
#       (assert 'REFUSED: another gate run holds the lock' in "...")
#     FAILED ...[tests-tests-tile:2/4-conf-tile:1/5-False]  (assert 'REFUSED' not in "...sts' lock.")
#   (TK-319 verifier A1) `all` taking "lake tests" (records dropped) -> 1 failed, 10 passed:
#     FAILED ...[records-records-all-True]: `all` got both locks and reached the fake preflight
#       (assert 'REFUSED: another gate run holds the lock' in "... FAKEPY: preflight stopped ...")
#   `all` taking "tests records" (lake dropped) -> 1 failed, 10 passed:
#     FAILED ...[lake-lean-all-True], the same assertion (all's lean could race a conf tile).
import shutil  # noqa: E402

import pytest  # noqa: E402

BASH = shutil.which("bash")


def _make_fake_py(tmp_path: Path) -> Path:
    fake = tmp_path / "fakepy.sh"
    real = Path(sys.executable).as_posix()
    fake.write_bytes((
        "#!/bin/bash\n"
        'case "$*" in *"import pytest, sqlmodel, hypothesis"*) '
        'echo "FAKEPY: preflight stopped after the lock"; exit 1 ;; esac\n'
        f'exec "{real}" "$@"\n').encode())
    # The exec bit (TK-336): write_bytes makes 0644, which Windows ignores and Linux does not.
    # Without it verify.sh cannot run $PY on CI ("Permission denied", tree=unknown), and the
    # failed lock acquire reads as "another gate run holds the lock".
    fake.chmod(0o755)
    # TK-336: assert it, so a regression says why. SABOTAGE 2026-12-14: with the chmod deleted
    # this assert is false on Linux (WSL repro `.scratch/tk336/sab.py`: rc 126, Permission denied,
    # no FAKEPY) and cannot fire on Windows, which has no exec bits.
    assert os.access(fake, os.X_OK), 'the fake ZANZIBAR_PY must be executable (TK-336)'
    return fake


def _verify_with_held_lock(tmp_path: Path, held_class: str, held_phase: str, phase: str,
                           extra_env: dict | None = None):
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / f"gate-{held_class}.lock").write_text(
        f"owner=incumbent\nphase={held_phase}\npid=1\nstarted={time.time():.3f}\nstamp=now\n",
        encoding="utf-8")
    fake = _make_fake_py(tmp_path)
    env = dict(os.environ, ZANZIBAR_GATE_RUNS_DIR=runs.as_posix(), ZANZIBAR_PY=fake.as_posix())
    env.pop("ZANZIBAR_GATE_LOG_CHILD", None)
    env.pop("ZANZIBAR_GATE_RUN_LOG", None)
    env.pop("ZANZIBAR_SCOPE_GUARD", None)
    env.pop("PYTEST_ADDOPTS", None)
    env.update(extra_env or {})
    out = subprocess.run([BASH, str(VERIFY_SH), phase], cwd=REPO, env=env, capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=300)
    rows = [ln for ln in (runs / "ledger.tsv").read_text(encoding="utf-8").splitlines()
            if ln and not ln.startswith("#")]
    left = sorted(p.name for p in runs.glob("gate-*.lock"))
    return out, rows, left


_MATRIX = [
    # (incumbent class, incumbent phase, new phase, refused?)
    ("lake", "lean", "conf-tile:1/5", True),
    ("lake", "lean", "lean", True),
    ("lake", "conf-tile:2/5", "conf-tile:1/5", True),
    ("lake", "lean", "tests-tile:1/4", False),
    ("lake", "lean", "records", False),
    ("tests", "tests-tile:2/4", "tests-tile:1/4", True),
    ("tests", "tests-tile:2/4", "conf-tile:1/5", False),
    ("tests", "tests-tile:2/4", "all", True),
    ("records", "records", "records", True),
    # `pg` wipes the DSN's database, so it shares the tests tiles' class (TK-343). SABOTAGE
    # 2026-12-23 (restored): `|pg` dropped from that class -> 2 failed: both rows
    # below (`gate-lake.lock (phase pg)` acquired beside the tile, refused beside lean).
    ("tests", "tests-tile:2/4", "pg", True),
    ("lake", "lean", "pg", False),
    # A pg tile and the merge of their files share it too (TK-343).
    ("tests", "tests-tile:2/4", "pg-tile:1/4", True),
    ("lake", "lean", "pg-tile:1/4", False),
    ("tests", "tests-tile:2/4", "pg-merge:4", True),
    ("lake", "lean", "pg-merge:4", False),
    # `all` takes every class (TK-319 verifier A1, 2026-12-11): it must be refused by each.
    ("lake", "lean", "all", True),
    ("records", "records", "all", True),
]


# --------------------------------------------------------------------------- #
# 6b. A held lock is not the only way an acquire fails (TK-338)
# --------------------------------------------------------------------------- #
# On CI (2026-12-14, TK-336) a non-executable ZANZIBAR_PY made every acquire fail with
# "Permission denied", and verify.sh printed "another gate run holds the lock" for it.
# gate_lock.py now exits 3 for a HELD lock and 4 for any other failure; verify.sh branches
# on the code. SABOTAGE 2026-12-23 (each restored, sha256-checked), literal output:
#   verify.sh `[ "$_lrc" -eq 3 ]` -> `[ "$_lrc" -ne 0 ]` (every failure called "held"): 3 failed,
#     all of test_verify_sh_names_a_failed_acquire_as_a_failure_not_a_held_lock[4|126|1]:
#     `gate_lock: simulated failure XYZZY` / `FAIL: refusing to start 'records' while another
#     gate run holds the 'records' lock.` / `assert 'gate_lock.py rc=1' in "..."`;
#   gate_lock.py acquire's makedirs branch `return EXIT_ERROR` -> `return EXIT_REFUSED`:
#     test_an_acquire_that_cannot_run_is_an_error_and_not_a_held_lock failed, `assert 3 == 4`
#     (stderr `gate_lock: cannot create ...`).
# SABOTAGE 2026-12-23 (polish; restored, cmp-checked): verify.sh's lock-error branch with its
#   `exit 1` replaced by `:` (the phase starts with no lock) -> all 3 params failed on the
#   assertion, not a timeout: `assert (not True)` / `where True = exists()` on
#   `phase-started.marker` (the fake preflight ran: `FAKEPY: preflight reached`, after
#   `FAIL: refusing to start 'records': taking the 'records' lock failed (gate_lock.py rc=1;...`).
# The heartbeat's waiting deadline is 120 s (was 20 s, which flaked on a loaded box, HEAD too);
#   only the wait moved, the asserted 60 s freshness did not. SABOTAGE 2026-12-23 (restored,
#   cmp-checked): gate_heartbeat.sh line 34 `touch -c "$f" 2>/dev/null` -> `:` (never re-stamps)
#   -> 1 failed after the full wait: `assert (time.time() - os.path.getmtime(...)) < 60`
#   with the mtime ~7300 s old (the `lock N of 2 was not re-stamped` message).
# The heartbeat assertion on the owner's winpid (`-` only off win32, TK-338): SABOTAGE 2026-12-23
#   (restored, sha256-checked): `_OWNER_SH` without its `/proc/$p/winpid` read (so it prints `-`)
#   -> test_the_heartbeat_keeps_a_live_lock_and_dies_with_its_owner failed:
#   `AssertionError: ('11353', '-')` / `assert False` where `'-'.isdigit`; before the tightening
#   it passed that line (the cleanup's `os.kill` then raised `OSError: [WinError 87]`).


def test_an_acquire_that_cannot_run_is_an_error_and_not_a_held_lock(tmp_path):
    """The lock's parent cannot be created (its ancestor is a regular file): not a held lock."""
    blocker = tmp_path / "blocker"
    blocker.write_text("a file, not a directory", encoding="utf-8")
    done = acquire(blocker / "sub" / "gate.lock", "owner-A")
    assert done.returncode == 4, (done.returncode, done.stderr)
    assert done.returncode != REFUSED
    assert "cannot create" in done.stderr and "REFUSED" not in done.stderr
    assert "Traceback" not in done.stderr


@pytest.mark.parametrize("fail_rc", [4, 126, 1])
def test_verify_sh_names_a_failed_acquire_as_a_failure_not_a_held_lock(tmp_path, fail_rc):
    """A fake ZANZIBAR_PY whose `gate_lock.py acquire` fails with `fail_rc` and a message:
    verify.sh must still refuse to start, say the lock could not be TAKEN (with the code, and
    the tool's own error above it), and ledger `lock-error`, never `lock-held`."""
    assert BASH, "bash is required"
    runs = tmp_path / "runs"
    runs.mkdir()
    fake = tmp_path / "fakepy.sh"
    started = tmp_path / "phase-started.marker"
    real = Path(sys.executable).as_posix()
    # The preflight line stops the phase the way _make_fake_py does, but leaves a marker first:
    # a verify.sh that goes on after the failed acquire reaches it, and the marker proves it.
    fake.write_bytes((
        "#!/bin/bash\n"
        'case "$*" in *gate_lock.py*acquire*) '
        f'echo "gate_lock: simulated failure XYZZY" >&2; exit {fail_rc} ;; '
        f'*"import pytest, sqlmodel, hypothesis"*) touch "{started.as_posix()}"; '
        'echo "FAKEPY: preflight reached"; exit 1 ;; esac\n'
        f'exec "{real}" "$@"\n').encode())
    fake.chmod(0o755)
    env = dict(os.environ, ZANZIBAR_GATE_RUNS_DIR=runs.as_posix(), ZANZIBAR_PY=fake.as_posix())
    for k in ("ZANZIBAR_GATE_LOG_CHILD", "ZANZIBAR_GATE_RUN_LOG", "ZANZIBAR_SCOPE_GUARD",
              "PYTEST_ADDOPTS"):
        env.pop(k, None)
    out = subprocess.run([BASH, str(VERIFY_SH), "records"], cwd=REPO, env=env,
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=300)
    text = out.stdout + out.stderr
    assert out.returncode != 0, text[-3000:]
    assert "XYZZY" in text, text[-3000:]                       # the underlying error is shown
    assert f"gate_lock.py rc={fail_rc}" in text, text[-3000:]
    assert "another gate run holds" not in text, text[-3000:]
    assert not started.exists() and "FAKEPY" not in text, text[-3000:]   # the phase never began
    rows = [ln for ln in (runs / "ledger.tsv").read_text(encoding="utf-8").splitlines()
            if ln and not ln.startswith("#")]
    assert len(rows) == 1 and "refused=lock-error:" in rows[0] and "lock-held" not in rows[0], rows
    assert not list(runs.glob("gate-*.lock"))


@pytest.mark.parametrize("held_class,held_phase,phase,refused", _MATRIX)
def test_the_lock_matrix_end_to_end(tmp_path, held_class, held_phase, phase, refused):
    assert BASH, "bash is required: verify.sh is a bash script (Git Bash on Windows)"
    out, rows, left = _verify_with_held_lock(tmp_path, held_class, held_phase, phase)
    text = out.stdout + out.stderr
    assert out.returncode != 0, text[-3000:]       # refused, or stopped by the fake preflight
    assert len(rows) == 1, rows
    if refused:
        assert "REFUSED: another gate run holds the lock" in text, text[-3000:]
        assert f"refused=lock-held:{held_class}" in rows[0], rows[0]
        assert "FAKEPY" not in text
    else:
        assert "REFUSED" not in text, text[-3000:]
        assert "FAKEPY: preflight stopped after the lock" in text, text[-3000:]
        assert "refused=" not in rows[0], rows[0]
    # The incumbent's lock is never released by the newcomer, and the newcomer leaves none.
    assert left == [f"gate-{held_class}.lock"], left


# --------------------------------------------------------------------------- #
# 7. The HEARTBEAT (TK-319 verifier B1, 2026-12-11)
# --------------------------------------------------------------------------- #
# Live tiles ran 3046-5120 s on 2026-12-11, past the old 3600 s run-age threshold, so a
# same-class phase started an hour into a live run would have stolen its lock. Staleness is
# now the age of the lock's last heartbeat (scripts/gate_heartbeat.sh re-stamps the mtime).
# Two properties, each seen red (SABOTAGE lines below):
#   * a LIVE run's lock is never stolen, however old its `started`;
#   * a DEAD run's lock still clears: the heartbeat exits on its own once the owner's pid is
#     gone, and the lock then ages out.
HEARTBEAT_SH = REPO / "scripts" / "gate_heartbeat.sh"
# The stand-in owner: a background `sleep` whose MSYS pid the heartbeat watches and whose
# Windows pid the test kills HARD (`exec sleep` would not do: MSYS exec keeps the pid on a
# new Windows process, so killing the Popen'd bash.exe leaves the pid alive). The wrapper
# bash's `wait` returns once the sleep is gone; its finally-kill below covers a red run.
# Portable (TK-336): /proc/<pid>/winpid exists only under MSYS/Git Bash, so the second field
# is `-` on Linux, where the sleep is killed with a plain SIGKILL instead of taskkill.
_OWNER_SH = ('sleep 120 & p=$!; w=-; [ -r /proc/$p/winpid ] && w=$(cat /proc/$p/winpid); '
             'echo "$p $w"; wait')


def _kill_owner(owner_pid, owner_winpid) -> None:
    """Kill the stand-in owner HARD: by Windows pid where MSYS gave one, else SIGKILL."""
    if owner_winpid and owner_winpid.isdigit():
        subprocess.run(["taskkill", "/F", "/PID", owner_winpid], capture_output=True)
    elif owner_pid and owner_pid.isdigit():
        try:
            os.kill(int(owner_pid), 9)
        except ProcessLookupError:
            pass


def _stop(hb, owner, owner_pid, owner_winpid) -> None:
    """Leave no process behind, red run or green: the sleep (see `_kill_owner`), then the
    wrapper bash and the heartbeat."""
    _kill_owner(owner_pid, owner_winpid)
    for p in (hb, owner):
        if p is not None and p.poll() is None:
            p.kill()
            p.wait(timeout=20)
    if owner.stdout:
        owner.stdout.close()


def test_a_live_lock_older_than_the_old_threshold_is_refused(tmp_path):
    """`started` 7200 s ago (twice the old 3600 s default) but a fresh heartbeat: refused.

    SABOTAGE 2026-12-11 (restored, sha256-checked): `_read_holder` judging by `started`
    only (the pre-heartbeat rule) -> this test and the end-to-end one below failed:
    `assert 0 == 3` (the live lock was STOLEN)."""
    lock = tmp_path / "gate.lock"
    assert acquire(lock, "owner-A", phase="tests-tile:1/4").returncode == 0
    age_the_lock(lock, 7200)
    now = time.time()
    os.utime(lock, (now, now))                     # what one heartbeat does
    done = acquire(lock, "owner-B", phase="tests-tile:2/4")
    assert done.returncode == REFUSED, done.stdout
    assert "STALE LOCK STOLEN" not in done.stdout
    assert "owner=owner-A" in lock.read_text(encoding="utf-8")


def test_the_heartbeat_keeps_a_live_lock_and_dies_with_its_owner(tmp_path):
    """End to end on the real scripts/gate_heartbeat.sh (Git Bash on Windows, MSYS pids).

    The owner is a background `sleep` (see `_OWNER_SH`). It holds TWO locks (as `all` holds
    three), both 7200 s old; with the owner alive the heartbeat must re-stamp EACH of them and
    a newcomer is REFUSED on each. The owner is then killed HARD (no trap can run); the
    heartbeat must exit by itself, and the lock, aged again, must be stolen by the next run.

    SABOTAGE 2026-12-11 (restored, sha256-checked): both `kill -0 "$owner_pid" ... || exit 0`
    lines in gate_heartbeat.sh replaced by `:` -> 1 failed:
    `subprocess.TimeoutExpired: Command '[...gate_heartbeat.sh', ...]' timed out after 20
    seconds` (the heartbeat outlived its dead owner; the test's finally killed it).
    SABOTAGE 2026-12-11 (round 3, the re-verifier's M2, which was green before the second
    lock): `break` after the first lock's `touch -c` (only the first held lock beats) ->
    1 failed: `AssertionError: lock 2 of 2 was not re-stamped`."""
    assert BASH, "bash is required"
    lock = tmp_path / "gate.lock"
    lock2 = tmp_path / "gate-2.lock"
    for lk in (lock, lock2):
        assert acquire(lk, "owner-A", phase="all").returncode == 0
        age_the_lock(lk, 7200)
    owner = subprocess.Popen([BASH, "-c", _OWNER_SH], stdout=subprocess.PIPE, text=True)
    hb, owner_pid, owner_winpid = None, None, None
    try:
        owner_pid, owner_winpid = owner.stdout.readline().split()
        # TK-338: `-` is the OFF-MSYS spelling only; under Git Bash a missing winpid is a
        # broken `_OWNER_SH` (and `_kill_owner` would then fall back to a kill that cannot work).
        assert owner_pid.isdigit(), owner_pid
        if sys.platform == "win32":
            assert owner_winpid.isdigit(), (owner_pid, owner_winpid)
        else:
            assert owner_winpid == "-", (owner_pid, owner_winpid)
        hb = subprocess.Popen([BASH, str(HEARTBEAT_SH), owner_pid, "owner-A", "1",
                               lock.as_posix(), lock2.as_posix()],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 120   # waiting only (was 20 s: flaked on a loaded box)
        while (max(time.time() - os.path.getmtime(lk) for lk in (lock, lock2)) > 60
               and time.time() < deadline):
            time.sleep(0.2)
        for n, lk in enumerate((lock, lock2), 1):
            assert time.time() - os.path.getmtime(lk) < 60, f"lock {n} of 2 was not re-stamped"
            live = acquire(lk, "owner-B", phase="tests-tile:2/4")
            assert live.returncode == REFUSED, live.stdout   # alive and beating: never stolen
        assert hb.poll() is None, "the heartbeat exited while its owner was alive"
        _kill_owner(owner_pid, owner_winpid)  # hard
        owner.wait(timeout=20)
        assert hb.wait(timeout=20) == 0                  # it noticed, and left by itself
        age_the_lock(lock, 7200)
        time.sleep(2)
        assert time.time() - os.path.getmtime(lock) > 3600, "a beat landed after the exit"
        dead = acquire(lock, "owner-B", phase="tests-tile:2/4")
        assert dead.returncode == 0, dead.stderr         # a dead run's lock clears
        assert "STALE LOCK STOLEN" in dead.stdout
    finally:
        _stop(hb, owner, owner_pid, owner_winpid)


def test_the_heartbeat_stops_once_the_lock_is_no_longer_its_own(tmp_path):
    """Released (or stolen) means not ours: the heartbeat exits even with its owner alive,
    and `touch -c` never re-creates a released lock."""
    assert BASH, "bash is required"
    lock = tmp_path / "gate.lock"
    assert acquire(lock, "owner-A").returncode == 0
    owner = subprocess.Popen([BASH, "-c", _OWNER_SH], stdout=subprocess.PIPE, text=True)
    hb, owner_pid, owner_winpid = None, None, None
    try:
        owner_pid, owner_winpid = owner.stdout.readline().split()
        hb = subprocess.Popen([BASH, str(HEARTBEAT_SH), owner_pid, "owner-A", "1",
                               lock.as_posix()],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.5)
        assert release(lock, "owner-A").returncode == 0
        assert hb.wait(timeout=20) == 0
        assert not lock.exists(), "a beat re-created a released lock"
    finally:
        _stop(hb, owner, owner_pid, owner_winpid)


def test_verify_sh_starts_the_heartbeat_after_the_locks_and_the_trap_stops_it():
    """Wiring: started only once every class is held (so it beats exactly the held locks),
    in the background with its output discarded (it must not hold the caller's pipe), and
    killed in the EXIT trap BEFORE the release loop."""
    src = VERIFY_SH.read_text(encoding="utf-8").replace("\r\n", "\n")
    acq_loop_end = src.index('GATE_LOCKS_HELD="${GATE_LOCKS_HELD:+$GATE_LOCKS_HELD }$_cls"\ndone\n')
    start = src.index('scripts/gate_heartbeat.sh" "$$" "$GATE_LOCK_OWNER" "$GATE_HEARTBEAT_S"')
    assert acq_loop_end < start
    assert '"${_hb_files[@]}" </dev/null >/dev/null 2>&1 &\nGATE_HEARTBEAT_PID=$!' in src
    trap_at = src.index("gate_on_exit() {")
    kill = src.index('kill "$GATE_HEARTBEAT_PID"', trap_at)
    rel = src.index('for _cls in $GATE_LOCKS_HELD; do', trap_at)
    assert trap_at < kill < rel


# --------------------------------------------------------------------------- #
# 8. verify.sh refuses to run with the read-scope guard disarmed (TK-319 verifier A3)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("extra_env,needle", [
    ({"ZANZIBAR_SCOPE_GUARD": "off"}, "FAIL: the read-scope guard is disarmed"),
    ({"ZANZIBAR_SCOPE_GUARD": " False "}, "FAIL: the read-scope guard is disarmed"),
    ({"PYTEST_ADDOPTS": "-p no:scripts.read_scope_guard"}, "FAIL: PYTEST_ADDOPTS is set"),
    ({"PYTEST_ADDOPTS": "--noconftest"}, "FAIL: PYTEST_ADDOPTS is set"),
    ({"PYTEST_ADDOPTS": "--confcutdir=tests"}, "FAIL: PYTEST_ADDOPTS is set"),
    ({"PYTEST_ADDOPTS": "-q"}, "FAIL: PYTEST_ADDOPTS is set"),
])
def test_verify_sh_refuses_a_disarmed_guard(tmp_path, extra_env, needle):
    """The guard's off switch is a sabotage switch, not a gate setting. The run is refused
    in the preflight, before the dependency check (so the fake interpreter's stop line never
    prints), and the row records no `guard=on`. The control is the matrix above: with the
    guard armed every allowed run reaches the fake preflight. ANY non-empty PYTEST_ADDOPTS
    is refused (round 3, the re-verifier's R2-A2): `--noconftest` and `--confcutdir=tests`
    each unload the guard without naming it, and nothing in the repo sets PYTEST_ADDOPTS.

    SABOTAGE 2026-12-11 (restored, sha256-checked), literal output:
      * the guard `case` blocks deleted from preflight_py (round 2) -> 3 failed:
        `assert 'FAIL: ZANZIBAR_SCOPE_GUARD=off disarms' in '... FAKEPY: preflight stopped
        after the lock ...'` (and likewise for the other two);
      * (round 3) the PYTEST_ADDOPTS refusal narrowed back to `*read_scope_guard*` ->
        3 failed: [extra_env3-...], [extra_env4-...], [extra_env5-...], each
        `assert 'FAIL: PYTEST_ADDOPTS is set' in "... FAKEPY: preflight stopped ..."`."""
    assert BASH, "bash is required"
    out, rows, left = _verify_with_held_lock(tmp_path, "records", "records", "lean", extra_env)
    text = out.stdout + out.stderr
    assert out.returncode != 0
    assert needle in text, text[-3000:]
    assert "FAKEPY" not in text, text[-3000:]
    assert len(rows) == 1 and "guard=on" not in rows[0], rows


@pytest.mark.parametrize("value", ["off", "no", "0", "on", ""])
def test_verify_sh_and_the_guard_agree_on_the_off_switch(tmp_path, value):
    """verify.sh asks the guard's own `_armed()`, so the two cannot drift (the re-verifier's
    M3: the guard gaining an off-word verify.sh did not know stayed green while verify.sh
    kept its own copy of the list). For each value, verify.sh refuses iff `_armed()` says
    disarmed; "no" is deliberately a word the guard does NOT accept today.

    SABOTAGE 2026-12-11 (round 3, restored, sha256-checked): M3 (`"no"` added to `_armed`'s
    off-words) together with verify.sh judging by its own copy of the old list (the round-2
    shape) -> 1 failed: [no], `AssertionError: verify.sh and _armed() disagree on
    ZANZIBAR_SCOPE_GUARD='no': guard armed=False, verify.sh refused=False`. M3 alone, on the
    shipped code: green (verify.sh follows the guard, which is the property)."""
    assert BASH, "bash is required"
    env = dict(os.environ, ZANZIBAR_SCOPE_GUARD=value)
    probe = subprocess.run(
        [sys.executable, "-c",
         "import sys; from scripts.read_scope_guard import _armed; sys.exit(0 if _armed() else 3)"],
        cwd=REPO, env=env, capture_output=True, text=True)
    assert probe.returncode in (0, 3), probe.stderr
    armed = probe.returncode == 0
    out, rows, _ = _verify_with_held_lock(tmp_path, "records", "records", "lean",
                                          {"ZANZIBAR_SCOPE_GUARD": value})
    text = out.stdout + out.stderr
    refused = "FAIL: the read-scope guard is disarmed" in text
    assert refused == (not armed), (
        f"verify.sh and _armed() disagree on ZANZIBAR_SCOPE_GUARD={value!r}: guard "
        f"armed={armed}, verify.sh refused={refused}\n{text[-2000:]}")
    assert ("FAKEPY: preflight stopped after the lock" in text) == armed, text[-2000:]


def test_an_armed_run_records_the_guard_fact(tmp_path):
    """The ledger says the guard was armed (`guard=on`), so a row can be audited later."""
    assert BASH, "bash is required"
    out, rows, _ = _verify_with_held_lock(tmp_path, "records", "records", "lean")
    assert len(rows) == 1 and "guard=on" in rows[0].split("\t")[5].split(), rows
