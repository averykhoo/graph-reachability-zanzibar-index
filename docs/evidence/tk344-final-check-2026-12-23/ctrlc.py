# Ctrl-C at every k-th executed line of zanzibar code during store.add_tuple(block)
import warnings,logging,collections,sys; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; from sqlalchemy.pool import StaticPool; import zanzibar; from zanzibar import Store
S="type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"
R=collections.Counter(); ex={}
def mk(sync):
    e=create_engine("sqlite://",poolclass=StaticPool); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,"s",schema=S,sync=sync); st.add_tuple("user:bob","viewer","doc:1"); return e,s,st
def run(st,N):
    c=[0]; at=[None]
    def tr(f,ev,a):
        if "/zanzibar/" not in f.f_code.co_filename: return None
        if ev=="line":
            c[0]+=1
            if c[0]==N: at[0]=f"{f.f_code.co_filename.split('/zanzibar/')[1]}:{f.f_code.co_name}"; sys.settrace(None); raise KeyboardInterrupt
        return tr
    sys.settrace(tr)
    try: st.add_tuple("user:bob","banned","doc:1")
    except BaseException: pass
    finally: sys.settrace(None)
    return c[0],at[0]
for sync in(True,False):
    total=run(mk(sync)[2],-1)[0]
    for after in("none","rollback","close"):
        for N in range(1,total+1,max(1,total//150)):
            e,s,st=mk(sync); at=run(st,N)[1]
            try: after!="none" and getattr(s,after)()
            except Exception: R[sync,after,"cleanup raised"]+=1; e.dispose(); continue
            try: st.add_tuple("user:bob","banned","doc:1"); r="retry-ok"
            except BaseException as x: r="retry-raised-"+type(x).__name__
            try: s.close()
            except Exception: s.invalidate()
            z=Store(Session(e),"s",sync=sync); sync or z.catch_up()
            k=(("sync" if sync else "async"),after,r,"LOST" if z.check("user:bob","viewer","doc:1") else "stored"); R[k]+=1; ex.setdefault(k,at); e.dispose()
print(zanzibar.__version__); [print(v,k,ex.get(k)) for k,v in sorted(R.items(),key=str)]
