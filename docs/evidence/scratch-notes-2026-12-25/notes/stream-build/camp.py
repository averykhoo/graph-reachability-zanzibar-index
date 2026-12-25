import sys,collections,traceback,time
import tests.test_tk28_streaming_build as T
from sqlmodel import Session,SQLModel,create_engine
fam,a,b=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]); c=collections.Counter(); t0=time.time()
for seed in range(a,b):
    d=T.page_graph(seed) if fam=='deep' else T.world(fam,seed)
    if d is None: c['refused schema']+=1; continue
    e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        try: r=T.compare(s,*d,every_ops=seed%5==0)
        except Exception as x:
            c[type(x).__name__]+=1; print(fam,seed,type(x).__name__,str(x)[:300],flush=True); continue
    c['DIFF' if r else 'equal']+=1
    if r: print(fam,seed,len(r),r[:4],flush=True)
    e.dispose()
print(fam,a,b,dict(c),round(time.time()-t0),'s',flush=True)
