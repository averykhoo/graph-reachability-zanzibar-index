"""Which call must have autoflush off to damage an index: one call at a time, against the oracle.

Liveness: FROZEN as of 2026-12-23. Evidence for the 0.1.4 "Upgrading" note (TK-344).
Run: from the repo root, with a Python that has the release to test (`pip install zanzibar-index==0.1.3`):
  python docs/evidence/tk344-upgrade-note-2026-12-23/census.py

0.1.3, 80 stores each (4 schemas, 14 tuples), wrong / opened: catch_up 17/39 (2 wrong ALLOW, 29 deny),
build_index / rebuild_index / adopt with bulk=False 32/53 (4 ALLOW, 58 deny); the rest of those 80
raised IntegrityError. 0/80 wrong: opening, refresh, the default (bulk) build / rebuild / adopt,
add_tuple on sync=False, TupleSource writes. 0.1.0, 0.1.1 and 0.1.2 gave the same numbers for
catch_up and the bulk=False calls. add_tuple / remove_tuple on a sync store show only errors here
(0 wrong of 69); docs/evidence/store-autoflush-off-2026-12-23.py shows their wrong answers.
"""
import sys,random,warnings,collections
warnings.simplefilter('ignore'); from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT/'tests')]        # the oracle only, never src/: the release under test is installed
from sqlmodel import SQLModel,Session,create_engine
import zanzibar
from zanzibar import Store
from zanzibar.setengine import SetEngine
from zanzibar.store import build_index,rebuild_index,TupleSource,save_schema
from schemas import SC,pool,grid
from oracle import Oracle,OracleTuple
def six(q):
    ty,n=q[0].split(':'); n,_,p=n.partition('#'); return (p or '...',ty,n,q[1],*q[2].split(':'))
C=collections.defaultdict(collections.Counter)
HOW=['open only','add sync','remove sync','add async (worker on)','catch_up','refresh','build_index','build_index bulk=False','rebuild_index','rebuild_index bulk=False','adopt','adopt bulk=False','TupleSource writes (worker on)']
for how in HOW:
  for i in range(80):
    r=random.Random(i); k=list(SC)[i%4]; e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    on=Session(e); off=Session(e,autoflush=False); T=r.sample(pool(k),14); drop=T[:4] if how=='remove sync' else []
    try:
        if how.startswith('adopt'):
            se=SetEngine(on,'s',SC[k]); [se.add_tuple(*six(x)) for x in T]; on.commit(); on.close()
            Store.adopt(off,'s',schema=SC[k],bulk='False' not in how); off.close(); ix=Store(Session(e),'s').widx
        elif how.startswith('TupleSource'):
            Store(on,'s',schema=SC[k],sync=False); on.close(); ts=TupleSource(off,'s')
            for x in T: ts.add(*x); off.commit()
            off.close(); a=Store(Session(e),'s',sync=False); a.catch_up(); ix=a.widx
        elif how.startswith('add'):
            Store(on,'s',schema=SC[k]); on.close(); a=Store(off,'s',sync='async' not in how); [a.add_tuple(*x) for x in T]; off.close(); b=Store(Session(e),'s',sync=False); b.catch_up(); ix=b.widx
        else:
            st=Store(on,'s',schema=SC[k],sync=how!='catch_up'); [st.add_tuple(*x) for x in T]; on.close()
            if how=='open only': Store(off,'s'); off.close()
            elif how=='remove sync': a=Store(off,'s'); [a.remove_tuple(*x) for x in drop]; off.close()
            elif how=='refresh': Store(off,'s').refresh(); off.close()
            elif how=='catch_up': Store(off,'s',sync=False).catch_up(); off.close()
            elif how.startswith('rebuild'): rebuild_index(off,'s',bulk='False' not in how); off.close()
            else: build_index(off,'s',index_store_id='alt',bulk='False' not in how); off.close()
            if how.startswith('build'):
                from zanzibar.store import open_graph_index
                ix=open_graph_index(Session(e),'alt')[0]
            else: ix=Store(Session(e),'s').widx
    except Exception as z: C[how]['RAISED '+type(z).__name__]+=1; continue
    o=Oracle(SC[k],[OracleTuple(*six(x)) for x in T if x not in drop]); b=[(ix.check(*six(q)),o.check(*six(q))) for q in grid(k)]
    al=sum(x and not y for x,y in b); dn=sum(y and not x for x,y in b)
    C[how]['stores']+=1; C[how]['bad']+=bool(al+dn); C[how]['ALLOW']+=al; C[how]['DENY']+=dn
print(zanzibar.__version__); [print(f'{h:32}',dict(C[h])) for h in HOW]
