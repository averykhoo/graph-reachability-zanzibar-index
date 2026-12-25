from g import *
from collections import Counter
from zanzibar.setengine.setops import ALL_SETOPS
from zanzibar.graphindex import bulk_build as B
from zanzibar.store import build as SB
from tests.oracle import Oracle,OracleTuple
a,b=int(sys.argv[1]),int(sys.argv[2]); c=Counter(); t0=time.time(); real=B.bulk_build
dsn=sys.argv[3] if len(sys.argv)>3 else None
if dsn: e=create_engine(dsn,isolation_level='READ COMMITTED')
import zanzibar.graphindex.closure_stream as CS, inspect, types
q=inspect.getsource(CS); q=q.replace("got = self.spread.get(id(reached))","got = self.spread.get(len(reached))").replace("self.spread[id(reached)] =","self.spread[len(reached)] ="); exec(compile(q,"m","exec"),CS.__dict__); B.ClosureBuilder=CS.ClosureBuilder
for sd in range(a,b):
    w=world(sd)
    if not w: c['none']+=1; continue
    txt,owc,facts,pool,rs=w
    if not dsn: e=create_engine('sqlite://')
    else: SQLModel.metadata.drop_all(e)
    SQLModel.metadata.create_all(e)
    with Session(e) as s:
        got=seed(s,'src',txt,owc,facts)
        errs={}; R={}
        for nm,bulk,ops in (('inc',False,None),('roar',True,ALL_SETOPS[0]),('py',True,ALL_SETOPS[1])):
            SB.bulk_build=lambda *x,**k: real(*x,ops=ops)
            try: rep=build_index(s,'src',index_store_id=nm,bulk=bulk); R[nm]=rows(s,nm); c[rep.constructor]+=1
            except Exception as x: errs[nm]=f'{type(x).__name__}: {str(x)[:150]}'; s.rollback()
        if errs:
            c['err all' if len(errs)==3 else 'ERR SOME']+=1
            print(sd,errs,flush=True); continue
        d=diff(R['inc'],R['roar']) or diff(R['inc'],R['py'])
        if d:
            kinds={x[0] for x in d}; only= kinds=={'res'} and all(x[2] and x[3] and x[2][:4]==x[3][:4] for x in d)
            c['VERSION ONLY' if only else 'DIFF']+=1; print(sd,'version' if only else 'DIFF',len(d),d[:3],flush=True)
        else: c['equal']+=1
        c['recursive']+=bool(rs.compiled and rs.compiled.sccs); c['bool']+=bool(rs.compiled and rs.compiled.plans); c['owc']+=bool(owc)
        c['v>1']+=any(x[4]>1 for x in R['inc']['res'].values()); c['cnt>1']+=any(x[1]>1 for x in R['inc']['edges'].values()); c['neg']+=any(x[2] for x in R['inc']['res'].values()); c['upos']+=any(x[3] for x in R['inc']['res'].values())
        c['edges']+=len(R['inc']['edges'])
    if not dsn: e.dispose()
print(a,b,dict(c),round(time.time()-t0),'s')
