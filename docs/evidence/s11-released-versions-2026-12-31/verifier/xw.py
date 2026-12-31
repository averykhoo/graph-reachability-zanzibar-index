import sys,random,warnings
warnings.simplefilter('ignore'); sys.dont_write_bytecode=True
REPO,DSN,CODE,*CMDS=sys.argv[1:]
if CODE!='installed': sys.path.insert(0,CODE)
import importlib.util
sp=importlib.util.spec_from_file_location('orc',REPO+'/tests/oracle.py'); O=importlib.util.module_from_spec(sp); sys.modules['orc']=O; sp.loader.exec_module(O)
import zanzibar, zanzibar.store as zs
from zanzibar.store.models import TupleLog
from zanzibar.setengine.models import RelationTuple
from zanzibar.store.schema_io import open_graph_index
from zanzibar.graphindex import Node
from sqlmodel import Session,SQLModel,create_engine,select
from sqlalchemy import text
assert (sys.prefix if CODE=='installed' else CODE) in zanzibar.__file__
print('--',zanzibar.__version__,zanzibar.__file__,CMDS)
E_=create_engine(DSN)
SCH='''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define parent: [folder]
    define viewer: [user, user:*, group#member, group:*#member] or viewer from parent
type doc
  relations
    define parent: [folder]
    define approved: [user, user:*]
    define blocked: [user, user:*, group#member]
    define viewer: [user, user:*, group#member] or viewer from parent
    define can_view: viewer but not blocked
    define can_sign: can_view and approved
    define can_leak: viewer but not can_sign
'''
U=[f'user:u{i}' for i in range(4)]; G=['group:g0','group:g1']; F=['folder:f0','folder:f1']; D=['doc:d0','doc:d1','doc:d2']
UNI=[(u,'member',g) for u in U for g in G]+[('group:g1#member','member','group:g0'),('folder:f0','parent','folder:f1')]
UNI+=[(s,'viewer',f) for s in U+['user:*','group:g0#member','group:*#member'] for f in F]
UNI+=[(f,'parent',d) for f in F for d in D]
UNI+=[(s,'approved',d) for s in U+['user:*'] for d in D]+[(s,'blocked',d) for s in U+['user:*','group:g0#member'] for d in D]
UNI+=[(s,'viewer',d) for s in U+['user:*','group:g1#member'] for d in D]
SUB=[('...','user',n) for n in ('u0','u1','u2','u3','ghost','*')]+[('member','group',n) for n in ('g0','g1','ghost','*')]+[('...','folder','f0')]
OBJ=[(t,n,r) for t,r in sorted(O.parse_schema_ast(SCH)) for n in {'group':['g0','g1','ghost'],'folder':['f0','f1','ghost'],'doc':['d0','d1','d2','ghost']}[t]]
def P(s):
    h,_,p=s.partition('#'); t,_,n=h.partition(':'); return p or '...',t,n
def orc(T): return O.Oracle(SCH,[O.t(*P(s),r,*P(o)[1:]) for s,r,o in T])
def want(T):
    r=orc(T); return [r.check(*s,ob[2],ob[0],ob[1]) for s in SUB for ob in OBJ]
def key(r): return (f'{r.subject_type}:{r.subject_name}'+('' if r.subject_predicate=='...' else '#'+r.subject_predicate),r.relation,f'{r.object_type}:{r.object_name}')
def stored(s,sid): return {key(r) for r in s.exec(select(RelationTuple).where(RelationTuple.store_id==sid)).all()}
def replay(s,sid,upto=None):
    T=set()
    for r in s.exec(select(TupleLog).where(TupleLog.store_id==sid).order_by(TupleLog.id)).all():
        if upto is not None and r.id>upto: break
        if str(r.op).lower().endswith('add'): assert key(r) not in T; T.add(key(r))
        else: assert key(r) in T; T.remove(key(r))
    return T
bad=0
def cmp(what,got,w):
    global bad
    n=sum(a!=b for a,b in zip(got,w,strict=True)); al=sum(a and not b for a,b in zip(got,w)); bad+=n>0
    print(f'   {"ok" if not n else "BAD"} {what}: {n} of {len(w)} differ, {al} stale/wrong ALLOW, {sum(w)} ALLOW expected')
QS=[(*s,ob[2],ob[0],ob[1]) for s in SUB for ob in OBJ]
def look(widx_or_store,s,index):
    x=widx_or_store
    def ks(r):
        if not index: return x.result_keys(r),x.excluded_keys(r)
        f=lambda ids:{(n.type,n.name,n.predicate) for n in s.exec(select(Node).where(Node.id.in_(list(ids)))).all()}
        return f(r.node_ids)|set(getattr(r,'implicit_keys',())),f(r.excluded_node_ids)|set(getattr(r,'implicit_excluded_keys',()))
    out=[]
    for sb in SUB:
        r=x.lookup(*sb); g,n=ks(r)
        out+=[(t,nm,rl) in g or ((t,rl,'all') in r.markers and (t,nm,rl) not in n) for t,nm,rl in OBJ]
    rev={}
    for ob in OBJ:
        r=x.lookup_reverse(ob[2],ob[0],ob[1]); g,n=ks(r)
        for p,t,nm in SUB: rev[(p,t,nm),ob]=(t,nm,p) in g or ((t,p,'any') in r.markers and (t,nm,p) not in n)
    return out,[rev[a,b] for a in SUB for b in OBJ]
