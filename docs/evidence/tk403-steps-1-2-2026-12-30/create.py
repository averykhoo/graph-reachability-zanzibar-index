import sys, threading, time
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import SQLModel, Session, select
from tests.cascade_world import World, bare
DIRECT='''model
  schema 1.1
type user
type doc
  relations
    define no: [user]
    define g: [user]
    define view: g but not no
'''
from zanzibar.graphindex import overlay, core
from zanzibar.graphindex.models import Node
dsn = sys.argv[1]
e = create_engine(dsn if dsn != '-' else 'sqlite:////var/tmp/tk403v_pg/x.db'); SQLModel.metadata.create_all(e)
sid = 'c' + str(time.time())
w = World(e, DIRECT, store_id=sid, paranoia='off')
def t(name, f):
    try: print(name, '->', f())
    except Exception as x: print(name, '-> RAISED', type(x).__name__, str(x)[:140].replace('\n',' ')); 
    w.session.rollback()
def mk(keys, implicit=False):
    with overlay.write_call(w.session, sid) as m:
        a = m.create(keys, implicit); return a, m
K = lambda n, p='view', wc='': (p, 'doc', n, wc)
t('duplicates', lambda: [n.name for n in mk([K('a'), K('b'), K('a')])[0]])
t('empty', lambda: mk([])[0])
def case():
    ks = [K('Abc'), K('abc'), K('ABC'), K('a_c'), K('a-c'), K('1'), K('01'), K('1.0'), K('1e0'), K('+1'), K('\u00e9'), K('e\u0301'), K('ss'), K('\u00df'), K('x '), K('x'), K('*', wc='any'), K('*', wc='all')]
    a, _ = mk(ks); return [(n.predicate, n.type, n.name, n.wildcard) for n in a] == ks and len({n.id for n in a}) == len(ks)
t('case/unicode/numeric names', case)
def many():
    ks = [K(f'n{(i*7919)%20011}') for i in range(20000)]; t0 = time.time()
    a, _ = mk(ks); ok = [n.name for n in a] == [k[2] for k in ks] and len({n.id for n in a}) == 20000
    n = w.session.connection().execute(text(f"select count(*), count(distinct ordinal) from zanzibar_index_entity_v2 where store_id='{sid}'")).all()
    return ok, n, round(time.time()-t0, 1)
t('20000 keys', many)
def exists():
    mk([K('q')]); return mk([K('p'), K('q')])
t('key exists already', exists)
def after():
    w.run(('add', bare('u', 'g', 'doc:z'))); return w.diffs([('...','user','u','view','doc','z')])
t('store works after', after)
# concurrent insertion on the server, bypassing the store lock
if dsn != '-':
    s2 = Session(e); s2.add(Node(store_id=sid, predicate='view', type='doc', name='race', wildcard='')); s2.flush()
    def go():
        th = threading.Timer(1, s2.commit); th.start()
        try: return mk([K('r1'), K('race')])
        finally: th.join()
    t('concurrent insert', go)
    t('retry after rollback', lambda: [n.name for n in mk([K('r1')])[0]])
    def commit_refused():
        try: mk([K('r2'), K('race')])
        except Exception: pass
        w.session.commit(); return 'COMMITTED'
    t('commit after failed create', commit_refused)
    # two real writers via the store lock
w.close()
