"""measure.py DB [what...]: the userset questions of a built Confluence store (read only)."""
import json, resource, sys, time, tracemalloc, warnings
from pathlib import Path
from sqlalchemy import event, text
from sqlmodel import Session, select
from benchmarks import atlassian_scale_bench as base
from zanzibar.graphindex.models import Node
from zanzibar.store.schema_io import open_graph_index
import zanzibar
warnings.filterwarnings('ignore')

db = sys.argv[1]
what = sys.argv[2:] or ['lookup', 'check', 'reverse', 'filtered', 'bitmap']
eng = base.make_engine(Path(db), False)
n_stmt = [0]
event.listen(eng, 'before_cursor_execute', lambda *a: n_stmt.__setitem__(0, n_stmt[0] + 1))
s = Session(eng)
store = s.execute(text('select distinct store_id from zanzibar_schema_record')).scalar()
w, rs = open_graph_index(s, store)

def timed(label, fn, mem=False):
    b = n_stmt[0]
    if mem:
        tracemalloc.start()
    t = time.perf_counter()
    out = fn()
    dt = time.perf_counter() - t
    rec = dict(q=label, ms=round(dt * 1000, 1), statements=n_stmt[0] - b)
    if mem:
        rec['peak_mb'] = round(tracemalloc.get_traced_memory()[1] / 2**20, 1)
        tracemalloc.stop()
    if hasattr(out, 'node_ids'):
        rec['answers'] = len(out.node_ids) + len(out.implicit_keys)
        rec['markers'] = len(out.markers)
        rec['excluded'] = len(out.excluded_node_ids)
    elif isinstance(out, bool):
        rec['answer'] = out
    elif out is not None and hasattr(out, 'bitmap'):
        rec['answers'] = len(out.bitmap())
    print(json.dumps(rec), flush=True)
    return out

def one(t):
    return s.exec(select(Node.name).where(Node.store_id == store, Node.type == t, Node.wildcard == '').limit(1)).first()

def grp():
    r = []
    for name in s.exec(select(Node.name).where(Node.store_id == store, Node.type == 'group', Node.predicate == 'member').limit(400)).all():
        n = w._get_concrete('member', 'group', name)
        r.append((len(w.idx.lookup_reachable(n.id)), name))
    return max(r)[1]

g = grp()
subjects = [('person', ('...', 'user', 'u1')), ('group', ('member', 'group', g)), ('org', ('member', 'organization', 'org1'))]
pages = sorted(s.exec(select(Node.name).where(Node.store_id == store, Node.type == 'page', Node.predicate == 'can_view', Node.wildcard == '').limit(2000)).all())
pg = pages[0] if pages else 'PG0'
sp = 'SP0'
mem = 'mem' in what
for label, sub in subjects:
    if 'only-org' in what and label != 'org':
        continue
    if 'lookup' in what:
        timed('lookup ' + label, lambda: w.lookup(*sub), mem)
    if 'filtered' in what:
        for ot, rel in (('space', 'granted_view'), ('page', 'can_view')):
            timed(f'filtered {ot}#{rel} {label}', lambda: w._lookup_filtered(*sub, ot, rel), mem)
    if 'bitmap' in what:
        from zanzibar.setengine.setops import DEFAULT_SETOPS
        timed('bitmap space#granted_view ' + label, lambda: w.lookup_bitmap(*sub, object_type='space', relation='granted_view'), mem)
    if 'check' in what:
        for rel, ot, on in (('granted_view', 'space', sp), ('can_view', 'page', pg)):
            timed(f'check {ot}:{on}#{rel} {label}', lambda: w.check(*sub, rel, ot, on), mem)
if 'reverse' in what:
    for rel, ot, on in (('granted_view', 'space', sp), ('can_view_pages', 'space', sp), ('can_view', 'page', pg)):
        r = timed(f'reverse {ot}:{on}#{rel}', lambda: w.lookup_reverse(rel, ot, on), mem)
        nodes = w.idx._load_nodes(r.node_ids)
        print(json.dumps(dict(usersets=sorted({(n.type, n.predicate) for n in nodes.values() if n.predicate != '...'}),
                              n_usersets=sum(n.predicate != '...' for n in nodes.values()))))
print(json.dumps(dict(maxrss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)))
