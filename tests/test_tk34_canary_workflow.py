"""TK-34: the canary workflow runs on push, never on a schedule, and proves its own alarm.

Text pins on ``.github/workflows/canary.yml`` (no yaml library in requirements.txt). The canary
itself (``benchmarks/canary.py``) is deliberately NOT imported here: scripts/gate_status.py keeps
benchmarks/ out of the code scope, so a test importing it would be a stale-verdict hole.

Pins: push trigger on master, no ``schedule``, no ``workflow_call`` (a noisy canary must not block
a release through publish.yml), ``contents: read``, a plain canary step, and a
step requiring rc 1 AND "CANARY RED" from ``--plant-slowdown N`` (a crash must not pass).

Sabotage (2026-12-07), literal output: see docs/tk34-canary-2026-12-07.md (section Sabotage).
"""
import re
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parent.parent / '.github' / 'workflows' / 'canary.yml'


def _text() -> str:
    return WORKFLOW.read_text(encoding='utf-8').replace('\r\n', '\n')


def test_canary_workflow_triggers():
    t = _text()
    assert re.search(r'^on:\n(?:  .*\n|\n)*?  push:\n    branches: \[master\]', t, re.M), \
        'canary.yml needs a push trigger on master'
    assert not re.search(r'^\s*schedule\s*:', t, re.M), 'canary.yml must not have a schedule trigger'
    assert not re.search(r'^\s*workflow_call\s*:', t, re.M), 'canary.yml must not be workflow_call'
    assert 'DEC-22' in t.split('\nname: canary')[0], 'the header must cite DEC-22'
    assert re.search(r'^permissions:\n  contents: read$', t, re.M), 'permissions must be contents: read'


def test_canary_workflow_runs_canary_and_proves_alarm():
    t = _text()
    assert re.search(r'^\s+run: python (?:-W ignore )?-m benchmarks\.canary$', t, re.M), \
        'a step must run the canary plainly'
    assert re.search(r'python (?:-W ignore )?-m benchmarks\.canary --plant-slowdown \d+ 2>&1\)', t), \
        'a step must run the canary with a planted slowdown so CI proves the alarm fires'


def test_canary_workflow_can_import_zanzibar_in_ci():
    """requirements.txt does not install the package, so CI needs PYTHONPATH=src (the repo's own mechanism)."""
    t = _text()
    assert re.search(r'^  canary:\n(?:    .*\n)*?    env:\n      PYTHONPATH: src$', t, re.M), \
        'the canary job needs env PYTHONPATH: src (zanzibar is not installed in CI)'


def test_canary_alarm_step_rejects_a_crash():
    """Step 2 must require exit 1 AND the 'CANARY RED' text: a crash is nonzero too and must not pass."""
    t = _text()
    m = re.search(r'--plant-slowdown \d+ 2>&1\) \|\| rc=\$\?', t)
    assert m, 'step 2 must capture rc with "|| rc=$?" (robust under bash -e)'
    assert re.search(r'^\s+\[ "\$rc" -eq 1 \] && echo "\$out" \| grep -q \'CANARY RED\'$', t, re.M), \
        'step 2 must require rc == 1 AND "CANARY RED" in the output'
