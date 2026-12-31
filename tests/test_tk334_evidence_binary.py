"""A compressed evidence file is committed byte for byte and decompresses to its end (TK-334: the records of the
final run go in as ``.gz``).

Sabotage, the ``*.gz binary`` line taken out of ``.gitattributes``: red, "git would change the bytes of a .gz".
"""
import gzip
import subprocess
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BYTES = b'\x1f\x8b\x08\x00\r\n\r\n\x00'
#: Tracked ``.gz`` files that are known not to decompress and have no true original, each with where that is said.
KNOWN_DAMAGED: dict = {}


def object_id(*how: str) -> str:
    return subprocess.run(['git', 'hash-object', *how, '--stdin'], cwd=ROOT, input=BYTES, capture_output=True, check=True).stdout.decode().strip()


def test_git_stores_a_compressed_evidence_file_unchanged():
    stored = object_id('--path=docs/evidence/some-run-2027-01-01/records.jsonl.gz')
    assert stored == object_id('--no-filters'), 'git would change the bytes of a .gz under docs/evidence'
    assert object_id('--path=docs/evidence/some-run-2027-01-01/records.jsonl') != stored, 'the control: a text file there is converted'


def test_every_tracked_gz_decompresses_to_its_end():
    """SABOTAGE, seen red: one file replaced by its bytes with each CR LF turned into LF: it is named in the failure."""
    names = subprocess.run(['git', 'ls-files', '-z', '*.gz'], cwd=ROOT, capture_output=True, check=True).stdout.decode().split('\0')
    names = [x for x in names if x]
    damaged = []
    for name in names:
        try:
            gzip.decompress((ROOT / name).read_bytes())     # reads to the end and holds CRC and length against it
        except (OSError, EOFError, zlib.error):
            damaged.append(name)
    assert names and damaged == sorted(KNOWN_DAMAGED), f'of {len(names)} tracked .gz files these do not decompress: {damaged}'
