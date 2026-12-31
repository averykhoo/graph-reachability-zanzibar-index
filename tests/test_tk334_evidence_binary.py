"""A compressed evidence file is committed byte for byte (TK-334: the records of the final run go in as ``.gz``).

Sabotage, the ``*.gz binary`` line taken out of ``.gitattributes``: red, "git would change the bytes of a .gz".
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BYTES = b'\x1f\x8b\x08\x00\r\n\r\n\x00'


def object_id(*how: str) -> str:
    return subprocess.run(['git', 'hash-object', *how, '--stdin'], cwd=ROOT, input=BYTES, capture_output=True, check=True).stdout.decode().strip()


def test_git_stores_a_compressed_evidence_file_unchanged():
    stored = object_id('--path=docs/evidence/some-run-2027-01-01/records.jsonl.gz')
    assert stored == object_id('--no-filters'), 'git would change the bytes of a .gz under docs/evidence'
    assert object_id('--path=docs/evidence/some-run-2027-01-01/records.jsonl') != stored, 'the control: a text file there is converted'
