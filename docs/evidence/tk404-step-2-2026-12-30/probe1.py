"""merge / bulk_build / raw savepoint / dirty ORM / shared connection / stale ORM / two stores / missing row.
argv: sqlite path or pg dsn"""
import sys, warnings, threading, time
warnings.filterwarnings('ignore')
from sqlalchemy import create_engine, event, text
from sqlmodel import Session, SQLModel, select
import zanzibar.store.models, zanzibar.bitmapengine.models, zanzibar.setengine.models
from zanzibar.graphindex import ReachabilityIndex, cascade_mark
from zanzibar.graphindex.models import IndexStore, Node
from zanzibar.graphindex.wildcard import WildcardIndex
from zanzibar.store import Store, open_graph_index
from zanzibar.graphindex import core
dsn = sys.argv[1]
HAS = hasattr(IndexStore, 'change_seq')
lite = dsn.startswith('sqlite')
E = create_engine(dsn)
if lite:
    import os
    p = E.url.database
    for x in ('', '-wal', '-shm'):
        if os.path.exists(p+x): os.remove(p+x)
    @event.listens_for(E, 'connect')
    def _c(d, r): d.execute('pragma journal_mode=wal')
else:
    with E.begin() as c:
        c.exec_driver_sql('drop schema public cascade'); c.exec_driver_sql('create schema public')
SQLModel.metadata.create_all(E)
R = create_engine(dsn)
def pos(w):
    p = w._position(); w.idx.session.rollback(); return p[0]
SCHEMA = '''
type user
type doc
  relations
    define banned: [user]
    define viewer: [user, user:*]
    define view: viewer but not banned
'''
def seed(sid):
    with Session(E) as s:
        st = Store(s, sid, schema=SCHEMA)
        st.add_tuple('user:*', 'viewer', 'doc:d'); s.commit()
def edge(w, op, name, rel='banned', log=False):
    getattr(w, op+'_tuple')('...', 'user', name, rel, 'doc', 'd')
def case(name, sid, fn, committed=None):
    """fn commits a change with an edge; position must differ."""
    seed(sid)
    r = Session(R); w, _ = open_graph_index(r, sid); r.commit()
    fn(sid, 'prep')
    a = pos(w)
    try: fn(sid, 'go'); err = ''
    except Exception as e: err = f' RAISED {type(e).__name__}: {str(e)[:150]}'
    b = pos(w)
    print(f'{name:48s} {a} -> {b}  {"MOVED" if a != b else "*** NOT MOVED"}{err}'); r.close()

def merge_then_write(sid, ph):
    with Session(E) as s:
        s.merge(IndexStore(id=sid)); w, _ = open_graph_index(s, sid)
        edge(w, 'add', ph); cascade_mark.clear(s, sid); s.commit()
case('merge(IndexStore) then a write, each transaction', 'm1', merge_then_write)
def write_then_merge(sid, ph):
    with Session(E) as s:
        w, _ = open_graph_index(s, sid); edge(w, 'add', ph); cascade_mark.clear(s, sid)
        s.merge(IndexStore(id=sid)); s.commit()
case('write then merge, each transaction', 'm2', write_then_merge)
def dirty(sid, ph):
    with Session(E) as s:
        o = s.get(IndexStore, sid); o.description = 'x' + ph
        w, _ = open_graph_index(s, sid); edge(w, 'add', ph); cascade_mark.clear(s, sid)
        o.description += 'y'; s.commit()
case('dirty ORM row (description only)', 'm3', dirty)
def rawsp(sid, ph):
    if ph == 'prep': return
    with Session(E) as s:
        w, _ = open_graph_index(s, sid)
        s.connection().exec_driver_sql('SAVEPOINT x'); edge(w, 'add', 'a1')
        s.connection().exec_driver_sql('ROLLBACK TO SAVEPOINT x')
        s.expire_all()
        edge(w, 'add', 'b1'); cascade_mark.clear(s, sid); s.commit()
case('raw SAVEPOINT rolled back round the first write', 'm4', rawsp)
def rawsp2(sid, ph):
    if ph == 'prep': return
    with Session(E) as s:
        w, _ = open_graph_index(s, sid); edge(w, 'add', 'a1')
        s.connection().exec_driver_sql('SAVEPOINT x'); edge(w, 'add', 'a2')
        s.connection().exec_driver_sql('ROLLBACK TO SAVEPOINT x'); s.expire_all()
        edge(w, 'add', 'b1'); cascade_mark.clear(s, sid); s.commit()
