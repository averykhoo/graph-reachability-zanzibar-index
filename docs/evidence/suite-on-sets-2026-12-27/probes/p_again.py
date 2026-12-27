import sys, traceback, pathlib, tempfile
import pytest
T='/tmp/scratch/wt/setcensus'
sys.path[:0]=[T+'/tests', T]
import test_tk349_overlay as t
import cascade_world as cw
from zanzibar.graphindex import overlay
engine = cw.engine_for(pathlib.Path(tempfile.mkdtemp()))
n=[0]
def make(schema, **kw):
    n[0]+=1
    return t.World(engine, schema, store_id=f'w{n[0]}', **kw)
schema, first, steps = t.WITNESSES['an exception goes and comes back in one write']
for how in t.ROUTES:
  for par in ('residue','off','full'):
    w = make(schema, paranoia=par); w.run(*first)
    try:
        for ops in steps: t.send(w, ops, how)
    except Exception as e:
        print(how, par, type(e).__name__, str(e)[:300]); continue
    grid=[('...','user',u,r,'page',f'p{i}') for u in 'abc*' for r in [r for k,r in w.rs.compiled.plans if k=='page'] for i in range(4)]
    print(how, par, 'committed; diffs', w.diffs(grid))
print('schema', schema); print(first); print(steps)
