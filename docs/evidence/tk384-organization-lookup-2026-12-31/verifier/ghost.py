import warnings; warnings.simplefilter('ignore')
from sqlmodel import SQLModel, Session, create_engine
from zanzibar import Store
from tests.oracle import Oracle, OracleTuple
S="""model
  schema 1.1
type user
type org
  relations
    define member: [user]
    define banned: [user]
    define ok: member but not banned
type team
  relations
    define member: [user]
    define ok: member
type doc
  relations
    define src: [org, team:*]
    define banned: [user]
    define view: ok from src but not banned
"""
T=[('...','team','*','src','doc','1'),('...','user','u','member','team','t')]
e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
with Session(e) as s:
    st=Store(s,'x',schema=S)
    for t in T: st.add_tuple(*t)
    s.commit()
    o=Oracle(S,[OracleTuple(*t) for t in T])
    for n in ('t','ghost'):
        r=st.lookup('member','team',n)
        q=('member','team',n,'view','doc','1')
        print(n,'lookup',sorted(st.result_keys(r)),'check',st.check(*q),'oracle',o.check(*q),'bitmap',list(st.lookup_bitmap('member','team',n,object_type='doc',relation='view').ids) if hasattr(st.lookup_bitmap('member','team',n,object_type='doc',relation='view'),'ids') else st.lookup_bitmap('member','team',n,object_type='doc',relation='view'))
        try: print('  setengine', sorted(st.source.engine.result_keys(st.source.engine.lookup('member','team',n))))
        except Exception as x: print(x)
