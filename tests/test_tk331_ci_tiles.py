"""TK-331: each tile matrix in ``.github/workflows/gate.yml`` is exactly 1..K for the K it
passes to ``formal/verify.sh``. ``[1, 2, 3, 4]`` with ``/8`` would run half a suite with every
job green. Text reads only: no yaml library is in requirements.txt.

SABOTAGE (2026-12-26, each restored; the failing case is the job named):
  * tests matrix cut to [1, 2, 3, 4] with /8 -> 1 failed [tests-tile], "assert [1, 2, 3, 4] == [...]";
  * tests matrix [1..7] with /8 -> 1 failed [tests-tile];
  * an ``exclude:`` under the tests matrix -> 1 failed [tests-tile];
  * conf matrix [1..4] with /5 -> 1 failed [conf-tile];
  * postgres-tile matrix [1..4] with /5 -> 1 failed [pg-tile];
  * ``fail-fast: true`` on tests -> 1 failed [tests-tile];
  * a `run: |` block with an early `exit 0`, one with `set +e`, a `shell:` that forgives, and a
    tile step renamed "Upload gate logs x" with `if: false` -> 1 failed [tests-tile] each;
  * a fourth job with a matrix -> 1 failed (test_every_matrix_job_is_one_of_these).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

GATE_YML = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "gate.yml"

#: job name -> the verify.sh phase its tiles run
TILED = {"conf": "conf-tile", "tests": "tests-tile", "postgres-tile": "pg-tile"}


def _jobs() -> dict[str, str]:
    text = GATE_YML.read_text(encoding="utf-8").replace("\r\n", "\n")
    body = text.split("\njobs:\n")[1]
    parts = re.split(r"^  ([\w-]+):\n", body, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def test_every_matrix_job_is_one_of_these():
    assert {name for name, job in _jobs().items() if "matrix" in job} == set(TILED)


@pytest.mark.parametrize("name,phase", TILED.items(), ids=list(TILED.values()))
def test_the_matrix_is_every_tile_of_the_k_that_verify_sh_gets(name, phase):
    job = _jobs()[name]
    # the whole strategy block: no exclude:, include: or second dimension fits it
    m = re.search(r"^    strategy:\n      fail-fast: false\n      matrix:\n"
                  r"        tile: \[([\d, ]+)\]\n(?=    \S)", job, re.M)
    assert m, job
    tiles = [int(i) for i in m[1].split(",")]
    k = len(tiles)
    assert k > 1 and tiles == list(range(1, k + 1)), tiles
    # a whole one-line step: in a `run: |` block another line could end it early or forgive it
    calls = [line for line in job.split("\n") if "verify.sh" in line and "- name:" not in line]
    assert calls == [f"        run: bash formal/verify.sh {phase}:${{{{ matrix.tile }}}}/{k}"], calls
    assert not re.search(r"^\s*(- )?(shell|defaults):", job, re.M), job
    # a tile step is never skipped or forgiven: only the log upload is
    steps = re.split(r"\n(?=      - )", job)
    for step in steps:
        if "- name: Upload gate logs\n" not in step:
            assert not re.search(r"^\s*(- )?(if|continue-on-error):", step, re.M), step
    assert not re.search(r"^    (if|continue-on-error):", job, re.M), job
