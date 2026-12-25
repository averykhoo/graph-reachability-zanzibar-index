"""an object that reaches a target on TWO roads: does the batch keep the path count? argv: 'm' = mutant"""
import sys, warnings; warnings.filterwarnings('ignore')
from tests.cascade_world import World, _memory_engine, bare
from tests.test_tk349_edge_batches import OneEdge
from zanzibar.graphindex import core
SCHEMA = """model
  schema 1.1
type user
type team
  relations
    define raw: [user, user:*]
    define out: [user, user:*]
    define member: raw but not out
type group
  relations
    define member: [user, group#member, team#member]
"""
if 'm' in sys.argv:
    import inspect, textwrap
    src = textwrap.dedent(inspect.getsource(core.ReachabilityIndex._change_edges_piece)); a = "[(t, 0, n * count) for t, n in below.items()]"; assert src.count(a) == 1
    ns = {}; exec(compile('from __future__ import annotations\n' + src.replace(a, "[(t, 0, count) for t, n in below.items()]"), 'm', 'exec'), core.__dict__, ns); core.ReachabilityIndex._change_edges_piece = ns['_change_edges_piece']
for par in ('residue', 'full'):
  for name, cls in (('batch', None), ('one edge at a time', OneEdge)):
    w = World(_memory_engine(None), SCHEMA, 's', par, *([cls] if cls else []))
    g = lambda a, b: ('member', 'group', a, 'member', 'group', b)
    w.run(('add', ('member', 'team', 't', 'member', 'group', 'g1')), ('add', ('member', 'team', 't', 'member', 'group', 'g2')), ('add', g('g1', 'top')), ('add', g('g2', 'top')))
    grid = [('...', 'user', x, 'member', 'group', o) for x in 'ab' for o in ('g1', 'g2', 'top')]; out = []
    for ops in ([('add', bare(x, 'raw', 'team:t')) for x in 'ab'], [('remove', g('g1', 'top'))], [('add', g('g1', 'top'))], [('add', bare('*', 'out', 'team:t'))], [('remove', bare('*', 'out', 'team:t'))], [('remove', bare(x, 'raw', 'team:t')) for x in 'ab']):
        try: w.run(*ops); v = 'ok'
        except Exception as e: v = type(e).__name__
        d = w.diffs(grid); out.append((v, 'stale ALLOW', len(d[0]), 'wrong deny', len(d[1]), [e[3] for e in w.rows()[1] if e[0][2] == 'a' and e[1][2] == 'top']))
    print(par, name, *out, sep='\n   ')
real = core.ReachabilityIndex._change_edges_from_unreached
def spy(self, ids, o, c): n = self.session.get(core.Node, o); print('BATCH', len(ids), n.type, n.name, n.predicate, c, 'below', {(m := self.session.get(core.Node, k)).name + '#' + m.predicate: v for k, v in self._paths_below(ids[0], o, c).items()}); return real(self, ids, o, c)
core.ReachabilityIndex._change_edges_from_unreached = spy
w = World(_memory_engine(None), SCHEMA, 's', 'off')
for ops in ([('add', ('member', 'team', 't', 'member', 'group', 'g1')), ('add', ('member', 'team', 't', 'member', 'group', 'g2')), ('add', g('g1', 'top')), ('add', g('g2', 'top'))], [('add', bare(x, 'raw', 'team:t')) for x in 'ab']): w.run(*ops)
print([(e[1], e[3]) for e in w.rows()[1] if e[0][2] == 'a'])
