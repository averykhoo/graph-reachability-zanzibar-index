"""The gate's own status tool, pinned against the four ways it used to lie.

`scripts/gate_status.py` answers the question every session opens with -- "were
the ten phases run, and do they apply to the code in front of me?" -- and until
2026-08-17 it was the only assurance artifact in this repo with no tests at all.
Four defects shipped in it as a direct result, in a file whose own docstring
argues carefully about fail direction. That is the house failure mode
(`docs/sabotage-procedure.md`) applied to the instrument instead of the subject,
so the instrument now has a suite.

PROPERTY GUARDED, in one sentence: *a ledger row's tree id names the CONTENT the
phase actually ran against -- it survives a commit that changes nothing, it moves
when any covered file's content moves, it is never invented when the tree cannot
be read -- and a green verdict earned on a tree is not erased by a later run of
the same phase somewhere else.*

SABOTAGE RECORD (observed 2026-08-17 against the pre-fix
`scripts/gate_status.py`, on the real repo at HEAD `0cddd4a`). Each of the four
is a permanent test below -- durability rank 1, "make the sabotage a permanent
test" -- rather than a docstring warning:

  1. GS-1, the filed defect: committing changed the id although the content did
     not. Direction: fail-SAFE (it under-reports freshness).
         ledger row earned pre-commit  b53bfc9+1eabb8af
         `--tree-id` one commit later  0cddd4a+clean
     -> ten green phases read stale one second after `git commit`.
     Pinned by `test_tree_id_survives_a_commit_that_changes_no_content`.

  2. Untracked file CONTENTS were never read -- `git status --porcelain` names
     them. Direction: fail-OPEN.
         baseline                                 0cddd4a+clean
         untracked tests/zz_probe.py created      0cddd4a+0e72b085
         that file's contents rewritten           0cddd4a+0e72b085   <-- unchanged
     Pinned by `test_tree_id_moves_when_an_untracked_files_contents_change`.

  3. The same hole, wider: an untracked DIRECTORY collapses to a single
     `?? dir/` line, so whole subtrees were invisible. Direction: fail-OPEN.
         zz_probe_dir/one.py (new untracked dir)  0cddd4a+36649ed0
         zz_probe_dir/two.py added inside it      0cddd4a+36649ed0   <-- unchanged
     Pinned by `test_tree_id_moves_when_a_file_appears_inside_an_untracked_dir`.

  4. A failed `git status` was coalesced to `""`; untracked-only dirt leaves
     `git diff HEAD` empty too, so ONE failed command sufficed to report the
     CLEAN id. Direction: fail-OPEN.
         dirty (untracked only), git healthy      0cddd4a+1a7b0c67
         dirty (untracked only), `git status` down  0cddd4a+clean    <-- fabricated
     Pinned by `test_tree_id_refuses_to_guess_when_git_cannot_be_read` and
     `test_tree_id_cli_exits_nonzero_and_prints_no_id_on_failure`.

  5. And the reader's own: `report` kept the last row per PHASE, so re-running
     one phase on another tree discarded the green row earned on yours.
     Direction: fail-safe, but it is why the board carried a green gate as
     "will read stale". Observed against the real `.gate-runs/ledger.tsv`:
         PASSED rows recorded for b53bfc9+1eabb8af   ->  10 phases (all ten)
         gate_status.py concluded                    ->  lean: missing, COVERED: False
         keyed by (phase, tree) instead              ->  lean: PASSED,  COVERED: True
     Pinned by `test_a_green_verdict_is_not_erased_by_a_later_run_elsewhere`,
     with `test_a_phase_rerun_red_on_the_same_tree_is_not_green` as the negative
     control -- the keying must not buy freshness by forgetting failures.

  6. GS-1 again, 2026-09-05b, in the content-addressed scheme itself: a PENDING
     deletion hashed as `path + "absent"`, a COMMITTED one as nothing, so any
     commit carrying a deletion or rename moved the id. Direction: fail-SAFE.
         ten phases earned pre-commit   t2c:ce27f3337040   t2a:3c6cd121680f
         `--tree-id` one commit later   t2c:82a9ff014f3f   t2a:44ac835f64e1
     -> "the ten-phase gate is NOT covered on this tree", every byte identical,
     the one pending change a board-row rename into `tasks/closed/`.
     Pinned by `test_tree_id_survives_a_commit_of_a_deletion_or_rename` (its
     docstring has the pre-fix failure verbatim), with
     `test_tree_id_moves_when_a_tracked_file_is_deleted` as the control that
     skipping the entry does not hide the deletion.

CONTROLS. `test_tree_id_moves_when_a_tracked_file_is_edited` is the positive
control: the pre-fix scheme got this case RIGHT, so a "fix" that broke it would
be a regression the four sabotages above could not see.
`test_tree_id_ignores_gitignored_files` asserts the SCOPE the tool claims rather
than merely that it ran -- the `.gate-runs/` ledger lives in that blind spot on
purpose, and if it ever stopped doing so every row would be born stale.

SUITE-LEVEL SABOTAGE, the one that certifies the suite rather than the fix: the
pre-2026-08-17 `tree_id` and per-phase `green_phases` were reinstalled verbatim
into `scripts/gate_status.py` and this file was run against them. Observed:

    10 failed, 6 passed in 3.57s

and the six survivors are exactly the controls above plus the unchanged
`coverage` behaviour -- the red is ATTRIBUTABLE, not blanket, which is what
distinguishes "these tests pin the four defects" from "this file is broken".
Two of the failures, verbatim:

    assert {'conf-tile:1/1'} == {'conf-tile:1/1', 'lean'}
      Extra items in the right set: 'lean'        <- the (phase, tree) keying
    AssertionError: unknown
      assert {'lean'} == set()
      Extra items in the left set: 'lean'         <- `unknown` matched itself
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable

# `scripts/` has no __init__.py and pytest.ini sets no pythonpath, so there is no
# established idiom in this repo for importing a scripts module from a test. The
# gate happens to run pytest as `cd $REPO_ROOT && python -m pytest`, which puts
# the root on sys.path -- but a bare `pytest tests/` does not, and a test that
# only collects under the gate is exactly the kind of coverage that leaks. Hence
# the explicit insert.
sys.path.insert(0, str(REPO_ROOT))
from scripts import gate_status  # noqa: E402


# --------------------------------------------------------------------------- #
# temp-repo helpers
# --------------------------------------------------------------------------- #
def _git(repo: Path, *args: str) -> None:
    """Run git in `repo`, failing the test loudly on nonzero.

    `commit.gpgsign=false` is set per-invocation so a developer's global signing
    config cannot make these fixtures block on a passphrase prompt. That is test
    hermeticity, not a project-level signing bypass.
    """
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "commit.gpgsign=false",
         "-c", "user.email=gate@test", "-c", "user.name=gate test", *args],
        capture_output=True, text=True, timeout=120,
    )
    assert done.returncode == 0, (
        f"git {' '.join(args)} failed ({done.returncode}):\n{done.stdout}\n{done.stderr}"
    )


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    """A real git repo with one committed file, clean at HEAD."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "kept.txt").write_text("original\n", encoding="utf-8")
    _git(root, "add", "kept.txt")
    _git(root, "commit", "-q", "-m", "initial")
    return root


