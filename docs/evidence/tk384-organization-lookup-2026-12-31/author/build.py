import itertools, json, os, sys, time, warnings
from pathlib import Path
from sqlalchemy import text
from sqlmodel import Session
from benchmarks import atlassian_scale_bench as base, atlassian_scale_gen as gen
from zanzibar.store import build_index
warnings.filterwarnings('ignore')
f, db = float(sys.argv[1]), sys.argv[2]
if os.path.exists(db): os.remove(db)
w = gen.make_world('confluence', f, restricted_share=0.05)
eng = base.make_engine(Path(db), False)
n = base.seed(eng, 'bm', gen.schema_text('confluence'), itertools.chain(gen.generate(w), [('member','organization','org1','perm_admin','space',x) for x in sys.argv[3:]]))
t = time.time()
with Session(eng) as s:
    build_index(s, 'bm'); s.commit()
with eng.connect() as c:
    c.execute(text('analyze')); c.commit()
print(json.dumps(dict(f=f, tuples=n, build_s=round(time.time()-t,1), db_mb=os.path.getsize(db)>>20)))
