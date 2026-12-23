import sys,random,warnings,logging,collections,asyncio,time,gc,tempfile,os,traceback
warnings.simplefilter("ignore"); logging.disable(50); sys.path.insert(0,"src/tests")
from sqlmodel import *; from sqlalchemy import event,text; import zanzibar; from zanzibar import *; from zanzibar.store import *; from zanzibar.store.models import IndexCursor; from zanzibar.setengine import SetEngine,RelationTuple as R
from schemas import SC,pool,grid; from oracle import Oracle,t; from inj import Inj
OLD=zanzibar.__version__!="0.1.4"
class Custom(BaseException): pass
EX=[KeyboardInterrupt,SystemExit,asyncio.CancelledError,GeneratorExit,Custom]
def sp(u): ty,n=u.split(":"); n,_,p=n.partition("#"); return (p or "...",ty,n)
def six(q): return (*sp(q[0]),q[1],*q[2].split(":"))
key=lambda r:(r.subject_predicate,r.subject_type,r.subject_name,r.relation,r.object_type,r.object_name)
loud=[]; from sqlalchemy.orm.exc import DetachedInstanceError; from sqlalchemy.exc import InvalidRequestError,OperationalError
try: from zanzibar.schema.errors import InterruptedWrite; from zanzibar.setengine.engine import SetEngineStateLost
except ImportError:
    class InterruptedWrite(Exception): pass
    SetEngineStateLost=InterruptedWrite
