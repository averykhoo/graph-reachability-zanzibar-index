# faults inside the catch-up of a follower: python h5.py kind seed0 n
import collections,gc
from common import *
from sqlalchemy.exc import OperationalError
src=open(os.path.dirname(os.path.abspath(__file__))+'/h1.py').read(); src=src[src.index('class Cut'):src.index('facts=fired')]; exec(src)
from sqlalchemy import Table,Column,MetaData,String,insert
kind,s0,ns=sys.argv[1],int(sys.argv[2]),int(sys.argv[3])
e=engine(kind,pool=NullPool); clean=create_engine(e.url,poolclass=NullPool,**({'isolation_level':'READ COMMITTED'} if kind=='pg' else {}))
M=MetaData(); APP=Table('app',M,Column('k',String,primary_key=True)); M.create_all(clean)
seen=collections.Counter(); facts=0
for seed in range(s0,s0+ns):
    r=random.Random(seed); sch=good_schema(r); sid=f'f{seed}'
    A,B,C=Session(clean),Session(e),Session(clean)
    BitmapStore(C,sid,schema=sch); build_index(A,sid); g=Store(A,sid,paranoia=False); b=BitmapStore(B,sid); c=BitmapStore(C,sid)
    model=frozenset()
    for i in range(45):
        for _ in range(r.randrange(0,4)):
            t=r.choice(sorted(model)) if model and r.random()<.45 else None
            try:
                if t: g.remove_tuple(*t); model-={t}
                else: t=rtuple(r); g.add_tuple(*t); model|={t}
            except zanzibar.AdmissionRejected: pass
        app=kind=='pg' and r.random()<.4; key=f'{seed}-{i}'
        surf=r.choice(['check','many','lookup','catch','catch1','lag'])
        q=r.choice(GRID); lines=r.random()<.5; mode=r.choice(['kbd','kbd','kbd2','err'])
        if app and surf not in('catch','catch1'): B.execute(insert(APP).values(k=key))
        else: app=False
        exc=OperationalError('x',{},Exception('planted')) if mode=='err' else KeyboardInterrupt()
        cut=Cut(e,int(r.expovariate(1/(350 if lines else 25)))+1,exc,lines,mode=='kbd2'); out='ok'
        try:
            with cut: got={'check':lambda:b.check(*q),'many':lambda:b.check_many(GRID),'lookup':lambda:b.lookup('...','user','u0'),'catch':b.catch_up,'catch1':lambda:b.catch_up(1),'lag':b.lag}[surf]()
        except KeyboardInterrupt: out='int'
        except Exception as x: out=type(x).__name__
        W=truth(sch,model)
        if out=='ok':
            if surf=='check': assert got==dict(zip(GRID,W))[q]
            if surf=='many': assert got==W
        exc=cut2=None; f=cut.fired; cut=None; gc.collect()
        seen[(out,f)]+=1
        if app:
            assert B.in_transaction() and B.execute(select(APP.c.k).where(APP.c.k==key)).scalar()==key,(seed,i,out)
            with Session(clean) as o: assert o.execute(select(APP.c.k).where(APP.c.k==key)).scalar() is None
            B.rollback()
        tup,head,wm=state(clean,sid); assert tup==model and wm<=head
        # the view must be exactly the log's prefix up to the watermark: at_least=wm is served
        with Session(clean) as o:
            rows=o.execute(select(LOG.c.op,*[LOG.c[x] for x in COL]).where(LOG.c.store_id==sid,LOG.c.id<=wm).order_by(LOG.c.id)).all()
            st=o.execute(select(VIEW.c.stalled_after,VIEW.c.stall_error).where(VIEW.c.store_id==sid)).one()
        P=frozenset()
        for x in rows: P=P|{tuple(x[1:])} if x[0]=='ADD' else P-{tuple(x[1:])}
        assert c.check_many(GRID,at_least=wm)==truth(sch,P),(seed,i); facts+=len(GRID)
        stalled=st[0]==wm and wm<head
        for x in (b,c):
            try: assert x.check_many(GRID)==W; assert not stalled; facts+=len(GRID)
            except zanzibar.IndexStalled as z: assert stalled,(seed,i,z); seen['stalled '+out]+=1
        if stalled:
            assert r.choice([b,c]).catch_up()>0; assert c.check_many(GRID)==W
    facts+=c.verify()
print(kind,s0,ns,'facts',facts,dict(seen))
