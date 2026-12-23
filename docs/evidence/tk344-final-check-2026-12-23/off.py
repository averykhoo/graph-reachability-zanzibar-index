# phase w (0.1.3): each listed call with autoflush off, everything else on; phase c (0.1.4): compare, follow note, compare
import sys,random,warnings,collections,json,re,textwrap; warnings.simplefilter("ignore"); sys.path[:0]=["../vfy344b/tests"]
from sqlmodel import *; import zanzibar; from zanzibar import Store; from zanzibar.store import *; from zanzibar.setengine import SetEngine; from schemas import *; from oracle import Oracle,t
from zanzibar.store.schema_io import open_graph_index
def six(q):
    def sp(u): ty,n=u.split(":"); n,_,p=n.partition("#"); return (p or "...",ty,n)
    return (*sp(q[0]),q[1],*q[2].split(":"))
op,url=sys.argv[1:3]; e=create_engine(url); C=collections.defaultdict(collections.Counter)
H=["worker only","async writer only","open+refresh","rebuild bulk","rebuild incr","build alt bulk","build alt incr","adopt incr","adopt bulk"]
if op=="w":
    SQLModel.metadata.create_all(e); M={}
    for h in H:
        for i in range(40):
            sid=f"{h}{i}"; r=random.Random(i); k=list(SC)[i%4]; T=r.sample(pool(k),14); gone=[]; ix=sid; on=Session(e); of=Session(e,autoflush=False)
            try:
                if h.startswith("adopt"):
                    x=SetEngine(on,sid,SC[k]); [x.add_tuple(*six(q)) for q in T]; on.commit(); on.close(); Store.adopt(of,sid,schema=SC[k],bulk="bulk" in h)
                else:
                    asy=h in("worker only","async writer only"); st=Store(of if h=="async writer only" else on,sid,schema=SC[k],sync=not asy)
                    for n,q in enumerate(T):
                        st.add_tuple(*q)
                        if h=="open+refresh" and n%5==0: Store(of,sid).refresh()
                        if asy and n%5==4: w=Store(on if h!="worker only" else of,sid,sync=False) if h=="worker only" else Store(Session(e),sid,sync=False); w.catch_up(); w.session.close()
                    if asy: w=Store(of if h=="worker only" else Session(e),sid,sync=False); w.catch_up(); w.session.close()
                    on.close()
                    if h.startswith("rebuild"): rebuild_index(of,sid,bulk="bulk" in h)
                    if h.startswith("build"): ix="ALT"+sid; build_index(of,sid,index_store_id=ix,bulk="bulk" in h)
            except Exception as x: C[h][type(x).__name__]+=1; of.rollback(); on.rollback()
            finally: on.close(); of.close()
            M[sid]=dict(h=h,k=k,ix=ix)
    json.dump(M,open("off.json","w")); print(zanzibar.__version__,{k:dict(v) for k,v in C.items()})
else:
    from zanzibar.setengine import RelationTuple as R; from zanzibar.store.models import IndexCursor
    block=textwrap.dedent(re.search(r"   ```python\n(.*?)   ```",open("../vfy344b/CHANGELOG.md").read(),re.S)[1]); M=json.load(open("off.json"))
    for ph in("before","after"):
        C.clear()
        if ph=="after":
            with Session(e) as s: curs=[(c.source_store_id,c.index_store_id) for c in s.exec(select(IndexCursor))]
            for a,b in curs: exec(block.replace("DATABASE_URL","url").replace('rebuild_index(session, "my-app")',"rebuild_index(session, a, index_store_id=b)") if a!=b else block.replace("DATABASE_URL","url").replace("my-app",a),dict(url=url,a=a,b=b))
        for sid,m in M.items():
            with Session(e) as s:
                rows=[t(r.subject_predicate,r.subject_type,r.subject_name,r.relation,r.object_type,r.object_name) for r in s.exec(select(R).where(R.store_id==sid))]
                if not s.exec(select(IndexCursor).where(IndexCursor.index_store_id==m["ix"])).first(): C[m["h"]]["no index"]+=1; continue
                w=open_graph_index(s,m["ix"])[0]; o=Oracle(SC[m["k"]],rows)
                for q in grid(m["k"]): a,b=w.check(*six(q)),o.check(*six(q)); C[m["h"]]["ALLOW"]+=a and not b; C[m["h"]]["DENY"]+=b and not a
        print(ph,{k:dict(v) for k,v in C.items()})