C=collections.Counter(); bad=[]; mx=collections.defaultdict(lambda:400)
def trial(url,seed,double):
    r=random.Random(seed); k=r.choice(list(SC)); sid=f"h{seed}-{os.getpid()}"; sync=r.random()<.6; P=pool(k); g=grid(k)
    if url: e=create_engine(url)
    else:
        d=f"dbs{os.getpid()}.db"; e=create_engine("sqlite:///"+d,connect_args={"timeout":1})
    if not getattr(trial,"made",0):
        trial.made=1; SQLModel.metadata.create_all(e)
        if not url:
            with e.connect() as c: c.exec_driver_sql("pragma journal_mode=wal")
    if not url: event.listen(e,"connect",lambda d,_:d.execute("pragma synchronous=off"))
    s=Session(e,autoflush=r.random()<.75,expire_on_commit=r.random()<.75); have=set(); paranoia=r.choice(["off","off","full"])
    op=r.choice(["add"]*4+["remove"]*3+["catch_up"]*2+["refresh","build","rebuild","rebuild","adopt","open","check_many","lookup"]); 
    if op in("catch_up","check_many","lookup"): sync=False
    log=[(k,op,"sync" if sync else "async",s.autoflush,s.expire_on_commit,paranoia)]
    if op=="adopt":
        x=SetEngine(s,sid,SC[k]); [x.add_tuple(*six(q)) for q in P[:8]]; s.commit(); have=set(P[:8]); st=None
    else:
        st=Store(s,sid,schema=SC[k],sync=sync,paranoia=paranoia)
        for _ in range(r.randint(2,9)):
            q=r.choice(P); st.add_tuple(*q); have.add(q)
    st2=None
    if r.random()<.25: st2=Store(s,sid+"B",schema=SC[k]); st2.add_tuple(*P[0])
    if op in("catch_up","check_many","lookup") :
        w=Store(Session(e),sid,sync=False)
        for q in r.sample(P,4): w.add_tuple(*q); have.add(q)
        w.session.close(); s.rollback()
    q=r.choice(sorted(have)) if op=="remove" else r.choice([x for x in P if x not in have]); before=set(have); after=set(have)
    if op=="add": after.add(q)
    if op=="remove": after.discard(q)
    def do():
        if op=="add": return st.add_tuple(*q)
        if op=="remove": return st.remove_tuple(*q)
        if op=="catch_up": return st.catch_up(batch=r.choice([None,2]))
        if op=="refresh": return st.refresh()
        if op=="build": return build_index(s,sid,index_store_id=sid+"I",bulk=r.random()<.5)
        if op=="rebuild": return rebuild_index(s,sid,bulk=r.random()<.5)
        if op=="adopt": return Store.adopt(s,sid,schema=SC[k],bulk=r.random()<.5)
        if op=="open": return Store(s,sid,sync=sync)
        if op=="check_many": return st.check_many((x for x in g[:20]),at_least=None)
        if op=="lookup": return st.check(*g[0],at_least=tok)
    if op in("lookup","check_many"):
        w=Session(e); from zanzibar.store.source import log_watermark; tok=log_watermark(w,sid); w.close()
        if op=="check_many": do0=do; do=lambda:(st.check_many((x for x in g[:20]),at_least=tok))
    N=r.randint(1,mx[op]) if r.random()<.7 else r.randint(1,60); plan=[N]+([r.randint(1,r.choice([3,30,300]))] if double else [])+([r.randint(1,40)] if double and r.random()<.3 else [])
    exc=r.choice(EX); res="done"
    with Inj(plan,exc) as I:
        try: do()
        except exc: res="int"
        except BaseException as x: res="other:"+type(x).__name__
        n=I["n"]; hits=list(I["hits"])
    if not hits: mx[op]=max(150,min(mx[op],int(n*1.05)+5)); C["no hit"]+=1
    log.append((plan,exc.__name__,res,hits))
    if res.startswith("other"): C["other-exc "+res]+=1; 
    # follow ups
    how=r.choice(["none","none","none","rollback","rollback"])
    if how!="none":
        try: getattr(s,how)()
        except Exception as x: log.append(("user "+how,type(x).__name__)); C["user "+how+" raised"]+=1
    log.append(how); objs=[x for x in(st,st2) if x]; truth=[None]
    def rows():
        with Session(e) as z: return {q3 for q3 in P if six(q3) in {key(a) for a in z.exec(select(R).where(R.store_id==sid))}}
    # an interrupted recovery
    if double and st and r.random()<.4:
        with Inj([r.randint(1,r.choice([20,400]))],exc) as I:
            try: r.choice([lambda:st.check(*g[0]),lambda:st.lookup("user:u1"),st.refresh,st.catch_up,lambda:st.lag()])()
            except BaseException as x: log.append(("recovery cut",I["hits"],type(x).__name__))
    fail=[]
    first=rows()
    if first not in(before,after): fail.append(f"NOT ATOMIC {first^before}")
    if res=="done" and op in("add","remove") and first!=after: fail.append("returned ok, not stored")
    cur=set(first)
    for attempt in(0,1,2):
     try:
        for _ in range(r.randint(0,3)):
            o=r.random()
            if o<.3 and op in("add","remove"):     # the retry
                try: (st.add_tuple if op=="add" else st.remove_tuple)(*q)
                except AdmissionRejected:
                    if op=="add" or q in cur: raise
                (cur.add if op=="add" else cur.discard)(q); log.append("retry")
            elif o<.5 and st2 is not None: st2.add_tuple(*r.choice(P)); log.append("st2 write")
            elif o<.6 and st: st.catch_up(); log.append("catch_up")
            elif o<.7 and st: st.check(*g[3]); log.append("check")
            elif o<.75: rebuild_index(s,sid) if st else None
            elif st: x=r.choice(P); (st.remove_tuple if x in cur else st.add_tuple)(*x); cur^={x}; log.append(("write",x))
        s.commit(); log.append("user commit")
        if op=="adopt" and res!="done":
            with Session(e) as z: has=z.exec(select(IndexCursor).where(IndexCursor.index_store_id==sid)).first()
            st=Store(s,sid) if has else Store.adopt(s,sid,schema=SC[k])[0]
        if op=="build":
            with Session(e) as z: has=z.exec(select(IndexCursor).where(IndexCursor.index_store_id==sid+"I")).first()
            if not has: build_index(s,sid,index_store_id=sid+"I")
        break
     except (InterruptedWrite,SetEngineStateLost,InvalidRequestError,DetachedInstanceError) as x:
        w="; ".join(f"{f.filename.split(chr(47))[-1]}:{f.lineno}:{f.name}" for f in traceback.extract_tb(x.__traceback__) if "sqlalchemy" not in f.filename)
        C["loud follow-up #%d %s%s"%(attempt," double" if double else " SINGLE",type(x).__name__)]+=1; log.append(("loud",type(x).__name__,w[-300:])); loud.append((seed,double,list(log)))
        if attempt==2 or "IllegalState" in type(x).__name__: fail.append("STAYS "+type(x).__name__+" "+w[-300:]); break
        try:
            s.rollback(); 
            if attempt==1:
                for y in objs: y.refresh()
        except BaseException as x: log.append(("remedy raised",type(x).__name__))
        cur=rows()
     except BaseException as x: fail.append("FOLLOW-UP "+type(x).__name__+": "+str(x)[:160]+" @ "+' | '.join(f'{f.filename.split(chr(47))[-1]}:{f.lineno}:{f.name}' for f in traceback.extract_tb(x.__traceback__) if 'sqlalchemy' not in f.filename)[-420:]); break
    stuck=fail and "IllegalStateChange" in fail[-1] and len(fail)==1
    if stuck and op not in("adopt","build"):
        C["SQLAlchemy session stuck (loud), new session used"]+=1; fail=[]; gc.collect(); 
        try: st=Store(Session(e),sid,sync=sync); cur=rows()
        except OperationalError: C["stuck session still holds the SQLite lock"]+=1; e.dispose(); return
        if cur not in(before,after) and not any(isinstance(x,(str,tuple)) and x and (x=="retry" or x[0]=="write") for x in log): fail.append("STUCK NOT ATOMIC")
    elif stuck: C["stuck adopt/build"]+=1; fail=[]; e.dispose(); return
    if not fail:
        try:
            now=rows()
            if now!=cur: fail.append(f"ROWS {now^cur}")
            if not sync: st.catch_up()
            o=Oracle(SC[k],[t(*six(x)) for x in now]); ex=[o.check(*six(x)) for x in g]
            
            try: st.source.catch_up_evaluator(); st.source.check(*g[0])
            except SetEngineStateLost as x: C['direct source.check StateLost']+=1; loud.append((seed,double,log,'source.check')); st.source.refresh_evaluator()
            live=[st.widx.check(*six(x)) for x in g]; se=[st.source.check(*x) for x in g]; pub=st.check_many(g)
            z=Store(Session(e),sid,sync=sync); re=[z.widx.check(*six(x)) for x in g]; lg=z.lag(); z2=[z.source.check(*x) for x in g]; 
            from zanzibar.graphindex.invariants import check_invariants
            try: check_invariants(z.session,sid,z.widx.schema_info)
            except AssertionError as x: fail.append("INVARIANT "+str(x)[:150])
            if op=="build":
                from zanzibar.store.schema_io import open_graph_index
                w=open_graph_index(z.session,sid+"I")[0]; alt=[w.check(*six(x)) for x in g]; o2=Oracle(SC[k],[t(*six(x)) for x in now])
            z.session.close()
            for nm,v in dict(live=live,setengine=se,public=pub,reopened=re,reopened_se=z2).items():
                if v!=ex: fail.append(f"{nm} != oracle: ALLOW {sum(a and not b for a,b in zip(v,ex))} DENY {sum(b and not a for a,b in zip(v,ex))}")
            if lg: fail.append(f"lag {lg}")
        except BaseException as x: fail.append("FINAL "+type(x).__name__+": "+str(x)[:160]+' | '.join(f'{f.filename.split(chr(47))[-1]}:{f.lineno}:{f.name}' for f in traceback.extract_tb(x.__traceback__) if 'sqlalchemy' not in f.filename)[-420:])
    C[op,res.split(":")[0]]+=1
    if fail: bad.append((seed,double,log,fail)); C["BAD "+fail[0][:28]]+=1
    try: s.close()
    except Exception: pass
    e.dispose()
if __name__=="__main__":
    kinds=set()
    url=None if sys.argv[1]=="-" else sys.argv[1]; a,b=int(sys.argv[2]),int(sys.argv[3]); end=time.time()+int(sys.argv[4]) if len(sys.argv)>4 else 9e99; n=0
    for i in range(a,b):
        if time.time()>end: break
        try: trial(url,i,i%2==1)
        except BaseException as x: C["TRIAL RAISED "+type(x).__name__]+=1; C["HARNESS OperationalError "+str(getattr(x,"orig",""))[:30]]+=1; [o.connection.invalidate() for o in ()]; gc.collect()
        n+=1
    print(zanzibar.__version__,"trials",n); [print(" ",v,k) for k,v in sorted(C.items(),key=str)]
    [print("BAD",x) for x in bad[:16]]
    print("bad",len(bad)); [print("LOUD",x) for x in loud if not x[1]][:10]
