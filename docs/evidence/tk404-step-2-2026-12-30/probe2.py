import sys, warnings, threading, time, os
warnings.filterwarnings('ignore')
from sqlalchemy import create_engine, event, text
from sqlmodel import Session, SQLModel, select
import zanzibar.store.models, zanzibar.bitmapengine.models, zanzibar.setengine.models
from zanzibar.graphindex import ReachabilityIndex, cascade_mark, core, invariants
from zanzibar.graphindex.models import IndexStore, Node
from zanzibar.store import Store, open_graph_index
from zanzibar.store.schema_io import ensure_schema, load_schema
from zanzibar.graphindex.bulk_build import bulk_build
dsn = sys.argv[1]; lite = dsn.startswith('sqlite')
if lite and os.path.exists(dsn[10:]): os.remove(dsn[10:])
E = create_engine(dsn, connect_args={} if lite else {'options': '-c deadlock_timeout=200ms'})
if not lite:
    with E.begin() as c: c.exec_driver_sql('drop schema public cascade'); c.exec_driver_sql('create schema public')
SQLModel.metadata.create_all(E)
SCHEMA = '''
type user
type doc
  relations
    define banned: [user]
    define viewer: [user, user:*]
    define view: viewer but not banned
'''
def msg(e): return type(e).__name__ + ': ' + str(getattr(e, 'orig', e)).strip().split('\n')[0]
def seqrow(sid):
    with E.connect() as c:
        try: return c.exec_driver_sql(f"select change_seq from zanzibar_store_v2 where id='{sid}'").scalar()
        except Exception: return 'n/a'
with Session(E) as s:
    st = Store(s, 'as', schema=SCHEMA, sync=False); st.add_tuple('user:a', 'viewer', 'doc:d'); st.catch_up()
    a = seqrow('as')
    for _ in range(5): st.catch_up()
    print('idle catch_up x5 moves the counter:', a, '->', seqrow('as'))
    from zanzibar.graphindex.outbox import outbox_watermark
with Session(E) as s:
    st = Store(s, 'sy', schema=SCHEMA); st.add_tuple('user:a', 'viewer', 'doc:d'); a = seqrow('sy')
    for f in (lambda: st.add_tuple('user:a', 'viewer', 'doc:d'), lambda: st.remove_tuple('user:q', 'viewer', 'doc:d')):
        try: f()
        except Exception as e: print('  refused', type(e).__name__)
    print('refused writes:', a, '->', seqrow('sy'))
if lite:
    from sqlalchemy.pool import StaticPool
    F = create_engine('sqlite://', poolclass=StaticPool)
    @event.listens_for(F, 'connect')
    def fk(d, r): d.execute('pragma foreign_keys=on')
    SQLModel.metadata.create_all(F)
    with Session(F) as s:
        idx = ReachabilityIndex(s, 'typo')
        try:
            idx.node('...', 'user', 'a', create_if_missing=True); s.commit(); out = 'written'
        except Exception as e: out = msg(e); s.rollback()
        print('FK ON, no store row, a write:', out, 'rows', s.connection().exec_driver_sql('select id from zanzibar_store_v2').all())
    with Session(F) as s:
        idx = ReachabilityIndex(s, 'typo2')
        try: idx.remove_edge('...', 'user', 'a', 'm', 'g', 'x')
        except Exception as e: print('  remove on a missing store', msg(e)[:80])
        s.commit(); print('  rows after', s.connection().exec_driver_sql('select id from zanzibar_store_v2').all())
    sys.exit()

def edge(w, name, rel='viewer'): w.add_tuple('...', 'user', name, rel, 'doc', 'd')
# 2a readers at RR
RR = create_engine(dsn, isolation_level='REPEATABLE READ')
def writer(sid, name):
    with Session(E) as s:
        w, _ = open_graph_index(s, sid); edge(w, name); cascade_mark.clear(s, sid); s.commit()
with Session(RR) as s:
    s.connection().exec_driver_sql('select count(*) from zanzibar_node_v2')
    writer('sy', 'w1')
    try:
        with core.one_state(s, 'sy') as why: print('one_state at RR after a commit: ok, why_not', why)
    except Exception as e: print('one_state at RR after a commit:', msg(e))
# through the post-commit check: engine at RR whose begin listener asks a query
RR2 = create_engine(dsn, isolation_level='REPEATABLE READ')
@event.listens_for(RR2, 'checkout')
def ask(d, r, p):
    c = d.cursor(); c.execute('select count(*) from zanzibar_store_v2'); c.close()
real = core.one_state
import contextlib
@contextlib.contextmanager
def slow(session, sid):
    writer('sy', 'w%f' % time.time())
    with real(session, sid) as y: yield y
core.one_state = slow
try:
    with invariants._read_one_state(RR2, 'sy') as f: print('_read_one_state, RR engine with a begin query, commit in between: ok')
