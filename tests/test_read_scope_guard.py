"""The read-scope guard (`scripts/read_scope_guard.py`, TK-319, 2026-12-11).

PROPERTY GUARDED, in one sentence: a test that opens, or lists a directory holding, a path the
pytest tiles' key (`t2c`) leaves out FAILS, unless `scripts/gate_status.py::RECORDS_READERS`
names it (the `records` phase re-runs those on every file); a read of a path `t2c` covers does
not fail.

The guard is wired from the repo-root conftest.py for every run in this repo; here it is driven
end to end in a child pytest over a throwaway test module in `tmp_path` (so nothing is written
into the repo), loading the same plugin with `-p scripts.read_scope_guard`.

SABOTAGE 2026-12-11 (each restored, sha256-checked), literal output:
  * the `os.listdir`/`os.scandir` branch of `_Guard.hook` made dead (`elif False:`) -> 1 failed;
    the child reported `.E....  5 passed, 2 errors` and `assert 'PASSED' == 'ERROR'` (the
    listing case passed);
  * the `rep.outcome = "failed"` / `rep.longrepr` lines in pytest_runtest_makereport replaced
    by `pass` -> 1 failed; the child reported `.....  5 passed, 1 error` (only the import-time
    read still failed: the guard saw the open and reported nothing);
  * the benchmarks/ exclusion put back in `gate_status._in_scope` ->
    test_the_guard_and_the_key_use_one_rule: AssertionError: ['benchmarks/_harness.py',
    'benchmarks/analyze.py', 'benchmarks/atlassian_scale_bench.py', ...] / assert not True;
  * `_glob_cannot_yield`'s select_wildcard filter replaced by `return True` (every glob
    exempt) -> 1 failed; the child reported `7 passed, 3 errors` and
    `assert 'PASSED' == 'ERROR'` on test_globs_md_under_ledger (a glob of *.md went unseen);
  * write-mode opens skipped (`if len(args) > 1 and args[1] and any(c in str(args[1])
    for c in "wax+"): return` at the top of the `open` branch; TK-319 verifier's S4b, which
    was green before this case existed) -> 1 failed; the child reported `8 passed, 4 errors`
    and `assert 'PASSED' == 'ERROR'` on test_opens_an_excluded_file_for_append;
  * `ZANZIBAR_SCOPE_GUARD=off` is the standing control below: the same probe is all green.

TK-337, 2026-12-23: `importlib.metadata.FastPath.children` lists every sys.path directory (the
repo root among them) and re-lists one when its mtime changed, so the first such call in a tile
failed a test with `list ./ (holds an excluded file)`. REPRODUCED deterministically: a probe
test calling `importlib.metadata.version("pytest")`, then `os.utime(<root>)`, then the call
again, run with `-p scripts.read_scope_guard` and the exemption `_Guard._by_importlib_metadata`
sabotaged to `return False` -> `list ./ (holds an excluded file)` / `1 passed, 1 error`; with the
fix: `1 passed`. The fix exempts ONLY that one `children` frame, not the calling test, and the
probe pair above pins both sides. SABOTAGE 2026-12-23 (each restored, sha256-checked):
  * `_by_importlib_metadata` -> `return False` -> test_the_guard_fails_excluded_reads_and_only_those
    failed: the child reported `10 passed, 7 errors` and `assert 'ERROR' == 'PASSED'`
    (test_importlib_metadata_relists_the_root was failed by the guard);
  * `_by_importlib_metadata` -> `return True` (exemption over-broad: every listing in the
    root by any library ignored) -> the same test failed: the child reported `10 passed, 3 errors`
    and `assert 'PASSED' == 'ERROR'` (test_a_library_that_lists_the_root, a `pkgutil.iter_modules`
    of the root, went unseen).

TK-337 polish, 2026-12-23: the exemption also checks the FILE. SABOTAGE (restored, cmp-checked):
`.endswith("/importlib/metadata/__init__.py")` -> `.endswith("")` (any function called
`children` exempt) -> test_the_guard_fails_excluded_reads_and_only_those failed: the child
reported `11 passed, 6 errors` and `assert 'PASSED' == 'ERROR'` on
test_a_local_function_called_children_lists_the_root (it was 10 passed before this case).

FIRST RUN, 2026-12-11: collecting tests/ with the guard armed failed on
tests/test_atlassian_scale_gen.py, `list benchmarks/ (holds an excluded file)`: it imports
benchmarks/ code (TK-314) while benchmarks/ was excluded from t2c, a live fail-open. Fixed by
putting benchmarks/ back in the code scope (scripts/gate_status.py::_in_scope).

FIRST COUNTED GATE, 2026-12-11, tests-tile:3/4: rc=1, 1203 passed, 2 errors, both guard
teardown errors on repo walks that only keep `.py` names
(tests/test_invariants_docstring_matches_body.py, tests/test_tk3_cascade_mark.py, each
`rglob('*.py')`). Not record reads; fixed by `_Guard._glob_cannot_yield` and pinned by the
two glob cases in the probe.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from scripts import gate_status, read_scope_guard  # noqa: E402

_PROBE = '''
import os
from pathlib import Path
R = Path({root!r})

def test_opens_an_excluded_file():
    (R / "CLAUDE.md").read_bytes()

def test_opens_a_kept_file():
    (R / "PYPI_README.md").read_bytes()

def test_opens_code():
    (R / "pytest.ini").read_bytes()

def test_lists_a_directory_holding_an_excluded_file():
    os.listdir(R / "docs" / "ledger")

def test_reads_nothing_in_the_repo(tmp_path):
    (tmp_path / "x.md").write_text("x")
    (tmp_path / "x.md").read_text()

def test_rglobs_only_py_under_docs():
    list((R / "docs").rglob("*.py"))

def test_globs_md_under_ledger():
    list((R / "docs" / "ledger").glob("*.md"))

def test_opens_an_excluded_file_for_append():
    open(R / "HANDOFF.md", "a").close()      # writes nothing: the content is unchanged

def test_importlib_metadata_relists_the_root():
    import importlib.metadata as md
    md.FastPath.__new__.cache_clear()       # what a changed root mtime does (TK-337)
    assert md.version("pytest")
    assert list(md.distributions())

def children(path):                          # NAMED like importlib's, but a test-local function
    return os.listdir(path)

def test_a_local_function_called_children_lists_the_root():
    children(R)

def test_a_library_that_lists_the_root():
    import pkgutil
    list(pkgutil.iter_modules([str(R)]))    # os.listdir(root) by way of the stdlib
'''

_PROBE_AT_IMPORT = '''
from pathlib import Path
DATA = (Path({root!r}) / "HANDOFF.md").read_bytes()

def test_nothing():
    pass
'''


def _run_child(tmp_path: Path, env_extra: dict[str, str] | None = None) -> str:
    (tmp_path / "test_probe_guard.py").write_text(_PROBE.format(root=str(REPO)), encoding="utf-8")
    (tmp_path / "test_probe_import.py").write_text(
        _PROBE_AT_IMPORT.format(root=str(REPO)), encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO), str(REPO / "src")]))
    env.pop(read_scope_guard.ENV, None)
    env.update(env_extra or {})
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-p", "scripts.read_scope_guard",
         "-q", "-rA", "--continue-on-collection-errors", "--rootdir", str(tmp_path),
         "-c", str(tmp_path / "pytest.ini"),
         str(tmp_path)],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=300)
    return out.stdout + out.stderr


def _outcomes(text: str) -> dict[str, str]:
    """The worst outcome per test name in the -rA summary (a teardown ERROR outranks the
    call phase's PASSED line for the same test)."""
    rank = {"PASSED": 0, "FAILED": 1, "ERROR": 2}
    got: dict[str, str] = {}
    for ln in text.splitlines():
        for word in rank:
            if ln.startswith(word + " "):
                name = ln.split(" ", 2)[1].split("::")[-1]
                if rank[word] >= rank.get(got.get(name, "PASSED"), 0):
                    got[name] = word
    return got


def test_the_guard_fails_excluded_reads_and_only_those(tmp_path: Path) -> None:
    text = _run_child(tmp_path)
    got = _outcomes(text)
    assert got.get("test_opens_a_kept_file") == "PASSED", text[-4000:]
    assert got.get("test_opens_code") == "PASSED", text[-4000:]
    assert got.get("test_reads_nothing_in_the_repo") == "PASSED", text[-4000:]
    # a repo walk that can only yield .py names (rglob("*.py")) is not a read of a record
    assert got.get("test_rglobs_only_py_under_docs") == "PASSED", text[-4000:]
    assert got.get("test_globs_md_under_ledger") == "ERROR", text[-4000:]
    # a write-mode open of an excluded file counts too (A5): what a test writes there it can read
    assert got.get("test_opens_an_excluded_file_for_append") == "ERROR", text[-4000:]
    assert got.get("test_opens_an_excluded_file") == "ERROR", text[-4000:]
    # TK-337: importlib.metadata's own root listing is not a read; a library that lists it is
    assert got.get("test_importlib_metadata_relists_the_root") == "PASSED", text[-4000:]
    assert got.get("test_a_library_that_lists_the_root") == "ERROR", text[-4000:]
    # the exemption is the FILE too, not just the name `children`
    assert got.get("test_a_local_function_called_children_lists_the_root") == "ERROR", text[-4000:]
    assert got.get("test_lists_a_directory_holding_an_excluded_file") == "ERROR", text[-4000:]
    assert "open CLAUDE.md" in text, text[-4000:]
    assert "list docs/ledger/ (holds an excluded file)" in text, text[-4000:]
    # a module-level read at COLLECTION is attributed to the module and fails its collection
    assert "open HANDOFF.md" in text and "ERROR" in text and "test_probe_import.py" in text, \
        text[-4000:]


def test_the_off_switch_is_the_only_reason_the_reds_go_away(tmp_path: Path) -> None:
    """The instrument control: with the guard disarmed, the same probe is all green, so the
    reds above are the guard's and not the probe module's."""
    text = _run_child(tmp_path, {read_scope_guard.ENV: "off"})
    got = _outcomes(text)
    assert set(got.values()) == {"PASSED"} and len(got) == 12, (got, text[-3000:])


@pytest.mark.parametrize("nodeid,expected", [
    ("tests/test_tk301_engine_ref_pin.py::test_gate_yml_runs_engine_lint", True),
    ("tests/test_handoff_lint_citations.py::test_the_live_tree_is_clean", True),
    ("tests/test_handoff_lint_citations.py::test_the_live_tree_is_clean[x]", True),
    ("tests/test_handoff_lint_citations.py::test_some_other", False),
    ("tests/test_tasktool.py::test_shipped_config_is_measured_not_an_example", True),
    ("tests/test_tasktool.py::test_anything_else", False),
    ("tests/test_tk301_engine_ref_pin.py", True),
])
def test_reader_matching_is_by_node_id_or_module(nodeid: str, expected: bool) -> None:
    assert read_scope_guard._Guard.reader(nodeid) is expected


def test_the_guard_and_the_key_use_one_rule() -> None:
    """The guard's excluded set is `_in_scope(..., SCOPE_CODE)` over the same file list the
    key hashes, so moving a path in or out of the key moves it in or out of the guard."""
    g = read_scope_guard._Guard(REPO)
    rels = set(g.excluded.values())
    assert "CLAUDE.md" in rels and "HANDOFF.md" in rels and "context.toml" in rels
    # No excluded path is importable: the guard ignores the import system's directory
    # listings (`_by_the_import_system`) on exactly that premise. The first run of the guard
    # (2026-12-11) found tests/test_atlassian_scale_gen.py importing benchmarks/, then
    # excluded; benchmarks/ came back into the code scope for it.
    assert not any(r.endswith((".py", ".pyi", ".pth")) for r in rels), \
        sorted(r for r in rels if r.endswith(".py"))
    # Nor is one NAMED like a distribution: `_by_importlib_metadata` ignores
    # importlib.metadata's root listing on that premise (TK-337).
    assert not any(part.endswith((".dist-info", ".egg-info", ".egg-link"))
                   for r in rels for part in r.split("/")), sorted(rels)
    for r in rels:
        assert not gate_status._in_scope(r.encode(), gate_status.SCOPE_CODE), r
    assert "PYPI_README.md" not in rels and "formal/CORRESPONDENCE.md" not in rels
