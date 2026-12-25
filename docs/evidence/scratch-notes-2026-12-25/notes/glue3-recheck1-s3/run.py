"""run.py CODE WORLD DB REPS [level]: CPU seconds, statements and rows of the same writes. One JSON line each.

CODE: shipped (whatever zanzibar is on PYTHONPATH), set (the set-based prototype), or a step 3 patch (py, sql) on the code on PYTHONPATH.
DB: sqlite, or a PostgreSQL database name. Each write runs, then its reverse; medians of REPS rounds."""
import hashlib, importlib.util, json, os, re, shutil, sqlite3, statistics, sys, time, warnings
from collections import Counter
from pathlib import Path
S = Path('/tmp/claude-0/s/625499367457/scratchpad'); H = S / 'notes/glue3-recheck1-s3'
warnings.simplefilter('ignore')
spec = importlib.util.spec_from_file_location('probe', S / 'wtduck/benchmarks/columnar_db_probe.py'); probe = importlib.util.module_from_spec(spec); spec.loader.exec_module(probe)
code, world, db, reps, *rest = sys.argv[1:]; reps = int(reps); level = rest[0] if rest else 'off'; tag = os.environ.get('TAG', code)
only = os.environ.get('ONLY', '').split(',') if os.environ.get('ONLY') else None
base = S / f'columnar/scoped-1000u-{world}/base.sqlite'; pg = db != 'sqlite'
PG = 'postgresql+psycopg2://postgres@127.0.0.1:55936/'
import zanzibar
def backend(pid): return int(Path(f'/proc/{pid}/schedstat').read_text().split()[0]) / 1e9
rules = probe.jira_rules(); count = Counter(); work = H / 'w' / f'{tag}-{world}-{os.getpid()}.sqlite'
if code == 'set':
    if pg: ix = probe.Pg(f'host=127.0.0.1 port=55936 user=postgres dbname={db}', rules)
    else: ix = probe.Lite(work, rules)
    probe.load(ix, base); ix.settle()
    def write(ops): ix.write(ops)
    pid = ix.pid if pg else None
    def digest(): return hashlib.sha256(repr(sorted(probe.state_of(ix).items())).encode()).hexdigest()[:12]
else:
    if not pg: shutil.copyfile(base, work)
    writer, sess, eng = probe.shipped_writer(PG + db if pg else work, rules)
    if level != 'off':
        from zanzibar.graphindex.invariants import install_paranoia
        install_paranoia(sess, 'gidx', rules.schema_info, level=level)
    if code != 'shipped':
        sys.path.insert(0, str(H)); import step3; step3.install(code)
    from sqlalchemy import event
    @event.listens_for(eng, 'before_cursor_execute')
    def _s(conn, cur, sql, params, ctx, many):
        v = sql.split(None, 1)[0].upper(); m = re.search(r'(?:from|into|update)\s+"?(?:zanzibar_)?(\w+)', sql, re.I)
        count['n'] += 1; count[v + ' ' + (m.group(1) if m else '')] += 1
        if many and v != 'INSERT': count['more'] += len(params) - 1
    pid = sess.connection().connection.driver_connection.get_backend_pid() if pg else None; sess.commit()
    def write(ops):
        writer.apply(ops); count['n'] += 1        # the commit
    def digest():
        if pg: q = lambda s: sess.connection().exec_driver_sql(s).fetchall()
        else: c = sqlite3.connect(work); q = lambda s: c.execute(s).fetchall()
        st = named(q); sess.commit(); return st
    def named(q):
        nm = {i: tuple(x) for i, *x in q("select id,type,name,predicate,wildcard from zanzibar_node where store_id='gidx'")}; h = hashlib.sha256()
        for r in sorted((nm[s], nm[o], a, b, bool(c)) for s, o, a, b, c in q("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge where store_id='gidx'")): h.update(repr(r).encode())
        for r in sorted((nm[o], st, sorted(map(str, (nm.get(i) for i in json.loads(n)))), sorted(map(str, (nm.get(i) for i in json.loads(u))))) for o, st, n, u in q("select object_node_id,stars,neg,upos from zanzibar_residue where store_id='gidx'")): h.update(repr(r).encode())
        for r in sorted((*x[:4], bool(x[4]), x[5]) for x in q("select type,name,predicate,wildcard,implicit,reference_count from zanzibar_node where store_id='gidx'")): h.update(repr(r).encode())
        top = q("select coalesce(max(id),0) from zanzibar_delta_outbox")[0][0]
        return h.hexdigest()[:12], top
def cpu(): return time.process_time(), backend(pid) if pg else 0.0
def plan():
    out = [(k, ops) for k, ops in probe.write_plan(base) if k != 'add_team_member'][:3]
    f = H / 'widest.json'
    if f.exists(): out[1:1] = [('widest_join', [('add', tuple(json.loads(f.read_text())[world]))]), ('narrow_join', next(o for k, o in probe.write_plan(base) if k == 'add_team_member'))]
    ticket = sqlite3.connect(f'file:{base}?mode=ro', uri=True).execute("select object_name from zanzibar_relation_tuple where relation='project' and object_type='ticket' order by object_name").fetchone()[0]
    out.append(('one_assignee', [('add', ('...', 'user', 'u7', 'assignee', 'ticket', ticket))]))
    return [(k, o) for k, o in out if k != 'revoke_team_member']
if __name__ == '__main__':
    for kind, ops in plan():
        if only and kind not in only: continue
        got = {'do': [], 'undo': []}; info = {}; rows = {}
        for _ in range(reps):
            for step, todo in (('do', ops), ('undo', probe.back(ops))):
                count.clear()
                if code == 'set': n0 = ix.statements
                a, t = cpu(), time.perf_counter(); write(todo); w = time.perf_counter() - t; b = cpu()
                got[step].append((b[0] - a[0] + b[1] - a[1], b[0] - a[0], b[1] - a[1], w))
                info[step] = dict(statements=ix.statements - n0 + 1) if code == 'set' else dict(statements=count['n'], more=count['more'], by=dict(Counter({k: v for k, v in count.items() if ' ' in k}).most_common(7)))
                if os.environ.get('DIGEST') and _ == 0: rows[step] = digest()
        calls = {}
        for step, todo in (('do', ops), ('undo', probe.back(ops))) if os.environ.get('CALLS') else ():
            n = [0]
            def prof(f, e, a, n=n): n[0] += e in ('call', 'c_call')
            sys.setprofile(prof); write(todo); sys.setprofile(None); calls[step] = n[0]
        for step, xs in got.items():
            med = [round(statistics.median(c), 3) for c in zip(*xs)]
            print(json.dumps(dict(code=tag, world=world, db='pg' if pg else 'sqlite', paranoia=level, kind=kind, step=step, cpu=med[0], client=med[1], server=med[2], wall=med[3], low=round(min(x[0] for x in xs), 3), high=round(max(x[0] for x in xs), 3), reps=reps, **info[step], rows=rows.get(step), calls=calls.get(step))), flush=True)
    for f in work.parent.glob(work.name + '*'): f.unlink()
