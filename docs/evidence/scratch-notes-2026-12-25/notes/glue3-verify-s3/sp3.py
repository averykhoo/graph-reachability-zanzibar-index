import warnings, os; warnings.filterwarnings('ignore')
from sqlmodel import SQLModel, create_engine
from sqlalchemy import event
from tests.cascade_world import World, bare
from tests.test_tk349_named_scopes import SCHEMA, adds, removes
from zanzibar.graphindex import core; print('CODE', core.__file__.split('/')[-5], os.environ['DSN'].split(':')[0], 'paranoia', os.environ['PAR'])
eng = create_engine(os.environ['DSN'], **({'isolation_level': 'READ COMMITTED'} if 'postgres' in os.environ['DSN'] else {}))
if 'sqlite' in os.environ['DSN']:
    event.listen(eng, 'connect', lambda d, _: setattr(d, 'isolation_level', None)); event.listen(eng, 'begin', lambda c: c.exec_driver_sql('BEGIN'))
SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
w = World(eng, SCHEMA, store_id='s', paranoia=os.environ['PAR']); errors = []
w.run(*adds(*[bare(x, 'member', 'group:z') for x in 'abc'], ('viewer', 'folder', 'f', 'shared', 'doc', 'd'), *[bare(x, 'viewer', f'folder:{o}') for x in 'abc' for o in 'fhg'], bare('*', 'blocked', 'folder:g'), *[('viewer', 'folder', 'g', 'shared', 'doc', f's{i}') for i in range(6)]))
w.widx.idx.max_closure_fanout = 4; base = set(w.stored); s = w.session
try:
    with s.begin_nested():                       # a trial write; the cap refuses its second half
        real = s.commit, s.rollback; s.commit = s.rollback = lambda: None
        try: w.run(('add', bare('*', 'blocked', 'folder:f')), ('add', bare('*', 'blocked', 'folder:h')), ('remove', bare('*', 'blocked', 'folder:g')))
        finally: s.commit, s.rollback = real
except ValueError as e: print('refused', type(e).__name__); errors.append(e)
w.stored = base; grid = [('...', 'user', x, 'viewer', 'folder', o) for x in 'abc' for o in 'fgh'] + [('...', 'user', x, 'shared', 'doc', 'd') for x in 'abc']
grid += [('...', 'user', x, 'member', 'group', 'z') for x in 'abc']
for op in (removes(bare('a', 'viewer', 'folder:g')), removes(bare('a', 'viewer', 'folder:h')), removes(bare('a', 'viewer', 'folder:f'))):
    try: w.run(*op); v = 'ok'
    except Exception as e: v = type(e).__name__ + ' ' + str(getattr(e, 'orig', e))[:160].replace('\n', ' ')
    d = w.diffs(grid); print(op[0][1][2:], v, '| stale ALLOW', d[0], '| wrong deny', d[1]); s.commit()
