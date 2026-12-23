import warnings,logging,tempfile; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; from sqlalchemy import event; from sqlalchemy.pool import QueuePool; import zanzibar; from zanzibar import Store
S="type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"
e=create_engine(f"sqlite:///{tempfile.mkdtemp(dir='.')}/x.db",poolclass=QueuePool,pool_size=1,max_overflow=0,pool_timeout=.2); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,"s",schema=S); st.add_tuple("user:bob","viewer","doc:1"); arm=[1]; hog=[]
@event.listens_for(e,"commit")
def k(c):
    if arm: arm.clear(); raise RuntimeError("ordinary failed commit")
@event.listens_for(e,"checkin")
def ci(d,r): pass
_r=s.rollback
def rb(): _r(); s.rollback=_r; hog.append(e.connect())     # another request takes the freed connection
s.rollback=rb
try: st.add_tuple("user:bob","banned","doc:1")
except Exception as x: print("block failed:",type(x).__name__,"| context:",type(x.__context__).__name__)
hog.pop().close(); print("retry",st.add_tuple("user:bob","banned","doc:1")); s.close(); print(zanzibar.__version__,"bob allowed:",Store(Session(e),"s").check("user:bob","viewer","doc:1"))
