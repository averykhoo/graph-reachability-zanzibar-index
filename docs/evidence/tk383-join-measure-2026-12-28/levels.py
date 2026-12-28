# PROTOTYPE (monkeypatch, outside the tree): the recursive solve evaluates one DEPTH LEVEL of acyclic keys at a
# time with blocks.py, under the changed people's names, in place of one whole-object reconcile per key.
# Cycles keep the shipped road. Compared with the shipped road: stored pairs, residues, nodes, outbox multiset.
from common import *
import collections, hashlib
from collections import deque
from pathlib import Path
from zanzibar import Store
from zanzibar.graphindex import processor as P, overlay as O, blocks as B
fs.load_models()
scale=sys.argv[1]; mode=sys.argv[2]; bound=int(sys.argv[3]) if len(sys.argv)>3 else 50000
P_=P.DeltaProcessor; O.PAIRS_IN_MEMORY=bound
C=collections.Counter()
import t383plugin as T
OLD=(T.OLD_SOLVE,T.OLD_PARK); NEW=(T.solve,T.park); P_._solve_scc,P_._park_scc_keys=OLD
C=T.C
if 'chunk' in mode: import chunked
db=Path(D)/f'lev{scale}{mode}.db'; shutil.copy(Path(D)/f'conf{scale}.db',db)
if 'new' in mode: P_._solve_scc,P_._park_scc_keys=NEW
w=world(float(scale)); collections.deque(gen.generate(w),0); eng=engine(db)
def digest():
    with eng.connect() as c:
        h=hashlib.sha256()
        for t in ('zanzibar_reach_in','zanzibar_reach_out','zanzibar_reach_family','zanzibar_reach_where','zanzibar_node'):
            h.update(repr(sorted(tuple(r) for r in c.execute(text(f'select * from {t}')))).encode())
        h.update(repr(sorted((r[0],r[1],r[2]) for r in c.execute(text('select object_node_id,stars,neg||upos from zanzibar_residue')))).encode())
        ob=hashlib.sha256(repr(sorted(tuple(r) for r in c.execute(text('select subject_node_id,object_node_id,action from zanzibar_delta_outbox where id>1')))).encode()).hexdigest()[:10]
    return h.hexdigest()[:10]+' outbox '+ob
small,outside,n=small_group(w)
with Session(eng) as s:
    store=Store(s,fs.STORE); s.rollback()
    for op in (store.add_tuple, store.remove_tuple):
        C.clear(); c=cpu(); op('...','user',outside[0],'member','group',small); c=cpu()-c; print(scale,mode,bound,op.__name__,'cpu',round(c,2),dict(C),digest(),flush=True)
