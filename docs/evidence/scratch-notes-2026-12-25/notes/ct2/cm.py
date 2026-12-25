import os, random, sys, time, warnings, collections, itertools
warnings.simplefilter('ignore')
from sqlalchemy import event, select, func, create_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.exc import DBAPIError
from sqlmodel import Session, SQLModel
import zanzibar
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view
from zanzibar.store import Store, TupleSource, build_index, save_schema
from zanzibar.store.models import TupleLog, IndexCursor
from zanzibar.setengine.models import RelationTuple
from zanzibar.setengine import ALL_SETOPS
from zanzibar.bitmapengine import BmStore, BmEntity, BmObj, BmSubj
from tests.oracle import Oracle, OracleTuple
L,T,V=TupleLog.__table__,RelationTuple.__table__,BmStore.__table__
C=('subject_predicate','subject_type','subject_name','relation','object_type','object_name')
HERE=os.path.dirname(os.path.abspath(__file__))
def eng(url, wal=True, fresh=False, tmo=8, **kw):
    if url.startswith('pg'):
        e=create_engine('postgresql+psycopg2://postgres@127.0.0.1:55617/'+url[3:],isolation_level='READ COMMITTED',connect_args={'options':'-c lock_timeout=25000'},**kw)
        if fresh:
            with e.begin() as c: c.exec_driver_sql('drop schema public cascade; create schema public')
    else:
        if fresh:
            for x in ('','-wal','-shm','-journal'):
                if os.path.exists(url+x): os.remove(url+x)
        e=create_engine('sqlite:///'+url,connect_args={'timeout':tmo,'check_same_thread':False},**kw)
        @event.listens_for(e,'connect')
        def c(raw,_):
            raw.execute('PRAGMA journal_mode='+('WAL' if wal else 'DELETE')); raw.execute('PRAGMA synchronous=OFF')
    if fresh: SQLModel.metadata.create_all(e)
    return e
# schemas of my own: exclusion through groups, parent chain, wildcard, intersection
S1='''type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define parent: [folder]
    define blocked: [user, group#member]
    define viewer: [user, user:*, group#member] or viewer from parent
    define ok: viewer but not blocked
type doc
  relations
    define parent: [folder]
    define banned: [user, group#member] or blocked from parent
    define own: [user]
    define viewer: [user, user:*, group#member] or own or viewer from parent
    define can: viewer but not banned
    define both: viewer and own
'''
S2='''type user
type team
  relations
    define member: [user, user:*, team#member] or lead
    define lead: [user]
type doc
  relations
    define parent: [doc]
    define ban: [user, user:*, team#member]
    define ed: [user, team#member] or ed from parent
    define can: ed but not ban
    define see: (can or can from parent) and ed
'''
U=['u%d'%i for i in range(4)]
def rt(r,s):
    a=r.choice; u=('...','user',a(U)); st=('...','user','*')
    if s is S1:
        g=('member','group',a('gh')); d=('doc',a('de')); f=('folder',a('xyz'))
        return a([u+('member','group',a('gh')),g+('member','group',a('gh')),('...','folder',a('xyz'),'parent')+f,('...','folder',a('xyz'),'parent')+d,
          a([u,u,g])+('blocked',)+f,a([u,g,st])+('viewer',)+f,a([u,g])+('banned',)+d,u+('own',)+d,a([u,g,st])+('viewer',)+d])
    g=('member','team',a('gh')); d=('doc',a('abc'))
    return a([a([u,st,g])+('member','team',a('gh')),u+('lead','team',a('gh')),('...','doc',a('abc'),'parent')+d,a([u,st,g])+('ban',)+d,a([u,g])+('ed',)+d,a([u,g])+('ed',)+d])
def grid(s):
    if s is S1:
        subj=[('...','user',u) for u in U+['nobody']]+[('member','group',g) for g in 'gh']
        obj=[('ok','folder',f) for f in 'xyz']+[(x,'doc',d) for x in ('can','both') for d in 'de']+[('member','group',g) for g in 'gh']
    else:
        subj=[('...','user',u) for u in U+['nobody']]+[('member','team',g) for g in 'gh']
        obj=[(x,'doc',d) for x in ('can','see') for d in 'abc']+[('member','team',g) for g in 'gh']
    return [a+b for a in subj for b in obj]
GR={S1:grid(S1),S2:grid(S2)}
_m={}
def truth(s,tup):
    k=(s,frozenset(tup))
    if k not in _m:
        if len(_m)>20000:_m.clear()
        o=Oracle(s,[OracleTuple(*t) for t in tup]); _m[k]=tuple(bool(o.check(*q)) for q in GR[s])
    return _m[k]
def logof(e,sid):
    with Session(e) as x: return [(r[0],r[1],tuple(r[2:])) for r in x.execute(select(L.c.id,L.c.op,*[L.c[c] for c in C]).where(L.c.store_id==sid).order_by(L.c.id))]
def stored(e,sid):
    with Session(e) as x: return frozenset(tuple(r) for r in x.execute(select(*[T.c[c] for c in C]).where(T.c.store_id==sid)))
def replay(log):
    st=[(0,frozenset())]; cur=frozenset()
    for i,op,t in log:
        if op=='ADD': assert t not in cur,('dup add',i,t); cur=cur|{t}
        else: assert t in cur,('ghost remove',i,t); cur=cur-{t}
        st.append((i,cur))
    return st
def wm(e,sid):
    with Session(e) as x:
        r=x.execute(select(V.c.watermark,V.c.stalled_after).where(V.c.store_id==sid)).first(); return tuple(r) if r else None
def members(s,K,M,X,q0,rev):
    """answers to the grid part for one subject or one object, from a three-part result"""
    out={}
    for g in GR[s]:
        if rev and g[3:]==q0: k,m=(g[1],g[2],g[0]),(g[1],g[0])
        elif not rev and g[:3]==q0: k,m=(g[4],g[5],g[3]),(g[4],g[3])
        else: continue
        out[g]=k in K or (m in M and k not in X)
    return out
def full(b,s,tup,r,**kw):
    want=dict(zip(GR[s],truth(s,tup))); got=b.check_many(GR[s],**kw)
    assert got==list(want.values()),[(q,g) for q,g in zip(GR[s],got) if want[q]!=g][:3]
    n=len(got); q=r.choice(GR[s]); assert b.check(*q,**kw)==want[q]
    l=b.lookup(*q[:3],**kw); a=members(s,b.result_keys(l),l.markers,b.excluded_keys(l),q[:3],False)
    v=b.lookup_reverse(*q[3:],**kw); c=members(s,b.result_keys(v),v.markers,b.excluded_keys(v),q[3:],True)
    x=b.expand(*q[3:],**kw); d=members(s,x.keys,x.markers,x.excluded_keys,q[3:],True)
    for p in (a,c,d):
        for g,z in p.items(): assert z==want[g],(g,z); n+=1
    return n+1