def _id(repo: Path) -> str:
    return gate_status.tree_id(repo)


# --------------------------------------------------------------------------- #
# 1. GS-1 -- the id must not depend on HEAD
# --------------------------------------------------------------------------- #
def test_tree_id_survives_a_commit_that_changes_no_content(repo: Path) -> None:
    """Staging and committing identical content must not move the id (GS-1).

    Pre-fix the id was `<short HEAD>+<sha1 of porcelain+diff>` for a dirty tree
    and `<short HEAD>+clean` for a clean one, so BOTH halves changed at the
    commit: ten phases earned at `b53bfc9+1eabb8af` read stale at `0cddd4a+clean`
    one second later, with not one byte of tracked content different.
    """
    (repo / "kept.txt").write_text("edited\n", encoding="utf-8")
    (repo / "fresh.txt").write_text("new file\n", encoding="utf-8")
    dirty = _id(repo)

    _git(repo, "add", "-A")
    assert _id(repo) == dirty, "staging changed the id although content did not"

    _git(repo, "commit", "-q", "-m", "same content, now committed")
    assert _id(repo) == dirty, "committing changed the id although content did not"


def test_tree_id_survives_a_commit_of_a_deletion_or_rename(repo: Path) -> None:
    """GS-1 in a new costume: a PENDING deletion hashed differently from a
    committed one, so the id moved at `git commit` although no byte did.

    Observed 2026-09-05b on the real repo, with every tracked file identical
    before and after the commit and the only pending deletion a board-row
    rename (`tasks/P3-*.md` -> `tasks/closed/P3-*.md`):

        ten phases earned pre-commit   t2c:ce27f3337040   t2a:3c6cd121680f
        `--tree-id` one commit later   t2c:82a9ff014f3f   t2a:44ac835f64e1
        gate_status.py                 -> lean: missing; formal/conformance:
                                          no green tile; tests/: no green tile

    Mechanism: `_file_fingerprint` returned an `absent` MARKER for an index
    entry with no worktree file, so the pending deletion contributed
    `path + "absent"` to the hash while the committed deletion (path gone from
    `ls-files --cached`) contributed nothing. Fail-SAFE, like GS-1 -- and, like
    GS-1, it turns ten green phases stale one second after the commit the
    green was earned for, on every rename or deletion this repo's board makes.

    The test against the pre-fix code, verbatim:

        FAILED tests/test_gate_status.py::test_tree_id_survives_a_commit_of_a_deletion_or_rename
          AssertionError: staging the deletion changed the id
          assert 't2a:f75e122a9466' == 't2a:cef5c8a446fd'
        1 failed, 24 deselected in 1.17s

    (the STAGING step is where the old scheme lost it, `git rm` dropping the
    index entry that carried the marker). The deletion itself stays visible --
    `test_tree_id_moves_when_a_tracked_file_is_deleted` is the control.
    """
    (repo / "other.txt").write_text("stays\n", encoding="utf-8")
    _git(repo, "add", "other.txt")
    _git(repo, "commit", "-q", "-m", "a second file so the scope never empties")
    before = _id(repo)

    (repo / "kept.txt").rename(repo / "moved.txt")   # a rename = delete + create
    pending = _id(repo)
    assert pending != before, "a pending rename did not move the id (control)"

    _git(repo, "add", "-A")
    assert _id(repo) == pending, "staging the deletion changed the id"

    _git(repo, "commit", "-q", "-m", "same content, rename now committed")
    assert _id(repo) == pending, "committing the deletion changed the id"

    (repo / "moved.txt").unlink()
    deleted = _id(repo)
    assert deleted not in (pending, before), "a pending deletion did not move the id"
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "deletion committed")
    assert _id(repo) == deleted, "committing a plain deletion changed the id"


def test_two_repos_with_identical_content_but_different_history_agree(
    tmp_path: Path,
) -> None:
    """The id is a content address, so unrelated history must not separate them.

    The complement of the test above: it is not enough that the id survives ONE
    commit, it must not encode history at all -- otherwise `git commit --amend`,
    a rebase, or a re-clone would each resurrect GS-1 in a new costume.
    """
    ids = []
    for name, messages in (("a", ["one"]), ("b", ["one", "two", "three"])):
        root = tmp_path / name
        root.mkdir()
        _git(root, "init", "-q")
        (root / "kept.txt").write_text("original\n", encoding="utf-8")
        _git(root, "add", "kept.txt")
        for msg in messages:                      # different number of commits
            _git(root, "commit", "-q", "--allow-empty", "-m", msg)
        ids.append(_id(root))
    assert ids[0] == ids[1], "identical content got different ids from history alone"


# --------------------------------------------------------------------------- #
# 2 + 3. the untracked blind spots -- both were fail-OPEN
# --------------------------------------------------------------------------- #
def test_tree_id_moves_when_an_untracked_files_contents_change(repo: Path) -> None:
    """Editing an untracked file must move the id.

    Pre-fix it did not: `git status --porcelain` NAMES untracked files but never
    reads them, so `0cddd4a+0e72b085` was returned both before and after
    rewriting the probe file's contents. A session that wrote a new test file,
    ran the ten phases green, then edited it before `git add` kept a full green
    verdict for code the gate had never seen.
    """
    (repo / "untracked.py").write_text("print(1)\n", encoding="utf-8")
    before = _id(repo)

    (repo / "untracked.py").write_text("print(2)  # changed\n", encoding="utf-8")
    assert _id(repo) != before, "untracked file contents are still invisible to the id"


def test_tree_id_moves_when_a_file_appears_inside_an_untracked_dir(repo: Path) -> None:
    """A new file inside an already-untracked directory must move the id.

    The wider form of the same hole: porcelain collapses an untracked directory
    to one `?? dir/` line, so `zz_probe_dir/two.py` left the id at
    `0cddd4a+36649ed0`, exactly where `zz_probe_dir/one.py` had put it. Whole
    subtrees could appear with no effect on the recorded tree.
    """
    (repo / "probe_dir").mkdir()
    (repo / "probe_dir" / "one.py").write_text("a\n", encoding="utf-8")
    before = _id(repo)

    (repo / "probe_dir" / "two.py").write_text("b\n", encoding="utf-8")
    assert _id(repo) != before, "an untracked subtree is still summarised by its name"


