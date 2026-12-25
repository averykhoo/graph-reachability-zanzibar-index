"""fuzz.py KIND FIRST LAST: random batches on random schemas; answers against the oracle, rows against the whole-object cascade, full audit after every batch."""
import os, sys, warnings; warnings.simplefilter('ignore'); sys.path.insert(0, '/tmp/claude-0/s/625499367457/scratchpad/notes/fast-schema/plug'); import fuseplugin
from tests import test_tk349_scope_fuzz as F; from tests.cascade_world import _memory_engine
kind, a, b = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]); st = F._stats(); bad = []; leaves = 0
for s in range(a, b):
    try: f = F._first_failure(_memory_engine(None), kind, range(s, s + 1), st)
    except Exception as e: f = f'{kind} seed {s}: {type(e).__name__} {str(e)[:300]}'
    if f: bad.append(f); print(f, flush=True)
print('ZFS', os.environ.get('ZFS'), 'FUSE', os.environ.get('FUSE'), kind, a, b, st, 'failures', len(bad)); 
if os.environ.get('FUSE'): import fuse; print(dict(fuse.STAT))
