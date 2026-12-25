"""savepoint rolled back around a cascade, node objects still held; then one more write; which counts are stored?"""
import sys, warnings
warnings.filterwarnings('ignore')
from sqlmodel import select
from tests.cascade_world import World, _memory_engine, bare
from tests.test_tk349_named_scopes import SCHEMA, GRANT, IN_F, sees_f, adds, removes, GRID
KEPT = [bare(x, 'aa', 'doc:z') for x in 'abc']
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.models import Node
from zanzibar.graphindex import core; print(core.__file__.split('/')[-5])
from zanzibar.schema import Entity, RelationalTriple
def ops_no_commit(w, ops):
    real = w.session.commit; w.session.commit = lambda: None
    try: w.run(*ops)
    finally: w.session.commit = real
from sqlalchemy import create_engine, event
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel
for hold in (False, True):
  for name, before, inside, after in (
      ('gain undone', [GRANT, *KEPT], adds(*sees_f('a', 'b', 'c')), removes(*KEPT)),
      ('gain undone, then same gain', [GRANT, *KEPT], adds(*sees_f('a', 'b', 'c')), adds(*sees_f('a', 'b', 'c'))),
      ('loss undone', [GRANT, *KEPT, *sees_f('a', 'b', 'c')], removes(*sees_f('a', 'b', 'c')), removes(*KEPT)),
      ('block undone', [GRANT, *KEPT, *sees_f('a', 'b', 'c')], adds(bare('*', 'blocked', 'folder:f')), removes(*KEPT)),
      ('unblock undone', [GRANT, *KEPT, *sees_f('a', 'b', 'c'), bare('*', 'blocked', 'folder:f')], removes(bare('*', 'blocked', 'folder:f')), removes(*sees_f('a', 'b', 'c')))):
    import os; eng = create_engine(os.environ['DSN'], isolation_level='READ COMMITTED'); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
    w = World(eng, SCHEMA, store_id='s', paranoia='off'); w.run(*adds(*before)); stored = set(w.stored)
    held = w.session.exec(select(Node)).all() if hold else None
    if held: [n.reference_count for n in held]
    sp = w.session.begin_nested(); ops_no_commit(w, inside); sp.rollback(); w.stored = stored; w.proc._bumped.clear()
    stale = [(n.name, n.predicate, n.reference_count, d) for n in held or () if (d := w.session.connection().exec_driver_sql(f'select reference_count from zanzibar_node where id={n.id}').scalar()) != n.reference_count]
    try: w.run(*after); r = 'ok'
    except Exception as e: r = f'{type(e).__name__}: {str(e)[:150]}'
    f = World(eng, SCHEMA, store_id='f', paranoia='off'); f.run(*adds(*sorted(w.stored)))
    A, B = f.rows(), w.rows(); same = A == B; d = w.diffs(GRID)
    w.close(); f.close(); print('hold' if hold else 'free', '|', name, '| stale objects', stale[:3], '|', r, '| rows as a rebuild', same, '| wrong', len(d[0]), 'stale ALLOW', len(d[1]), 'deny')
    if not same: print('     ', [str((x - y, y - x))[:500] for x, y in zip(A[:1], B[:1])])
