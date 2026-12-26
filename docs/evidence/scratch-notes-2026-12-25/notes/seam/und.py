import sys,itertools
from tests import cascade_world as cw
from tests.cascade_world import World
from sqlmodel import SQLModel
from zanzibar.graphindex import overlay
from zanzibar.graphindex.overlay import Overlay
S='''model
  schema 1.1
type user
type doc
  relations
    define parent: [doc]
    define r0: [user]
    define r1: [user]
    define r2: r0 and r0 from parent
    define r3: r0 but not r0 from parent
    define r4: r3 from parent
'''
overlay.PAIRS_IN_MEMORY=int(sys.argv[1])
rf=Overlay.forget
def forget(self):
    import traceback
    if TR: print('FORGET',[f.name for f in traceback.extract_stack()[-9:-1]])
    rf(self)
Overlay.forget=forget; TR=False
e=cw._memory_engine(None)
n=0
base=[('...','user','u%d'%i,r,'doc','d1') for i in (0,1,2) for r in ('r0','r1')]
for k in range(1,len(base)+1):
  for sub in itertools.combinations(base,k):
    n+=1
    w=World(e,S,store_id=f'w{n}',paranoia='residue')
    for t in sub: w.run(('add',t))
    try: w.run(('add',('...','doc','d1','parent','doc','d1')))
    except Exception as x:
        print(type(x).__name__,x,sub); TR=True
        w=World(e,S,store_id=f'x{n}',paranoia='residue')
        for t in sub: w.run(('add',t))
        print('----')
        w.run(('add',('...','doc','d1','parent','doc','d1')))
print('green',n)
