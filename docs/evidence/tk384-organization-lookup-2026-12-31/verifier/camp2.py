"""transactions: camp2.py SEED0 SEED1"""
import warnings; warnings.simplefilter('ignore')
import os,sys,random,time,traceback
import camp; from camp import C, gen, tup, Bad
from sqlmodel import SQLModel, Session, create_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar.schema import parse_openfga_schema
from zanzibar.graphindex import WildcardIndex, DeltaProcessor, ReachabilityIndex
from zanzibar.graphindex.models import IndexStore
from zanzibar import AdmissionRejected
from zanzibar.schema import RelationalTriple, Entity
def keys(w,res):
    n=w.idx._load_nodes(res.node_ids)
    return {(x.type,x.name,x.predicate) for x in n.values() if x.wildcard==''}|set(res.implicit_keys)
def stars(res): return {(m[0],m[1]) for m in res.markers if m[2]=='all'}
def mk(s,rs,sid):
    w=WildcardIndex(ReachabilityIndex(s,store_id=sid),rs.schema_info)
    return w,(DeltaProcessor(w,rs.compiled) if rs.compiled and rs.compiled.plans else None)
class W: pass
def run(seed,eng):
    r=random.Random(seed)
    while True:
        text,ts,rels,slots,ow=gen(r)
        if 'and' not in text and 'but not' not in text: continue
        try: Oracle(text,[]); rs=parse_openfga_schema(text,object_wildcard_shapes=ow)
        except ValueError: C['refused']+=1; continue
        if rs.compiled and rs.compiled.plans: break
    names=['1','2','3']; ns=names+['ghost']; sid=f'x{seed}'
    subs=[(p,t,n) for t in ts for p in rels[t] for n in ns]; objs=[(rl,t,n) for t in ts for rl in rels[t] for n in ns]
    A,B=Session(eng),Session(eng)
    A.add(IndexStore(id=sid)); A.commit(); C['worlds']+=1
    w,proc=mk(A,rs,sid); wb,_=mk(B,rs,sid)
    trail=[text,ow]
    def raw(t,op):
        fn=w.add_tuple if op=='add' else w.remove_tuple
        for d in rs.apply(RelationalTriple(Entity(t[1],t[2]),t[3],Entity(t[4],t[5]),Ellipsis if t[0]=='...' else t[0])):
            p=d.subject_predicate; fn('...' if p is Ellipsis or p is None else p,d.subject.type,d.subject.name,d.relation,d.object.type,d.object.name)
    def cmp(ww,cur,what,k=4,inside=False):
        o=Oracle(text,[OracleTuple(*t) for t in cur]) if cur is not None else None
        for s in r.sample(subs,min(k,len(subs))):
            C[what]+=1
            res=ww.lookup(*s); ks=keys(ww,res); st=stars(res)
            if inside:
                with ww.idx._write_call(): r2=ww.lookup(*s); k2=keys(ww,r2)
                C['inside call']+=1
                if (k2,stars(r2))!=(ks,st): raise Bad('INSIDE!=OUTSIDE',what,s,ks^k2)
            for q in objs:
                got=(q[1],q[2],q[0]) in ks
                v=ww.check(*s,*q); C['checks']+=1
                if o is not None and v!=o.check(*s,*q): raise Bad('CHECK',what,s,q)
                C['T' if v else 'F']+=1
                if got and not v: raise Bad('EXTRA ALLOW',what,s,q)
                if v and not got and (q[1],q[0]) not in st: raise Bad('MISSING',what,s,q)
    committed=cur=frozenset()
    def step(cur,mid=True):
        k='add' if r.random()<.65 or not cur else 'rm'
        t=tup(r,slots,names,ow) if k=='add' else r.choice(sorted(cur))
        if k=='add' and t in cur: return cur
        sp=A.begin_nested()
        try:
            raw(t,k); 
            if mid and r.random()<.3: trail.append((k,t,'pre-cascade ask')); cmp(w,None,'before cascade',2)
            proc.run_cascade(); sp.commit(); trail.append((k,t))
        except AdmissionRejected:
            sp.rollback(); C['rejected']+=1; return cur
        return cur|{t} if k=='add' else cur-{t}
    try:
        for _ in range(r.choice((5,12,20))): cur=step(cur,False)
        A.commit(); committed=cur; B.rollback(); cmp(wb,committed,'other session')
        for _ in range(5):
            for _ in range(r.randint(1,2)): cur=step(cur)
            cmp(w,cur,'after cascade',4,inside=True)
            if r.random()<.7:
                sp=A.begin_nested(); trail.append('sp'); c2=cur
                for _ in range(r.randint(1,3)): c2=step(c2)
                cmp(w,c2,'in savepoint',3,inside=r.random()<.5)
                sp.rollback(); trail.append('sp rollback'); cmp(w,cur,'after savepoint rollback',4)
            B.rollback(); cmp(wb,committed,'other session, uncommitted beside',2)
            x=r.random()
            if x<.4: A.commit(); committed=cur; trail.append('commit'); B.rollback(); cmp(wb,committed,'other session')
            elif x<.6: A.rollback(); cur=committed; trail.append('rollback'); cmp(w,cur,'after rollback')
    except Bad as x:
        print('SEED',seed,x.args)
        for a in trail: print(a)
        C['BAD '+x.args[0]]+=1
    finally: A.rollback(); B.rollback(); A.close(); B.close()
if __name__=='__main__':
    a,b=int(sys.argv[1]),int(sys.argv[2]); t0=time.time(); dsn=os.environ.get('CAMP_DSN')
    f=os.environ['CAMP_FILE'] if not dsn else None
    from sqlalchemy import event
    eng=create_engine(dsn,isolation_level='READ COMMITTED') if dsn else create_engine('sqlite:///'+f)
    if not dsn:
        @event.listens_for(eng,'connect')
        def _(c,_r):
            c.isolation_level=None; c.execute('PRAGMA journal_mode=WAL'); c.execute('PRAGMA synchronous=OFF')
        @event.listens_for(eng,'begin')
        def _b(c): c.exec_driver_sql('BEGIN')
    SQLModel.metadata.create_all(eng)
    for seed in range(a,b):
        try: run(seed,eng)
        except Exception as x: C['CRASH '+type(x).__name__]+=1; print('CRASH',seed); traceback.print_exc()
        if sum(v for k,v in C.items() if k.startswith(('BAD','CRASH')))>int(os.environ.get('MAXBAD',5)): break
    print(dict(C),f'{time.time()-t0:.0f}s last {seed}')
    sys.exit(1 if any(k.startswith(('BAD','CRASH')) for k in C) else 0)
