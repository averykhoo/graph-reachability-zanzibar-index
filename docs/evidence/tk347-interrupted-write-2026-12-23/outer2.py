import warnings,sys,time; warnings.simplefilter("ignore")
from sqlmodel import *; import zanzibar; from zanzibar import Store; from zanzibar.store import *
S="type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"
e=create_engine("postgresql+psycopg2://postgres@127.0.0.1:55442/up"); SQLModel.metadata.create_all(e)
for how in("none","refresh","new object"):
  for kind in("Store","TupleSource"):
    i=f"o{time.time()}"; z=Store(Session(e),i,schema=S); z.add_tuple("user:bob","viewer","doc:1"); z.session.close()
    c=e.connect(); t=c.begin(); s=Session(c); m=lambda:Store(s,i) if kind=="Store" else TupleSource(s,i); st=m(); add=lambda x:(x.add_tuple if kind=="Store" else x.add)("user:bob","banned","doc:1")
    add(st); s.commit(); t.rollback(); t=c.begin()
    try:
        if how=="refresh": (st.refresh if kind=="Store" else st.refresh_evaluator)()
        if how=="new object": s.close(); s=Session(c); st=m()
        r=add(st); s.commit(); t.commit()
    except Exception as x: r=type(x).__name__+str(x)[:80]; t.rollback()
    c.close(); z=Store(Session(e),i); z.catch_up(); print(zanzibar.__version__,kind,how,"retry",r,"| bob allowed:",z.check("user:bob","viewer","doc:1")); z.session.close()
