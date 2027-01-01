"""grants.py: the big group gets one space permission after another on a COPY of the reduced Confluence site: time each, pairs by relation."""
import collections, os, shutil, sqlite3, time, warnings
warnings.filterwarnings('ignore'); os.environ['ZANZIBAR_MAX_CLOSURE_FANOUT'] = '0'
from sqlmodel import Session
from zanzibar import Store
from zanzibar.graphindex import pairsets as p
from benchmarks import atlassian_scale_bench as base
from benchmarks.full_scale import STORE
D = '/var/tmp/bulkspike_data/'; W = D + 'grants-copy.sqlite'
shutil.copy(D + 'confluence0.05-r0.05.sqlite', W)
with sqlite3.connect(W) as c:
    if 'change_seq' not in [r[1] for r in c.execute('pragma table_info(zanzibar_store_v2)')]:
        c.execute('alter table zanzibar_store_v2 add column change_seq BIGINT NOT NULL DEFAULT 0')
def count():
    c = sqlite3.connect(W); n = collections.Counter()
    for t, r, b in c.execute('select n.type, n.predicate, i.body from zanzibar_reach_in_v2 i join zanzibar_node_v2 n on n.id = i.object_id'):
        n[t + '#' + r] += len(p.members_in(b))
    c.close(); return n
eng = base.make_engine(W, wal=True); was = count(); first = was
with Session(eng) as s:
    st = Store(s, STORE); s.rollback()
    for rel in ('perm_view', 'perm_add_page', 'perm_add_restrictions', 'perm_delete_restrictions'):
        t = time.process_time(); st.add_tuple('member', 'group', 'g0', rel, 'space', 'SP0'); t = time.process_time() - t
        now = count(); d = {k: v - was[k] for k, v in now.items() if v - was[k] > 1000}
        print(f'{rel}: {t:.1f} CPU s, {sum(d.values()):,} pairs', d, flush=True); was = now
print('all:', f'{sum(was.values()) - sum(first.values()):,}')
eng.dispose()
for x in ('', '-wal', '-shm'):
    if os.path.exists(W + x): os.remove(W + x)
