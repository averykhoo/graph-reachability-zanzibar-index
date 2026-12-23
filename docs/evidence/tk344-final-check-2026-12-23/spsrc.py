"""SQLite, default driver settings. TupleSource write cut off once inside a savepoint that is the transaction's first statement; the interrupt is caught inside the block."""
import warnings,logging,os; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; import zanzibar; from zanzibar.store import *; from zanzibar.setengine import RelationTuple as R; from zanzibar.store.models import TupleLog
S="type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"
Q=("user:bob","viewer","doc:1"); B=("user:bob","banned","doc:1")
for earlier in(False,True):
    if os.path.exists("sps.db"): os.remove("sps.db")
    e=create_engine("sqlite:///sps.db"); SQLModel.metadata.create_all(e); st=Store(Session(e),"a",schema=S,sync=False); st.add_tuple(*Q); st.catch_up(); s=Session(e); src=TupleSource(s,"a"); s.rollback(); o=[]
    if earlier: src.add("user:amy","viewer","doc:1")
    real=TupleSource._append
    def cut(*a,**k): raise KeyboardInterrupt
    TupleSource._append=cut
    with s.begin_nested():
        try: src.add(*B)
        except KeyboardInterrupt: o.append("interrupt caught")
    TupleSource._append=real
    try: s.commit(); o.append("commit ok")
    except Exception as x: o.append("commit "+type(x).__name__); s.rollback()
    z=Session(e); o.append(("banned stored",z.exec(select(R).where(R.relation=="banned")).first() is not None,"logged",z.exec(select(TupleLog).where(TupleLog.relation=="banned")).first() is not None)); z.close()
    for _ in range(2):
        try: src.add(*B); s.commit(); o.append("write again ok"); break
        except Exception as x: o.append("again "+type(x).__name__); s.rollback(); src.refresh_evaluator()
    st=Store(Session(e),"a",sync=False); st.catch_up(); print(zanzibar.__version__,"earlier write in the transaction" if earlier else "savepoint first",o,"| bob allowed:",st.check(*Q),"lag",st.lag()); os.remove("sps.db")
