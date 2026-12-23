# tuples written with autoflush ON; only the bulk/other calls run with it OFF
import sys,random,warnings,collections
warnings.simplefilter("ignore"); sys.path.insert(0,"../up"); sys.path.insert(0,"../../vfy344/tests")
from sqlmodel import *; import zanzibar; from zanzibar import Store
from zanzibar.store import *; from zanzibar.store import build_index,TupleSource,rebuild_index
from schemas import *; from oracle import Oracle,t
def six(q):
    def sp(u): ty,n=u.split(":"); n,_,p=n.partition("#"); return (p or "...",ty,n)
    return (*sp(q[0]),q[1],*q[2].split(":"))
C=collections.Counter()
for how in("catch_up","rebuild","build_alt","build_alt_incr"):
  for i in range(60):
    r=random.Random(i); k=list(SC)[i%4]; e=create_engine("sqlite://"); SQLModel.metadata.create_all(e)
    s=Session(e); st=Store(s,"s",schema=SC[k],sync=how!="catch_up"); T=r.sample(pool(k),14)
    for x in T:
        try: st.add_tuple(*x)
        except Exception as z: C[how,type(z).__name__]+=1
    s.close(); w=Session(e,autoflush=False)
    try:
        if how=="catch_up": a=Store(w,"s",sync=False); a.catch_up(); ix=a.widx
        elif how=="rebuild": rebuild_index(w,"s"); ix=Store(Session(e),"s").widx
        else: ix=build_index(w,"s",index_store_id="alt",bulk=how=="build_alt").widx
    except Exception as z: C[how,"FAIL",type(z).__name__]+=1; w.rollback(); continue
    o=Oracle(SC[k],[t(*six(x)) for x in T]); b=[(ix.check(*six(q)),o.check(*six(q))) for q in grid(k)]
    C[how,"stores"]+=1; C[how,"ALLOW"]+=sum(x and not y for x,y in b); C[how,"DENY"]+=sum(y and not x for x,y in b)
print(zanzibar.__version__); [print(k,v) for k,v in C.items()]