except Exception as e: print('_read_one_state, RR engine with a begin query, commit in between:', msg(e))
core.one_state = real
# bare lookup at RR under commits
with Session(RR) as s:
    w, _ = open_graph_index(s, 'sy'); n = [0]
    @event.listens_for(RR, 'before_cursor_execute')
    def st_(*a):
        n[0] += 1
        if 1 < n[0] < 40: writer('sy', f'k{n[0]}')
    try: w.lookup_reverse('view', 'doc', 'd'); print('bare lookup_reverse at RR, commit before each statement: ok,', n[0], 'statements')
    except Exception as e: print('bare lookup at RR:', msg(e))
    event.remove(RR, 'before_cursor_execute', st_)
# RR bare writer
with Session(RR) as s:
    w, _ = open_graph_index(s, 'sy'); writer('sy', 'x1')
    try: edge(w, 'x2'); cascade_mark.clear(s, 'sy'); s.commit(); print('bare write at RR after a commit: ACCEPTED on a stale snapshot')
    except Exception as e: print('bare write at RR after a commit:', msg(e))

# 2c two transactions; each holds something then locks
def duel(name, first):
    out = []; bar = threading.Barrier(2)
    def run(i):
        with Session(E) as s:
            try:
                s.connection().exec_driver_sql("set lock_timeout='4s'")
                first(s, i); bar.wait(5)
                time.sleep(.05 * i)
                w, _ = open_graph_index(s, 'sy'); edge(w, f'dl{i}{time.time()}'); cascade_mark.clear(s, 'sy'); s.commit(); out.append('ok')
            except Exception as e: s.rollback(); out.append(msg(e))
    ts = [threading.Thread(target=run, args=(i,)) for i in (0, 1)]
    [t.start() for t in ts]; [t.join(12) for t in ts]
    print('duel', name, out)
def child(s, i):
    s.add(Node(store_id='sy', predicate='...', type='zz', name=f'n{i}{time.time()}')); s.flush()
duel('both inserted a child row first (KEY SHARE)', child)
duel('both FOR SHARE first (hold_one_state)', lambda s, i: core.hold_one_state(s, 'sy'))
duel('one FOR SHARE, one child row', lambda s, i: child(s, 1) if i else core.hold_one_state(s, 'sy'))
duel('one holds FOR SHARE, other nothing', lambda s, i: None if i else core.hold_one_state(s, 'sy'))
duel('one_state then write', lambda s, i: core.one_state(s, 'sy').__enter__() and None)
# 2b what goes past an open writer now
def beside(name, act):
    A = Session(E); w, _ = open_graph_index(A, 'sy'); edge(w, 'b' + str(time.time())); out = []
    def run():
        with Session(E) as s:
            s.connection().exec_driver_sql("set lock_timeout='1s'")
            try: act(s); s.commit(); out.append('goes past the open writer')
            except Exception as e: s.rollback(); out.append('waits (' + msg(e) + ')')
    t = threading.Thread(target=run); t.start(); t.join(8); cascade_mark.clear(A, 'sy'); A.commit(); A.close()
    print('beside', name, out)
beside('plain Node insert', lambda s: child(s, 9))
beside('IndexStore delete', lambda s: s.connection().exec_driver_sql("delete from zanzibar_store_v2 where id='sy'"))
beside('FOR SHARE', lambda s: s.connection().exec_driver_sql("select 1 from zanzibar_store_v2 where id='sy' for share"))
beside('FOR KEY SHARE', lambda s: s.connection().exec_driver_sql("select 1 from zanzibar_store_v2 where id='sy' for key share"))
beside('PairSets.lock', lambda s: __import__('zanzibar.graphindex.pairsets', fromlist=['x']).PairSets(s, 'sy').lock())
# bulk_build beside a writer, same names
with Session(E) as s:
    ensure_schema(s, 'c', *load_schema(s, 'sy')); open_graph_index(s, 'c'); s.commit()
A = Session(E); wa, _ = open_graph_index(A, 'c'); edge(wa, 'a'); out = []
def run():
    with Session(E) as s:
        s.connection().exec_driver_sql("set lock_timeout='1500ms'")
        w, rules = open_graph_index(s, 'c')
        try: bulk_build(s, 'sy', 'c', rules, w.schema_info); s.commit(); out.append('built beside the open write')
        except Exception as e: out.append(msg(e)); s.rollback()
t = threading.Thread(target=run); t.start(); t.join(10)
try: cascade_mark.clear(A, 'c'); A.commit(); out.append('writer committed')
except Exception as e: out.append('writer: ' + msg(e)); A.rollback()
print('direct bulk_build beside an open writer, same names:', out)
# privileges: a role with UPDATE on description only
with E.begin() as c:
    c.exec_driver_sql("drop owned by if exists narrow") if False else None
