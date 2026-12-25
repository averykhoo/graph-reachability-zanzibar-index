"""Worlds of the checker's generator (check_worlds.py) and of the test's 'helpers' family: streaming build, over
both set types, against the tuple-by-tuple load. camp_order.py <first> <last> <seconds> [helpers] [dsn]"""
import sys,time,random; sys.path.insert(0,'docs/evidence/tk28-streaming-builder-2026-12-25')
from check_worlds import *
from tests.test_tk28_streaming_build import _helpers,built,differences,ALL_SETOPS
a,b,sec=map(int,sys.argv[1:4]); fam='helpers' in sys.argv; dsn=next((x for x in sys.argv if '://' in x),'sqlite://')
t=time.time(); n=boo=bad=ref=ver=0
for sd in range(a,b):
    if time.time()-t>sec: break
    if fam:
        r=random.Random(f'h{sd}'); txt,owc,pool=_helpers(r); facts=r.sample(pool,min(len(pool),r.choice((6,12,25,60))))
    else:
        txt,owc,facts,_,_=world(sd)
    e=create_engine(dsn); SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        seed(s,'src',txt,owc,facts)
        try: want=built(s,'i',bulk=False)
        except Exception as x: ref+=1; print('referee',sd,repr(x)[:100]); continue
        for ops in ALL_SETOPS:
            d=differences(want,built(s,ops.name,bulk=True,ops=ops))
            if d: bad+=1; print('DIFF',sd,ops.name,d[0],flush=True)
        n+=1; boo+=bool(want['residues'] or any(k[2] for k in want['pairs'].values())); ver+=any(v[3]>1 for v in want['residues'].values())
    e.dispose()
print(f'{dsn[:8]} {"helpers" if fam else "check_worlds.py"} seeds {a}..{sd}: {n} worlds, {boo} with boolean pairs or residues, {ver} with a version above 1, {bad} different, {ref} refused by the referee, {time.time()-t:.0f} s',flush=True)
