"""What a changed SQLAlchemy would do. Mode 'renamed': state has no committed_state. Mode 'moved': the dict store no longer reaches the attribute."""
import sys,warnings;warnings.filterwarnings('ignore')
from sqlmodel import Session,SQLModel,create_engine,select
from sqlalchemy import func
import zanzibar
from zanzibar import Store
from zanzibar.graphindex import overlay
from zanzibar.graphindex.models import Node
mode=sys.argv[1]
class NoAttr:
    expired_attributes=()
class Shadow:
    def __init__(s,n): s.__dict__['n']=n
if mode=='renamed': overlay.instance_state=lambda n: NoAttr()
if mode=='moved': overlay._set_counts=lambda n,c,i: None      # the store lands where nothing reads it
S='''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define blocked: [user]
    define viewer: [user, group#member] but not blocked
'''
import inspect
e=create_engine('sqlite://');SQLModel.metadata.create_all(e)
with Session(e) as s:
    st=Store(s,'x',schema=S)
    try:
        for g in ('g1','g2','g3'):
            st.add_tuple('...','user','u',"member",'group',g); st.add_tuple('member','group',g,'viewer','doc','d')
        st.add_tuple('...','user','u','viewer','doc','d')
        st.remove_tuple('member','group','g1','viewer','doc','d')
        st.remove_tuple('...','user','u','viewer','doc','d')
        s.commit()
        print(mode,'writes ok; check',st.check('...','user','u','viewer','doc','d'))
    except Exception as x: print(mode,'RAISED',type(x).__name__,str(x)[:150]); s.rollback()
    print({(n.type,n.name,n.predicate):(n.reference_count,n.implicit) for n in s.exec(select(Node))})
