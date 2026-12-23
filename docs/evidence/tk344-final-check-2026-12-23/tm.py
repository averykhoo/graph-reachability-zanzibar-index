import time,warnings,logging,statistics,sys,json,os,re; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; from sqlalchemy import event; from zanzibar.store import *; from schemas import SC,pool,grid
url=None if sys.argv[1]=="-" else sys.argv[1]; out={}; 
for sync in(True,False):
    db=f"tm{os.getpid()}.db"; e=create_engine(url or "sqlite:///"+db); event.listen(e,"connect",lambda d,_:d.execute("pragma synchronous=off")) if not url else None
    SQLModel.metadata.create_all(e); s=Session(e); sid=f"t{os.getpid()}{sync}"; st=Store(s,sid,schema=SC["ban"],sync=sync,paranoia="off"); n=int(sys.argv[2])
    T=[("user:u%d"%i,"member","group:g%d"%(i%9)) for i in range(n)]
    a=[]; 
    for q in T: t=time.perf_counter(); st.add_tuple(*q); a.append(time.perf_counter()-t)
    out[f"add {sync}"]=statistics.median(a)*1e3
    if not sync:
        t=time.perf_counter(); st.catch_up(); out["catch_up/row"]=(time.perf_counter()-t)/n*1e3
        for q in T[:100]: st.remove_tuple(*q)
        t=time.perf_counter(); st.catch_up(batch=1); out["catch_up b1/row"]=(time.perf_counter()-t)/100*1e3
    c=[]
    for i in range(600): t=time.perf_counter(); st.check(*T[i%n]); c.append(time.perf_counter()-t)
    out[f"check {sync}"]=statistics.median(c)*1e3
    t=time.perf_counter(); st.check_many(T*3); out[f"many {sync}"]=(time.perf_counter()-t)/(3*n)*1e3
    s.close(); e.dispose()
    if not url: os.remove(db)
print(json.dumps(out))
