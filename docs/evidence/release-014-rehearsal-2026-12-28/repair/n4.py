"""Node rows held on a writing session (0.1.3), then repair.  n4.py DSN break|repair"""
import sys, warnings, itertools; warnings.simplefilter('ignore')
from sqlmodel import SQLModel, Session, create_engine, select
from sqlalchemy import text
from zanzibar import Store
from zanzibar.store import rebuild_index
from zanzibar.setengine.models import RelationTuple
from zanzibar.graphindex.models import Node
SC='''
model
  schema 1.1
type user
type doc
  relations
    define blocked: [user]
    define viewer: [user, user:*] but not blocked
'''
e=create_engine(sys.argv[1]); SQLModel.metadata.create_all(e)
Q=[('user:al','viewer','doc:1'),('user:al','viewer','doc:2'),('user:bo','viewer','doc:1')]
if sys.argv[2]=='break':
    with Session(e) as s:
        st=Store(s,'n',schema=SC); st.add_tuple('user:*','viewer','doc:1'); st.add_tuple('user:*','viewer','doc:2'); st.add_tuple('user:al','blocked','doc:1')
    with Session(e, expire_on_commit=False) as s:
        st=Store(s,'n'); held=s.exec(select(Node)).all(); 
        if e.dialect.name=='sqlite': s.commit()
        with Session(e) as o: Store(o,'n').add_tuple('user:al','blocked','doc:2')
        try: st.add_tuple('user:bo','blocked','doc:1'); st.remove_tuple('user:al','blocked','doc:1')
        except Exception as x: print('raised',type(x).__name__,str(x)[:120]); s.rollback()
        try: st.remove_tuple('user:al','blocked','doc:1')
        except Exception as x: print('raised',type(x).__name__,str(x)[:120]); s.rollback()
else:
    with Session(e) as s: rebuild_index(s,'n')
with Session(e) as s:
    st=Store(s,'n'); print(sys.argv[2],[ (q[0],q[2],st.check(*q)) for q in Q], sorted((r.subject_name,r.relation,r.object_name) for r in s.exec(select(RelationTuple))))
    if sys.argv[2]!='break':
        st=Store(s,'n',paranoia='full'); st.add_tuple('user:zz','blocked','doc:1'); print('full audit ok')
