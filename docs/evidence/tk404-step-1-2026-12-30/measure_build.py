"""build.py <world> <scale> <restricted_share>: a graph index file + the write plan."""
import json, sys, time, warnings
warnings.filterwarnings('ignore')
from pathlib import Path
from sqlmodel import Session
from benchmarks import atlassian_scale_bench as base, atlassian_scale_gen as gen
from benchmarks.full_scale import STORE, GraphSide, write_plan
world, scale, share = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
name = f'{world}{scale}' + (f'-r{share}' if world == 'confluence' else '')
path = Path(f'/var/tmp/bulkspike_data/{name}.sqlite')
knobs = {'restricted_share': share, 'overlap': 0.6} if world == 'confluence' else {}
w = gen.make_world(world, scale, seed=20261206, n_users=1000, **knobs)
eng = base.make_engine(path, wal=True)
t = time.time()
n = base.seed(eng, STORE, gen.schema_text(world), gen.generate(w))
with Session(eng) as s:
    GraphSide.build(s)
base.settle_db(eng)
plan = write_plan(w, 1, 1, 20261206)
path.with_suffix('.plan.json').write_text(json.dumps(plan))
print(name, n, 'tuples', round(time.time() - t), 's', round(path.stat().st_size / 2**20), 'MB', [p['target'] for p in plan])
