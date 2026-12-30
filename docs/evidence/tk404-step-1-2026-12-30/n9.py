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
import sys
@probe
def second_store_rolled_back(e,s,w,p,wm):
    w2,p2=mk(s,'t',make=True); put(w2,'a','g'); p2.run_cascade(); s.commit()
    put(w2,'a','no'); put(w,'a','no'); sp=s.begin_nested(); p.run_cascade(); p2.run_cascade(); sp.rollback(); p.run_cascade(); p2.run_cascade(); s.commit()
    return 'store t: %s' % w2.check('...','user','a','view','page','p')
class C(Exception): pass
for at in range(1,40):
    e=eng(); s,w,p=base(e); put(w,'a','no'); sp=s.begin_nested(); n=[0]
    def tr(f,ev,a):
        if f.f_code.co_name not in ('drain','chunks','hear','_keys_heard'): return None
        if ev=='line':
            n[0]+=1
            if n[0]==at: sys.settrace(None); raise C
        return tr
    sys.settrace(tr); x='uncut'
    try: p.run_cascade()
    except C: x='cut'
    sys.settrace(None)
    try: sp.commit(); p.run_cascade(); s.commit(); y='committed'
    except Exception as q: s.rollback(); y=type(q).__name__
    v=view(e); R=globals().setdefault('R',__import__('collections').Counter()); R[(x,y,'STALE' if y=='committed' and v else 'ok')]+=1; s.close()
print(dict(R))
