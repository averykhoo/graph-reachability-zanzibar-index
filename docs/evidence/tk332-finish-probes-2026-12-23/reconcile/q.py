import time,os,sys
sys.argv=['x']
src=open('p.py').read().split("e=eng('a.db')")[0]; exec(src)
from zanzibar.graphindex.core import take_row_write_lock,store_lock_statements
e=eng('b.db'); s=Session(e); a=Store(s,'x',schema=S,paranoia='residue')
a.add_tuple('user:*','viewer','folder:f2'); a.add_tuple('user:alice','viewer','folder:f3')
N=20000
def t(st):
    st.lookup('user:alice',object_type='doc',relation='viewer'); 
    t0=time.perf_counter(); s.commit(); return time.perf_counter()-t0
print('commit after a read, residue tier, few residues',round(t(a),4))
sid0=s.execute(text('select max(id) from zanzibar_node')).scalar()
s.execute(insert(Node),[dict(id=sid0+1+i,store_id='x',type='doc',name=f'd{i}',predicate='viewer',wildcard='',implicit=False,reference_count=0) for i in range(N)])
s.execute(insert(Residue),[dict(store_id='x',object_node_id=sid0+1+i,relation='viewer',stars='[["user", "..."]]',neg='[]',upos='[]',version=1) for i in range(N)])
s.commit()
print('same with',N,'starred residues',round(t(a),3),'s')
s2=Session(e); 
take_row_write_lock(s,*store_lock_statements('x'))
t0=time.perf_counter()
try: take_row_write_lock(s2,*store_lock_statements('x')); print('got')
except Exception as ex: print('SQLite reader taking write lock while a writer holds it:',type(ex).__name__,round(time.perf_counter()-t0,1),'s')
