# the trial's "a big group gets a space" write on a small world: pairs flipped, CPU, peak memory above the open store,
# and where the memory is (tracemalloc at the peak of the live rows list)
import os, sys
os.environ['ZANZIBAR_MAX_CLOSURE_FANOUT']='0'
from common import *
import collections, gc, tracemalloc
from pathlib import Path
from zanzibar import Store
from zanzibar.graphindex import overlay as O, processor as P
fs.load_models()
mode=sys.argv[2] if len(sys.argv)>2 else 'old'
if 'chunk' in mode: import chunked
if 'lev' in mode: import t383plugin
scale=sys.argv[1]; trace='trace' in mode; db=Path(D)/f'sp{scale}.db'; shutil.copy(Path(D)/f'conf{scale}.db',db)
w=world(float(scale)); collections.deque(gen.generate(w),0); eng=engine(db)
plan=[p for p in fs.write_plan(w,1,1,20261206) if p['kind']=='a big group gets a space'][0]
def status(k):
    return int([l for l in open('/proc/self/status') if l.startswith(k)][0].split()[1])/1024
m=collections.Counter()
h=O.Overlay.hear
def hear(self):
    r=h(self)
    if hasattr(r,'__len__') and len(r)>m['rows']:
        m['rows']=len(r)
        if trace:
            snap=tracemalloc.take_snapshot()
            for st in snap.statistics('lineno')[:14]: print('   ',round(st.size/2**20,1),'MB',st.count,str(st.traceback[0]).split('site-packages/')[-1].split('src/')[-1])
    m['max_changed']=max(m['max_changed'],len(self.changed)); return r
O.Overlay.hear=hear
with Session(eng) as s:
    store=Store(s,fs.STORE); s.rollback(); gc.collect()
    with eng.connect() as c: mark=c.execute(text('select max(id) from zanzibar_delta_outbox')).scalar() or 0
    open('/proc/self/clear_refs','w').write('5'); base_=status('VmRSS')
    if trace: tracemalloc.start()
    c=cpu(); store.add_tuple(*plan['reps'][0]['ops'][0][1]); c=cpu()-c
    peak=status('VmHWM')
    with eng.connect() as cn: n=cn.execute(text('select count(*) from zanzibar_delta_outbox where id>:m'),dict(m=mark)).scalar()
    print(scale,mode,plan['target'],'pairs',n,'cpu',round(c,1),'open rss MB',round(base_),'extra peak MB',round(peak-base_),'B/pair',round((peak-base_)*2**20/max(n,1)),'largest heard batch',m['rows'],flush=True)
import hashlib
with eng.connect() as c:
    h=hashlib.sha256()
    for t in ('zanzibar_reach_in','zanzibar_reach_out','zanzibar_residue','zanzibar_node'):
        h.update(repr(sorted(tuple(r)[:4] for r in c.execute(text(f'select * from {t}')))).encode())
    h.update(repr(sorted(tuple(r) for r in c.execute(text('select subject_node_id,object_node_id,action from zanzibar_delta_outbox where id>1')))).encode())
print('state',h.hexdigest()[:12])
