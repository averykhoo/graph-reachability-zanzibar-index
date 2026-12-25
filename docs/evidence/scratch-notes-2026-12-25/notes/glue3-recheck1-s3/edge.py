"""exact limits, refused from INSIDE the batch: n people gain folder#viewer, which reaches k documents, and a group on p paths"""
import os, re, itertools, traceback, collections, sys, warnings; warnings.filterwarnings('ignore')
from sqlmodel import SQLModel, create_engine
from tests.cascade_world import World, _memory_engine, bare
from tests.oracle import Oracle
from zanzibar.graphindex import core
from zanzibar.graphindex.processor import DeltaProcessor
class One(DeltaProcessor):
    def _write_derived_people(self, people, key, add):
        for n in people: self._write_derived((n.predicate, n.type, n.name), *key, add=add)
T = """model
  schema 1.1
type user
type grp
  relations
    define in: [user, folder#viewer, grp#in]
type folder
  relations
    define shared: [user]
    define blocked: [user, user:*]
    define viewer: shared but not blocked
type doc
  relations
    define x: [folder#viewer, grp#in]
    define y: [user]
    define viewer: x but not y
"""
eng = create_engine(os.environ['DSN'], isolation_level='READ COMMITTED') if os.environ.get('DSN') else _memory_engine(None); SQLModel.metadata.create_all(eng)
st = collections.Counter(); BIG = core.MAX_PATH_COUNT
def go(w, ops):
    try: w.run(*ops); return 'ok', False
    except ValueError as e: return re.sub(r'_id=\d+', '', f'{type(e).__name__}: {e}').replace(repr(w.store_id), 'S'), '_change_edges_from_unreached' in traceback.format_exc()
for n, k, p in itertools.product((1, 2, 5), (0, 1, 4), (0, 1, 2, 3)):
    ws = [World(eng, T, f'{c}{n}{k}{p}', 'full', pr) for c, pr in (('a', DeltaProcessor), ('b', One))]; P = [f'p{i}' for i in range(n)]
    base = [bare(x, 'shared', 'folder:f') for x in P] + [bare('*', 'blocked', 'folder:f')] + [('viewer', 'folder', 'f', 'x', 'doc', f'd{i}') for i in range(k)]
    base += [('viewer', 'folder', 'f', 'in', 'grp', f'm{i}') for i in range(p)] + [('in', 'grp', f'm{i}', 'in', 'grp', 'end') for i in range(p)]
    for w in ws: w.run(*[('add', t) for t in base])
    below = len([e for e in ws[0].rows()[1] if e[0][:3] == ('viewer', 'folder', 'f')]); grid = [(*s, r, t, o) for s in [('...', 'user', x) for x in P + ['z']] for r, t, o in [('viewer', 'folder', 'f'), ('in', 'grp', 'end')] + [('viewer', 'doc', f'd{i}') for i in range(k)]]
    for kind, vals in (('cap', range(max(1, below - 1), below + 3)), ('paths', range(1, max(p, 1) + 2))):
        for v in vals:
            res = []
            for w in ws:
                r0 = w.rows(); w.session.commit(); o0 = w.outbox(); w.widx.idx.max_closure_fanout = v if kind == 'cap' else 0; core.MAX_PATH_COUNT = v if kind == 'paths' else BIG
                got, inside = go(w, [('remove', bare('*', 'blocked', 'folder:f'))])
                if got != 'ok': assert w.rows() == r0 and w.outbox() == o0, 'atomic'
                res.append((got, w.rows(), w.outbox())); assert w.diffs(grid) == ([], [])
                if w is ws[0]: st[kind + ' ' + got.split(':')[0]] += 1; st[kind + ' inside'] += inside; first = got
                if got == 'ok':                                 # a removal is never refused, whatever the limits
                    w.widx.idx.max_closure_fanout = 1 if kind == 'cap' else 0; core.MAX_PATH_COUNT = 1 if kind == 'paths' else BIG
                    g2 = go(w, [('add', bare('*', 'blocked', 'folder:f'))]); st['back ' + g2[0].split(':')[0]] += w is ws[0]; res[-1] += (g2[0], w.rows()); assert w.diffs(grid) == ([], [])
            assert res[0] == res[1], (n, k, p, kind, v, res[0][0], res[1][0])
            want = (v >= below) if kind == 'cap' else (v >= max(p, 1)); assert (first == 'ok') == want, (n, k, p, below, kind, v, first)
    core.MAX_PATH_COUNT = BIG; [w.close() for w in ws]
print('EDGE', dict(st))
