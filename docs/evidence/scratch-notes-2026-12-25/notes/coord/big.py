import warnings,sys; warnings.simplefilter('ignore')
from sqlmodel import *
from zanzibar.store import Store,build_index
from zanzibar.graphindex import overlay
b=int(sys.argv[1]); name=sys.argv[2]
setattr(overlay,name,b)
D="""model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define e: [group#member]
    define no: [user]
    define x: [user]
    define view: e but not no
    define see: view but not x
"""
from zanzibar.store import TupleSource
def mk(s):
    from zanzibar.setengine import SetEngine
    build_index_ok=True
    return Store(s,'s',schema=D)
e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
N=300
with Session(e) as s:
    import inspect
    from zanzibar.setengine import SetEngine
    try: st=mk(s)
    except Exception as x: print(x, inspect.signature(Store)); raise
    for u in range(3): st.add_tuple('...','user',f'u{u}','member','group','in') 
    for d in range(N): st.add_tuple('member','group','out','e','doc',f'd{d}')
    s.commit()
    def n(): return sum(st.check('...','user',f'u{u}','see','doc',f'd{d}') for u in range(3) for d in range(N))
    print('before',n()); st.add_tuple('member','group','in','member','group','out'); s.commit(); print('joined',n(),3*N)
    st.remove_tuple('member','group','in','member','group','out'); s.commit(); print('left',n(),0)
