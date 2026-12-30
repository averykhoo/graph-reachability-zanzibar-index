"""directed probes: each prints stale allow / refused / ok. Works on base and new."""
import sys, warnings; warnings.simplefilter('ignore')
from sqlalchemy import event, text
from sqlmodel import Session, SQLModel, create_engine
import zanzibar.store
from zanzibar._interrupt import InterruptedWrite
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex, unheard as uh, overlay
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.schema import parse_openfga_schema
import tempfile
NEW = True
T='''model
  schema 1.1
type user
type page
  relations
    define no: [user]
    define g: [user]
    define view: g but not no
'''
rs = parse_openfga_schema(T)
from zanzibar.schema import Entity, RelationalTriple
def eng():
    e = create_engine('sqlite:///' + tempfile.mkdtemp(dir='/dev/shm', prefix='pr-') + '/x.db')
    def conn(c, _): c.isolation_level = None
    event.listen(e, 'connect', conn); event.listen(e, 'begin', lambda c: c.exec_driver_sql('BEGIN')); SQLModel.metadata.create_all(e); return e
def mk(s, sid='s', make=False):
    if make: s.add(IndexStore(id=sid)); s.commit()
    w = WildcardIndex(ReachabilityIndex(s, store_id=sid), rs.schema_info); return w, DeltaProcessor(w, rs.compiled)
def put(ix, u, rel, page='p'):
    for d in rs.apply(RelationalTriple(Entity('user', u), rel, Entity('page', page), Ellipsis)):
        f = ix.add_tuple if isinstance(ix, WildcardIndex) else ix.add_edge
        f('...', 'user', u, d.relation, 'page', page)
def base(e):
    s = Session(e); w, p = mk(s, make=True); put(w, 'a', 'g'); p.run_cascade(0); s.commit(); assert w.check('...', 'user', 'a', 'view', 'page', 'p'); s.rollback(); return s, w, p
def view(e, u='a', pg='p'):
    with Session(e) as s: return WildcardIndex(ReachabilityIndex(s, store_id='s'), rs.schema_info).check('...', 'user', u, 'view', 'page', pg)
def probe(f):
    e = eng(); s, w, p = base(e); wm = outbox_watermark(s, 's'); s.rollback()
    try: r = f(e, s, w, p, wm); 
    except Exception as x: r = f'raised {type(x).__name__}: {str(x)[:110]}'; s.rollback()
    s.close(); print(f'{f.__name__:46s} ban a: view(a)={view(e)}  {r or ""}')
@probe
def bare_index_commit_then_cascade_next_txn(e, s, w, p, wm):
    put(ReachabilityIndex(s, store_id='s'), 'a', 'no'); s.commit(); p.run_cascade(wm); s.commit()
@probe
def bare_index_commit_then_backfill(e, s, w, p, wm):
    put(ReachabilityIndex(s, store_id='s'), 'a', 'no'); s.commit(); p.backfill(); s.commit()
@probe
def bare_index_commit_then_later_write_same_page(e, s, w, p, wm):
    put(ReachabilityIndex(s, store_id='s'), 'a', 'no'); s.commit(); put(w, 'b', 'g'); p.run_cascade(wm); s.commit()
@probe
def cascade_on_other_session(e, s, w, p, wm):
    put(ReachabilityIndex(s, store_id='s'), 'a', 'no'); s.commit()
    with Session(e) as t: mk(t)[1].run_cascade(wm); t.commit()
@probe
def two_sessions_one_connection(e, s, w, p, wm):
    s.close()
    with e.connect() as c:
        with c.begin():
            a = Session(c, join_transaction_mode='rollback_only'); b = Session(c, join_transaction_mode='rollback_only')
            put(ReachabilityIndex(a, store_id='s'), 'a', 'no'); a.commit(); mk(b)[1].run_cascade(wm); b.commit()
@probe
def two_sessions_one_connection_facade(e, s, w, p, wm):
    s.close()
    with e.connect() as c:
        with c.begin():
            a = Session(c); b = Session(c)
            put(mk(a)[0], 'a', 'no'); a.flush(); mk(b)[1].run_cascade(wm); b.commit(); a.commit()
@probe
def raw_connection_savepoint_cascade_rolled_back(e, s, w, p, wm):
    put(w, 'a', 'no'); sp = s.connection().begin_nested(); p.run_cascade(wm); sp.rollback(); s.expire_all(); p.run_cascade(wm); s.commit()
@probe
def sql_text_savepoint_cascade_rolled_back(e, s, w, p, wm):
    put(w, 'a', 'no'); s.execute(text('SAVEPOINT q')); p.run_cascade(wm); s.execute(text('ROLLBACK TO q')); s.expire_all(); p.run_cascade(wm); s.commit()
@probe
def write_through_facade_of_a_plain_schema(e, s, w, p, wm):
    from zanzibar.schema import SchemaInfo
    pl = WildcardIndex(ReachabilityIndex(s, store_id='s'), parse_openfga_schema(T.replace('g but not no', '[user]')).schema_info)
    put(pl, 'a', 'no'); p.run_cascade(wm); s.commit()
@probe
def write_before_the_processor_exists(e, s, w, p, wm):
    w2 = WildcardIndex(ReachabilityIndex(s, store_id='s'), rs.schema_info); put(w2, 'a', 'no'); DeltaProcessor(w2, rs.compiled).run_cascade(); s.commit()
@probe
def expunge_and_new_handles(e, s, w, p, wm):
    put(w, 'a', 'no'); s.expunge_all(); mk(s)[1].run_cascade(); s.commit()
@probe
def info_cleared_by_app(e, s, w, p, wm):
    put(w, 'a', 'no'); s.commit
    p.run_cascade(); s.commit()
@probe
def waived(e, s, w, p, wm):
    from zanzibar.graphindex.cascade_mark import _cascade_check_waived
    with _cascade_check_waived(s, 's'): put(w, 'a', 'no'); s.commit()
    p.run_cascade(wm); s.commit()
@probe
def conn_commit_then_cascade(e, s, w, p, wm):
    put(w, 'a', 'no'); s.connection().commit(); p.run_cascade(wm); s.commit()
@probe
def conn_commit_close_then_cascade(e, s, w, p, wm):
    put(w, 'a', 'no'); s.connection().commit(); s.close(); p.run_cascade(wm); s.commit()
