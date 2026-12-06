"""TK-301: the engine ref pinned in CLAUDE.md and the one in gate.yml's `engine-lint` job are equal.

The ref lives in two places (the local install recipe in CLAUDE.md and the CI job), so an engine
upgrade that moves only one leaves CI linting with a different engine than the sessions use.
Text reads only (no yaml library in requirements.txt).  Pins: the two 40-hex refs are equal, and
gate.yml runs `context_engine lint`.

Sabotage (2026-12-07), literal output (each restored afterwards; 2 passed):
  * one hex char of the ref changed in gate.yml (ce4 -> ce5): 1 failed;
    FAILED test_engine_ref_in_claude_md_equals_gate_yml (the equality assert).
  * one hex char of the ref changed in CLAUDE.md (ce4 -> ce3): 1 failed; same test.
  * `-m context_engine lint` replaced by `-m context_engine --help` in gate.yml: 1 failed, 1 passed;
    FAILED test_gate_yml_runs_engine_lint.
  * job renamed `engine-lint:` -> `engine-check:`: 1 failed, 1 passed; FAILED test_gate_yml_runs_engine_lint.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLAUDE = ROOT / 'CLAUDE.md'
GATE = ROOT / '.github' / 'workflows' / 'gate.yml'
REF = re.compile(r'context-engine@([0-9a-f]{40})\b')


def _read(p: Path) -> str:
    return p.read_text(encoding='utf-8').replace('\r\n', '\n')


def test_engine_ref_in_claude_md_equals_gate_yml():
    claude = REF.findall(_read(CLAUDE))
    gate = REF.findall(_read(GATE))
    assert len(claude) == 1, f'CLAUDE.md must name exactly one engine ref, found {claude}'
    assert len(gate) == 1, f'gate.yml must name exactly one engine ref, found {gate}'
    assert claude == gate, f'engine ref differs: CLAUDE.md {claude} vs gate.yml {gate}'


def test_gate_yml_runs_engine_lint():
    text = _read(GATE)
    assert re.search(r'^\s*engine-lint:\s*$', text, re.M), 'gate.yml needs an engine-lint job'
    assert re.search(r'^\s*run: .*-m context_engine lint', text, re.M), \
        'gate.yml must run `python -m context_engine lint`'
