"""Interrupt between _put(mark) and `try:` in run_owned (one signal). rollback(), the advice of the message, does not clear the mark."""
import warnings,sys; warnings.simplefilter("ignore")
from sqlmodel import *; from zanzibar.store import Store,rebuild_index; from schemas import SC,pool; import zanzibar._interrupt as I
from sqlalchemy.pool import StaticPool
class Mine(SQLModel,table=True): id:int|None=Field(default=None,primary_key=True)
for what in("Store.add_tuple","rebuild_index"):
  for at in("before try","at _end, after the COMMIT"):
    e=create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False}); SQLModel.metadata.create_all(e); s=Session(e); P=pool("ban"); st=Store(s,"a",schema=SC["ban"]); st.add_tuple(*P[0])
    if at=="before try":
        class S:
            def exc_info(*a): I.sys=sys; raise KeyboardInterrupt
        I.sys=S()
    else:
        real=I._end
        def end(*a): I._end=real; raise KeyboardInterrupt
        I._end=end
    try: st.add_tuple(*P[1]) if "add" in what else rebuild_index(s,"a")
    except KeyboardInterrupt: pass
    out=[]
    for i in range(4):
        s.rollback(); s.add(Mine())
        try: s.commit(); out.append("committed")
        except Exception as x: out.append(type(x).__name__)
        if i==2: s.rollback(); st.add_tuple(*P[2]); out.append("Store write")
    print(what,"|",at,"|",out)
