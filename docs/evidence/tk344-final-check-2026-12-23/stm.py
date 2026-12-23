import sys,re,random,hashlib,warnings; warnings.simplefilter("ignore")
from sqlmodel import *; from sqlalchemy import event; from sqlalchemy.pool import StaticPool; import zanzibar; from zanzibar import Store; from zanzibar.store import *; from zanzibar.setengine import SetEngine; from schemas import *; from zanzibar.graphindex.outbox import prune_outbox
def six(q):
    def sp(u): ty,n=u.split(":"); n,_,p=n.partition("#"); return (p or "...",ty,n)
    return (*sp(q[0]),q[1],*q[2].split(":"))
u=sys.argv[1]; pg=u!="sqlite://"; L=[]; e=create_engine(u) if pg else create_engine(u,poolclass=StaticPool); (SQLModel.metadata.drop_all(e),SQLModel.metadata.create_all(e))
event.listen(e,"before_cursor_execute",lambda c,cu,q,p,*a:L.append(re.sub(r"\s+"," ",q)+"|"+(re.sub(r"[0-9a-f]{12,}","",repr(p)) if "datetime" not in repr(p) else ""))); event.listen(e,"commit",lambda c:L.append("COMMIT")); event.listen(e,"rollback",lambda c:L.append("ROLLBACK"))
def sec(n):
    print(n,len(L),hashlib.md5("\n".join(L).encode()).hexdigest()[:10],end=" ; "); 
    if len(sys.argv)>2: open(sys.argv[2]+n.replace(" ","_"),"w").write("\n".join(L))
    L.clear()
print(zanzibar.__version__,u[:6])
for k in SC:
    r=random.Random(3); P=pool(k); g=grid(k)
    for sync in(True,False):
        i=f"{k}{sync}"; st=Store(Session(e),i,schema=SC[k],sync=sync); H=[]
        for _ in range(30):
            q=r.choice(P)
            try: (st.remove_tuple if q in H else st.add_tuple)(*q); H.remove(q) if q in H else H.append(q)
            except ValueError: pass
        sync or st.catch_up(); sec(i+" writes")
        [st.check(*q) for q in g[:20]]; st.lookup("user:u1"); st.lookup_reverse(g[0][1],g[0][2]); st.expand(g[0][1],g[0][2]); st.refresh(); sec("reads")
    st=Store(Session(e),k+"True"); sec("open"); s=Session(e); rebuild_index(s,k+"True"); sec("rebuild"); rebuild_index(s,k+"True",bulk=False); sec("incr"); build_index(s,k+"True",index_store_id=k+"alt"); sec("alt")
    x=SetEngine(s,k+"se",SC[k]); [x.add_tuple(*six(q)) for q in P[:10]]; s.commit(); sec("se"); y=TupleSource(Session(e),k+"True"); [y.add(*q) for q in P[:12]]; y.session.commit(); sec("src")
print()
