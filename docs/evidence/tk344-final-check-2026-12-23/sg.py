import sys,random,warnings,logging,collections,time,os,gc,signal,threading,ctypes
warnings.simplefilter("ignore"); logging.disable(50); sys.path.insert(0,"src/tests")
from sqlmodel import *; import zanzibar; from zanzibar.store import *; from zanzibar import AdmissionRejected; from zanzibar.setengine import SetEngine,RelationTuple as R
from zanzibar.setengine.engine import SetEngineStateLost; import traceback
from schemas import SC,pool,grid; from oracle import Oracle,t; from hs import six,key
mode,url,n,seed=sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4]); url=None if url=="-" else url
class Kill(BaseException): pass
signal.signal(signal.SIGALRM,signal.default_int_handler); OPS=(sys.argv[5].split(",") if len(sys.argv)>5 else ["add","add","remove","rebuild","catch_up"]); C=collections.Counter(); bad=[]; est=collections.defaultdict(lambda:.02); r=random.Random(seed); hit=0; i=0; T0=time.time()
while hit<n and time.time()-T0<560:
    i+=1; k=r.choice(["ban","and","nest"]); P=pool(k); g=grid(k); sid=f"s{seed}-{i}-{os.getpid()}"; db=f"sg{os.getpid()}.db"
    e=create_engine(url or "sqlite:///"+db,**({} if url else {"connect_args":{"timeout":.5,"check_same_thread":False}}))
    SQLModel.metadata.create_all(e) if i==1 or not url else None
    s=Session(e); sync=r.random()<.6; op=r.choice(OPS); sync=sync and op!="catch_up"
    st=Store(s,sid,schema=SC[k],sync=sync); have=set(r.sample(P,6)); [st.add_tuple(*q) for q in sorted(have)]
    q=r.choice(sorted(have) if op=="remove" else [p for p in P if p not in have]); want=set(have); 
    if op=="add": want.add(q)
    if op=="remove": want.discard(q)
    f=dict(add=lambda:st.add_tuple(*q),remove=lambda:st.remove_tuple(*q),rebuild=lambda:rebuild_index(s,sid),catch_up=lambda:st.catch_up(batch=1))[op]
    d=r.random()*est[op]*1.05; box=[None]; t0=time.perf_counter()
    if mode=="signal":
        try:
            signal.setitimer(signal.ITIMER_REAL,max(d,1e-6)); f(); signal.setitimer(signal.ITIMER_REAL,0)
        except BaseException as x: box[0]=type(x).__name__
        finally:
            signal.setitimer(signal.ITIMER_REAL,0)
    else:
        def run():
            try: f()
            except BaseException as x: box[0]=type(x).__name__
        th=threading.Thread(target=run); th.start(); time.sleep(d); ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(th.ident),ctypes.py_object(Kill)); th.join()
    if box[0] is None: est[op]=.8*est[op]+.2*(time.perf_counter()-t0); s.close(); e.dispose(); continue
    hit+=1; C[op,box[0]]+=1; fail=[]
    try:
        nx=r.choice(["retry","other","read","commit"])
        if nx=="commit":
            try: s.commit()
            except Exception as x: C["user commit "+type(x).__name__]+=1; s.rollback()
        if nx=="read":
            st.check(*g[0])
        if nx=="other":
            z=r.choice([p for p in P if p not in want|have]); st.add_tuple(*z); want.add(z)
        if op!="rebuild" and op!="catch_up":
            try: f()
            except AdmissionRejected:
                if op=="add": raise
        elif op=="rebuild" and r.random()<.5: f()
        if not sync: st.catch_up()
        with Session(e) as z: now={x for x in P if six(x) in {key(a) for a in z.exec(select(R).where(R.store_id==sid))}}
        if now!=want: fail.append(("rows",now^want))
        o=Oracle(SC[k],[t(*six(x)) for x in now]); ex=[o.check(*six(x)) for x in g]; z=Store(Session(e),sid,sync=sync)
        for nm,v in dict(live=[st.widx.check(*six(x)) for x in g],pub=st.check_many(g),se=[st.source.check(*x) for x in g],re=[z.widx.check(*six(x)) for x in g]).items():
            if v!=ex: fail.append((nm,sum(a and not b for a,b in zip(v,ex)),sum(b and not a for a,b in zip(v,ex))))
        z.session.close()
    except SetEngineStateLost as x:
        tok=st.add_tuple(*r.choice([p for p in P if p not in want])); w=traceback.extract_tb(x.__traceback__)[0].line
        try: st.check(*g[0],at_least=tok); C["StateLost, public heals: "+w[:60]]+=1
        except BaseException as y: fail.append(("public NOT healed",type(y).__name__,w[:60]))
    except BaseException as x: fail.append((type(x).__name__,str(x)[:110],nx))
    if fail: bad.append((i,op,sync,box[0],nx,fail))
    del f; box=None
    try: s.close()
    except Exception: pass
    e.dispose(); s=st=None; gc.collect()
    if not url:
        for x in("","-journal"):
            if os.path.exists(db+x): os.remove(db+x)
print(zanzibar.__version__,mode,"interrupted",hit,"of",i,dict(C),"bad",len(bad)); [print("  ",b) for b in bad[:8]]
