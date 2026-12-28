# the same write with the overlay's bound lowered: what a write of 1/frac times the keys does at the shipped bound
from common import *
import collections
from pathlib import Path
from zanzibar import Store
from zanzibar.graphindex import processor as P, overlay as O
fs.load_models()
scale=sys.argv[1]; bound=int(sys.argv[2]); db=Path(D)/f'bound{scale}.db'; shutil.copy(Path(D)/f'conf{scale}.db',db)
w=world(float(scale)); collections.deque(gen.generate(w),0); eng=engine(db)
O.PAIRS_IN_MEMORY=bound
C=collections.Counter()
P_=P.DeltaProcessor
d0=P_._declare
def d(self,group,whole=True):
    m=self._overlay(); n=len([1 for k in group if not self._was_declared(m,k,group[k])])
    r=d0(self,group,whole=whole); C['declare']+=1; C['declare_keys_asked']+=n; C['declare_False']+= (not r); return r
P_._declare=d
r0=P_._reconcile
def r(self,*k): C['reconcile']+=1; return r0(self,*k)
P_._reconcile=r
O_=O.Overlay; f0=O_.forget
def fg(self): C['forget']+=1; return f0(self)
O_.forget=fg
small,outside,n=small_group(w)
with Session(eng) as s:
    store=Store(s,fs.STORE); s.rollback()
    for op in (store.add_tuple, store.remove_tuple):
        C.clear(); c=cpu(); op('...','user',outside[0],'member','group',small); print(scale,bound,op.__name__,'cpu',round(cpu()-c,2),dict(C),flush=True)
