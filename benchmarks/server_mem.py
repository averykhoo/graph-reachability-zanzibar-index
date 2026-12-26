"""The memory of a PostgreSQL server's processes during one call (TK-334), sampled from /proc. Standard library only:

    python -I benchmarks/server_mem.py <pid of the postmaster>

A line ``go [seconds]`` on stdin starts sampling that often (``LOOK`` when not said), ``stop <pid>...`` (our backends) answers with one JSON line.
At each look the private memory (RssAnon) of those backends and their parallel workers alive THEN is added up, and the
largest sum is kept: processes that never lived together are never added. A peak between two looks is missed.
"""
from __future__ import annotations

import json
import select
import sys
from pathlib import Path

LOOK = 0.005


def memory_of(pid, proc: Path = Path('/proc')) -> tuple:
    """``(private kB, shared kB)`` of one process now."""
    got = {}
    for line in (proc / str(pid) / 'status').read_text().splitlines():
        name, _, rest = line.partition(':')
        if name in ('RssAnon', 'RssShmem'):
            got[name] = int(rest.split()[0])
    return got['RssAnon'], got['RssShmem']


class Sampler:
    """The children of one postmaster, look by look."""

    def __init__(self, postmaster: int, proc: Path = Path('/proc')):
        self.postmaster, self.proc = postmaster, proc
        self.titles: dict = {}
        self.shots: list = []                   # each look that differs from the one before: {pid: (private, shared)}
        self.looks = 0

    def pids(self) -> list:
        try:
            return [int(p) for p in (self.proc / f'{self.postmaster}/task/{self.postmaster}/children').read_text().split()]
        except OSError:                         # a kernel without that list
            out = []
            for d in self.proc.iterdir():
                if d.name.isdigit():
                    try:
                        if int((d / 'stat').read_text().rpartition(')')[2].split()[1]) == self.postmaster:
                            out.append(int(d.name))
                    except (OSError, IndexError, ValueError):
                        continue
            return out

    def look(self) -> None:
        shot = {}
        for pid in self.pids():
            try:
                shot[pid] = memory_of(pid, self.proc)
                if 'parallel worker' not in self.titles.get(pid, ''):     # a worker is born with its parent's title
                    self.titles[pid] = (self.proc / str(pid) / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')
            except (OSError, KeyError, ValueError):
                continue                        # it ended while we looked
        if not self.shots or shot != self.shots[-1]:
            self.shots.append(shot)
        self.looks += 1

    def begin(self) -> None:
        self.titles, self.shots, self.looks = {}, [], 0
        self.look()

    def answer(self, mine: set) -> dict:
        """MB of the backends ``mine`` and their parallel workers. ``shared_extra_mb``: of the one process that touched
        the most (they map the same buffers, so their sum would count a buffer several times)."""
        self.look()
        ours = {p for p, t in self.titles.items() if p in mine or ('parallel worker' in t and any(f'PID {m} ' in t + ' ' for m in mine))}
        if not ours:
            return dict(why_not='none of our backends was seen')
        sums = [sum(shot[p][0] for p in ours if p in shot) for shot in self.shots]
        first: dict = {}
        shared = 0
        for shot in self.shots:
            for p in ours & shot.keys():
                first.setdefault(p, shot[p][1] if shot is self.shots[0] else 0)     # one born meanwhile held nothing before
                shared = max(shared, shot[p][1] - first[p])
        return dict(base_mb=round(sums[0] / 1024, 1), peak_mb=round(max(sums) / 1024, 1), extra_mb=round((max(sums) - sums[0]) / 1024, 1),
                    shared_extra_mb=round(shared / 1024, 1), looks=self.looks)


def main() -> int:
    s = Sampler(int(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else Path('/proc'))
    going, every = False, LOOK
    print('ready', flush=True)
    while True:
        if not select.select([sys.stdin], [], [], every if going else None)[0]:
            s.look()
            continue
        word = sys.stdin.readline().split()
        if word[:1] == ['go']:
            every = float(word[1]) if len(word) > 1 else LOOK
            s.begin()
            going = True
            print('going', flush=True)
        elif word[:1] == ['stop']:
            going = False
            print(json.dumps(s.answer({int(p) for p in word[1:]})), flush=True)
        else:
            return 0


if __name__ == '__main__':
    sys.exit(main())
