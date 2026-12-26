import os,sys,warnings; warnings.simplefilter('ignore')
from sqlmodel import Session,SQLModel,create_engine,select
from sqlalchemy.pool import StaticPool
from zanzibar.store import Store
from zanzibar.graphindex.models import Edge
B=int(os.environ.get('BOUND',5)); N=int(os.environ.get('N',8))
try:
    from zanzibar.graphindex import overlay; overlay.PAIRS_IN_MEMORY=B
except ImportError: pass
T="""model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define banned: [user]
    define viewer: [user, group#member] but not banned
    define plain: [user, group#member]
"""
e=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False}); SQLModel.metadata.create_all(e)
s=Session(e); st=Store(s,'x',schema=T,sync=False)
for i in range(N): st.source.add('...','user',f'u{i}','member','group','g') if False else st.add_tuple('...','user',f'u{i}','member','group','g')
st.add_tuple('...','user','u1','member','group','other'); st.catch_up()
st.remove_tuple('...','user','u1','member','group','g'); st.add_tuple('...','user','u1','member','group','g')
st.add_tuple('member','group','g',os.environ.get('REL','plain'),'doc','d')
if os.environ.get('ROUTE')=='catch':
    print('catch_up',st.catch_up())
else:
    s.close(); s=Session(e); st=Store(s,'x',sync=True)
    print('lag',st.lag())
    try: st.add_tuple('...','user','z','plain','doc','d2'); print('write ok, lag',st.lag())
    except Exception as x: print('WRITE REFUSED',type(x).__name__,str(x)[:400])
    try: st.refresh(); print('refresh ok')
    except Exception as x: print('REFRESH',type(x).__name__,str(x)[:300])
print('u1 plain d',st.check('...','user','u1','plain','doc','d'),'lag',st.lag())