# --------------------------------------------------------------------------- #
# 4. it must never invent an id
# --------------------------------------------------------------------------- #
def test_tree_id_refuses_to_guess_when_git_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A git failure must raise, never return a plausible id.

    Pre-fix, `_git` coalesced any failure to `""`; with untracked-only dirt
    `git diff HEAD` is empty anyway, so a single failed `git status` produced
    `0cddd4a+clean` -- byte-identical to the id a genuinely clean tree carries,
    and therefore a match against a clean tree's green rows. One failed command
    was the whole exploit.
    """
    not_a_repo = tmp_path / "bare"
    not_a_repo.mkdir()
    (not_a_repo / "kept.txt").write_text("content\n", encoding="utf-8")
    # Stop git discovering an enclosing repo if the temp root ever sits inside
    # one -- otherwise this test would quietly assert nothing.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))

    with pytest.raises(gate_status.TreeIdError):
        gate_status.tree_id(not_a_repo)


def test_tree_id_refuses_to_guess_when_git_cannot_be_executed(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The other failure branch: git present but unrunnable, e.g. a broken PATH."""
    def _boom(*args, **kwargs):
        raise OSError("simulated: git could not be spawned")

    monkeypatch.setattr(gate_status.subprocess, "run", _boom)
    with pytest.raises(gate_status.TreeIdError):
        gate_status.tree_id(repo)


def test_tree_id_cli_exits_nonzero_and_prints_no_id_on_failure(tmp_path: Path) -> None:
    """`--tree-id` must fail visibly, because verify.sh consumes its stdout.

    The recorder does `out=$(... --tree-id) || ...` and writes `out` into the
    ledger's tree column. If a failure ever printed a fallback id on stdout, that
    id would be recorded as fact. So: nonzero, and nothing id-shaped on stdout.
    """
    # The script derives its repo root from __file__, so it is copied into the
    # temp tree to make that root a NON-repo. Running the real one from a foreign
    # cwd would still identify this repo -- correctly -- and assert nothing.
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    copy = scripts_dir / "gate_status.py"
    copy.write_bytes((REPO_ROOT / "scripts" / "gate_status.py").read_bytes())

    env = dict(os.environ)
    env["GIT_CEILING_DIRECTORIES"] = str(tmp_path)
    done = subprocess.run(
        [PY, str(copy), "--tree-id"],
        cwd=str(tmp_path), capture_output=True, text=True, timeout=120, env=env,
    )

    assert done.returncode != 0, (
        f"--tree-id exited 0 on a non-repo and printed {done.stdout.strip()!r}"
    )
    assert not done.stdout.strip(), "a failing --tree-id printed something to stdout"
    assert "cannot identify" in done.stderr, done.stderr


# --------------------------------------------------------------------------- #
# controls: the cases the OLD scheme got right, and the scope it claims
# --------------------------------------------------------------------------- #
def test_tree_id_moves_when_a_tracked_file_is_edited(repo: Path) -> None:
    """Positive control. The pre-fix scheme handled this correctly.

    Without it, a "fix" that returned a constant would satisfy every sabotage
    above -- an id that never changes is trivially invariant under commit.
    """
    before = _id(repo)
    (repo / "kept.txt").write_text("edited\n", encoding="utf-8")
    assert _id(repo) != before


def test_tree_id_moves_when_a_tracked_file_is_deleted(repo: Path) -> None:
    """Deletion is a content change: the file's bytes leave the hash.

    A deletion that removes coverage is precisely the edit this repo's `-ge`
    floors exist to catch, so this is the control for
    `test_tree_id_survives_a_commit_of_a_deletion_or_rename`: since 2026-09-05b
    an index entry with no worktree file is SKIPPED (not given an `absent`
    marker), and this test is what proves skipping does not hide the deletion.
    UNREADABLE entries are a different case and still refuse -- see
    `test_tree_id_refuses_to_guess_when_git_cannot_be_read`.

    A second committed file keeps the scope non-empty after the deletion: an
    id over zero files is refused outright (`TreeIdError`), which is correct but
    would make this test pass for the wrong reason.
    """
    (repo / "other.txt").write_text("stays\n", encoding="utf-8")
    _git(repo, "add", "other.txt")
    _git(repo, "commit", "-q", "-m", "a second file so the scope never empties")
    before = _id(repo)
    (repo / "kept.txt").unlink()
    assert _id(repo) != before


def test_tree_id_ignores_gitignored_files(repo: Path) -> None:
    """The claimed blind spot, asserted rather than assumed.

    `.gate-runs/` lives here on purpose: the ledger is written DURING a run, so
    if it were inside the hash each row would change the id the next row records
    and every row would be born stale. This test is what keeps that property from
    silently regressing -- and it is also the honest statement of the limitation,
    since `formal/lean/.lake/**` is ignored too and a matching id therefore does
    not mean the same Lean build.
    """
    (repo / ".gitignore").write_text(".gate-runs/\n", encoding="utf-8")
    _git(repo, "add", ".gitignore")
    _git(repo, "commit", "-q", "-m", "ignore the ledger")
    before = _id(repo)

    (repo / ".gate-runs").mkdir()
    (repo / ".gate-runs" / "ledger.tsv").write_text("a row\n", encoding="utf-8")
    assert _id(repo) == before, "the run ledger is inside its own tree id"

    (repo / ".gate-runs" / "ledger.tsv").write_text("a row\nanother\n", encoding="utf-8")
    assert _id(repo) == before, "appending to the ledger moved the tree id"


def test_tree_id_is_shaped_as_the_ledger_and_docs_describe(repo: Path) -> None:
    """`t2<scope-tag>:<12 hex>` -- versioned TWICE over, so neither a legacy row
    nor a differently-scoped one can match by accident.

    Was `t1:<12 hex>` until 2026-08-17, when per-phase scoping (`GS-2`) split the
    id into `t2a:` (all inputs) and `t2c:` (code inputs only). Bumping the algo
    letter is the same discipline that retired the pre-2026-08-17 `<sha>+<hash>`
    scheme: make every pre-existing row STRUCTURALLY incapable of matching, rather
    than merely unlikely to.
    """
    for scope, tag in gate_status.SCOPE_TAGS.items():
        got = gate_status.tree_id(repo, scope=scope)
        algo, _, digest = got.partition(":")
        assert algo == gate_status.TREE_ID_ALGO + tag
        assert len(digest) == 12 and all(c in "0123456789abcdef" for c in digest)
        assert not gate_status.LEGACY_TREE_RE.match(got)


# --------------------------------------------------------------------------- #
# 5. the reader: verdicts are keyed by (phase, tree)
# --------------------------------------------------------------------------- #
def _row(phase: str, status: str, tree: str) -> dict:
    return {"started": "2026-08-17T10:00:00+0800", "dur_s": "10", "phase": phase,
            "status": status, "tree": tree, "facts": "rc=0", "log": f"{phase}.log"}


