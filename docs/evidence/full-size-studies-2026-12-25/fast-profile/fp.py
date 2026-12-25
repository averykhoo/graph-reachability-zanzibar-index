"""World, writes, profiler. fp.py MODE WORLD DB REPS CODE   MODE cpu | prof | stmt | same   WORLD 300i 1000i conf   DB sqlite | pg database"""
import hashlib, importlib.util, json, os, re, shutil, signal, sqlite3, statistics, sys, time, warnings
from collections import Counter, defaultdict
from pathlib import Path
warnings.simplefilter('ignore')
S = Path('/tmp/claude-0/s/625499367457/scratchpad'); H = S / 'notes/fast-profile'; W = S / 'wtfp'; PGU = 'postgresql+psycopg2://postgres@127.0.0.1:56011/'
sys.path[:0] = [str(H), str(W), str(W / 'src')]
spec = importlib.util.spec_from_file_location('probe', S / 'wtduck/benchmarks/columnar_db_probe.py'); probe = importlib.util.module_from_spec(spec); spec.loader.exec_module(probe)
def backend(pid): return int(Path(f'/proc/{pid}/schedstat').read_text().split()[0]) / 1e9
def t(st, sn, rel, ot, on, sp='...'): return (sp, st, sn, rel, ot, on)
back = lambda ops: [('remove' if o == 'add' else 'add', x) for o, x in reversed(ops)]
def base_of(world): return H / 'w/conf.sqlite' if world == 'conf' else S / f'columnar/scoped-1000u-{world}/base.sqlite'
def conf_rules():
    from zanzibar.schema import parse_openfga_schema
    return parse_openfga_schema((W / 'tests/fga_schemas/confluence.fga').read_text())
def build_conf(N=300, PG=40):
    from sqlmodel import Session, SQLModel, create_engine
    from benchmarks.atlassian_scale_bench import seed
    from zanzibar.store import build_index
    R = [t('organization', 'o', 'organization', 'space', 's'), t('group', 'all', 'member', 'organization', 'o', 'member'), t('organization', 'o', 'perm_view', 'space', 's', 'member'),
         t('organization', 'o', 'perm_add_page', 'space', 's', 'member'), t('user', 'root', 'admin', 'organization', 'o')]
    R += [t('user', f'u{i}', 'member', 'group', 'all') for i in range(N)] + [t('user', f'u{i}', 'member', 'group', 'team') for i in range(20)] + [t('space', 's', 'space', 'page', 'P0')]
    for i in range(PG): R += [t('space', 's', 'home_space', 'page', f'P{i}'), *openp(f'P{i}')] + ([t('page', f'P{(i-1)//3}', 'parent', 'page', f'P{i}')] if i else [])
    eng = create_engine(f'sqlite:///{base_of("conf")}'); SQLModel.metadata.create_all(eng); seed(eng, 'src', (W / 'tests/fga_schemas/confluence.fga').read_text(), sorted(set(R)))
    with Session(eng) as s: build_index(s, 'src', index_store_id='gidx', bulk=True); s.commit()
    eng.dispose()
openp = lambda p: [t(k, '*', r, 'page', p) for k in ('user', 'anonymous') for r in ('view_open', 'edit_open')]
def writes(world):
    if world == 'conf':
        vo = [t(k, '*', 'view_open', 'page', 'P1') for k in ('user', 'anonymous')]
        return dict(site_join=[('add', t('user', 'new', 'member', 'group', 'all'))], restrict=[('add', t('group', 'team', 'restricted_viewer', 'page', 'P1', 'member'))] + [('remove', x) for x in vo])
    first = {}
    for k, o in probe.write_plan(base_of(world)): first.setdefault(k, o)
    return dict(new_issue=first['add_ordinary_issue'], level=first['set_level'], widest=[('add', t('user', 'u114', 'member', 'group', 'g20'))], narrow=first['add_team_member'])
