import warnings,sys; warnings.simplefilter("ignore")
from sqlmodel import *; from sqlalchemy import event,text
import zanzibar; from zanzibar import Store; from zanzibar.store import *; from zanzibar.store import rebuild_index
from zanzibar.graphindex import Edge,Node
S="model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"
for url in ("sqlite:////"+sys.argv[1].lstrip("/"),"postgresql+psycopg2://postgres@127.0.0.1:55442/up"):
  for iso in (None,"AUTOCOMMIT"):
    base=create_engine(url); SQLModel.metadata.create_all(base); sid="atom"+str(iso)
    st=Store(Session(base),sid,schema=S); [st.add_tuple(f"user:u{i}","viewer","doc:1") for i in range(5)]; st.session.close()
    snap=lambda:[(len(s.exec(select(Edge).where(Edge.store_id==sid)).all()),len(s.exec(select(Node).where(Node.store_id==sid)).all())) for s in [Session(base)]]
    e=create_engine(url,isolation_level=iso) if iso else create_engine(url); n=[0]
    b=snap()
    @event.listens_for(e,"before_cursor_execute")
    def f(c,cu,q,*a):
        if q.upper().startswith("INSERT INTO ZANZIBAR_EDGE") : raise RuntimeError("boom")
    try: 
        with Session(e) as s: rebuild_index(s,sid)
    except Exception as x: print(url[:8],iso,type(x).__name__,str(x)[:90])
    print("  before",b,"after",snap(), "check u1", Store(Session(base),sid).widx.check("...","user","u1","viewer","doc","1"))
    # pending row, unknown id, success commits by itself
    e2=create_engine(url)
    with Session(e2) as s:
        try: rebuild_index(s,"nosuch")
        except Exception as x: print("  nosuch:",type(x).__name__,str(x)[:120])
    with Session(e2) as s: rebuild_index(s,sid)
    print("  rebuilt, seen elsewhere",snap())
    live=Store(Session(e2),sid)
    with Session(e2) as s: rebuild_index(s,sid)
    live.refresh(); print("  live after refresh",live.check("user:u1","viewer","doc:1"), live.add_tuple("user:u1","banned","doc:1") and live.check("user:u1","viewer","doc:1"))
