import sys
from tests.test_tk349_overlay import *
from tests.test_tk349_overlay import _edges
import tests.test_tk349_overlay as T
from tests import cascade_world as cw
from sqlmodel import SQLModel,create_engine
name='two people leave what three pages read'; bad=0
real=T.replay
def rp(w):
    h=real(w); want={p[:2] for p in w.rows()[1]}
    if h!=want:
        print('EXTRA',h-want,'MISSING',want-h)
        for r in outbox_rows(w.session,w.store_id,0): print('  ',r.id,r.action,r.subject_node_id,r.subject_type,r.subject_name,r.subject_predicate,r.object_node_id,r.object_type,r.object_name,r.object_predicate)
        for n in w.session.execute(select(Node.id,Node.type,Node.name,Node.predicate,Node.wildcard).where(Node.store_id==w.store_id)): print('   node',n)
    return h
T.replay=rp
for i in range(int(sys.argv[1])):
    e=cw._memory_engine(None); n=[0]
    def make(schema,**kw):
        n[0]+=1; return World(e,schema,store_id=f'w{n[0]}',**kw)
    got=T.run_witness(make,name,'public',size=1,paranoia='residue')
    if got!='green': bad+=1; print(got); break
print(bad,'of',i+1)
