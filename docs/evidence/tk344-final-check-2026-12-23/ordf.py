import sys,warnings,logging,os,threading,time; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; from sqlalchemy import event,text; import zanzibar; from zanzibar.store import *; from zanzibar.setengine import SetEngine; from schemas import SC,pool
url=sys.argv[1]; pg=url!="-"
class Mine(SQLModel,table=True): id:int|None=Field(default=None,primary_key=True); tag:str=""
if not pg and os.path.exists("ordf.db"): os.remove("ordf.db")
mk=lambda **k:create_engine(url if pg else "sqlite:///ordf.db",**k,**({} if pg else {"connect_args":{"timeout":.1}})); E=mk(); SQLModel.metadata.create_all(E); P=pool("ban"); n=0
def T(label,cause,kind="Store",sync=True,after=("rollback-less","own commit","write"),env={}):
    global n; n+=1; sid=f"o{n}-{os.getpid()}-{zanzibar.__version__}"; e=mk(); s=Session(e); old=dict(os.environ); os.environ.update(env)
    try:
        if kind=="Store": st=Store(s,sid,schema=SC["ban"],sync=sync); add,rem=st.add_tuple,st.remove_tuple
        elif kind=="TupleSource": save_schema(s,sid,SC["ban"]); s.commit(); st=TupleSource(s,sid); add,rem=st.add,st.remove
        else:
            st=SetEngine(s,sid,SC["ban"]); six=lambda f:lambda u,r,o:f("...",*u.split(":"),r,*o.split(":")); add,rem=six(st.add_tuple),six(st.remove_tuple)
        A=("user:u1","viewer","doc:d1"); add(*A); s.commit(); out=[]
        try: cause(e,s,st,add,rem); out.append("no error")
        except BaseException as x: out.append(type(x).__name__)
        for step in after:
            try:
                if step=="own commit": s.add(Mine()); s.commit()
                elif step=="write": add("user:u2","viewer","doc:d1"); s.commit()
                else: s.commit()
                out.append("ok")
            except Exception as x: out.append(type(x).__name__); s.rollback()
        print(f"{label:34}{kind:12}",*out)
    except BaseException as x: print(label,kind,"SETUP",type(x).__name__,str(x)[:80])
    finally:
        os.environ.clear(); os.environ.update(old)
        try: s.close()
        except Exception: pass
        e.dispose()
def refused(e,s,st,add,rem): add("user:u1","nosuch","doc:d1")
def gone(e,s,st,add,rem): rem("user:u7","viewer","doc:d1")
def busy(e,s,st,add,rem):
    if pg: s.execute(text("set statement_timeout=300")); s.commit(); event.listen(e,"begin",lambda c:c.exec_driver_sql("set statement_timeout=300"))
    z=Session(E); z.execute(text("update zanzibar_store set description=description" if pg else "create table if not exists zz(a int)")); pg or z.execute(text("insert into zz values(1)")); 
    if pg: z.execute(text("update zanzibar_schema_record set created_at=created_at"))
    try: add("user:u3","viewer","doc:d1")
    finally: z.rollback(); z.close()
def once(name,exc):
    def f(e,s,st,add,rem):
        arm=[1]
        def h(c,*a):
            if arm: arm.clear(); raise exc("x",{},Exception("boom")) if exc is not RuntimeError else exc("x")
        event.listen(e,name,h)
        try: add("user:u3","viewer","doc:d1"); s.commit()
        finally: event.remove(e,name,h)
    return f
def lost(e,s,st,add,rem):
    arm=[1]
    def h(c,cu,q,*a):
        if arm and "INSERT" in q: 
            arm.clear(); c.connection.dbapi_connection.close()
    event.listen(e,"before_cursor_execute",h)
    try: add("user:u3","viewer","doc:d1"); s.commit()
    finally: event.remove(e,"before_cursor_execute",h)
def inhandler(e,s,st,add,rem):
    try: raise KeyboardInterrupt
    except KeyboardInterrupt: rem("user:u7","viewer","doc:d1")
def ctxki(e,s,st,add,rem):
    try: raise KeyboardInterrupt
    except KeyboardInterrupt as k: pass
    x=ValueError("mine"); x.__context__=KeyboardInterrupt()
    event.listen(e,"commit",h:=lambda c:(_ for _ in()).throw(x))
    try: add("user:u3","viewer","doc:d1"); s.commit()
    finally: event.remove(e,"commit",h)
def fan(e,s,st,add,rem):
    for i in range(6): add(f"user:v{i}","member","group:g1")
    s.commit()
    for i in range(6): add("group:g1#member","viewer",f"doc:w{i}")
from sqlalchemy.exc import IntegrityError,OperationalError
for k in("Store","TupleSource","SetEngine"):
    for l,c in dict(refused=refused,absent=gone,busy=busy,integrity=once("before_cursor_execute",IntegrityError),failed_commit=once("commit",RuntimeError),opfail=once("before_cursor_execute",OperationalError),lost_connection=lost,refusal_in_KI_handler=inhandler,error_with_KI_context=ctxki).items(): T(l,c,k)
T("fanout",fan,"Store",env={"ZANZIBAR_MAX_CLOSURE_FANOUT":"3"})
for nm in("catch_up","refresh","check","rebuild"):
    def f(e,s,st,add,rem):
        arm=[1]
        def h(c,*a):
            if arm: arm.clear(); raise OperationalError("x",{},Exception("boom"))
        event.listen(e,"before_cursor_execute",h)
        try: dict(catch_up=st.catch_up,refresh=st.refresh,check=lambda:st.check("user:u1","viewer","doc:d1",at_least=1),rebuild=lambda:rebuild_index(s,st.store_id))[nm]()
        finally: event.remove(e,"before_cursor_execute",h)
    T("opfail "+nm,f,"Store",nm!="catch_up")