class World:
    def __init__(self, world, db, code):
        self.rules = conf_rules() if world == 'conf' else probe.jira_rules(); self.pg = db != 'sqlite'; self.name = world
        if self.pg: path = PGU + db
        else: path = H / f'w/run-{world}-{os.getpid()}.sqlite'; shutil.copyfile(base_of(world), path)
        self.path = path; self.count = Counter(); self.code = code
        self.writer, self.sess, self.eng = probe.shipped_writer(path, self.rules)
        c, _, p = code.partition('+')
        if c and c != 'now' and not p.startswith('m'): import step3; step3.install(c)
        if p and p[0] == 'm': import mem; mem.install(p[1:], self)
        elif p: import patches; patches.install(p, self)
        from sqlalchemy import event
        @event.listens_for(self.eng, 'before_cursor_execute')
        def _s(conn, cur, sql, params, ctx, many): self.count['n'] += 1
        raw = self.sess.connection().connection.driver_connection; self.pid = raw.get_backend_pid() if self.pg else None; self.sess.commit(); self.raw = raw
    def write(self, ops): self.writer.apply(ops); self.count['n'] += 1
    def cpu(self): return time.process_time(), backend(self.pid) if self.pg else 0.0
    def q(self, sql):
        c = self.eng.raw_connection(); cur = c.cursor(); cur.execute(sql); r = cur.fetchall(); c.rollback(); c.close(); return r
    def digest(self):
        q = self.q; h = hashlib.sha256(); nm = {i: tuple(x) for i, *x in q("select id,type,name,predicate,wildcard from zanzibar_node where store_id='gidx'")}
        for r in sorted((nm[a], nm[o], x, y, bool(c)) for a, o, x, y, c in q("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge where store_id='gidx'")): h.update(repr(r).encode())
        for r in sorted((nm[o], st, sorted(str(nm.get(i)) for i in json.loads(n)), sorted(str(nm.get(i)) for i in json.loads(u))) for o, st, n, u in q("select object_node_id,stars,neg,upos from zanzibar_residue where store_id='gidx'")): h.update(repr(r).encode())
        for r in sorted((*x[:4], bool(x[4]), x[5]) for x in q("select type,name,predicate,wildcard,implicit,reference_count from zanzibar_node where store_id='gidx'")): h.update(repr(r).encode())
        return h.hexdigest()[:10]
    def close(self):
        self.sess.close(); self.eng.dispose()
        if not self.pg:
            for f in self.path.parent.glob(self.path.name + '*'): f.unlink()
# ---------------------------------------------------------------- where the time goes
PURPOSE = [('_name_entity', 'nodes'), ('node', 'nodes'), ('create', 'nodes'), ('_flush_outbox', 'outbox'), ('outbox_rows', 'outbox'), ('outbox_watermark', 'outbox'), ('gc_many', 'gc'), ('_gc_public_node', 'gc'), ('_gc_subject_node', 'gc'),
           ('_sync_residue_refs', 'residue'), ('_store_residue', 'residue'), ('_residue_states', 'residue'), ('bump_refs', 'derived edges'), ('batch', 'derived edges'), ('finish', 'derived edges'), ('_write_derived', 'derived edges'), ('_clear_derived_key', 'derived edges'),
           ('prefetch', 'evaluate'), ('_SetContext', 'evaluate'), ('_map_deltas_to_keys', 'evaluate'), ('_fan_out_bumped', 'evaluate'), ('_record_answers', 'evaluate'), ('_reconcile_subjects', 'evaluate'), ('_reconcile', 'evaluate'), ('_solve_scc', 'evaluate'), ('_solve', 'evaluate'),
           ('_run_cascade', 'cascade loop'), ('run_cascade', 'cascade loop'), ('scoped', 'cascade loop'), ('add_tuple', 'user edges'), ('remove_tuple', 'user edges'), ('commit', 'commit')]
PUR = dict(PURPOSE)
def purpose(f):
    while f is not None:
        c = f.f_code
        if 'zanzibar' in c.co_filename or 'fast-profile' in c.co_filename or c.co_filename == '<string>' or c.co_name == 'commit':
            p = PUR.get(c.co_name)
            if p is None and c.co_name == '__init__' and '_SetContext' in c.co_qualname: p = 'evaluate'
            if p: return p
        f = f.f_back
    return 'other'
def layer(f):
    fn, name = f.f_code.co_filename, f.f_code.co_name
    if fn.startswith('<sqlalchemy'): return 'sa orm'
    if 'sqlalchemy' in fn:
        if name in ('do_execute', 'do_executemany', 'do_execute_no_params', 'do_commit', 'do_rollback', 'do_begin') or (fn.endswith('engine/cursor.py') and name in ('fetchall', 'fetchone', 'fetchmany')) or 'psycopg2' in fn: return 'driver'
        p = fn.split('sqlalchemy/')[-1]
        if p.startswith('orm/'): return 'sa orm'
        if p.startswith('sql/') or 'dialects' in p: return 'sa sql build/compile'
        return 'sa engine/result'
    if 'sqlmodel' in fn or 'pydantic' in fn: return 'sqlmodel'
    if 'psycopg2' in fn or 'sqlite3' in fn: return 'driver'
    if '/wtfp/' in fn or 'fast-profile' in fn or fn == '<string>': return 'our python'
    g = f.f_back
    return layer(g) if g else 'other'
def ours(f):
    while f is not None:
        fn = f.f_code.co_filename
        if '/wtfp/' in fn or 'fast-profile' in fn or fn == '<string>': return f.f_code.co_qualname
        f = f.f_back
    return '?'
