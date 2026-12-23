import warnings,sys,time; warnings.simplefilter("ignore")
from sqlmodel import *; from sqlalchemy import event
import zanzibar; from zanzibar import Store; from zanzibar.store import rebuild_index
S="model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"
P="postgresql+psycopg2://postgres@127.0.0.1:55442/up"; print(zanzibar.__version__)
for name,mk in (("iso",lambda:create_engine(P,isolation_level="AUTOCOMMIT")),("exec",lambda:create_engine(P).execution_options(isolation_level="AUTOCOMMIT"))):
    try:
        e=mk(); SQLModel.metadata.create_all(e); st=Store(Session(e),"ac"+name+str(time.time()),schema=S); st.add_tuple("user:a","viewer","doc:1"); print(name,"Store works, check",st.check("user:a","viewer","doc:1"))
    except Exception as x: print(name,type(x).__name__,str(x)[:150]); continue
    try: rebuild_index(Session(mk()),st.store_id); print("  rebuild ok")
    except Exception as x: print("  rebuild",type(x).__name__)
    print("  after:",Store(Session(create_engine(P)),st.store_id).check("user:a","viewer","doc:1"))
@event.listens_for(Engine if 0 else create_engine("sqlite://"),"commit")
def _(c):pass
# interrupt inside a Store write
from sqlalchemy.pool import StaticPool
e=create_engine("sqlite://",poolclass=StaticPool); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,"k",schema=S); st.add_tuple("user:b","viewer","doc:1")
arm=[1]
@event.listens_for(e,"commit")
def c(conn):
    if arm: arm.clear(); raise KeyboardInterrupt
try: st.add_tuple("user:b","banned","doc:1")
except KeyboardInterrupt: print("KI (Ctrl-C / SystemExit from a timeout handler)")
s.rollback()
try: print("retry",st.add_tuple("user:b","banned","doc:1"))
except Exception as x: print(type(x).__name__,x)
print("bob after retry, reopened:",Store(Session(e),"k").check("user:b","viewer","doc:1"))
