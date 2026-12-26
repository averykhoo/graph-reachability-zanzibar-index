import sys,os; sys.path[:0]=[os.getcwd(),os.getcwd()+'/src']
import pytest
from tests import test_tk349_overlay as T, cascade_world as cw
from zanzibar.graphindex import overlay
only=sys.argv[1:]
for name,patch in [(k,v) for k,v in T.SABOTAGES.items() if callable(v)]:
    if only and not any(o in name for o in only): continue
    hits={}
    for size in (50000,5,1):
        for how in ('public','outer','outer2'):
            for w in T.WITNESSES:
                eng=cw._memory_engine(None); made=[]
                def make(schema,**kw):
                    made.append(T.World(eng,schema,store_id=f'w{len(made)}',**kw)); return made[-1]
                class L(dict): pass
                # sabotage only the steps
                got=T.run_witness(make,w,how,paranoia='off',size=size,patch=patch)
                if got!='green': hits.setdefault(got,[]).append((size,how,w[:40]))
    print('##',name); [print('   ',k,len(v),v[:4]) for k,v in hits.items()]; sys.stdout.flush()
