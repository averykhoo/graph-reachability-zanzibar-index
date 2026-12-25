from dir import *
from collections import Counter
a,b=int(sys.argv[1]),int(sys.argv[2]); c=Counter(); t0=time.time()
for kind in ('dense','ring','chain'):
  for sd in range(a,b):
    e=create_engine('sqlite://'); SQLModel.metadata.create_all(e); w=dw(kind,sd)
    with Session(e) as s:
        got=seed(s,'src',*w); R={}; E={}
        for nm,bulk in(('inc',False),('new',True)):
            try: assert build_index(s,'src',index_store_id=nm,bulk=bulk).constructor==('bulk' if bulk else 'incremental'); R[nm]=rows(s,nm)
            except Exception as x: E[nm]=repr(x)[:200]; s.rollback()
        if E: c[kind,'err',len(E)]+=1; print(kind,sd,E,flush=True); continue
        d=diff(R['inc'],R['new']); c[kind,'DIFF' if d else 'eq']+=1; c['v>1']+=any(x[4]>1 for x in R['inc']['res'].values())
        if d: print(kind,sd,len(d),d[:3],flush=True)
    e.dispose()
print(dict(c),round(time.time()-t0))