def test_a_green_verdict_is_not_erased_by_a_later_run_elsewhere() -> None:
    """Re-running a phase on another tree must not discard your tree's verdict.

    Observed pre-fix on the real ledger: ten PASSED rows existed for
    `b53bfc9+1eabb8af`, `lean` had since been re-run twice on other trees, and
    the report said `lean: missing` / `VERDICT: NOT covered` for a tree the
    ledger recorded as fully green.
    """
    rows = [
        _row("lean", "PASSED", "t1:aaaaaaaaaaaa"),
        _row("conf-tile:1/1", "PASSED", "t1:aaaaaaaaaaaa"),
        _row("lean", "PASSED", "t1:bbbbbbbbbbbb"),   # later, different tree
    ]
    green = gate_status.green_phases(rows, "t1:aaaaaaaaaaaa")
    assert green == {"lean", "conf-tile:1/1"}


def test_a_phase_rerun_red_on_the_same_tree_is_not_green() -> None:
    """Negative control: the keying must not buy freshness by forgetting reds.

    The whole risk of keying by (phase, tree) is that it could remember a PASSED
    row forever. It must not: on a given tree the LAST row still wins.
    """
    rows = [
        _row("lean", "PASSED", "t1:aaaaaaaaaaaa"),
        _row("lean", "FAILED", "t1:aaaaaaaaaaaa"),
    ]
    assert gate_status.green_phases(rows, "t1:aaaaaaaaaaaa") == set()


def test_rows_that_identify_no_tree_never_match() -> None:
    """`unknown` is not a tree. Two runs that both failed to identify themselves
    must not be treated as having agreed with each other.

    `verify.sh` writes `unknown` when `--tree-id` fails, so these rows exist in
    real ledgers; `nogit` is the pre-fix sentinel and may persist in old ones.
    """
    for opaque in ("unknown", "nogit", ""):
        rows = [_row("lean", "PASSED", opaque)]
        assert gate_status.green_phases(rows, opaque) == set(), opaque


def test_legacy_head_based_ids_cannot_match_a_content_address(repo: Path) -> None:
    """Old rows are history, not coverage -- and must not collide with a new id.

    Versioning the id (`t1:`) is what makes this structural instead of a lucky
    accident: every pre-2026-08-17 row is `<hex>+<something>`, which cannot be
    equal to any `t1:<hex>`.
    """
    rows = [_row("lean", "PASSED", "b53bfc9+1eabb8af"),
            _row("conf-tile:1/1", "PASSED", "0cddd4a+clean")]
    assert gate_status.green_phases(rows, _id(repo)) == set()
    for r in rows:
        assert gate_status.LEGACY_TREE_RE.match(r["tree"])


def test_coverage_still_refuses_tiles_at_mixed_K() -> None:
    """Unchanged behaviour, pinned because the keying change rewrote its caller.

    `conf-tile:1/5` + `conf-tile:2/8` provably leaves holes, so a mix must be
    refused rather than summed -- and now that verdicts can be assembled from
    rows written at different times, the chance of a mixed-K set reaching
    `coverage` is strictly higher than it was.
    """
    ok, _ = gate_status.coverage({"lean", "conf-tile:1/5", "conf-tile:2/8",
                                  "tests-tile:1/1"})
    assert not ok

    ok, notes = gate_status.coverage({"lean", "records", "conf-tile:1/1", "tests-tile:1/1"})
    assert ok, notes


# --------------------------------------------------------------------------- #
# 6. GS-2 -- PER-PHASE INPUT SCOPING (2026-08-17)
#
# One id used to cover every tracked file, so editing a MARKDOWN paragraph
# invalidated nine green pytest tiles. It happened twice in one session, ~50 min
# of gate time, and a rule whose cost is that visible is one sessions start
# overriding from memory -- the habit the ledger exists to retire. So a phase's
# id now covers only the inputs that phase can read: `lean` keeps everything
# (steps 4d/4e/4f really do read markdown), the pytest tiles drop *.md and
# benchmarks/.
#
# ⚠ THIS IS A FAIL-OPEN SURFACE: every excluded input is one that can no longer
# invalidate a cached green. So the tests below are written as a PAIR -- for each
# exclusion, one test that it IS excluded, and one that a real input in the same
# neighbourhood is NOT. An exclusion test alone would pass just as happily if the
# code scope covered nothing at all.
#
# SABOTAGE (docs/sabotage-procedure.md), run 2026-08-17 before these were
# believed. Eight probes against the real repo, mutating one file at a time and
# restoring it; literal result::
#
#     edit a backend .py      -> BOTH change   PASS
#     edit a test .py         -> BOTH change   PASS
#     edit an .fga fixture    -> BOTH change   PASS
#     edit a .txt golden      -> BOTH change   PASS
#     edit a .md              -> all ONLY      PASS
#     edit benchmarks/*.py    -> all ONLY      PASS
#     new untracked .py       -> BOTH change   PASS
#     new untracked .md       -> all ONLY      PASS
#
# ⚠ THE FIRST RUN OF THAT SWEEP REPORTED TWO FALSE FAILURES, and the cause is
# worth carrying: the probe harness read and rewrote files in TEXT mode, so on
# Windows an LF-only file came back CRLF. The baseline id drifted mid-sweep and
# the two markdown/benchmarks probes looked broken. The instrument mutated its
# own subject. Re-run with `read_bytes`/`write_bytes` -- what `_file_fingerprint`
# itself uses -- all eight passed and the ids restored exactly. Use binary I/O in
# any future probe here.
# --------------------------------------------------------------------------- #
def _code_id(repo: Path) -> str:
    return gate_status.tree_id(repo, scope=gate_status.SCOPE_CODE)


def test_markdown_edit_does_not_move_the_code_scoped_id(repo: Path) -> None:
    """A docs edit must not invalidate a pytest tile's verdict."""
    (repo / "notes.md").write_bytes(b"first\n")
    before_all, before_code = _id(repo), _code_id(repo)
    (repo / "notes.md").write_bytes(b"first\nsecond, rewritten\n")
    assert _id(repo) != before_all, (
        "the ALL scope must still see a markdown edit -- `lean` steps 4d/4e/4f "
        "read markdown, so a docs-only edit can legitimately turn lean red")
    assert _code_id(repo) == before_code


def test_python_edit_does_move_the_code_scoped_id(repo: Path) -> None:
    """The control for the test above: without it, a code scope covering NOTHING
    would pass the exclusion test and silently certify every tree as unchanged."""
    (repo / "mod.py").write_bytes(b"x = 1\n")
    before = _code_id(repo)
    (repo / "mod.py").write_bytes(b"x = 2\n")
    assert _code_id(repo) != before


def test_benchmarks_edit_moves_the_code_scoped_id(repo: Path) -> None:
    """benchmarks/ was excluded on 2026-08-17 as leaf tooling nothing under tests/ imported.
    FLIPPED 2026-12-11 (TK-319): the read-scope guard's first run failed collection of
    tests/test_atlassian_scale_gen.py with "list benchmarks/ (holds an excluded file)" -- it
    imports benchmarks/atlassian_scale_gen.py and benchmarks/_harness.py (TK-314). So a
    benchmarks edit must move `t2c`. SABOTAGE 2026-12-11 (restored): the benchmarks/
    exclusion put back in `_in_scope` -> AssertionError: assert 't2c:68bffe60e873' !=
    't2c:68bffe60e873'."""
    (repo / "benchmarks").mkdir()
    (repo / "benchmarks" / "bench.py").write_bytes(b"x = 1\n")
    before_all, before_code = _id(repo), _code_id(repo)
    (repo / "benchmarks" / "bench.py").write_bytes(b"x = 2\n")
    assert _id(repo) != before_all
    assert _code_id(repo) != before_code


