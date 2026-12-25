import sys, json, shutil, sqlite3, os, hashlib, tempfile
sys.path.insert(0, os.environ['N'])
import h1 as h
from pathlib import Path
import zanzibar.graphindex.processor as P
from benchmarks import tk345_closure_blobs as tk
h.B.DeltaProcessor._record_answers = None
NEW, OLD = P.DeltaProcessor, h.B.DeltaProcessor
WORLDS = {'open-200i': ('open', 2e-4, 1000, None), 'scoped-200i': ('scoped', 2e-4, 1000, None)}
KINDS = ('add_ordinary_issue', 'set_level', 'add_team_member', 'revoke_team_member')
want = {(w['world'], w['kind'], w['target']): w for w in json.load(open('docs/evidence/tk349-step2-counts-2026-12-24.json'))['writes']}
def digest(p):
    c = sqlite3.connect(p); nm = {i: (t, n, q, w) for i, t, n, q, w in c.execute("select id,type,name,predicate,wildcard from zanzibar_node where store_id='gidx'")}
    e = sorted(repr((nm[a], nm[b], d, i, v)) for a, b, d, i, v in c.execute("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge where store_id='gidx'"))
    r = sorted(repr((nm[o], rel, s, sorted(map(str, (nm.get(x) for x in json.loads(n)))), sorted(map(str, (nm.get(x) for x in json.loads(u)))))) for o, rel, s, n, u in c.execute("select object_node_id,relation,stars,neg,upos from zanzibar_residue where store_id='gidx'"))
    c.close(); return hashlib.sha256('\n'.join([*e, *r, *sorted(map(repr, nm.values()))]).encode()).hexdigest()[:16], len(e), len(r)
for name in WORLDS:
    d = Path(tempfile.mkdtemp(dir=os.environ['N'])); tk.EXTRA_WORLDS[name] = WORLDS[name]
    w, tuples, base, ruleset = tk.build_world(name, d)
    for kind, target, ops, _ in tk.write_plan(w, tuples):
        if kind not in KINDS: continue
        dig = {}; ok = []
        for label, cls in (('step1', OLD), ('step2', NEW)):
            P.DeltaProcessor = cls; work = d / 'work.sqlite'; shutil.copyfile(base, work)
            eng, sess, meter, writer = tk.open_meter(work, ruleset); assert type(writer.proc) is cls if hasattr(writer, 'proc') else True
            meter.reset(); writer.apply(ops); got = (meter.statements, meter.reconciles); sess.close(); eng.dispose()
            x = want[name, kind, target]; ok.append((label, got, got[0] == x['statements'][label] and (cls is OLD or got[1] == x['people'][label]))); dig[label] = digest(work)
        print(name, kind, target, ok, 'SAME ROWS' if dig['step1'] == dig['step2'] else 'ROWS DIFFER', dig['step2'], want[name,kind,target]['changed_pairs'], flush=True)
    shutil.rmtree(d)
