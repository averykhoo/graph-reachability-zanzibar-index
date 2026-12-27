"""Time and peak memory of what ``remove_node`` reads first for a heavily connected node of a
built pair-set index: every pair that starts there with its path count (TK-370). Read only.

    python full_reads_of_a_node.py DB TYPE NAME [PREDICATE]
"""
import sys
import time
from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session, create_engine

from zanzibar.graphindex.pairfacts import SetPairs


def status_mb(key):
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith(key + ':'):
            return int(line.split()[1]) / 1024


def main():
    path, type_, name = sys.argv[1:4]
    predicate = sys.argv[4] if len(sys.argv) > 4 else '...'
    with Session(create_engine(f'sqlite:///file:{path}?mode=ro&uri=true')) as s:
        node = s.execute(text(
            "select id from zanzibar_node where store_id='s' and predicate=:p and type=:t "
            "and name=:n and wildcard=''"), {'p': predicate, 't': type_, 'n': name}).scalar()
        pairs = SetPairs(s, 's')
        Path('/proc/self/clear_refs').write_text('5')
        before, t = status_mb('VmRSS'), time.perf_counter()
        got = pairs.paths_out_of(node)
        print(f'paths_out_of {type_}:{name}#{predicate}: {len(got)} pairs, '
              f'{time.perf_counter() - t:.2f} s, peak +{status_mb("VmHWM") - before:.0f} MB, '
              f'{sum(sys.getsizeof(x) for x in got) / 1e6:.0f} MB of tuples kept')


if __name__ == '__main__':
    main()
