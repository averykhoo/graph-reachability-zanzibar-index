import warnings; warnings.simplefilter('ignore')
from sqlmodel import Session,SQLModel,create_engine; from sqlalchemy.pool import StaticPool
from zanzibar.store import Store
T="""model
  schema 1.1
type user
type folder
  relations
    define x: [user]
    define a: [user] but not x
    define b: [user] but not a
    define c: [user] but not b
type doc
  relations
    define parent: [folder]
    define y: [user]
    define v: c from parent but not y
"""
e=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False}); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,'x',schema=T,sync=False)
U=('...','user','u')
for r in 'abc': st.add_tuple(*U,r,'folder','f')
st.catch_up(); print('c before',st.check(*U,'c','folder','f'))
st.add_tuple('...','folder','f','parent','doc','d'); st.add_tuple(*U,'x','folder','f')   # a no, b yes, c no
try: st.catch_up(); print('v',st.check(*U,'v','doc','d'),'truth',st.source.check(*U,'v','doc','d'),'c',st.check(*U,'c','folder','f'))
except Exception as x: print(type(x).__name__,str(x)[:200])