def test_non_python_test_inputs_stay_in_the_code_scope(repo: Path) -> None:
    """Fixtures and goldens are DATA, not code, and a coverage-based dependency
    scheme would miss them. Only two extensions are excluded by name, so these
    stay in scope by construction -- this pins that they really do."""
    (repo / "schema.fga").write_bytes(b"type user\n")
    (repo / "golden.txt").write_bytes(b"row\n")
    (repo / "corpus.json").write_bytes(b"{}\n")
    for name, new in (("schema.fga", b"type user\ntype doc\n"),
                      ("golden.txt", b"row\nrow2\n"),
                      ("corpus.json", b'{"a": 1}\n')):
        before = _code_id(repo)
        (repo / name).write_bytes(new)
        assert _code_id(repo) != before, f"{name} must stay inside the code scope"


def test_scope_tags_make_the_two_ids_structurally_distinct(repo: Path) -> None:
    """`t2a:` vs `t2c:`. A code-scoped id must be incapable of matching an
    all-scoped row even by coincidence -- the same versioning discipline that
    made pre-2026-08-17 `<sha>+<hash>` ids unable to match `t1:`/`t2:` ones."""
    assert _id(repo).startswith("t2a:")
    assert _code_id(repo).startswith("t2c:")
    assert _id(repo) != _code_id(repo)


def test_unknown_phase_gets_the_widest_scope(repo: Path) -> None:
    """A new or mistyped phase must OVER-invalidate (safe, wasteful), never
    under-invalidate (fast, wrong)."""
    assert gate_status.phase_scope("lean") == gate_status.SCOPE_PROOF   # TK-319
    assert gate_status.phase_scope("records") == gate_status.SCOPE_ALL
    assert gate_status.phase_scope("conf-tile:1/5") == gate_status.SCOPE_CODE
    assert gate_status.phase_scope("tests-tile:3/4") == gate_status.SCOPE_CODE
    assert gate_status.phase_scope("some-new-phase") == gate_status.SCOPE_ALL
    assert gate_status.phase_scope("") == gate_status.SCOPE_ALL
    assert gate_status.phase_scope(None) == gate_status.SCOPE_ALL


def test_an_empty_scope_is_refused_rather_than_certifying_everything(
    tmp_path: Path,
) -> None:
    """An id over zero files would equal every other empty-scope id, i.e. it
    would certify any tree as matching. Refuse, exactly as an unreadable file
    does."""
    root = tmp_path / "mdonly"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "only.md").write_bytes(b"docs\n")
    _git(root, "add", "only.md")
    _git(root, "commit", "-q", "-m", "docs only")
    assert gate_status.tree_id(root).startswith("t2a:")     # all scope still fine
    with pytest.raises(gate_status.TreeIdError):
        gate_status.tree_id(root, scope=gate_status.SCOPE_CODE)


def test_green_phases_matches_each_row_against_its_own_scope(repo: Path) -> None:
    """The reader must compare a tile row against the CODE id and a lean row
    against the ALL id. Mixing them up green-lights nothing -- it silently makes
    every tile row stale, which is how this would fail quietly."""
    all_id, code_id = _id(repo), _code_id(repo)
    proof_id = gate_status.tree_id(repo, scope=gate_status.SCOPE_PROOF)   # lean, since TK-319
    rows = [
        {"phase": "lean", "tree": proof_id, "status": "PASSED"},
        {"phase": "conf-tile:1/5", "tree": code_id, "status": "PASSED"},
        {"phase": "tests-tile:1/4", "tree": all_id, "status": "PASSED"},
    ]
    green = gate_status.green_phases(
        rows, {gate_status.SCOPE_ALL: all_id, gate_status.SCOPE_CODE: code_id,
               gate_status.SCOPE_PROOF: proof_id})
    assert "lean" in green
    assert "conf-tile:1/5" in green
    # recorded under the wrong scope -> must NOT count
    assert "tests-tile:1/4" not in green



# --------------------------------------------------------------------------- #
# the markdown the suite READS stays in the code scope (fix-hk, 2026-10-07d)
# --------------------------------------------------------------------------- #
# The 2026-09-03c lesson recurred: three test modules joined the gate reading LIVE
# markdown (PYPI_README.md, CHANGELOG.md, formal/CORRESPONDENCE.md, plus one day of
# CLAUDE.md) and nobody re-ran the survey, so an edit to any of them could redden a
# tests tile while `gate_status.py` reported it COVERED. Two tests close it: a PAIR
# (each kept file moves `t2c`, and its excluded neighbour does not), and a literal
# survey of the test modules themselves, so the next module that reads a root .md
# is red on arrival instead of found by a reviewer.
# SABOTAGE 2026-10-07d (in memory, `.scratch/hk-2026-10-07d/fixhk_sweep3.py`):
#   drop b"PYPI_README.md" from CODE_SCOPE_MD_KEEP -> 2 failed (both tests below)
#   drop b"formal/CORRESPONDENCE.md"               -> 1 failed (the pair test only:
#       "formal/CORRESPONDENCE.md is read by a collected test; t2c must move") --
#       the survey test's stated limit, an indirect read, observed rather than assumed.
# And the survey's regex, fed the line the TK131 module carried for one day,
# `(REPO_ROOT / 'CLAUDE.md').read_text(...)` (double-quoted there; single-quoted here so
# this module's own survey does not read its comment), resolves `CLAUDE.md` -> red.
# TK185 (2026-11-20): the root `README.md` moved from EXCLUDED to KEPT, because
# tests/test_tk185_docs.py reads it; `docs/README.md` takes its place as the excluded
# neighbour (the keep entry is a prefix match on the repo-relative path).
# SABOTAGE 2026-11-20: drop b"README.md" from CODE_SCOPE_MD_KEEP -> `2 failed, 27 passed`:
#   "README.md is read by a collected test; t2c must move" (the pair test) and
#   "tests/test_tk185_docs.py reads README.md, which t2c does not cover" (the survey).
# TK-319 (2026-12-11): `tasks/` and `HANDOFF.md` moved from KEPT to EXCLUDED: their live
# readers run in the `records` phase (RECORDS_READERS), keyed on every file.
_KEPT_MD = ("PYPI_README.md", "CHANGELOG.md", "formal/CORRESPONDENCE.md", "README.md")
_EXCLUDED_MD = ("docs/notes.md", "formal/HANDOFF.md", "CLAUDE.md", "docs/README.md",
                "tasks/T1-x.md", "HANDOFF.md")


