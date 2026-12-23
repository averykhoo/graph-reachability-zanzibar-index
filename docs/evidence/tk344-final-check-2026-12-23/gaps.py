import warnings,logging; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; from sqlalchemy import text; from zanzibar.store import *; from zanzibar.setengine import SetEngine; import zanzibar.setengine.engine as E; from schemas import SC,pool; from sqlalchemy import event
P=pool("ban")
e=create_engine("sqlite:///gap.db"); SQLModel.metadata.create_all(e); st=Store(Session(e),"a",schema=SC["ban"],sync=False); c=e.connect(); t=c.begin(); s=Session(c,join_transaction_mode="rollback_only"); src=TupleSource(s,"a"); real=TupleSource._append
def cut(*a,**k): raise KeyboardInterrupt
TupleSource._append=cut
try: src.add(*P[0])
except KeyboardInterrupt: pass
TupleSource._append=real
try: s.commit(); print("session.commit passed")
except Exception as x: print("session.commit:",type(x).__name__)
s.flush(); t.commit(); c.close(); print("Connection commit stored half (declared gap):",len(Session(e).exec(text("select * from zanzibar_relation_tuple")).all()),"tuple",len(Session(e).exec(text("select * from zanzibar_tuple_log")).all()),"log")
