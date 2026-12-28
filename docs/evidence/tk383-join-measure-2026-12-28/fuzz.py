# referee for the depth-level solve: random worlds with recursion, groups, stars, `but not`, data cycles.
# After every write: the oracle on every (user, view|edit, page), and the stored rows equal those of the shipped road.
import sys, random, collections
sys.argv+=[]
import t383plugin as T, chunked
from zanzibar.graphindex import processor as P
NEW=(T.solve, T.park)
import importlib
from sqlmodel import Session, SQLModel, create_engine
from zanzibar.graphindex.invariants import snapshot_rows
from zanzibar.store import Store, TupleSource, build_index, save_schema
from tests.oracle import Oracle, OracleTuple
P_=P.DeltaProcessor
OLD=(T.OLD_SOLVE, T.OLD_PARK)
SCHEMA='''
type user
type group
  relations
    define member: [user, group#member]
type page
  relations
    define parent: [page]
    define entry: [user, user:*, group#member]
    define ok: [user, user:*, group#member]
    define banned: [user, group#member]
    define editor: [user, group#member]
    define view: ((entry or view from parent) and ok) but not banned
    define edit: view and editor
'''
def use(pair): P_._solve_scc, P_._park_scc_keys = pair
def mk():
    e=create_engine('sqlite:///:memory:'); SQLModel.metadata.create_all(e); s=Session(e)
    save_schema(s,'s',SCHEMA,frozenset()); s.commit(); build_index(s,'s'); return s, Store(s,'s')
U=['u0','u1','u2','u3']; G=['g0','g1','g2']; PG=['p%d'%i for i in range(7)]
def rand(r):
    k=r.random()
    if k<.2: return ('...','user',r.choice(U),'member','group',r.choice(G))
    if k<.25: return ('member','group',r.choice(G),'member','group',r.choice(G))
    if k<.55:
        a,b=r.sample(PG,2)
        if r.random()<.8: a,b=sorted([a,b])
        return ('...','page',a,'parent','page',b)
    rel=r.choice(['entry','ok','ok','banned','editor'])
    s=r.choice([('...','user',r.choice(U)),('member','group',r.choice(G)),('member','group',r.choice(G))]+([('...','user','*')] if rel in('entry','ok') else []))
    return (*s,rel,'page',r.choice(PG))
tot=collections.Counter()
for seed in range(int(sys.argv[1]),int(sys.argv[2])):
    r=random.Random(seed)
    use(OLD); a,sa=mk(); use(NEW); b,sb=mk(); have=[]
    seedw=[('...','user','*','ok','page',p) for p in PG if r.random()<.8]+[('...','page',PG[i],'parent','page',PG[i+1]) for i in range(len(PG)-1) if r.random()<.6]+[('member','group','g0','entry','page',PG[0]),('member','group','g1','editor','page',PG[2])]
    for step in range(90):
        if step<len(seedw): raw=seedw[step]; op='add'
        elif have and r.random()<.35: op,raw='remove',r.choice(have)
        else:
            raw=rand(r)
            if raw in have: continue
            op='add'
        res=[]
        for pair,store,mapping,hr in ((OLD,sa,chunked.md0,chunked.HEAR0),(NEW,sb,chunked.md,chunked.hear)):
            use(pair); P_._map_deltas_to_keys=mapping; chunked.O.Overlay.hear=hr
            try: getattr(store,op+'_tuple')(*raw); res.append('ok')
            except Exception as ex: res.append(type(ex).__name__); store.session.rollback()
        assert res[0]==res[1],(seed,step,op,raw,res)
        if res[0]!='ok': tot['refused']+=1; continue
        (have.append if op=='add' else have.remove)(raw); tot['writes']+=1
        o=Oracle(SCHEMA,[OracleTuple(*t) for t in have])
        for u in U:
            for rel in ('view','edit'):
                for p in PG:
                    want=o.check('...','user',u,rel,'page',p)
                    got=sb.check('...','user',u,rel,'page',p)
                    assert got==want,(seed,step,op,raw,u,rel,p,got,want,have)
                    tot['allow' if want else 'deny']+=1
        x,y=snapshot_rows(a,'s'),snapshot_rows(b,'s')
        assert x==y,('rows differ',seed,step,op,raw,have)
print(dict(tot),'solve counters',dict(T.C),'chunk',chunked.CHUNK,'sab',chunked.SAB)
