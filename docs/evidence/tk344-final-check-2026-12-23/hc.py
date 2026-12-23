"""Caller-owned transactions: TupleSource / SetEngine / graph classes / save_schema, own rows, savepoints."""
import sys,random,warnings,logging,collections,asyncio,time,os,gc
warnings.simplefilter("ignore"); logging.disable(50); sys.path.insert(0,"src/tests")
from sqlmodel import *; import zanzibar; from zanzibar.store import *; from zanzibar.setengine import SetEngine,RelationTuple as R; from zanzibar.store.models import TupleLog
from schemas import SC,pool,grid; from oracle import Oracle,t; from inj import Inj; from hs import six,key,EX
from zanzibar.schema.errors import InterruptedWrite; from zanzibar.setengine.engine import SetEngineStateLost
class Mine(SQLModel,table=True): id:int|None=Field(default=None,primary_key=True); tag:str
C=collections.Counter(); bad=[]; made=0
def trial(url,seed):
    global made
    r=random.Random(seed); k=r.choice(["ban","and","nest"]); sid=f"c{seed}-{os.getpid()}"; P=pool(k); g=grid(k)
    e=create_engine(url or f"sqlite:///dbc{os.getpid()}.db",**({} if url else {"connect_args":{"timeout":1}}))
    if not made: made=1; SQLModel.metadata.create_all(e)
    s=Session(e,autoflush=r.random()<.7,expire_on_commit=r.random()<.7); kind=r.choice(["source","engine"])
    if kind=="source": save_schema(s,sid,SC[k]); s.commit(); x=TupleSource(s,sid); add,rem=x.add,x.remove
    else: x=SetEngine(s,sid,SC[k]); add,rem=x.add_tuple,x.remove_tuple
    base=r.sample(P,5); [add(*six(q)) for q in base]; s.commit(); have=set(base)
    ops=[]; 
    for q in r.sample(P,r.randint(1,4)): ops.append((rem if q in have else add,q))
    before=set(have); after=before^{q for _,q in ops}
    own=r.random()<.6; sp=r.choice([None,None,"around","own"])
    def do():
        if own: s.add(Mine(tag=sid))
        n=s.begin_nested() if sp=="around" else None
        for f,q in ops: f(*six(q))
        if n: n.commit()
        s.commit()
    with Inj([r.randint(1,300) if r.random()<.5 else r.randint(1,1400)],r.choice(EX)) as I:
        try: do(); res="done"
        except BaseException as z: res=type(z).__name__
        hits=list(I["hits"])
    log=[k,kind,own,sp,s.autoflush,s.expire_on_commit,len(ops),res,hits]
    how=r.choice(["commit","commit","next","rollback","spback"]); fail=[]
    def rows():
        with Session(e) as z:
            K={key(a) for a in z.exec(select(R).where(R.store_id==sid))}; l=z.exec(select(TupleLog).where(TupleLog.store_id==sid).order_by(TupleLog.id)).all(); m=len(z.exec(select(Mine).where(Mine.tag==sid)).all())
            rep=set()
            for a in l: (rep.add if a.op.lower()=="add" else rep.discard)(key(a))
            return {q for q in P if six(q) in K},rep=={*K},m
    try:
        if how=="spback" and s.in_nested_transaction(): s.get_nested_transaction().rollback()
        if how=="next":
            q=r.choice([p for p in P if p not in after|before]); 
            try: add(*six(q)); s.commit(); have.add(q); after.add(q); before.add(q); log.append("next committed")
            except (InterruptedWrite,SetEngineStateLost) as z: C["next refused "+type(z).__name__]+=1; s.rollback()
        elif how=="commit":
            try: s.commit(); log.append("commit passed"); C["commit passed"]+=1
            except InterruptedWrite: C["commit refused"]+=1; s.rollback()
        s.rollback() if how!="spback" else None
        if how=="spback":
            try: s.commit(); C["spback commit passed"]+=1; log.append("spb passed")
            except InterruptedWrite: C["spback refused"]+=1; s.rollback()
    except Exception as z:
        log.append(("odd",type(z).__name__)); C["odd "+type(z).__name__+" "+how]+=1
        try: s.rollback()
        except Exception: C["sqla stuck"]+=1; e.dispose(); return
    log.append(how); now,logok,m=rows()
    # a prefix of whole writes may stand (each is whole; caller owns the tx) -- but a refused/raised one must be all or nothing with the log
    pre=[set(before)]; 
    for _,q in ops: pre.append(pre[-1]^{q})
    if now not in pre: fail.append(("not a whole prefix",now^before))
    elif now not in(before,after): C["prefix of whole writes committed"]+=1
    if kind=="source" and not logok: fail.append("log != tuples")
    # must be usable now without anything standing
    try:
        q=r.choice([p for p in P if p not in now])
        try: add(*six(q))
        except SetEngineStateLost: C["needs rebuild"]+=1; s.rollback(); x.refresh_evaluator() if kind=="source" else x.rebuild(); add(*six(q))
        s.commit()
    except Exception as z: fail.append(("STUCK",type(z).__name__,str(z)[:80]))
    if not fail:
        now,logok,m=rows(); o=Oracle(SC[k],[t(*six(y)) for y in now]); ex=[o.check(*six(y)) for y in g]; ck=[x.check(*six(y)) for y in g]
        if ck!=ex: fail.append(("memory != oracle",sum(a and not b for a,b in zip(ck,ex)),sum(b and not a for a,b in zip(ck,ex))))
        if kind=="source" and not logok: fail.append("log!=tuples 2")
    C[kind,res]+=1
    if fail: bad.append((seed,log,fail))
    s.close(); e.dispose()
if __name__=="__main__":
    url=None if sys.argv[1]=="-" else sys.argv[1]; end=time.time()+int(sys.argv[3]); i=int(sys.argv[2]); n=0
    while time.time()<end: trial(url,i); i+=1; n+=1
    print("trials",n,dict(C)); [print("BAD",b) for b in bad[:12]]; print("bad",len(bad))
