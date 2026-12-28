# inclusive CPU by phase, one add and one remove
from common import *
import collections
from pathlib import Path
from zanzibar import Store
from zanzibar.graphindex import processor as P, overlay as O, core as CO, pairsets
fs.load_models()
scale=sys.argv[1]; bound=int(sys.argv[2]) if len(sys.argv)>2 else 50000; db=Path(D)/f'phase{scale}.db'; shutil.copy(Path(D)/f'conf{scale}.db',db)
w=world(float(scale)); collections.deque(gen.generate(w),0); eng=engine(db); O.PAIRS_IN_MEMORY=bound
T=collections.Counter()
def timed(cls,name,label):
    f=getattr(cls,name); depth=[0]
    def g(*a,**k):
        depth[0]+=1; t=time.process_time()
        try: return f(*a,**k)
        finally:
            depth[0]-=1
            if not depth[0]: T[label]+=time.process_time()-t
    setattr(cls,name,g)
P_=P.DeltaProcessor
if os.environ.get('T383_NEW'): import t383plugin, chunked
for n,l in [('run_cascade','cascade'),('_map_deltas_to_keys','map deltas'),('_evaluate_stratum','strata as blocks'),('_solve_scc','recursive solve'),('_reconcile','..per-key reconcile'),('_declare','..declare (reads)'),('_record_answers','..answer+write')]: timed(P_,n,l)
timed(O.Overlay,'send','send (pair sets+outbox+rows)')
timed(pairsets.PairSets,'apply','..PairSets.apply')
import zanzibar.store.apply as A
if hasattr(A,'advance_index'): timed(A,'advance_index','advance_index (all)')
small,outside,n=small_group(w)
with Session(eng) as s:
    store=Store(s,fs.STORE); s.rollback()
    for op in (store.add_tuple, store.remove_tuple):
        T.clear(); c=cpu(); op('...','user',outside[0],'member','group',small); print(scale,bound,op.__name__,'total cpu',round(cpu()-c,2),{k:round(v,2) for k,v in T.items()},flush=True)