def test_markdown_a_collected_test_reads_moves_the_code_scoped_id(repo: Path) -> None:
    for rel in _KEPT_MD + _EXCLUDED_MD:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(b"first\n")
    for rel in _KEPT_MD:
        before = _code_id(repo)
        (repo / rel).write_bytes(b"first\nedited\n")
        assert _code_id(repo) != before, f"{rel} is read by a collected test; t2c must move"
    for rel in _EXCLUDED_MD:
        before = _code_id(repo)
        (repo / rel).write_bytes(b"first\nedited\n")
        assert _code_id(repo) == before, f"{rel} is read by no collected test"


# TK-329 (2026-12-11): the survey read only DOUBLE-quoted segments, so
# tests/test_tk301_engine_ref_pin.py's single-quoted CLAUDE.md read (outside t2c) passed it.
# Now: either quote, `/` or `os.path.join(ROOT, ...)`, and comment lines are skipped.
_SEG = r"""(?:"[^"\n]+"|'[^'\n]+')"""
_ROOT_PATH = re.compile(
    r"\b(?:ROOT|REPO_ROOT|REPO|LIVE_TREE)((?:\s*/\s*" + _SEG + r")+)"
    r"|os\.path\.join\(\s*(?:ROOT|REPO_ROOT|REPO|LIVE_TREE)((?:\s*,\s*" + _SEG + r")+)")


def _root_relative_reads(text: str) -> list[str]:
    """Every literal root-relative path in `text`, comment lines skipped."""
    code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    out = []
    for m in _ROOT_PATH.finditer(code):
        segs = re.findall(r"""["']([^"'\n]+)["']""", m.group(1) or m.group(2))
        out.append("/".join(segs))
    return out


def _reader_modules() -> set[str]:
    return {r.split("::", 1)[0] for r in gate_status.RECORDS_READERS}


def test_every_md_a_test_module_names_from_the_repo_root_is_in_the_code_scope() -> None:
    """Literal survey: `<ROOT> / "a" / "b.md"` (either quote, or `os.path.join`) in any
    collected test module must resolve to a path `t2c` covers, OR the module must be a
    records reader (scripts/gate_status.py::RECORDS_READERS, re-run by the `records` phase on
    every file). Its LIMIT, stated so nobody over-trusts it: an INDIRECT read -- a module
    constant like `claim_rot.DOC` read by tests/test_claim_rot_gate.py -- is invisible to it;
    the runtime half is scripts/read_scope_guard.py (tests/test_read_scope_guard.py).

    Observed red with b"PYPI_README.md" dropped from CODE_SCOPE_MD_KEEP (2026-10-07d)::

        AssertionError: tests/test_tk122_release_metadata.py reads PYPI_README.md, which
        t2c does not cover ...

    TK-329, observed 2026-12-11 with the widened regex and tk301 NOT yet a reader (red before
    the scope fix; the old double-quote-only regex was green on the same tree)::

        AssertionError: tests/test_tk301_engine_ref_pin.py reads CLAUDE.md, which t2c does
        not cover and no RECORDS_READERS entry names ...
    """
    mods = sorted(REPO_ROOT.glob("tests/test_*.py")) + sorted(
        REPO_ROOT.glob("formal/conformance/test_*.py"))
    readers = _reader_modules()
    seen = 0
    for mod in mods:
        name = mod.relative_to(REPO_ROOT).as_posix()
        for rel in _root_relative_reads(mod.read_text(encoding="utf-8")):
            if not rel.endswith(".md"):
                continue
            seen += 1
            assert gate_status._in_scope(rel.encode(), gate_status.SCOPE_CODE) or name in readers, (
                f"{name} reads {rel}, which t2c does not cover and no RECORDS_READERS entry "
                f"names: add the test to scripts/gate_status.py::RECORDS_READERS (the records "
                f"phase re-runs it on every file), or add the path to CODE_SCOPE_MD_KEEP (and "
                f"re-do the survey there), or stop reading the live file")
    assert seen >= 3, f"the survey found only {seen} root-relative .md read(s); it went blind"


def test_the_survey_regex_reads_both_quote_styles_and_os_path_join() -> None:
    """The instrument control for the survey above (TK-329): each spelling resolves."""
    # Split as "RO" "OT" so this module's own survey does not read these sample lines.
    got = _root_relative_reads(
        "A = RO" "OT / 'CLAUDE.md'\n"
        'B = REPO_RO' 'OT / "docs" / "x.md"\n'
        "C = os.path.join(REPO_RO" "OT, 'tasks', 'TK-1.md')\n"
        "# D = RO" "OT / 'comment.md'\n")
    assert got == ["CLAUDE.md", "docs/x.md", "tasks/TK-1.md"], got


# --------------------------------------------------------------------------- #
# The record engine's files are prose to the tiles (context-engine CE-167, 2026-11-03).
# Written as a PAIR like the exclusions above: the exclusion, and its control.
# SABOTAGE (run by the CE-167 import script, each restored): drop the exclusion -> the first
# test red; widen it to any `context.toml` or any `docs/ledger*` -> the control red.
# --------------------------------------------------------------------------- #
def test_engine_writes_do_not_move_the_code_scoped_id(repo: Path) -> None:
    """`context.toml` and `docs/ledger/` (the engine's op log) change on engine writes only."""
    (repo / "docs" / "ledger").mkdir(parents=True)
    (repo / "context.toml").write_bytes(b"[engine]\n")
    (repo / "docs" / "ledger" / "ops.jsonl").write_bytes(b'{"op": "new"}\n')
    before_all, before_code = _id(repo), _code_id(repo)
    (repo / "context.toml").write_bytes(b"[engine]\ncommit = 'off'\n")
    (repo / "docs" / "ledger" / "ops.jsonl").write_bytes(b'{"op": "new"}\n{"op": "set"}\n')
    assert _id(repo) != before_all, "the ALL scope (lean) must still see an engine write"
    assert _code_id(repo) == before_code


def test_engine_named_files_elsewhere_stay_in_the_code_scope(repo: Path) -> None:
    """The control: only the ROOT `context.toml` and the `docs/ledger/` directory are excluded."""
    for rel in ("tests/context.toml", "docs/ledgers.toml", "docs/x.jsonl", "src/docs/ledger/x.py"):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(b"x = 1\n")
        before = _code_id(repo)
        (repo / rel).write_bytes(b"x = 2\n")
        assert _code_id(repo) != before, f"{rel} must stay inside the code scope"


# --------------------------------------------------------------------------- #
# TK-319 (2026-12-11): the lean/records split. `lean` keeps the proof steps and is keyed on
# the PROOF scope (`t2p`: all minus docs/ledger/, context.toml and every *.md but
# LEAN_SCOPE_MD_KEEP); `records` runs every record reader and is keyed on ALL. Plan:
# docs/tk328-records-vs-gate-2026-12-11.md option C; build: docs/tk319-records-phase-2026-12-11.md.
# --------------------------------------------------------------------------- #
def _proof_id(repo: Path) -> str:
    return gate_status.tree_id(repo, scope=gate_status.SCOPE_PROOF)


