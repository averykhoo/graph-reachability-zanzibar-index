"""Raise an interrupt at the N-th executed line of zanzibar / SQLAlchemy orm+engine+pool code; and again M lines later."""
import sys
M=sys.monitoring; TID=4; M.use_tool_id(TID,"inj"); L=M.events.LINE
FILES=("/zanzibar/","/sqlalchemy/orm/session.py","/sqlalchemy/orm/state_changes.py","/sqlalchemy/engine/base.py","/sqlalchemy/engine/default.py","/sqlalchemy/pool/base.py","/sqlalchemy/orm/persistence.py","/sqlalchemy/orm/unitofwork.py","/sqlalchemy/util/langhelpers.py","/sqlalchemy/event/attr.py")
st=dict(n=0,plan=[],exc=None,hits=[])
def line(code,no):
    f=code.co_filename
    if not any(x in f for x in FILES): return M.DISABLE
    st["n"]+=1
    if st["plan"] and st["n"]>=st["plan"][0]:
        st["plan"].pop(0); st["n"]=0
        st["hits"].append(f"{f.split('site-packages/')[-1]}:{code.co_name}:{no}"); raise st["exc"]()
M.register_callback(TID,L,line)
class Inj:
    def __init__(s,plan,exc=KeyboardInterrupt): s.plan=list(plan); s.exc=exc
    def __enter__(s): st.update(n=0,plan=s.plan,exc=s.exc,hits=[]); M.set_events(TID,L); return st
    def __exit__(s,*a): M.set_events(TID,0); st["plan"]=[]; return False