case('raw SAVEPOINT after an earlier write', 'm5', rawsp2)
def orm_sp(sid, ph):
    if ph == 'prep': return
    with Session(E) as s:
        w, _ = open_graph_index(s, sid)
        a = s.begin_nested(); b = s.begin_nested(); edge(w, 'add', 'a1'); b.rollback()
        edge(w, 'add', 'a2'); a.rollback()
        c = s.begin_nested(); d = s.begin_nested(); edge(w, 'add', 'b1'); d.commit(); c.commit()
        cascade_mark.clear(s, sid); s.commit()
case('nested begin_nested rolled back, then released', 'm6', orm_sp)
def orm_sp2(sid, ph):
    if ph == 'prep': return
    with Session(E) as s:
        w, _ = open_graph_index(s, sid)
        a = s.begin_nested(); b = s.begin_nested(); edge(w, 'add', 'b1'); b.commit(); edge(w,'add','b2'); a.rollback()
        edge(w, 'add', 'b3'); cascade_mark.clear(s, sid); s.commit()
case('inner released, outer rolled back, then a write', 'm7', orm_sp2)
def two(sid, ph):
    if ph == 'prep': return
    with Session(E) as s:
        w, _ = open_graph_index(s, sid); w2, _ = open_graph_index(s, 'm1')
        edge(w2, 'add', 'q'); edge(w, 'add', 'b1'); edge(w2, 'add', 'q2')
        cascade_mark.clear(s, sid); cascade_mark.clear(s, 'm1'); s.commit()
case('two stores in one session', 'm8', two)
def stale(sid, ph):
    if ph == 'prep': return
    with Session(E, expire_on_commit=False) as s:
        o = s.get(IndexStore, sid)
        w, _ = open_graph_index(s, sid)
        for n in ('b1', 'b2'):
            edge(w, 'add', n); cascade_mark.clear(s, sid); s.commit()
        if HAS: print('   stale ORM change_seq', o.change_seq, 'then description edit'); 
        o.description = 'z'; s.add(o); s.commit()
case('stale ORM object then description edit', 'm9', stale)

# bulk_build
from zanzibar.graphindex.bulk_build import bulk_build
from zanzibar.store.schema_io import ensure_schema, load_schema
def marks(s): s.connection().exec_driver_sql('delete from zanzibar_delta_outbox_v2')
for off in (False, True):
    sid = f'b{off}'; seed(sid + 'src')
    with Session(E) as s:
        ensure_schema(s, sid, *load_schema(s, sid + 'src')); w, rules = open_graph_index(s, sid); s.commit()
    r = Session(R); wr, _ = open_graph_index(r, sid); r.commit(); a = pos(wr)
    with Session(E) as s:
        w, rules = open_graph_index(s, sid)
        bulk_build(s, sid + 'src', sid, rules, w.schema_info)
        if off: marks(s)
        s.commit()
    print(f'direct bulk_build, log {"off" if off else "on"}: {a} -> {pos(wr)}'); r.close()
if not lite:
    # does a direct bulk_build wait for a writer that holds the lock?
    seed('csrc')
    with Session(E) as s:
        ensure_schema(s, 'c', *load_schema(s, 'csrc')); open_graph_index(s, 'c'); s.commit()
    A = Session(E); wa, _ = open_graph_index(A, 'c'); edge(wa, 'add', 'z', 'viewer.0')
    out = []
    def run():
        with Session(E) as s:
            s.connection().exec_driver_sql("set lock_timeout='1500ms'")
            w, rules = open_graph_index(s, 'c')
            try: bulk_build(s, 'csrc', 'c', rules, w.schema_info); s.commit(); out.append('went through beside the open write')
            except Exception as e: out.append(type(e).__name__ + ' ' + str(e.orig).split('\n')[0]); s.rollback()
    t = threading.Thread(target=run); t.start(); t.join(10)
    try: cascade_mark.clear(A, 'c'); A.commit(); out.append('writer committed')
    except Exception as e: out.append('writer: ' + str(e)[:200]); A.rollback()
    with Session(E) as s:
        n = s.connection().exec_driver_sql("select type,name,predicate,wildcard,count(*) from zanzibar_node_v2 where store_id='c' group by 1,2,3,4 having count(*)>1").all()
    print('direct bulk_build beside an open writer:', out, 'duplicate nodes', n)