def test_each_phase_is_keyed_on_its_own_scope() -> None:
    ps = gate_status.phase_scope
    assert ps("lean") == gate_status.SCOPE_PROOF
    assert ps("records") == gate_status.SCOPE_ALL
    assert ps("conf-tile:1/5") == ps("tests-tile:4/4") == gate_status.SCOPE_CODE
    assert ps("all") == ps("lean2") == ps("") == gate_status.SCOPE_ALL   # unknown -> widest
    assert gate_status.SCOPE_TAGS[gate_status.SCOPE_PROOF] == "p"
    assert len(set(gate_status.SCOPE_TAGS.values())) == len(gate_status.SCOPE_TAGS)


def test_record_writes_move_records_but_not_lean(repo: Path) -> None:
    """A close, a task write, a HANDOFF write-back or a doc freeze moves the records key
    (ALL) and neither the lean key (PROOF) nor, since TK-319, the tiles' key (CODE)."""
    files = ("docs/ledger/session-log.md", "docs/ledger/ops.jsonl", "context.toml",
             "tasks/TK-1.md", "HANDOFF.md", "CLAUDE.md", "docs/tk1-plan.md")
    for rel in files:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(b"first\n")
    for rel in files:
        a, p, c = _id(repo), _proof_id(repo), _code_id(repo)
        (repo / rel).write_bytes((repo / rel).read_bytes() + b"edited\n")
        assert _id(repo) != a, f"{rel}: the records (all) key must move"
        assert _proof_id(repo) == p, f"{rel}: no lean step reads it; t2p must not move"
        assert _code_id(repo) == c, f"{rel}: no non-reader test reads it; t2c must not move"


def test_a_correspondence_edit_moves_the_lean_key(repo: Path) -> None:
    """The control for the exclusion above, and plan §4 sabotage 4: steps 4d/4d2/4d3 read
    formal/CORRESPONDENCE.md, so an edit to it MUST move `t2p`. So must code, a pin, a Lean
    file and benchmarks/ (4h's ruff lints it)."""
    files = ("formal/CORRESPONDENCE.md", "src/m.py", "formal/audited_theorems.txt",
             "formal/lean/X.lean", "benchmarks/b.py", "pyproject.toml")
    for rel in files:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes(b"first\n")
    for rel in files:
        p = _proof_id(repo)
        (repo / rel).write_bytes((repo / rel).read_bytes() + b"edited\n")
        assert _proof_id(repo) != p, f"{rel} is read by a lean step; t2p must move"


def test_the_gate_is_not_covered_without_records() -> None:
    tiles = {"conf-tile:1/1", "tests-tile:1/1"}
    ok, notes = gate_status.coverage({"lean"} | tiles)
    assert not ok and "records: missing" in notes, notes
    ok, notes = gate_status.coverage({"records"} | tiles)
    assert not ok and "lean: missing" in notes, notes
    assert gate_status.coverage({"lean", "records"} | tiles)[0]


def test_a_records_row_without_engine_lint_does_not_cover() -> None:
    """A4 (TK-319 verifier, 2026-12-11). `verify.sh records` skips `context-engine lint` where
    the engine env is absent and records `engine_lint=absent`; that row is PASSED but did not
    run the engine lint, so it must not reach COVERED (PROVISIONAL call, doc § 4).

    SABOTAGE 2026-12-11 (restored, sha256-checked): `engine_lint_skipped` made to return
    False -> 1 failed: `assert gate_status.engine_lint_skipped(rows, ids)` (assert False)."""
    tiles = {"conf-tile:1/1", "tests-tile:1/1"}
    ok, notes = gate_status.coverage({"lean", "records"} | tiles, engine_lint_absent=True)
    assert not ok, notes
    assert "records: PASSED (engine lint NOT run: no engine env; not covered)" in notes, notes
    ids = {s: f"t2{t}:x" for s, t in gate_status.SCOPE_TAGS.items()}
    here = ids[gate_status.SCOPE_ALL]
    ran = {"phase": "records", "tree": here, "status": "PASSED", "facts": "rc=0 engine_lint=ran"}
    absent = dict(ran, facts="rc=0 readers=4 engine_lint=absent")
    rows = [ran, absent]
    assert gate_status.engine_lint_skipped(rows, ids)            # the LAST row decides
    assert not gate_status.engine_lint_skipped([absent, ran], ids)
    elsewhere = dict(absent, tree="t2a:other")
    assert not gate_status.engine_lint_skipped([ran, elsewhere], ids)


@pytest.mark.parametrize("lint,verdict", [("absent", "NOT covered"), ("ran", "COVERED")])
def test_report_applies_the_engine_lint_rule(tmp_path, monkeypatch, capsys, lint, verdict):
    """The A4 rule end to end through `report()` (round 3, the re-verifier's R2-A3): a ledger
    whose only gap is a `records` row with `engine_lint=absent` must print NOT covered and
    exit 1 under --require-green; the same ledger with `engine_lint=ran` is COVERED.

    SABOTAGE 2026-12-11 (round 3, the re-verifier's M4, green before this test; restored,
    sha256-checked): `report()` calling `coverage(green_here)` without the flag -> 1 failed:
    [absent-NOT covered], `AssertionError: assert 'VERDICT: the gate (lean, records and both
    tile sets) is NOT covered' in ...` (it printed COVERED)."""
    ids = {s: f"t2{t}:feedc0de" for s, t in gate_status.SCOPE_TAGS.items()}
    monkeypatch.setattr(gate_status, "tree_id", lambda repo=None, scope="all": ids[scope])
    monkeypatch.setattr(gate_status, "head_description", lambda repo=None: "test")
    monkeypatch.setenv("ZANZIBAR_GATE_RUNS_DIR", str(tmp_path))
    rows = [("lean", ids[gate_status.SCOPE_PROOF], "rc=0"),
            ("records", ids[gate_status.SCOPE_ALL], f"rc=0 readers=4 engine_lint={lint}"),
            ("conf-tile:1/1", ids[gate_status.SCOPE_CODE], "rc=0"),
            ("tests-tile:1/1", ids[gate_status.SCOPE_CODE], "rc=0")]
    (tmp_path / gate_status.LEDGER_NAME).write_text("".join(
        f"2026-12-11T00:00:00+0800\t1\t{ph}\tPASSED\t{tree}\t{facts}\t{ph}.log\n"
        for ph, tree, facts in rows), encoding="utf-8")
    rc = gate_status.report(require_green=True)
    out = capsys.readouterr().out
    assert f"VERDICT: the gate (lean, records and both tile sets) is {verdict}" in out, out
    assert rc == (1 if lint == "absent" else 0), out
    assert ("engine lint NOT run" in out) == (lint == "absent"), out


