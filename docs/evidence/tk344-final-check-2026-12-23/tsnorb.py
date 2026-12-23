"""TupleSource writer (own session) interrupted once, not rolled back, same session used again; worker catch_up. Every k-th executed line."""
import sys,warnings,logging,collections; warnings.simplefilter("ignore"); logging.disable(50); sys.path.insert(0,"src/tests")
from sqlmodel import *; import zanzibar; from zanzibar.store import *; from zanzibar.setengine import RelationTuple as R; from zanzibar.store.models import TupleLog
from sqlalchemy.pool import StaticPool; import inj; from inj import Inj; inj.FILES=("/zanzibar/",)
S="type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"; C=collections.Counter(); ex=None
for retry in("commit only","retry","other write"):
  k=0
  while 1:
    k+=7; e=create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False}); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,"a",schema=S,sync=False); st.add_tuple("user:bob","viewer","doc:1"); st.catch_up(); src=TupleSource(s,"a")
    with Inj([k]) as I:
        try: src.add("user:bob","banned","doc:1")
        except KeyboardInterrupt: pass
        hits=list(I["hits"])
    if not hits: break
    try:
        if retry=="retry": src.add("user:bob","banned","doc:1")
        if retry=="other write": src.add("user:amy","viewer","doc:1")
        s.commit()
    except Exception as x: C[retry,"loud "+type(x).__name__]+=1; continue
    s.close(); w=Store(Session(e),"a",sync=False); w.catch_up(); z=Session(e)
    stored=z.exec(select(R).where(R.relation=="banned")).first() is not None; logged=z.exec(select(TupleLog).where(TupleLog.relation=="banned")).first() is not None
    r=("tuple stored, NOT logged: index allows blocked bob=%s lag %s"%(w.check("user:bob","viewer","doc:1"),w.lag()) if stored and not logged else "fine" if stored==logged else "log only")
    if retry=="retry" and not stored: r="retry returned, not stored"
    C[retry,r]+=1; 
    if stored!=logged:
        ex=hits; z.close(); rebuild_index(Session(e),"a"); w=Store(Session(e),"a",sync=False); C["after rebuild allows bob",w.check("user:bob","viewer","doc:1")]+=1
print(zanzibar.__version__,ex); [print("  ",v,k) for k,v in C.items()]
