import warnings,sys,time; warnings.simplefilter("ignore")
from sqlmodel import *; from sqlalchemy import event; from sqlalchemy.pool import NullPool,StaticPool,QueuePool; import zanzibar
from zanzibar import Store; from zanzibar.store import *; from zanzibar.setengine import SetEngine
from zanzibar.graphindex import Edge
U=sys.argv[1]; pg=U.startswith("post"); S="type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"; n=0; print(zanzibar.__version__,U[:8])
A="AUTOCOMMIT"
base=create_engine(U); SQLModel.metadata.create_all(base)
def drv(set_):
    e=create_engine(U); event.listen(e,"connect",lambda d,r:set_(d)); return Session(e)
def begin():
    e=create_engine(U); event.listen(e,"connect",lambda d,r:setattr(d,"isolation_level",None)); event.listen(e,"begin",lambda c:c.exec_driver_sql("BEGIN")); return Session(e)
def pre():
    s=Session(create_engine(U)); s.connection(execution_options={"isolation_level":A}); return s
def pre2():
    s=Session(create_engine(U)); s.exec(select(Edge)).first(); s.commit(); s.connection(execution_options={"isolation_level":A}); s.exec(select(Edge)).first(); return s
def outer():
    c=create_engine(U).connect(); s=Session(c); s._t=c.begin(); return s
W={"engine":lambda:Session(create_engine(U,isolation_level=A)),"engine.exec_opts":lambda:Session(create_engine(U).execution_options(isolation_level=A)),"create_engine(execution_options)":lambda:Session(create_engine(U,execution_options={"isolation_level":A})),
"connection":lambda:Session(create_engine(U).connect().execution_options(isolation_level=A)),"session.connection":pre,"session.connection used":pre2,"driver":lambda:drv(lambda d:setattr(d,"autocommit" if pg else "isolation_level",True if pg else None))}
if not pg: W["py312 autocommit=True"]=lambda:Session(create_engine(U,connect_args={"autocommit":True}))
OK={"plain":lambda:Session(create_engine(U)),"nullpool":lambda:Session(create_engine(U,poolclass=NullPool)),"pool":lambda:Session(create_engine(U,poolclass=QueuePool,pool_size=1,max_overflow=0,pool_pre_ping=True)),"autoflush off":lambda:Session(create_engine(U),autoflush=False),
"joined conn":lambda:Session(create_engine(U).connect()),"joined outer txn":outer,"joined ctrl":lambda:Session(create_engine(U).connect(),join_transaction_mode="control_fully"),"expire":lambda:Session(create_engine(U),expire_on_commit=False)}
if pg: OK|={"RC":lambda:Session(create_engine(U,isolation_level="READ COMMITTED")),"RR":lambda:Session(create_engine(U,isolation_level="REPEATABLE READ")),"SER":lambda:Session(create_engine(U,isolation_level="SERIALIZABLE"))}
else: OK|={"BEGIN listener":begin,"autocommit=False":lambda:Session(create_engine(U,connect_args={"autocommit":False})),"IMMEDIATE":lambda:Session(create_engine(U,connect_args={"isolation_level":"IMMEDIATE"})),"SER":lambda:Session(create_engine(U,isolation_level="SERIALIZABLE")),"READ UNC":lambda:Session(create_engine(U,isolation_level="READ UNCOMMITTED"))}
def snap(i): 
    with base.connect() as c: return [c.exec_driver_sql(f"select count(*) from {t} where {k}='{i}'").scalar() for t,k in (("zanzibar_edge","store_id"),("zanzibar_node","store_id"),("zanzibar_residue","store_id"),("zanzibar_index_cursor","index_store_id"),("zanzibar_schema_record","store_id"),("zanzibar_store","id"),("zanzibar_tuple_log","store_id"))]
for grp,ways in(("MUST REFUSE",W),("MUST WORK",OK)):
    for w,mk in ways.items():
        out=[]
        for call in("rebuild","build","adopt"):
            for bulk in(True,False):
                n+=1; i=f"q{time.time()}{n}"; b=Session(base)
                if call=="adopt": x=SetEngine(b,i,S); [x.add_tuple("...","user",u,"viewer","doc","1") for u in "ab"]; b.commit()
                else:
                    if call=="rebuild": st=Store(b,i,schema=S); [st.add_tuple("user:"+u,"viewer","doc:1") for u in "ab"]
                    else: save_schema(b,i,S); b.commit(); x=TupleSource(b,i); [x.add("user:"+u,"viewer","doc:1") for u in "ab"]; b.commit()
                b.close(); p=snap(i)
                try:
                    s=mk(); (rebuild_index(s,i,bulk=bulk) if call=="rebuild" else build_index(s,i,bulk=bulk) if call=="build" else Store.adopt(s,i,schema=S,bulk=bulk)); r="ok"
                    if hasattr(s,"_t"): s.commit(); s._t.commit()
                except Exception as x: r=type(x).__name__
                try: s.close(); (s.get_bind().close() if w.startswith(("joined","connection")) else s.get_bind().dispose())
                except Exception: pass
                q=snap(i); out.append(r+("" if (q==p)==(r!="ok") or call=="rebuild" and r=="ok" and q==p else f" CHANGED{p}{q}"))
        print(grp,w,":",out if len(set(out))>1 else out[0]+" x6")
