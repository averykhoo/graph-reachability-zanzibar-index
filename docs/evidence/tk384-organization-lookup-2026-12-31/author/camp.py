import sys, time, tempfile, warnings, random, faulthandler
from collections import Counter
from pathlib import Path
from sqlmodel import Session
warnings.filterwarnings('ignore')
import tests.test_tk356_group_reads as g
import tests.test_tk369_pair_reads as t369
from tests.dbengine import shared_engine
from zanzibar.graphindex import selfsets as S

cov = Counter()
def wrap(name, key):
    real = getattr(S.SelfSets, name)
    def f(self, *a):
        cov[key(self, *a)] += 1
        return real(self, *a)
    setattr(S.SelfSets, name, f)
wrap('_node', lambda self, t, node: 'node ' + type(node).__name__)
wrap('_solve', lambda self, m: 'solve')
real_obj = S.SelfSets.objects
def objects(self, t, rel):
    out = real_obj(self, t, rel); cov['objects nonempty' if out else 'objects empty'] += 1; return out
S.SelfSets.objects = objects

lo, hi = int(sys.argv[1]), int(sys.argv[2])
seen = Counter(); t0 = time.time()
tmp = Path(tempfile.mkdtemp())
for seed in range(lo, hi):
    faulthandler.dump_traceback_later(120, exit=True); print("seed", seed, flush=True)
    worlds = g._graph_worlds(seed)
    e = shared_engine(tmp, f'c{seed}.db')
    with Session(e) as s:
        done = n = 0
        while done < 6:
            drawn = next(worlds); n += 1
            try:
                w = t369.World(s, drawn, src=f'src{seed}_{n}', sets=f'sets{seed}_{n}')
            except ValueError:
                s.rollback(); continue
            if not w.stored: continue
            done += 1
            try:
                g._compare_reads(w, w.sets, g._usersets(w), seen)
            except Exception:
                print('FAIL seed', seed, n, drawn[0], sorted(w.stored), flush=True)
                raise
    e.dispose()
    if time.time() - t0 > float(sys.argv[3]): break
print('through seed', seed, dict(seen), dict(cov))
