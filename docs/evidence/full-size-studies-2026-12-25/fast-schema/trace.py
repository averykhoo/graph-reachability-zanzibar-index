"""trace.py WORLD BASE KIND: statements of one write, by the source function that sent them (first frame in graphindex or the prototypes)."""
import sys, os, traceback; sys.path.insert(0, os.path.dirname(__file__)); import bench; from collections import Counter
from sqlalchemy import event
world, base, kind = sys.argv[1:]; import shutil; from pathlib import Path
work = bench.N/'w'/f'trace-{os.getpid()}.sqlite'; shutil.copyfile(base, work)
import step3; step3.install(os.environ.get('STEP3', 'RpMAG'))
if os.environ.get('MAPB'): import mapbatch; mapbatch.install()
if os.environ.get('FUSE'): import fuse; fuse.install()
w, sess, eng = bench.probe.shipped_writer(work, bench.rules()); n = Counter(); ph = Counter(); s0 = {}
@event.listens_for(eng, 'before_cursor_execute')
def _(c, cur, sql, params, ctx, many):
    fr = [f for f in traceback.extract_stack() if 'graphindex' in f.filename or 'step3' in f.filename or 'fuse' in f.filename or '<string>' in f.filename]
    phase = 'cascade' if any(f.name in ('run', '_run_cascade') for f in fr) else 'raw edges'
    ph[phase] += 1; k = (phase, '/'.join(f.name for f in fr[-3:]), sql.split()[0] + ' ' + (sql.lower().split('zanzibar_')[1].split()[0].strip('".,') if 'zanzibar_' in sql else '')); n[k] += 1
w.apply(dict(bench.plan(world))[kind]); print(dict(ph))
for k, v in n.most_common(45): print(v, *k)
sess.close(); [f.unlink() for f in work.parent.glob(work.name + '*')]
