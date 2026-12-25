"""the real Store with the prototype installed (as glueplugin does), untouched otherwise."""
import os,sys,warnings; warnings.simplefilter('ignore')
T=os.environ.get('PROTO', os.getcwd()+'/docs/evidence/tk349-fastest-glue-2026-12-25'); sys.path[:0]=[T,os.getcwd()]
import seam, glue; glue.install()
from sqlmodel import create_engine, SQLModel, Session
from sqlalchemy.pool import StaticPool
from zanzibar.store import Store
S='model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user]\ntype doc\n  relations\n    define e: [group#member]\n    define no: [user]\n    define view: e but not no\n    define x: [user]\n    define see: view but not x\n'
e=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False}); SQLModel.metadata.create_all(e)
n=int(sys.argv[2])
with Session(e) as s:
    st=Store(s,'s',schema=S,paranoia=False); seam.BOUND=50000
    for i in range(n): st.add_tuple('group:g#member','e',f'doc:d{i}')
    st.add_tuple('user:u','member','group:g'); ask=lambda: sum(st.index.check('...','user','u','see','doc',f'd{i}') if hasattr(st,'index') else st.widx.check('...','user','u','see','doc',f'd{i}') for i in range(n))
    print('member: see',ask(),'of',n); seam.BOUND=int(sys.argv[1]); st.remove_tuple('user:u','member','group:g'); print('after Store.remove_tuple: index says see',ask(),'Store.check d..',sum(st.check('user:u','see',f'doc:d{i}') for i in range(n)),'want 0')
