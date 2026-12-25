import sys
from sqlmodel import SQLModel, Session, create_engine
from sqlalchemy.pool import StaticPool
from zanzibar.graphindex import overlay
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.schema import Entity, RelationalTriple
from zanzibar.store import Store
from tests.cascade_world import World,_memory_engine
S='''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define e: [group#member]
    define no: [user]
    define view: e but not no
    define x: [user]
    define see: view but not x
'''
overlay.PAIRS_IN_MEMORY=int(sys.argv[1]); N=300
import inspect
print(inspect.signature(Store.add_tuple), inspect.signature(Store.check))
e=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False}); SQLModel.metadata.create_all(e)
with Session(e) as s:
    st=Store(s,'s',schema=S)
    for i in range(N): st.add_tuple('member','group','g','e','doc',f'd{i}')
    m=('...','user','a','member','group','g')
    def n(r): return sum(st.check('...','user','a',r,'doc',f'd{i}') for i in range(N))
    st.add_tuple(*m); s.commit(); print('joined',n('view'),n('see'))
    st.remove_tuple(*m); s.commit(); print('left',n('view'),n('see'))
# lower layer: one old watermark, several cascades in one transaction
w=World(_memory_engine(None),S,store_id='w')
E=[('member','group','g','e','doc',f'd{i}') for i in range(N)]
w.run(*[('add',t) for t in E]); 
from tests.test_tk349_overlay import _edges
def go(ops):
    for op,t in _edges(w,ops): (w.widx.add_tuple if op=='add' else w.widx.remove_tuple)(*t)
old=outbox_watermark(w.session,w.store_id)
def cnt(): return sum(w.proc.derived_check('doc',r,f'd{i}',('...','user','a')) for i in range(N) for r in ('view','see'))
for op in ('add','remove','add','remove'):
    go([(op,('...','user','a','member','group','g'))]); w.proc.run_cascade(old); print(op,cnt())
go([('add',('...','user','a','member','group','g')),('remove',('...','user','a','member','group','g'))]); w.proc.run_cascade(old); print('both',cnt())
w.session.commit()
