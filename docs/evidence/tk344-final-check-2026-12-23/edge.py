import sys,warnings,logging,os,asyncio; warnings.simplefilter("ignore"); logging.disable(50); sys.path.insert(0,"src/tests")
from sqlmodel import *; from sqlalchemy import event; from sqlalchemy.engine.default import DefaultDialect; import zanzibar; from zanzibar.store import *; from zanzibar.setengine import RelationTuple as R,SetEngine; from schemas import SC,pool,grid; from oracle import Oracle,t; from hs import six,key
from zanzibar.schema.errors import InterruptedWrite
class Mine(SQLModel,table=True): id:int|None=Field(default=None,primary_key=True); tag:str=""
url=None if sys.argv[1]=="-" else sys.argv[1]; P=pool("ban"); g=grid("ban"); n=0; bad=0
for op in("add","remove","catch_up","rebuild","adopt","refresh","build"):
  for side in("before","after"):
    for nxt in("retry","read","own commit","shared store"):
      for exc in(KeyboardInterrupt,GeneratorExit,asyncio.CancelledError):
        n+=1; sid=f"e{n}-{os.getpid()}"; db=f"edge{os.getpid()}.db"; 
        if not url and os.path.exists(db): os.remove(db)
        e=create_engine(url or "sqlite:///"+db); (SQLModel.metadata.create_all(e) if n==1 or not url else None); s=Session(e); sync=op!="catch_up"; have=set(P[:5]); B=("user:u1","banned","doc:d0"); B=[p for p in P if p[1]=="banned" and p not in have][0]
        if op=="adopt": x=SetEngine(s,sid,SC["ban"]); [x.add_tuple(*six(q)) for q in P[:5]]; s.commit(); st=None
        else: st=Store(s,sid,schema=SC["ban"],sync=sync); [st.add_tuple(*q) for q in P[:5]]
        st2=Store(s,sid+"B",schema=SC["ban"]); st2.add_tuple(*P[0])
        d=e.dialect; real=d.do_commit; arm=[1]
        def dc(c):
            if arm:
                arm.clear()
                if side=="before": raise exc()
                real(c); raise exc()
            real(c)
        d.do_commit=dc
        f=dict(add=lambda:st.add_tuple(*B),remove=lambda:st.remove_tuple(*P[2]),catch_up=lambda:st.catch_up(),rebuild=lambda:rebuild_index(s,sid),adopt=lambda:Store.adopt(s,sid,schema=SC["ban"]),refresh=lambda:st.refresh(),build=lambda:build_index(s,sid,index_store_id=sid+"I"))[op]
        r=None
        try: f()
        except exc: r="int"
        d.do_commit=real; out=[]
        try:
            if nxt=="retry":
                try: 
                    v=f(); 
                    if op=="adopt": st=v[0]
                except Exception as x: out.append(type(x).__name__)
            if nxt=="read" and st: st.check(*g[0])
            if nxt=="own commit": s.add(Mine()); s.commit()
            if nxt=="shared store": st2.add_tuple(*P[1])
        except InterruptedWrite: out.append("own commit refused"); s.rollback()
        except Exception as x: out.append("!! "+type(x).__name__)
        try:
            z=Session(e); now={p for p in P if six(p) in {key(a) for a in z.exec(select(R).where(R.store_id==sid))}}; o=Oracle(SC["ban"],[t(*six(x)) for x in now]); ex=[o.check(*six(x)) for x in g]
            if op=="adopt" and st is None:
                try: st=Store(s,sid)
                except Exception: st=Store.adopt(s,sid,schema=SC["ban"])[0]
            if not sync: st.catch_up()
            w=Store(Session(e),sid,sync=sync); V=dict(live=[st.widx.check(*six(x)) for x in g],pub=st.check_many(g),se=[st.source.check(*x) for x in g],re=[w.widx.check(*six(x)) for x in g])
            for k,v in V.items():
                if v!=ex: out.append("!! "+k)
            w.session.close(); z.close()
        except Exception as x: out.append("!! final "+type(x).__name__+str(x)[:60])
        if any("!!" in q for q in out): bad+=1; print(op,side,nxt,exc.__name__,r,out)
        try: s.close()
        except Exception: pass
        e.dispose(); d.do_commit=real
print(zanzibar.__version__,"commit-edge cases",n,"bad",bad)
if not url: os.remove(db)
# generator into check_many, pending own rows
e=create_engine("sqlite://"); 
from sqlalchemy.pool import StaticPool
e=create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False}); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,"g",schema=SC["ban"])
[st.add_tuple(*q) for q in P[:5]]
def gen():
    yield P[0]; raise KeyboardInterrupt
try: st.check_many(gen())
except KeyboardInterrupt: s.add(Mine()); s.commit(); print("check_many generator: own commit ok", st.check(*P[0]))
def gen2():
    yield P[0]; st.add_tuple(*P[7]); yield P[1]
print("write inside generator",st.check_many(gen2()))
# own pending rows at the time of the interrupt
s.add(Mine(tag="pend"));
import zanzibar.graphindex.processor as pr; real=pr.DeltaProcessor.run_cascade
def cut(*a,**k): raise KeyboardInterrupt
pr.DeltaProcessor.run_cascade=cut
try: st.add_tuple(*P[8])
except BaseException as x: print("pending own row:",type(x).__name__)
pr.DeltaProcessor.run_cascade=real; s.commit(); st.add_tuple(*P[8]); print("stored own rows",[m.tag for m in s.exec(select(Mine))])
