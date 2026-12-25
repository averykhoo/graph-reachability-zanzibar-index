"""no node object held by the caller on purpose: a write refused inside a savepoint, the error kept in a list, the transaction goes on"""
import sys, warnings, os
warnings.filterwarnings('ignore')
from sqlmodel import select, SQLModel, create_engine
from tests.cascade_world import World, bare
from tests.test_tk349_named_scopes import SCHEMA, adds, removes, GRID as _g
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.models import Node
from zanzibar.graphindex import core; print(core.__file__.split('/')[-5], 'DB', os.environ['DSN'].split(':')[0])
from sqlalchemy import event
KEPT = [bare(x, 'aa', 'doc:z') for x in 'abc']; GRID = [('...', 'user', x, 'aa', 'doc', 'z') for x in 'abc']
par = sys.argv[1]
def no_commit(w, ops):
    real = w.session.commit; back = w.session.rollback; w.session.commit = w.session.rollback = lambda: None
    try: w.run(*ops)
    finally: w.session.commit, w.session.rollback = real, back
for keep in (True,):
    eng = create_engine(os.environ['DSN'], **({'isolation_level': 'READ COMMITTED'} if 'postgres' in os.environ['DSN'] else {}))
    if 'sqlite' in os.environ['DSN']:
        @event.listens_for(eng, 'connect')
        def c(d, _): d.isolation_level = None
        event.listen(eng, 'begin', lambda conn: conn.exec_driver_sql('BEGIN'))
    SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
    w = World(eng, SCHEMA, store_id='s', paranoia=par); errors = []
    shared = [('viewer', 'folder', 'f', 'shared', 'doc', 'd')]
    w.run(*adds(*KEPT, *shared, *[bare(x, 'viewer', 'folder:f') for x in 'abc'], *[('viewer', 'folder', 'g', 'shared', 'doc', f's{i}') for i in range(6)], *[bare(x, 'viewer', 'folder:g') for x in 'abc'], bare('*', 'blocked', 'folder:g')))
    w.widx.idx.max_closure_fanout = 4; base = set(w.stored)
    # refused: everybody is blocked on f (written: a loss), and g joins the org (refused by the cap: 6 documents)
    refused = adds(bare('*', 'blocked', 'folder:f'), ); refused = refused[:1] + removes(bare('*', 'blocked', 'folder:g'))
    try:
        with w.session.begin_nested(): no_commit(w, refused)
        print('not refused')
    except Exception as e:
        print('refused:', type(e).__name__, str(e)[:60]); 
        if keep: errors.append(e)
    w.stored = base; w.proc._bumped.clear()
    for ops in (removes(*KEPT), removes(*[bare(x, 'viewer', 'folder:g') for x in 'abc']), adds(bare('d', 'viewer', 'folder:f')), removes(bare('a', 'viewer', 'folder:f')), adds(bare('a', 'viewer', 'folder:f')), adds(('...', 'folder', 'f', 'parent', 'doc', 'd'))):
        try: w.run(*ops); r = 'ok'
        except Exception as e: r = f'{type(e).__name__}: {str(e)[:170]}'
        d = w.diffs(GRID); w.session.commit(); f = World(eng, SCHEMA, store_id=f'f{len(w.stored)}{id(ops)}', paranoia='off'); w.session.commit(); f.run(*adds(*sorted(w.stored))); f.session.commit()
        print('  error kept' if keep else '  error dropped', '|', r, '| equals rebuild', f.rows() == w.rows(), '| stale ALLOW', len(d[0]), 'wrong deny', len(d[1]), d[1][:2]); [print('      ', k, str((x - y, y - x))[:420]) for k, x, y in zip(('nodes', 'edges'), f.rows(), w.rows()) if x != y]; f.close(); w.session.commit()
    w.close()
