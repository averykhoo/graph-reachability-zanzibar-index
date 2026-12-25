"""bench.py build WORLD OUT | write WORLD BASE(sqlite path or pg db) LABEL STEP3CODE REPS | digest BASE
ZFS in the environment picks the compile form. JSON lines."""
import hashlib, json, os, re, resource, shutil, sqlite3, statistics, sys, time, warnings
from collections import Counter
from pathlib import Path
warnings.simplefilter('ignore')
S = Path('/tmp/claude-0/s/625499367457/scratchpad'); N = S/'notes/fast-schema'
import importlib.util
spec = importlib.util.spec_from_file_location('probe', S/'wtduck/benchmarks/columnar_db_probe.py'); probe = importlib.util.module_from_spec(spec); spec.loader.exec_module(probe)
PG = 'postgresql+psycopg2://postgres@127.0.0.1:56021/'
SCHEMA = os.environ.get('SCHEMA')
def text():
    from benchmarks.atlassian_scale_gen import schema_text
    return Path(SCHEMA).read_text() if SCHEMA else schema_text('jira')
def rules():
    from zanzibar.schema import parse_openfga_schema
    return parse_openfga_schema(text())
def src(world):
    c = sqlite3.connect(f'file:{S}/columnar/{world}/base.sqlite?mode=ro', uri=True)
    return sorted(c.execute("select subject_predicate,subject_type,subject_name,relation,object_type,object_name from zanzibar_relation_tuple"))
def build(world, out):
    from sqlmodel import Session, create_engine
    from benchmarks.atlassian_scale_bench import seed
    from zanzibar.store import build_index
    Path(out).unlink(missing_ok=True); eng = create_engine(f'sqlite:///{out}'); seed(eng, 'src', text(), src(world)); t = time.process_time()
    with Session(eng) as s: build_index(s, 'src', index_store_id='gidx', bulk=True); s.commit()
    t = time.process_time() - t; eng.dispose(); c = sqlite3.connect(out); c.execute('vacuum'); q = lambda x: c.execute(x).fetchone()[0]
    print(json.dumps(dict(world=world, out=out, zfs=os.environ.get('ZFS', ''), build_cpu=round(t, 1), rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024, edges=q('select count(*) from zanzibar_edge'), direct=q('select count(*) from zanzibar_edge where direct_edge_count>0'),
      derived=q('select count(*) from zanzibar_edge where derived'), nodes=q('select count(*) from zanzibar_node'), residues=q('select count(*) from zanzibar_residue'), refs=q('select count(*) from zanzibar_residue_ref'), outbox=q('select count(*) from zanzibar_delta_outbox'),
      index_bytes=sum(b for n, b in c.execute("select tbl_name, sum(pgsize) from dbstat join sqlite_schema on dbstat.name=sqlite_schema.name where tbl_name in ('zanzibar_edge','zanzibar_node','zanzibar_residue','zanzibar_residue_ref','zanzibar_index_entity') group by 1")),
      digest=answers(lambda x: c.execute(x).fetchall()))), flush=True)
def answers(q, rels=None):
    """The state of every declared relation, by name: closure rows of bare subjects, stars, bare names in neg. No leaf families, no usersets."""
    nm = {i: tuple(x) for i, *x in q("select id,type,name,predicate,wildcard from zanzibar_node where store_id='gidx'")}; h = []; keep = set((os.environ.get('RELS') or '').split(',')) - {''}
    ok = lambda o: '.' not in o[2].replace('...', '') and (not keep or f'{o[0]}#{o[2]}' in keep)
    for s, o in q("select subject_id,object_id from zanzibar_edge where store_id='gidx' and indirect_edge_count>0"):
        if nm[s][2] == '...' and ok(nm[o]): h.append(repr(('e', nm[s], nm[o])))
    for o, st, n in q("select object_node_id,stars,neg from zanzibar_residue where store_id='gidx'"):
        if ok(nm[o]):
            st = [x for x in json.loads(st) if x[1] == '...']; ne = sorted(nm[i] for i in json.loads(n) if i in nm and nm[i][2] == '...')
            if st or ne: h.append(repr(('r', nm[o], st, ne)))
    h.sort(); return len(h), hashlib.sha256('\n'.join(h).encode()).hexdigest()[:12]
