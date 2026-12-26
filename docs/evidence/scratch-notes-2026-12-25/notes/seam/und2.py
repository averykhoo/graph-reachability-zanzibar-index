exec(open('/tmp/claude-0/s/625499367457/scratchpad/notes/seam/und.py').read().split("n=0\nbase")[0])
from zanzibar.graphindex.processor import DeltaProcessor as D, _SetContext as C
from zanzibar.graphindex import processor as P
w=World(e,S,store_id='z',paranoia='residue')
for t in ('u0','u1'): w.run(('add',('...','user',t,'r0','doc','d1')))
TR=True
rd=D._declare
def d(self,g,**k):
    print('declare',dict(g),k,'epoch',self._overlay().epoch,'known',self._declared if self._declared_at==(self._overlay(),self._overlay().epoch) else '-'); r=rd(self,g,**k); m=self._overlay(); print('   ->',r,'cache users',[k for k in m.cache if k[1]=='user'],'epoch',m.epoch); return r
D._declare=d
rr=D.reconcile_subjects
w.run(('add',('...','doc','d1','parent','doc','d1')))
