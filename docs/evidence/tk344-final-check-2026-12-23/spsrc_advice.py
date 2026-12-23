"""SQLite: an interrupt caught inside, or leaving, a savepoint that is the transaction's first statement; then a rebuild."""
import warnings,logging,os,tempfile; warnings.simplefilter("ignore"); logging.disable(50)
from sqlmodel import *; from zanzibar.store import *
S="type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n"
Q=("user:bob","viewer","doc:1"); B=("user:bob","banned","doc:1")
for leaves in(False,True):
    d=tempfile.mkdtemp(); e=create_engine(f"sqlite:///{d}/x.db"); SQLModel.metadata.create_all(e)
    st=Store(Session(e),"a",schema=S,sync=False); st.add_tuple(*Q); st.catch_up(); s=Session(e); src=TupleSource(s,"a"); s.rollback()
    real=TupleSource._append
    def cut(*a,**k): raise KeyboardInterrupt
    TupleSource._append=cut
    try:
        with s.begin_nested():
            try: src.add(*B)
            except KeyboardInterrupt:
                if leaves: raise
    except KeyboardInterrupt: pass
    TupleSource._append=real
    try: s.commit(); c="ok"
    except Exception as x: c=type(x).__name__
    s.rollback(); src=TupleSource(Session(e),"a"); src.add(*B); src.session.commit() if hasattr(src,"session") else src._session.commit()
    st=Store(Session(e),"a",sync=False); st.catch_up(); a=st.check(*Q); st.session.close()
    with Session(e) as q: rebuild_index(q,"a")
    print("leaves the block" if leaves else "caught inside","| commit:",c,"| blocked bob allowed after writing it again:",a,"| after rebuild:",Store(Session(e),"a",sync=False).check(*Q))
