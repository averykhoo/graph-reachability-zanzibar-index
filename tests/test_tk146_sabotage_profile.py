"""TK-146: the ``sabotage`` hypothesis profile must not replay the example database.

Why: ``.hypothesis/`` stores failing examples and the ``ci`` profile's ``Phase.reuse``
replays them, so a property test run under a mutant can "catch" the mutant with a stored
example from an earlier run and fake a catch (docs/sabotage-procedure.md, 2026-12-06).

Demo: run 1 fails on every x >= THRESH (ci profile, tmp example database), so hypothesis
stores the shrunk failure x == THRESH.  Run 2 is the SAME test source with the failure
switched off, under the profile being examined, recording the examples it tries.  The REAL
``ci`` profile replays THRESH from the database; the REAL ``sabotage`` profile never does.
Both come from ``settings.get_profile`` after ``tests.hypothesis_profiles.register_profiles``,
the one definition the two hypothesis modules load.  A profile that still has a database
gets the tmp one injected, so removing ``database=None`` from the real profile reddens it.

Sabotage of tests/hypothesis_profiles.py (2026-12-06), literal output, 7 tests:
  * ``database=None`` removed alone: 5 failed, 2 passed.  Failed: the attribute test
    ("assert DirectoryBasedExampleDatabase(...examples) is None"), the load_env_profile test,
    and all three module cases ("AssertionError: DB_NONE False" /
    "assert ('DB_NONE True' in 'DB_NONE False\nNO_REUSE True\n')").  The replay demo stays
    green (Phase.reuse is also absent, so nothing reads the database).
  * ``Phase.reuse`` back alone: 5 failed, 2 passed, same five tests; literal lines
    "assert Phase.reuse not in (Phase.explicit, Phase.reuse, Phase.generate, Phase.shrink)" and
    "assert ('DB_NONE True' in 'DB_NONE True\nNO_REUSE False\n' and 'NO_REUSE True' in ...)".
    The demo stays green (database=None leaves nothing to replay).
  * BOTH removed: 6 failed, 1 passed; the demo itself reddens too,
    "AssertionError: assert 1234567 not in {0, 1107, 3319, 5673, 7111, 390625, ...}"
    (test_sabotage_profile_does_not_replay_stored_failure), plus the five above.
  * Restored (cmp identical): 7 passed in 5.79s.
CI-env root cause (2026-12-06): with CI / GITHUB_ACTIONS set, hypothesis auto-loads its built-in
``ci`` profile (database=None, derandomize=True); a ``register_profile`` without ``parent=``
inherits the profile loaded at that moment, so our ``ci`` lost its database and the replay control
failed on GitHub Actions ("AssertionError: assert 1234567 in {0, 731, 841, ...}", reproduced locally
under CI=true GITHUB_ACTIONS=true).  Fix: ``parent=settings.get_profile('default')`` on all three.
Sabotage under CI=true GITHUB_ACTIONS=true: ``parent=base`` removed -> "1 failed, 6 passed in
52.12s" (the replay control above); database=None removed + Phase.reuse back in ``sabotage`` ->
"6 failed, 1 passed in 71.70s" (demo: "assert 1234567 not in {0, 21, 332, 62525, 999999, 1234567,
...}").  Fixed, same env: 7 passed.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hypothesis import Phase, given, settings, strategies as st
from hypothesis.database import DirectoryBasedExampleDatabase

from tests.hypothesis_profiles import load_env_profile, register_profiles

register_profiles()

# Not round and not a foldable literal: hypothesis likes round numbers and module constants, and
# a draw of the old 10 ** 6 faked a replay in ~1 run in 100 (observed 2026-12-06). Run 1 uses
# max_examples=300 because 12 examples missed the failure ~1 run in 20.
THRESH = int('1234567')


def _make_test(state: dict):
    @given(st.integers(min_value=0, max_value=10 ** 12))
    def prop(x):
        state['seen'].add(x)
        assert not (state['fail'] and x >= THRESH)
    return prop


def _seen_in_second_run(profile_name: str, db_dir) -> set:
    db = DirectoryBasedExampleDatabase(str(db_dir))
    # run 1: store the failure x == THRESH (shrunk) under the ci profile
    s1 = {'fail': True, 'seen': set()}
    try:
        settings(settings.get_profile('ci'), database=db, max_examples=300)(_make_test(s1))()  # 12 examples missed the failure ~1 run in 20
    except AssertionError:
        pass
    else:  # pragma: no cover
        raise AssertionError('run 1 did not fail; nothing was stored')
    # run 2: same source, failure off, under the profile being examined
    prof = settings.get_profile(profile_name)
    if prof.database is not None:
        prof = settings(prof, database=db)
    s2 = {'fail': False, 'seen': set()}
    settings(prof)(_make_test(s2))()
    return s2['seen']


def test_ci_profile_replays_stored_failure(tmp_path):
    """Instrument control: the demo can see a replay at all."""
    assert THRESH in _seen_in_second_run('ci', tmp_path)


def test_sabotage_profile_does_not_replay_stored_failure(tmp_path):
    assert THRESH not in _seen_in_second_run('sabotage', tmp_path)


def test_sabotage_profile_has_no_database_and_no_reuse():
    prof = settings.get_profile('sabotage')
    assert prof.database is None
    assert Phase.reuse not in prof.phases


def test_ci_profile_prints_reproduce_blob():
    """The ``ci`` profile keeps ``print_blob=True`` so a randomized CI failure prints a
    ``@reproduce_failure`` blob (parenting on ``default`` dropped the built-in CI profile's).

    Sabotage (2026-12-06): ``print_blob=True`` removed from the ``ci`` registration -> RED,
    "AssertionError: assert False is True" (where False = settings(...).print_blob); 1 failed, 7 deselected in 1.43s.
    Restored: green, see the file run.
    """
    assert settings.get_profile('ci').print_blob is True


def test_load_env_profile_honours_hypothesis_profile(monkeypatch):
    """HYPOTHESIS_PROFILE selects the profile (hard-coding ci left the rest green).

    Sabotage (2026-12-06): ``load_env_profile`` hard-coded to ``load_profile('ci')`` ->
    RED, "assert (DirectoryBasedExampleDatabase(.../.hypothesis/examples) is None)"
    on the ``settings.default.database is None`` half of the assertion; restored, 7 passed (the file as of 2026-12-06: 4 at this sabotage, 3 module-load cases added after).
    """
    monkeypatch.setenv('HYPOTHESIS_PROFILE', 'sabotage')
    try:
        load_env_profile()
        assert settings.default.database is None and Phase.reuse not in settings.default.phases
    finally:
        monkeypatch.undo()  # the real env again, then reload the profile it names
        settings.load_profile(os.environ.get('HYPOTHESIS_PROFILE', 'ci'))


_CHILD = (
    "import importlib, sys\n"
    "from hypothesis import Phase, settings\n"
    "importlib.import_module(sys.argv[1])\n"
    "print('DB_NONE', settings.default.database is None)\n"
    "print('NO_REUSE', Phase.reuse not in settings.default.phases)\n"
)


@pytest.mark.parametrize('module', ['tests.test_hypothesis', 'tests.test_lookup_hypothesis',
                                    'tests.test_irrelevant_alternatives'])
def test_hypothesis_module_loads_env_profile(module, tmp_path):
    """Importing each hypothesis module under HYPOTHESIS_PROFILE=sabotage must leave
    ``settings.default`` with no database and no Phase.reuse (a module hard-coding
    ``settings.load_profile('ci')`` stayed green before this test).  Runs a child interpreter
    per module (cwd = repo root, repo root + src on PYTHONPATH, tmp example database).

    Sabotage (2026-12-06): tests/test_hypothesis.py's ``load_env_profile()`` replaced by
    ``register_profiles(); settings.load_profile("ci")`` (run under HYPOTHESIS_PROFILE=sabotage)
    -> "1 failed, 6 passed in 4.96s"; only [tests.test_hypothesis] failed, with
    "AssertionError: DB_NONE False" / "assert ('DB_NONE True' in 'DB_NONE False\nNO_REUSE False\n')".
    Restored (cmp identical): 7 passed.  Runtime of the 3 cases: ~4 s together.
    """
    root = Path(__file__).resolve().parent.parent
    env = dict(os.environ, HYPOTHESIS_PROFILE='sabotage',
               HYPOTHESIS_STORAGE_DIRECTORY=str(tmp_path / 'hyp'),
               PYTHONPATH=os.pathsep.join([str(root), str(root / 'src')]))
    r = subprocess.run([sys.executable, '-c', _CHILD, module], cwd=root, env=env,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    assert 'DB_NONE True' in r.stdout and 'NO_REUSE True' in r.stdout, r.stdout
