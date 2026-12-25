import sys, random, tri, runpy
sys.argv=['x','0','0']
exec(open(tri.__file__.replace('tri.py','nest.py')).read())
from tests.cascade_world import World
from zanzibar.graphindex.processor import _SetContext
seed=int(__import__('os').environ.get('SEED','6227')); r=random.Random(f'tri-{seed}'); text,rels,direct=gen(r)
pl=tri.pool(direct,OBJ)
subs = [('...', 'user', u) for u in tri.USERS + ['ghost', '*']] + [(q, t, o) for t in rels if t != '_' for q in rels[t] if q[0] in 'mr' for o in OBJ[t]]
grid=[(*s,q,t,o) for s in subs for t in rels for q in rels[t] for o in OBJ[t]]
if len(grid)>500: [g for g in grid if g[1]=='user']+r.sample([g for g in grid if g[1]!='user'],250)
tri.core.IDS_PER_STATEMENT=r.choice((900,900,8,13))
eng=tri._memory_engine(None)
ws=[World(eng,text,store_id='n',paranoia='off'),World(eng,text,store_id='o',paranoia='off',processor=tri.OneAtATime),World(eng,text,store_id='b',paranoia='off',processor=tri.B.DeltaProcessor)]
def trace(w,on):
    p=w.proc
    for nm in ('_reconcile','_reconcile_subjects','_gc_subject_node','_store_residue','_write_derived','_run_round') :
        if not hasattr(p,nm): continue
        real=getattr(type(p),nm).__get__(p)
        def call(*a,real=real,nm=nm,**k):
            if on: print('  '*depth[0],'>',nm,*[str(x)[:120] for x in a],k)
            depth[0]+=1
            c=real(*a,**k); depth[0]-=1
            if on: print('  '*depth[0],'<',nm,c)
            return c
        setattr(p,nm,call)
depth=[0]
ids=lambda w:{n.id:(n.predicate,n.type,n.name,n.wildcard) for n in w.session.exec(tri.h1.select(__import__('zanzibar.graphindex.models',fromlist=['Node']).Node).where(__import__('zanzibar.graphindex.models',fromlist=['Node']).Node.store_id==w.store_id))}
for i in range(5):
    ops=[('add',t) for t in r.sample(pl,min(len(pl),int(len(pl)*r.choice((.3,.5,.7)))+2))] if i==0 else tri.batch(r,ws[0].stored,pl)
    for w in ws:
        if i==4:
            print('=====',w.store_id); print(ids(w)); trace(w,True); print('ops',ops)
        try: w.run(*ops)
        except tri.AdmissionRejected as e: print(i,'ref')
print([t for t in sorted(ws[0].stored) if t[4]=='doc' and t[5]=='y'])
print(ws[0].rows()==ws[1].rows()==ws[2].rows())