class Prof:
    def __init__(self): self.a = Counter(); self.fn = Counter(); self.self_ = Counter(); self.last = 0
    def tick(self, sig, f):
        now = time.process_time(); w, self.last = now - self.last, now
        l = layer(f); self.a[l, purpose(f)] += w; o = ours(f); self.fn[o] += w
        if l == 'our python': self.self_[o] += w
    def on(self): self.last = time.process_time(); signal.signal(signal.SIGPROF, self.tick); signal.setitimer(signal.ITIMER_PROF, .001, .001)
    def off(self): signal.setitimer(signal.ITIMER_PROF, 0)
def spin():
    a = time.process_time(); d = {}
    for i in range(30000): d[i % 997, 'x'] = str(i)
    return time.process_time() - a
REF = 2.65e-3                    # constant: spintest.py, 800 spins, min 2.62 ms
def factor(a, b):
    sp = (a + b) / 2; return REF / sp if min(a, b) > 2.4e-3 and max(a, b) < 12e-3 else None
BAD = []
def main():
    mode, world, db, reps, code = sys.argv[1:6]; reps = int(reps); only = sys.argv[6].split(',') if len(sys.argv) > 6 else None
    w = World(world, db, code); out = []
    for kind, ops in writes(world).items():
        if only and kind not in only: continue
        got = defaultdict(list); n = {}; dg = {}; prof = {'do': Prof(), 'undo': Prof()}; st = {'do': Counter(), 'undo': Counter()}; cur = [None]
        if mode == 'stmt':
            from sqlalchemy import event
            t0 = [0, 0]
            def b(conn, c, sql, params, ctx, many): t0[:] = w.cpu()
            def a(conn, c, sql, params, ctx, many):
                x = w.cpu(); v = sql.split(None, 1)[0]; m = re.search(r'(?:from|into|update)\s+"?(?:zanzibar_)?(\w+)', sql, re.I); tb = m.group(1) if m else ''
                p = 'outbox' if tb == 'delta_outbox' else 'residue' if tb.startswith('residue') else purpose(sys._getframe()); s = st[cur[0]]; k = p, f'{v} {tb}', ours(sys._getframe(1)); s[k, 'n'] += 1; s[k, 'c'] += x[0] - t0[0]; s[k, 's'] += x[1] - t0[1]
            event.listen(w.eng, 'before_cursor_execute', b); event.listen(w.eng, 'after_cursor_execute', a)
        for r in range(reps + (mode != 'same')):
            for step, todo in (('do', ops), ('undo', back(ops))):
                warm = r == 0 and mode != 'same'; cur[0] = step; w.count.clear()
                if warm: st[step].clear()
                sp = spin(); a0 = w.cpu()
                if mode == 'prof' and not warm: prof[step].on()
                w.write(todo)
                if mode == 'prof': prof[step].off()
                b0 = w.cpu(); f = factor(sp, spin())
                if not warm: (f is None and BAD.append(1)) or (f and got[step].append(((b0[0] - a0[0] + b0[1] - a0[1]) * f, (b0[0] - a0[0]) * f, (b0[1] - a0[1]) * f, b0[0] - a0[0] + b0[1] - a0[1])))
                else: st[step].clear()
                n[step] = w.count['n']
                if mode == 'same': dg[step] = w.digest()
        if mode == 'stmt': event.remove(w.eng, 'before_cursor_execute', b); event.remove(w.eng, 'after_cursor_execute', a)
        for step in ('do', 'undo'):
            med = [round(statistics.median(c) * 1e3, 1) for c in zip(*got[step])]; row = dict(world=world, db='pg' if w.pg else 'sqlite', code=code, kind=kind, step=step, ms=med[0], client=med[1], server=med[2], raw=med[3], bad=len(BAD), low=round(min(x[0] for x in got[step]) * 1e3, 1), statements=n[step])
            if dg: row['rows'] = dg[step]
            if mode == 'prof':
                P = prof[step]; k = 1e3 / reps; row.update(split={f'{a}|{b}': round(v * k, 2) for (a, b), v in P.a.most_common()}, incl={x: round(v * k, 2) for x, v in P.fn.most_common(45)}, own={x: round(v * k, 2) for x, v in P.self_.most_common(30)})
            if mode == 'stmt':
                k = 1 / reps; keys = {x for x, _ in st[step]}; row['st'] = [[*x, round(st[step][x, 'n'] * k, 1), round(st[step][x, 'c'] * k * 1e3, 2), round(st[step][x, 's'] * k * 1e3, 2)] for x in sorted(keys, key=lambda x: -st[step][x, 'c'] - st[step][x, 's'])]
            print(json.dumps(row), flush=True)
    w.close()
if __name__ == '__main__': main()
