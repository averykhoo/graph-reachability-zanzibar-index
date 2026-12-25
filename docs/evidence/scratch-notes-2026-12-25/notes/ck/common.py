import os, random, sys, tempfile, warnings
warnings.simplefilter('ignore')
from sqlalchemy import event, select, func, text, create_engine
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view
from zanzibar.store import Store, build_index, save_schema
from zanzibar.store.models import TupleLog
from zanzibar.setengine.models import RelationTuple
from zanzibar.bitmapengine import BmStore, BmEntity, BmObj, BmSubj, BitmapView
import zanzibar
from tests.oracle import Oracle, OracleTuple
LOG,TUP,VIEW=TupleLog.__table__,RelationTuple.__table__,BmStore.__table__
PG='postgresql+psycopg2://postgres@127.0.0.1:55617/'+os.environ.get('CKDB','ck')
COL=('subject_predicate','subject_type','subject_name','relation','object_type','object_name')
def engine(kind, pool=None, fresh=True, path=None, timeout=5):
    kw={'poolclass':pool} if pool else {}
    if kind=='pg':
        e=create_engine(PG, isolation_level='READ COMMITTED', connect_args={'options':'-c lock_timeout=20000'}, **kw)
        if fresh:
            with e.begin() as c: c.exec_driver_sql('drop schema public cascade; create schema public')
    else:
        path=path or tempfile.mktemp(suffix='.db', dir=os.environ.get('CKTMP','/tmp/claude-0/s/625499367457/scratchpad/notes/ck'))
        mode='DELETE' if kind=='lite-del' else 'WAL'
        e=create_engine('sqlite:///'+path, connect_args={'timeout':timeout,'check_same_thread':False}, **kw)
        @event.listens_for(e,'connect')
        def c(raw,_):
            raw.execute('PRAGMA journal_mode='+mode); raw.execute('PRAGMA synchronous=OFF')
            if kind=='lite-begin': raw.isolation_level=None
        if kind=='lite-begin':
            @event.listens_for(e,'begin')
            def b(conn): conn.exec_driver_sql('BEGIN')
        e.path=path
    if fresh: SQLModel.metadata.create_all(e)
    return e
RESTR=['[user]','[user, group#member]','[user, user:*]','[user, user:*, group#member]']
def schema(r):
    a=r.choice
    def ex(d=0):
        leaf=[a(['ed','own','ban']), 'can from parent','own from parent']
        x=a(leaf+[None]*3) if d<2 else a(leaf)
        if x: return x
        op=a(['or','and','but not'])
        return f'({ex(d+1)} {op} {ex(d+1)})'
    def strip(s): return s[1:-1] if s[0]=='(' else s
    f=lambda: strip(f'({a(["ed","own"])} {a(["or","but not","and"])} {ex(1)})')
    # negated recursion is refused by parser: retry by caller
    return f'''
type user
type group
  relations
    define member: {a(["[user, group#member]","[user, user:*, group#member]"])}
type doc
  relations
    define parent: [doc]
    define ban: {a(RESTR)}
    define own: {a(RESTR)}
    define ed: {a(RESTR)} or own
    define can: {f()}
    define see: {strip(ex(0)) if False else 'can but not ban'}
'''
def good_schema(r):
    from zanzibar.bitmapengine import BitmapSchema
    while True:
        s=schema(r)
        try: BitmapSchema(s); Oracle(s,[]); return s
        except Exception: pass
U=['u0','u1','u2']; G=['g0','g1','g2']; D=['d0','d1','d2','d3']
def rtuple(r):
    k=r.random()
    if k<.3: 
        s=r.choice([('...','user',r.choice(U)),('member','group',r.choice(G)),('...','user',r.choice(U+['*']))])
        return s+('member','group',r.choice(G))
    if k<.45: return ('...','doc',r.choice(D),'parent','doc',r.choice(D))
    s=r.choice([('...','user',r.choice(U)),('...','user',r.choice(U+['*'])),('member','group',r.choice(G))])
    return s+(r.choice(['ban','own','ed']),'doc',r.choice(D))
SUBJ=[('...','user',u) for u in U+['ghost','*']]+[('member','group',g) for g in G]
GRID=[s+(rel,'doc',d) for s in SUBJ for rel in ('can','see','ed') for d in D]+[s+('member','group',g) for s in SUBJ for g in G]
_c={}
def truth(sch,tuples,grid=GRID):
    k=(sch,frozenset(tuples),len(grid))
    if k not in _c:
        if len(_c)>4000: _c.clear()
        o=Oracle(sch,[OracleTuple(*t) for t in tuples]); _c[k]=[bool(o.check(*q)) for q in grid]
    return _c[k]
def state(e,sid):
    with Session(e) as s:
        t=frozenset(tuple(x) for x in s.execute(select(*[TUP.c[c] for c in COL]).where(TUP.c.store_id==sid)))
        rows=s.execute(select(LOG.c.id,LOG.c.op,*[LOG.c[c] for c in COL]).where(LOG.c.store_id==sid).order_by(LOG.c.id)).all()
        w=s.execute(select(VIEW.c.watermark).where(VIEW.c.store_id==sid)).scalar()
    rep=set()
    for x in rows:
        q=tuple(x[2:])
        if x[1]=='ADD': assert q not in rep; rep.add(q)
        else: assert q in rep; rep.discard(q)
    assert rep==t, ('log and tuples differ',rep^t)
    return t,(rows[-1][0] if rows else 0),w
def surfaces(b, sch, tuples, r, kw={}):
    """every surface against the oracle; count of facts"""
    want=truth(sch,tuples); W=dict(zip(GRID,want))
    got=b.check_many(GRID,**kw); assert got==want, [(q,g) for q,g,w in zip(GRID,got,want) if g!=w][:3]
    q=r.choice(GRID); assert b.check(*q,**kw)==W[q]
    s=r.choice(SUBJ[:4]+SUBJ[5:]); L=b.lookup(*s,**kw); keys=b.result_keys(L); ex=b.excluded_keys(L)
    n=len(GRID)+1
    for g in GRID:
        if g[:3]==s:
            k=(g[4],g[5],g[3]); assert (k in keys or ((g[4],g[3]) in L.markers and k not in ex))==W[g],('lookup',g); n+=1
    o=r.choice(GRID)[3:]
    R=b.lookup_reverse(*o,**kw); keys=b.result_keys(R); ex=b.excluded_keys(R); E=b.expand(*o,**kw)
    assert (E.keys,E.excluded_keys)==(keys,ex) and set(E.markers)==set(R.markers)
    for g in GRID:
        if g[3:]==o and g[2]!='*':
            k=(g[1],g[2],g[0]); assert (k in keys or ((g[1],g[0]) in R.markers and k not in ex))==W[g],('rev',g); n+=2
    return n
