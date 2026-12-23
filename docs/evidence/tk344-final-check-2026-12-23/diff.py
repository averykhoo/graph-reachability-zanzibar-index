import sys,random,warnings,logging,json; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; from sqlalchemy.pool import StaticPool; import zanzibar; from zanzibar.store import *; from zanzibar.setengine import SetEngine
def expr(r,avail,d=0):
    x=r.random()
    if d>1 or x<.45: return r.choice(avail)
    return f"({expr(r,avail,d+1)} {r.choice(['or','or','and','but not'])} {expr(r,avail,d+1)})"
def schema(r):
    D=["[user]","[user, group#member]","[user, user:*]"]; o="type user\ntype group\n  relations\n    define member: "+r.choice(["[user]","[user, group#member]"])+"\ntype folder\n  relations\n    define fv: "+r.choice(D)+"\n    define ban: [user]\n    define fx: "+expr(r,["fv","ban"])+"\ntype doc\n  relations\n    define parent: [folder]\n    define a: "+r.choice(D)+"\n    define b: "+r.choice(D)+"\n"
    av=["a","b","fv from parent","fx from parent"]
    for n in("c","d"): o+=f"    define {n}: {expr(r,av)}\n"; av.append(n)
    return o
out=[]; url=None if sys.argv[1]=="-" else sys.argv[1]; e=create_engine(url) if url else create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False}); SQLModel.metadata.create_all(e)
for i in range(int(sys.argv[2])):
    r=random.Random(9000+i); sc=schema(r); o=[]; sid=f"{zanzibar.__version__}{i}{sys.argv[3]}"; s=Session(e,autoflush=True,expire_on_commit=r.random()<.8); sync=r.random()<.6; U=["user:u0","user:u1","user:u2","user:*"]; G=["group:g0#member","group:g1#member"]
    try: st=Store(s,sid,schema=sc,sync=sync); o.append("open")
    except Exception as x: out.append([type(x).__name__]); s.rollback(); continue
    for _ in range(22):
        k=r.random(); q=r.choice([(r.choice(U+G),r.choice(["a","b"]),r.choice(["doc:0","doc:1"])),(r.choice(U+G),r.choice(["fv","ban"]),"folder:0"),("folder:0","parent",r.choice(["doc:0","doc:1"])),(r.choice(U+G),"member",r.choice(["group:g0","group:g1"]))])
        try:
            if k<.6: st.add_tuple(*q); o.append("+")
            elif k<.8: st.remove_tuple(*q); o.append("-")
            elif k<.85: st.catch_up(); o.append("c")
            elif k<.9: st.refresh(); o.append("r")
            elif k<.94: rebuild_index(s,sid); o.append("b")
            else: s.commit(); s.rollback(); o.append("u")
        except Exception as x: o.append(type(x).__name__)
    st.catch_up()
    for u in U[:3]+G:
        for rel,ob in[(a,b) for a in "abcd" for b in("doc:0","doc:1")]+[("fx","folder:0")]: o.append((st.check(u,rel,ob),st.source.check(u,rel,ob)))
    for rel in "cd":
        o.append(str(sorted(map(str,getattr(st.lookup_reverse(rel,"doc:0"),"nodes",[]) or []))))
    if sync: o.append(st.lag())
    s.close(); out.append(o)
json.dump(out,open(sys.argv[4],"w"))
print(zanzibar.__version__,len(out),sum(len(x) for x in out))
