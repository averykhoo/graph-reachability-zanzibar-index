"""TK-330 (2026-12-22): a nested pytest config must not be able to skip the repo-root conftest.

WHY. pytest picks its inifile from the ARGS' common ancestor upward: a `pytest.ini` /
`pyproject.toml` / `tox.ini` / `setup.cfg` under `tests/` or `formal/conformance/` becomes
the inifile, and `confcutdir` defaults to that file's directory, so the repo-root
`conftest.py` is never loaded. That conftest holds the TK120 import check and (via
`pytest_plugins`) the TK-319 read-scope guard, so the suite would stay green with both OFF.

MEASURED 2026-12-22 (a throwaway `tests/pytest.ini`, removed): with `--trace-config`,
no args -> `rootdir: .../tests`, root conftest NOT registered; `--rootdir .` alone ->
rootdir moves back but `configfile: tests/pytest.ini`, root conftest STILL not registered;
`-c pytest.ini` -> `configfile: pytest.ini`, root conftest AND `scripts.read_scope_guard`
registered. So `-c` is the fix, `--rootdir` is not. `formal/verify.sh::PYTEST_CFG` carries
it into every gate pytest; `formal/conformance/doc_counts.py::_collect` likewise.

THE GUARDS (each sabotaged, observed 2026-12-22, literal output in the commit message):
  * test_no_nested_pytest_config_in_the_tree       -- a planted tests/tox.ini -> red
  * test_every_gate_pytest_names_the_root_config   -- PYTEST_CFG removed from a call -> red
  * test_the_root_conftest_is_loaded_in_this_run   -- runtime tripwire for any bypass
  * test_dash_c_is_what_restores_the_root_conftest -- instrument: pins the pytest behaviour

OBSERVED RED (all 2026-12-22; each weakening applied alone, then restored):
  * planted tests/tox.ini, run with -c pytest.ini:
    AssertionError: nested pytest config(s) ['tests/tox.ini']: they would become pytest's
    inifile ...                                  (test_no_nested_pytest_config_in_the_tree)
  * PYTEST_CFG stripped from the READERS call in verify.sh:
    AssertionError: verify.sh pytest call(s) without PYTEST_CFG (-c root pytest.ini):
    ['READER_N=$( cd "$REPO_ROOT" && "$PY" -m pytest -p no:cacheprovider "${READERS[@]}" -q
    --collect-only ...']
  * PYTEST_CFG stripped from the run_conf_tile collect call (COL_OUT):
    AssertionError: verify.sh pytest call(s) without PYTEST_CFG (-c root pytest.ini):
    ['COL_OUT=$( cd "$REPO_ROOT" && "$PY" -m pytest -p no:cacheprovider "$dir" -q
    --collect-only 2>&1 )']
  * "-c", str(REPO / "pytest.ini") removed from doc_counts._collect:
    AssertionError: doc_counts._collect must pass -c root pytest.ini
  * planted tests/pytest.ini, bare run (no -c):
    AssertionError: the repo-root conftest.py was not loaded in this run ...
    assert False where False = hasplugin('scripts.read_scope_guard')
    (test_the_root_conftest_is_loaded_in_this_run)
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CONFIG_NAMES = {"pytest.ini", ".pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg"}
GUARDED_DIRS = ("tests/", "formal/")


def _tracked_or_new() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                         cwd=REPO, capture_output=True, text=True, check=True).stdout
    return out.splitlines()


def test_no_nested_pytest_config_in_the_tree():
    nested = [f for f in _tracked_or_new()
              if f.startswith(GUARDED_DIRS) and f.rsplit("/", 1)[-1] in CONFIG_NAMES
              and not f.startswith("formal/lean/")]
    assert nested == [], (
        f"nested pytest config(s) {nested}: they would become pytest's inifile and the "
        f"repo-root conftest.py (TK120 import check, read-scope guard) would not load. "
        f"Put the setting in the repo-root pytest.ini (TK-330).")


def _pytest_lines(path: Path, pattern: str) -> list[str]:
    return [ln for ln in path.read_text(encoding="utf-8").splitlines()
            if re.search(pattern, ln) and not ln.lstrip().startswith("#")]


def test_every_gate_pytest_names_the_root_config():
    calls = _pytest_lines(REPO / "formal" / "verify.sh", r"-m pytest\b")
    assert len(calls) >= 3, f"expected the gate's pytest calls in verify.sh, found {calls}"
    bare = [ln.strip() for ln in calls if '"${PYTEST_CFG[@]}"' not in ln]
    assert bare == [], f"verify.sh pytest call(s) without PYTEST_CFG (-c root pytest.ini): {bare}"
    assert 'PYTEST_CFG=(-c "$REPO_ROOT/pytest.ini")' in (REPO / "formal" / "verify.sh").read_text(
        encoding="utf-8")
    dc = (REPO / "formal" / "conformance" / "doc_counts.py").read_text(encoding="utf-8")
    assert '"-c", str(REPO / "pytest.ini")' in dc, "doc_counts._collect must pass -c root pytest.ini"


def test_the_root_conftest_is_loaded_in_this_run(request):
    pm = request.config.pluginmanager
    assert pm.hasplugin("scripts.read_scope_guard"), (
        "the repo-root conftest.py was not loaded in this run (a nested config moved the "
        "inifile?): the read-scope guard and the TK120 import check are OFF. Run with "
        "-c pytest.ini (formal/verify.sh does).")
    assert request.config.inipath == REPO / "pytest.ini", request.config.inipath


def test_dash_c_is_what_restores_the_root_conftest(tmp_path):
    """Instrument control: a mini repo with a root conftest that drops a marker file and a
    nested tests/pytest.ini. Without -c the marker is absent; with -c (and with -c plus
    --rootdir) present; --rootdir alone is absent."""
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text(
        "from pathlib import Path\nPath(__file__).with_name('MARK').write_text('loaded')\n",
        encoding="utf-8")
    sub = tmp_path / "tests"
    sub.mkdir()
    (sub / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (sub / "test_x.py").write_text("def test_x():\n    pass\n", encoding="utf-8")

    def marker(*flags: str) -> bool:
        m = tmp_path / "MARK"
        m.unlink(missing_ok=True)
        r = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q",
                            *flags, "tests/test_x.py"],
                           cwd=tmp_path, capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr
        return m.exists()

    assert marker() is False
    assert marker("--rootdir", ".") is False
    assert marker("-c", "pytest.ini") is True
    assert marker("-c", str(tmp_path / "pytest.ini"), "--rootdir", ".") is True