def test_a_lean_row_earned_on_the_all_key_no_longer_matches(repo: Path) -> None:
    """Every pre-TK-319 `lean` row is `t2a:`-keyed; the reader must not credit it now."""
    ids = {s: gate_status.tree_id(repo, scope=s) for s in gate_status.SCOPE_TAGS}
    rows = [{"phase": "lean", "tree": ids[gate_status.SCOPE_ALL], "status": "PASSED"},
            {"phase": "records", "tree": ids[gate_status.SCOPE_ALL], "status": "PASSED"}]
    assert gate_status.green_phases(rows, ids) == {"records"}
    rows.append({"phase": "lean", "tree": ids[gate_status.SCOPE_PROOF], "status": "PASSED"})
    assert gate_status.green_phases(rows, ids) == {"records", "lean"}


def _shell_function(src: str, name: str) -> str:
    start = src.index(f"\n{name}() {{\n")
    return src[start:src.index("\n}\n", start)]


def _code_lines(body: str) -> str:
    return "\n".join(ln for ln in body.splitlines() if not ln.lstrip().startswith("#"))


def test_records_phase_runs_every_record_reader() -> None:
    """Plan §4 sabotage 6: the checks that read records (4e doc_counts, 4f handoff_lint, the
    reader tests) are in `run_records`, and NOT in `run_lean` -- a record reader left in
    lean would be keyed on t2p, blind to the very records it reads.

    SABOTAGE 2026-12-11 (each restored, sha256-checked), literal output:
      * the handoff_lint call in run_records replaced by `true` -> 1 failed:
        AssertionError: run_records no longer runs '"$REPO_ROOT/scripts/handoff_lint.py"'
      * a handoff_lint call put back into run_lean -> 1 failed:
        AssertionError: run_lean runs '"$REPO_ROOT/scripts/handoff_lint.py"', keyed on t2p
        which hides records
    """
    src = (REPO_ROOT / "formal" / "verify.sh").read_text(encoding="utf-8").replace("\r\n", "\n")
    records = _code_lines(_shell_function(src, "run_records"))
    lean = _code_lines(_shell_function(src, "run_lean"))
    for needle in ('"$REPO_ROOT/scripts/handoff_lint.py"', "formal.conformance.doc_counts --check",
                   "--records-readers", "-m context_engine lint"):
        assert needle in records, f"run_records no longer runs {needle!r}"
        assert needle not in lean, f"run_lean runs {needle!r}, keyed on t2p which hides records"
    dispatch = src[src.index('preflight_py\ncase "$PHASE" in'):]
    assert "  records)    run_records ;;" in dispatch
    assert "run_lean\n              run_records" in dispatch, "`all` must run records too"


def _lean_step_scripts(src: str) -> list[str]:
    body = _code_lines(_shell_function(src, "run_lean"))
    return sorted(set(re.findall(r"(?:formal/conformance|scripts)/[A-Za-z_]+\.py", body)))


def test_every_md_a_lean_step_reads_is_in_the_lean_scope() -> None:
    """Plan §4 sabotage 5: an `.md` a lean step reads but `t2p` leaves out would be a fail-open
    (edit it, lean stays green-cached, the step would have gone red). Three halves:

    1. DYNAMIC: anchor_check.py and claim_rot.py --check (the steps that read markdown) are
       run under an audit hook; every `.md` they open must be in the PROOF scope.
    2. STATIC: every `.md` named root-relative in a script run_lean calls, or on a non-comment
       line of run_lean itself, must be in the PROOF scope.
    3. NON-VACUITY: the dynamic half saw formal/CORRESPONDENCE.md, and the static half found
       the scripts (a survey over nothing is green).

    statement_pin.py (~3 min) and sorry_scan.py are not re-run here: the 2026-12-11 census
    (docs/tk319-records-phase-2026-12-11.md) saw them open no `.md` at all.

    SABOTAGE 2026-12-11 (restored, sha256-checked): LEAN_SCOPE_MD_KEEP = () -> 2 failed:
        AssertionError: a lean step reads formal/CORRESPONDENCE.md, which the lean key (t2p)
        leaves out: add it to scripts/gate_status.py::LEAN_SCOPE_MD_KEEP
      and test_a_correspondence_edit_moves_the_lean_key:
        AssertionError: formal/CORRESPONDENCE.md is read by a lean step; t2p must move
    """
    src = (REPO_ROOT / "formal" / "verify.sh").read_text(encoding="utf-8").replace("\r\n", "\n")
    scripts = _lean_step_scripts(src)
    assert {"formal/conformance/anchor_check.py", "formal/conformance/claim_rot.py",
            "scripts/lint_gate.py"} <= set(scripts), scripts
    probe = (
        "import os, runpy, sys\n"
        "root = os.path.normcase(os.getcwd()) + os.sep\n"
        "seen = set()\n"
        "def hook(ev, a):\n"
        "    if ev == 'open' and isinstance(a[0], (str, bytes, os.PathLike)):\n"
        "        p = os.path.normcase(os.path.abspath(os.fsdecode(a[0])))\n"
        "        if p.startswith(root) and p.endswith('.md'):\n"
        "            seen.add(p[len(root):].replace(os.sep, '/'))\n"
        "sys.addaudithook(hook)\n"
        "sys.argv = sys.argv[1:]\n"
        "try:\n"
        "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
        "except SystemExit:\n"
        "    pass\n"
        "sys.stdout.flush()\n"
        "print('MDREAD', '|'.join(sorted(seen)))\n")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO_ROOT), str(REPO_ROOT / "src")]))
    real = {r.decode().lower(): r.decode() for r in gate_status._tree_files(REPO_ROOT)
            if r.endswith(b".md")}
    opened: set[str] = set()
    for argv in (["formal/conformance/anchor_check.py"], ["formal/conformance/claim_rot.py", "--check"]):
        out = subprocess.run([PY, "-c", probe, *argv], cwd=REPO_ROOT, env=env, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=600)
        line = [ln for ln in out.stdout.splitlines() if ln.startswith("MDREAD")]
        assert line, (argv, out.returncode, out.stdout[-2000:], out.stderr[-2000:])
        opened |= {real.get(x, x) for x in line[-1].split(" ", 1)[1].split("|") if x}
    assert "formal/CORRESPONDENCE.md" in opened, opened          # non-vacuity
    named = set()
    for script in scripts:
        named |= {r for r in _root_relative_reads((REPO_ROOT / script).read_text(encoding="utf-8"))
                  if r.endswith(".md")}
    named |= set(re.findall(r"[\w.-]+(?:/[\w.-]+)+\.md\b", _code_lines(_shell_function(src, "run_lean"))))
    for rel in sorted(opened | named):
        assert gate_status._in_scope(rel.encode(), gate_status.SCOPE_PROOF), (
            f"a lean step reads {rel}, which the lean key (t2p) leaves out: add it to "
            f"scripts/gate_status.py::LEAN_SCOPE_MD_KEEP")
