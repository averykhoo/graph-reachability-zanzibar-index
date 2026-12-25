"""lookups.py WORLD [REPS]: "who has this permission on this object", every permission of one object, and "everything of one person", on one built store (SQLite).
Three versions side by side, on a copy patched with by_reference.py: today's rows as shipped, today's rows with the stored parents read once a lookup, and by
reference with the same.  Statements, CPU (median, scaled to one machine speed, the versions in turn), and the answers by name, which must be equal."""
import hashlib, json, os, shutil, statistics, subprocess, sys, time, warnings
warnings.simplefilter('ignore'); world, reps = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 5; sys.argv = ['b']; from pathlib import Path; sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench; from collections import Counter; from sqlalchemy import event, text; from sqlmodel import Session, create_engine; from zanzibar.store.schema_io import open_graph_index
def opened(form, once):
    path = bench.H / f'w/look-{world}{form}.sqlite'
    if not path.exists():
        shutil.copyfile(bench.base_of(world, ''), path)
        if form: subprocess.run([sys.executable, str(bench.HERE / 'upgrade_by_reference.py'), f'sqlite:///{path}', world], check=True, env=dict(os.environ, ZFS='ref'), stdout=sys.stderr)
    os.environ['ZFS'] = 'ref' if form else ''; rules = bench.rules_of(world); eng = create_engine(f'sqlite:///{path}'); s = Session(eng); w, _ = open_graph_index(s, 'gidx', ruleset=rules); n = [0]
    event.listen(eng, 'before_cursor_execute', lambda *a: n.__setitem__(0, n[0] + 1)); return s, w, n, once, rules
V = {'as shipped': opened('', '0'), 'parents once': opened('', '1'), 'by reference, once': opened('-ref', '1')}
s, _, _, _, rules = V['as shipped']
nodes = Counter(k for k, in s.execute(text("select type from zanzibar_node where wildcard=''"))); t = 'page' if world == 'conf' else max({a for a, _ in rules.compiled.plans}, key=lambda k: nodes[k]); name = 'P5' if world == 'conf' else sorted(x for x, in s.execute(text('select distinct name from zanzibar_node where type=:t'), dict(t=t)) if x != '*')[7]
def names(s, r):
    got = {i: '|'.join(x) for i, *x in s.execute(text("select id,type,name,predicate from zanzibar_node where store_id='gidx'"))}
    return hashlib.sha256(repr((sorted(got[i] for i in r.node_ids), sorted(got[i] for i in r.excluded_node_ids), sorted(r.markers), sorted(r.implicit_keys), sorted(r.implicit_excluded_keys))).encode()).hexdigest()[:12], len(r.node_ids)
ask = [(f'who has {r}', lambda w, r=r: w.lookup_reverse(r, t, name)) for a, r in sorted(rules.compiled.plans) if a == t] + [(f'all of {u}', lambda w, u=u: w.lookup('...', 'user', u)) for u in ('u5', 'u114')]
tot = {v: [0, 0.0] for v in V}
for what, f in ask:
    got, st, ans = {v: [] for v in V}, {}, {}
    for r in range(reps + 1):
        for v, (s, w, n, once, _) in V.items():
            os.environ['LOOKUP_ONCE'] = once; s.expire_all(); n[0] = 0; a = bench.spin(); c = time.process_time(); x = f(w); c = time.process_time() - c; k = 2 * bench.REF / (a + bench.spin()); st[v] = n[0]
            if r: got[v].append(c * 1e3 * k)
            else: ans[v] = names(s, x)
    a, b, c = (ans[v] for v in V)
    print(json.dumps(dict(world=world, ask=what, members=a[1], statements=list(st.values()), ms=[round(statistics.median(got[v]), 1) for v in V], answers='equal' if a == b == c else 'DIFFERENT')), flush=True)
    for v in V: tot[v][0] += st[v]; tot[v][1] += statistics.median(got[v])
print(json.dumps(dict(world=world, ask='sum', versions=list(V), statements=[x[0] for x in tot.values()], ms=[round(x[1]) for x in tot.values()])))
