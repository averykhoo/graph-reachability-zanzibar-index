"""sets larger than every chunk size: people>900, parents>300; new vs twin rows/outbox, oracle, max parameters per statement"""
import os, sys, time, collections, warnings
warnings.filterwarnings('ignore')

from sqlalchemy import event
from tests.cascade_world import World, bare, _memory_engine
from tests.test_tk349_edge_batches import OneEdge as OneAtATime
from tests.test_tk349_named_scopes import SCHEMA, adds, removes
from zanzibar.graphindex.outbox import outbox_watermark
P, F = int(sys.argv[1]), int(sys.argv[2])
if os.environ.get('ZANZIBAR_TEST_DSN'):
    from sqlmodel import SQLModel, create_engine
    eng = create_engine(os.environ['ZANZIBAR_TEST_DSN'], isolation_level='READ COMMITTED'); SQLModel.metadata.create_all(eng)
else: eng = _memory_engine(None)
mx = collections.Counter(); n = collections.Counter(); cur = ['']
@event.listens_for(eng, 'before_cursor_execute')
def on(c, k, sql, params, ctx, many):
    n[cur[0]] += 1
    if not many and params is not None:
        kind = cur[0], sql.split(None, 1)[0]; mx[kind] = max(mx[kind], len(params))
crowd = [f'p{i:04}' for i in range(P)]; fs = [f'f{i:03}' for i in range(F)]
import random; r = random.Random(5)
par = [('...', 'folder', f, 'parent', 'doc', 'd') for f in fs]
grants = [bare(p, 'viewer', 'folder:' + r.choice(fs)) for p in crowd]
steps = [('build', adds(*par, *grants)),
 ('hide many by name', adds(*[bare(p, 'hidden', 'doc:d') for p in crowd[:P // 2 + 100]])),
 ('star on a folder', adds(bare('*', 'viewer', 'folder:' + fs[-1]))),
 ('block many of the star', adds(*[bare(p, 'blocked', 'folder:' + fs[-1]) for p in crowd[100:P - 50]])),
 ('unhide many', removes(*[bare(p, 'hidden', 'doc:d') for p in crowd[:P // 2 + 100]])),
 ('half of the parents go', removes(*par[:F // 2])),
 ('star goes', removes(bare('*', 'viewer', 'folder:' + fs[-1]))),
 ('many leave by name', removes(*grants[:P - 100]))]
new, old = World(eng, SCHEMA, store_id='bn', paranoia='off'), World(eng, SCHEMA, store_id='bo', paranoia='off', processor=OneAtATime)
grid = [('...', 'user', p, q, 'doc', 'd') for p in [*crowd, 'ghost', '*'] for q in ('viewer', 'alias')]; facts = 0
for name, ops in steps:
    ob = []
    for tag, w in (('new', new), ('old', old)):
        cur[0] = tag; wm = outbox_watermark(w.session, w.store_id); w.run(*ops); cur[0] = ''; ob.append(w.outbox(wm))
    d = new.diffs(grid); facts += len(grid); a, b = new.rows(), old.rows()
    print(name, 'wrong', len(d[0]), len(d[1]), 'rows', len(a[1]), len(a[2]), a == b, 'outbox', sum(ob[0].values()), ob[0] == ob[1], 'statements', n['new'], n['old'], flush=True); n.clear()
    assert d == ([], []) and a == b and ob[0] == ob[1]
print('facts', facts, 'max params', dict(mx)); new.close(); old.close()
