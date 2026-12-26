"""The memory of a PostgreSQL server's processes during one call (TK-334), sampled from /proc. Standard library only:

    python -I benchmarks/server_mem.py <pid of the postmaster>

A line ``go`` on stdin starts sampling every ``LOOK`` seconds, ``stop`` answers with one JSON line. Private memory
(RssAnon) and shared (RssShmem, the shared buffers a process touched) are kept apart. A peak between two looks is
missed, so a figure from here is a lower bound; the end of stdin ends it.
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
    """The children of one postmaster: what each held at the first look, and the most it held at any."""

    def __init__(self, postmaster: int, proc: Path = Path('/proc')):
        self.postmaster, self.proc = postmaster, proc
        self.seen: dict = {}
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

    def look(self, first: bool = False) -> None:
        for pid in self.pids():
            try:
                anon, shm = memory_of(pid, self.proc)
                got = self.seen.get(pid)
                if got is None:
                    title = (self.proc / str(pid) / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')
                    # One born during the call held nothing before it.
                    got = self.seen[pid] = [title, anon if first else 0, anon, shm if first else 0, shm]
                got[2], got[4] = max(got[2], anon), max(got[4], shm)
            except (OSError, KeyError, ValueError):
                continue                        # it ended while we looked
        self.looks += 1

    def begin(self) -> None:
        self.seen, self.looks = {}, 0
        self.look(first=True)

    def answer(self) -> dict:
        self.look()
        return dict(seen=[(pid, *v) for pid, v in self.seen.items()], looks=self.looks)


def total(got: dict, mine: set) -> dict:
    """MB of the backends ``mine`` and their parallel workers, out of one answer: each one's own peak, added up."""
    anon0 = anon1 = shm = 0
    found = False
    for pid, title, a0, a1, s0, s1 in got['seen']:
        if pid in mine or ('parallel worker' in title and any(f'PID {m} ' in title + ' ' for m in mine)):
            found = True
            anon0, anon1, shm = anon0 + a0, anon1 + a1, shm + (s1 - s0)
    if not found:
        return dict(why_not='none of our backends was seen')
    return dict(base_mb=round(anon0 / 1024, 1), peak_mb=round(anon1 / 1024, 1), extra_mb=round((anon1 - anon0) / 1024, 1),
                shared_extra_mb=round(shm / 1024, 1), looks=got['looks'])


def main() -> int:
    s = Sampler(int(sys.argv[1]))
    going = False
    print('ready', flush=True)
    while True:
        if not select.select([sys.stdin], [], [], LOOK if going else None)[0]:
            s.look()
            continue
        line = sys.stdin.readline().strip()
        if line == 'go':
            s.begin()
            going = True
            print('going', flush=True)
        elif line == 'stop':
            going = False
            print(json.dumps(s.answer()), flush=True)
        else:
            return 0


if __name__ == '__main__':
    sys.exit(main())
