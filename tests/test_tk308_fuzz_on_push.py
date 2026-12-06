"""TK-308: the multi-seed fuzz workflow runs on push, never on a schedule, and its seeds differ.

Two pins, no yaml library (pyyaml is not in requirements.txt), so test (a) reads the workflow
as text:
  (a) ``.github/workflows/fuzz.yml`` has a ``push`` trigger under ``on:``, no ``schedule`` and no
      ``concurrency`` key, cites DEC-22 in its header, falls back to the default seeds and profile
      when ``inputs.*`` are empty (they ARE empty on a push event, which would otherwise run zero
      seeds and print GREEN), and carries a script guard that makes zero seeds run red.
  (b) Under the CI environment (CI / GITHUB_ACTIONS set) two different ``--hypothesis-seed`` values
      draw different examples and the same seed repeats.  Hypothesis auto-loads a built-in ``ci``
      profile there (derandomize=True), and our profiles used to inherit it, so every past GitHub
      six-seed sweep ran the SAME examples six times (fixed by parenting all profiles on
      ``default`` in tests/hypothesis_profiles.py).

Sabotage (2026-12-07), literal output:
  * ``schedule:`` block added to fuzz.yml: 1 failed, 1 passed;
    "AssertionError: fuzz.yml must not have a schedule trigger".
  * ``|| '7 19 31 53 71 97'`` removed from the SEEDS env line: 1 failed, 1 passed;
    "AssertionError: SEEDS must fall back to the default seeds on a push event".
  * ``DEC-22`` removed from the header: 1 failed, 1 passed;
    "AssertionError: the header must cite DEC-22".
  * the ``ran`` guard (``zero seeds ran``) removed: 1 failed, 1 passed;
    "AssertionError: the script must be red when zero seeds ran".
  * (b) ``parent=base`` removed from ``register_profile('ci', ...)`` under CI=true GITHUB_ACTIONS=true:
    1 failed, 1 passed; "AssertionError: seeds 7 and 19 drew identical examples: the CI profile is
    derandomized".  Restored: 2 passed.
  * the ``push:`` trigger removed: 1 failed, 1 passed; "fuzz.yml needs a push trigger on master under on:".
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / '.github' / 'workflows' / 'fuzz.yml'


def _header_and_body(text: str):
    i = text.index('\nname: fuzz')
    return text[:i], text[i:]


def test_fuzz_workflow_runs_on_push_never_scheduled():
    text = WORKFLOW.read_text(encoding='utf-8').replace('\r\n', '\n')
    header, body = _header_and_body(text)
    assert 'DEC-22' in header, 'the header must cite DEC-22'
    assert re.search(r'^on:\n(?:  .*\n|\n)*?  push:\n    branches: \[master\]', body, re.M), \
        'fuzz.yml needs a push trigger on master under on:'
    assert not re.search(r'^\s*schedule\s*:', body, re.M), 'fuzz.yml must not have a schedule trigger'
    assert not re.search(r'^\s*cron\s*:', body, re.M), 'fuzz.yml must not have a cron entry'
    assert not re.search(r'^\s*concurrency\s*:', body, re.M), \
        'no concurrency group: cancelling a run hides its verdict'
    assert re.search(r"^\s*SEEDS: \$\{\{ inputs\.seeds \|\| '7 19 31 53 71 97' \}\}\s*$", body, re.M), \
        'SEEDS must fall back to the default seeds on a push event'
    assert re.search(r"^\s*HYPOTHESIS_PROFILE: \$\{\{ inputs\.profile \|\| 'ci' \}\}\s*$", body, re.M), \
        'HYPOTHESIS_PROFILE must fall back to ci on a push event'
    assert re.search(r'\[ -n "\$SEEDS" \] \|\|', body), 'the script must refuse an empty SEEDS'
    assert re.search(r'if \[ "\$ran" -eq 0 \]; then\n\s*echo "RED: zero seeds ran"\n\s*exit 1', body), \
        'the script must be red when zero seeds ran'


_MODULE = '''
from hypothesis import given, strategies as st
from tests.hypothesis_profiles import load_env_profile

load_env_profile()


@given(st.integers(min_value=0, max_value=10 ** 12))
def test_draws(x):
    print('DRAW', x)
'''


def _draws(tmp_path: Path, seed: int):
    tmp_path.mkdir(parents=True, exist_ok=True)
    mod = tmp_path / 'test_draws_mod.py'
    mod.write_text(_MODULE, encoding='utf-8')
    env = dict(os.environ, CI='true', GITHUB_ACTIONS='true', HYPOTHESIS_PROFILE='ci',
               HYPOTHESIS_STORAGE_DIRECTORY=str(tmp_path / 'hyp'),
               PYTHONPATH=os.pathsep.join([str(ROOT), str(ROOT / 'src')]))
    r = subprocess.run([sys.executable, '-m', 'pytest', str(mod), f'--hypothesis-seed={seed}', '-q', '-s',
                        '-p', 'no:cacheprovider', '--rootdir', str(tmp_path)],
                       cwd=tmp_path, env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    draws = re.findall(r'^DRAW (\d+)$', r.stdout, re.M)
    assert len(draws) >= 5, r.stdout
    return draws


def test_seeds_differ_under_the_ci_environment(tmp_path):
    a7, b7 = _draws(tmp_path / 'a', 7), _draws(tmp_path / 'b', 7)
    a19 = _draws(tmp_path / 'c', 19)
    assert a7 == b7, 'the same seed must repeat its draws'
    assert a7 != a19, 'seeds 7 and 19 drew identical examples: the CI profile is derandomized'