def backend(pid): return int(Path(f'/proc/{pid}/schedstat').read_text().split()[0]) / 1e9
def plan(world):
    base = S/f'columnar/{world}/base.sqlite'; out = [(k, o) for k, o in probe.write_plan(base) if k != 'revoke_team_member']
    seen = Counter(); pick = []
    for k, o in out:
        if seen[k] < (1 if world.startswith('scoped') else 2): pick.append((k + (f'_{seen[k]}' if seen[k] else ''), o))
        seen[k] += 1
    w = json.loads((S/'notes/glue3-compare/widest.json').read_text()).get(world.rsplit('-', 1)[1]) if world.startswith('scoped') else None
    if w: pick.insert(1, ('widest_join', [('add', tuple(w))]))
    if os.environ.get('SITEJOIN', '1') == '1' :
        o = sqlite3.connect(base).execute("select object_type,object_name from zanzibar_relation_tuple where object_type='organization' and relation='member'").fetchone()
        g = sqlite3.connect(base).execute("select subject_name from zanzibar_relation_tuple where object_type='organization' and relation='member' and subject_type='group'").fetchone()
        pick.append(('site_join_new_person', [('add', ('...', 'user', 'brandnew', 'member', 'group', g[0])) if g else ('add', ('...', 'user', 'brandnew', 'member', *o))]))
    return pick
def write(world, base, label, code, reps):
    from sqlalchemy import event
    pg = '/' not in base; r = rules(); work = N/'w'/f'{label}-{os.getpid()}.sqlite'
    if not pg: shutil.copyfile(base, work)
    if code != '-':
        sys.path.insert(0, str(N)); import step3; step3.install(code)
    if os.environ.get('MAPB'): sys.path.insert(0, str(N)); import mapbatch; mapbatch.install()
    if os.environ.get('FUSE'):
        sys.path.insert(0, str(N)); import fuse; fuse.install()
    w, sess, eng = probe.shipped_writer(PG + base if pg else work, r)
    n = Counter()
    @event.listens_for(eng, 'before_cursor_execute')
    def _(conn, cur, sql, params, ctx, many):
        v = sql.split(None, 1)[0].upper(); m = re.search(r'(?:from|into|update)\s+"?(?:zanzibar_)?(\w+)', sql, re.I); n['n'] += 1; n[v + ' ' + (m.group(1) if m else '')] += 1
        if many and v == 'INSERT': n['rows ' + m.group(1)] += len(params)
    pid = sess.connection().connection.driver_connection.get_backend_pid() if pg else None; sess.commit()
    q = lambda s: [tuple(x) for x in sess.connection().exec_driver_sql(s).fetchall()]
    cpu = lambda: time.process_time() + (backend(pid) if pg else 0)
    only = [x for x in os.environ.get('ONLY', '').split(',') if x]
    for kind, ops in plan(world):
        if only and kind not in only: continue
        got = {'do': [], 'undo': []}; info = {}
        for k in range(reps):
            for step, todo in (('do', ops), ('undo', probe.back(ops))):
                e0, o0 = q('select count(*), (select coalesce(max(id),0) from zanzibar_delta_outbox) from zanzibar_edge')[0]; sess.commit(); n.clear(); a = cpu(); w.apply(todo); b = cpu(); got[step].append(b - a)
                st = n['n'] + 1; by = dict(Counter({k: v for k, v in n.items() if ' ' in k}).most_common(6))
                e1, o1 = q('select count(*), (select coalesce(max(id),0) from zanzibar_delta_outbox) from zanzibar_edge')[0]
                info[step] = dict(digest=info.get(step, {}).get('digest'), st=st, edges=e1 - e0, flips=o1 - o0, by=by)
                if k == 0: info[step]['digest'] = answers(q)[1]; sess.commit()
        for step in got: print(json.dumps(dict(label=label, world=world, db='pg' if pg else 'sqlite', kind=kind, step=step, cpu=round(statistics.median(got[step]), 3), low=round(min(got[step]), 3), **info[step])), flush=True)
    sess.close(); eng.dispose()
    for f in work.parent.glob(work.name + '*'): f.unlink()
if __name__ == '__main__':
    a = sys.argv[1:]
    if a[0] == 'build': build(*a[1:3])
    elif a[0] == 'write': write(a[1], a[2], a[3], a[4], int(a[5]))
