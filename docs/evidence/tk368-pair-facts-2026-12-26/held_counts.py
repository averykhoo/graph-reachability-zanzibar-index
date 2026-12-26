"""pytest plugin (-p held_counts): on every ``Overlay.held_directly``, also answer it from the count
of direct subjects of the node, and write what differs to $HELD_LOG."""
import collections, os
from zanzibar.graphindex import core
from zanzibar.graphindex.overlay import Overlay

old, C = Overlay.held_directly, collections.Counter()


def by_count(self, node):
    i = core.persisted_id(node)
    mine = self.by_o.get(i, {}).values()
    if any(p.d > 0 for p in mine):
        C['true from memory'] += 1
        return True
    stored = dict(tuple(r) for r in self.pairs.direct_counts_into((i,))).get(i, 0)
    here = sum(1 for p in mine if p.d0 > 0)
    C['counted'] += 1
    C['some stored direct pair in memory, all taken away'] += bool(here)
    return stored > here


def both(self, node):
    a, b = old(self, node), by_count(self, node)
    C[f'old {a} / count {b}'] += 1
    if a != b:
        with open(os.environ['HELD_LOG'], 'a') as f:
            f.write(f"DIFF old={a} count={b} {os.environ.get('PYTEST_CURRENT_TEST')}\n")
    return a


Overlay.held_directly = both


def pytest_sessionfinish(session, exitstatus):
    with open(os.environ['HELD_LOG'], 'a') as f:
        f.write(f'{dict(C)} exit {exitstatus}\n')