def verify(sid,sync):
    with Session(E_) as s:
        T=stored(s,sid); R=replay(s,sid); global bad
        if T!=R: bad+=1
        print(f'  [{sid}] {len(T)} tuples; log replay equal: {T==R}')
        st=zs.Store(s,sid,sync=sync); lag=st.lag(); cur=s.exec(text(f"select applied_log_id from {type(st.cursor).__tablename__} where index_store_id='{sid}'")).scalar()
        w=want(T); at=want(replay(s,sid,cur)) if lag else w
        head=s.exec(text(f"select max(id) from zanzibar_tuple_log where store_id='{sid}'")).scalar()
        print(f'   cursor {cur}, lag {lag}, answers that move with the lag: {sum(a!=b for a,b in zip(w,at))}')
        wi,_=open_graph_index(s,sid)
        cmp('index check = oracle at the cursor',[wi.check(*q) for q in QS],at)
        if hasattr(wi,'check_many'): cmp('index check_many = at the cursor',wi.check_many(QS),at)
        a,b=look(wi,s,True); cmp('index lookup',a,at); cmp('index lookup_reverse',b,at)
        calls=[0]; real=st.source.check
        def c(*a,**k): calls[0]+=1; return real(*a,**k)
        st.source.check=c
        cmp('Store.check',[st.check(*q) for q in QS],w if sync else at); print('     set engine calls',calls[0])
        calls[0]=0; cmp('Store.check at_least=head',[st.check(*q,at_least=head) for q in QS],w); print('     set engine calls',calls[0])
        if hasattr(st,'check_many'):
            cmp('Store.check_many',st.check_many(QS),w if sync else at); cmp('Store.check_many at_least=head',st.check_many(QS,at_least=head),w)
        ex={ob:st.expand(ob[2],ob[0],ob[1]) for ob in OBJ}
        cmp('Store.expand',[(((t,n,p) in ex[ob]) if n!='*' else ((t,p) in ex[ob].markers and (t,'*',p) not in ex[ob].excluded_keys)) for p,t,n in SUB for ob in OBJ],w)
        if not lag:
            a,b=look(st,s,False); cmp('Store.lookup',a,w); cmp('Store.lookup_reverse',b,w)
        if CODE!='installed' and not lag:
            from zanzibar.graphindex.invariants import check_invariants,check_residue_hygiene
            check_invariants(s,sid,st.ruleset.schema_info); check_residue_hygiene(s,sid,st.ruleset.schema_info); print('   audit clean')
def writes(sid,sync,seed,n,part):
    rng=random.Random(f'{seed}'); 
    with Session(E_) as s:
        st=zs.Store(s,sid,sync=sync); T=stored(s,sid)
        for i in range(n):
            if T and rng.random()<.45: t=rng.choice(sorted(T)); st.remove_tuple(*t); T.discard(t)
            else:
                t=rng.choice([x for x in UNI if x not in T]); st.add_tuple(*t); T.add(t)
            if not sync and i==part: st.catch_up(batch=5)
        global bad
        if stored(s,sid)!=T: bad+=1; print('   BAD: stored tuples are not what was written')
        print(f'  [{sid}] {n} writes, lag {st.lag()}')
def toggle(sid,sync):
    """wildcard and but-not changes, one each way, on every doc"""
    with Session(E_) as s:
        st=zs.Store(s,sid,sync=sync); T=stored(s,sid)
        for t in [('user:*','viewer','doc:d0'),('user:u1','blocked','doc:d0'),('user:*','approved','doc:d0'),('user:*','blocked','doc:d1'),('user:u2','viewer','doc:d1'),('user:*','viewer','doc:d2'),('group:g0#member','blocked','doc:d2'),('group:*#member','viewer','folder:f0'),('user:*','viewer','folder:f1'),('user:u3','member','group:g1')]:
            (st.remove_tuple if t in T else st.add_tuple)(*t)
        print(f'  [{sid}] 10 wildcard / but-not toggles, lag {st.lag()}')
for c in CMDS:
    n,*a=c.split(',')
    if n=='create': SQLModel.metadata.create_all(E_); s=Session(E_); [zs.Store(s,i,schema=SCH,sync=i!='as') for i in ('as','ss')]; s.close()
    elif n=='w': writes('as',False,a[0],40,25); writes('ss',True,a[0],40,0)
    elif n=='t': toggle('as',False); toggle('ss',True)
    elif n=='v': verify('as',False); verify('ss',True)
    elif n=='cu':
        with Session(E_) as s: print('  catch_up applied',zs.Store(s,'as',sync=False).catch_up(batch=7))
    elif n in('build','rebuild'):
        SQLModel.metadata.create_all(E_)
        for i in ('as','ss'):
            with Session(E_) as s: getattr(zs,n+'_index')(s,i)
    elif n=='sql':
        with E_.begin() as x: print('  sql rows',x.execute(text(','.join(a))).rowcount)
print('  BAD:' ,bad); sys.exit(bad>0)
