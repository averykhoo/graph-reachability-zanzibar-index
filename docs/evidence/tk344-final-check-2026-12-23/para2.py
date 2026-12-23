import warnings,logging; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; from sqlalchemy import delete as D; from sqlalchemy.pool import StaticPool; import zanzibar; from zanzibar import Store; from zanzibar.store import *; from zanzibar.graphindex.outbox import prune_outbox,outbox_watermark; from zanzibar.graphindex import Edge
import zanzibar.store.build as B
S="type user\ntype group\n  relations\n    define member: [user, group#member]\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user, group#member] but not banned\n"
def mk(lv):
    e=create_engine("sqlite://",poolclass=StaticPool); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,"s",schema=S,paranoia=lv); st.add_tuple("user:a","member","group:g"); st.add_tuple("group:g#member","member","group:h"); st.add_tuple("user:b","viewer","doc:1"); return s,st
def t(f):
    try: return f()
    except BaseException as x: return type(x).__name__+": "+str(x)[:90]
for lv in("off","residue","full","fixpoint"):
    s,st=mk(lv)
    def a(): x=s.exec(select(Edge).where(Edge.store_id=="s",Edge.direct_edge_count==0,Edge.derived==False)).first(); assert x; s.delete(x); s.commit(); return "committed"
    ra=t(a)
    s,st=mk(lv)
    def b():
        w0=outbox_watermark(s,"s"); st.widx.add_tuple(...,"user","z","member","group","h"); st.widx.add_tuple("member","group","h","member","group","k"); st.proc.run_cascade(w0); n=prune_outbox(s,"s",outbox_watermark(s,"s")); s.commit(); return "committed, pruned %d"%n
    rb=t(b)
    s,st=mk(lv); real=B.bulk_build
    def bad(*k,**q): r=real(*k,**q); s.flush(); x=s.exec(select(Edge.id).where(Edge.store_id=="s",Edge.direct_edge_count==0,Edge.derived==False)).first(); assert x; s.execute(D(Edge).where(Edge.id==x)); return r
    B.bulk_build=bad; rd=t(lambda:rebuild_index(s,"s") and "committed"); B.bulk_build=real
    s,st=mk(lv); rg=t(lambda:rebuild_index(s,"s") and "committed")
    print(zanzibar.__version__,lv,"| lost closure row:",ra,"| prune own:",rb,"| bad bulk:",rd,"| good bulk:",rg)
