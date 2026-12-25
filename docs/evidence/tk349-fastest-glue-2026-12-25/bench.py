"""bench.py VERSION WORLD DB REPS [KINDS]: CPU and statements of single writes, each done and undone, the graph index alone (no Store), its own checks off.
VERSION  now: the code on PYTHONPATH as it is | RpMAG, RpMAGZN: the 3a + 3b prototype (../tk349-step3-shape-2026-12-25/step3.py; ZN with step 4)
         fast: this directory's seam, stratum batch and ordered solve; run on a copy patched with by_reference.py it is reported as fast-ref
WORLD    300i 1000i (Jira, 1,000 people) | conf (Confluence, one space, 300 people, 40 pages)
DB       sqlite | a PostgreSQL database name (port from PGPORT); give a fresh copy of a template
WORK: where built and copied worlds go.  ROUTE: how the prototype is sent a write (routes.py), one call unless said.
Every line: median CPU ms of client and server scaled to one machine speed (a fixed loop before and after each write), the smallest, the median as measured, the statements, and with MODE=same a digest of every row by name."""
import hashlib, importlib.util, json, os, shutil, statistics, sys, time, warnings
from collections import Counter, defaultdict
from pathlib import Path
warnings.simplefilter('ignore')
HERE = Path(__file__).resolve().parent; S = Path(os.environ.get('WORLDS', '/tmp/claude-0/s/625499367457/scratchpad')); H = Path(os.environ.get('WORK', S / 'notes/fast-proto')); TREE = Path(os.getcwd()); FORM = '-ref' if 'by_ref' in (TREE / 'src/zanzibar/schema/boolean.py').read_text() else ''
if FORM: os.environ['ZFS'] = 'ref'
PGU = f"postgresql+psycopg2://postgres@127.0.0.1:{os.environ.get('PGPORT', '56041')}/"
sys.path[:0] = [str(HERE), str(HERE.parent / 'tk349-step3-shape-2026-12-25')]
spec = importlib.util.spec_from_file_location('probe', S / 'wtduck/benchmarks/columnar_db_probe.py'); probe = importlib.util.module_from_spec(spec); spec.loader.exec_module(probe)
def t(st, sn, rel, ot, on, sp='...'): return (sp, st, sn, rel, ot, on)
back = lambda ops: [('remove' if o == 'add' else 'add', x) for o, x in reversed(ops)]
CONF = TREE / 'tests/fga_schemas/confluence.fga'; PEOPLE, PAGES = int(os.environ.get('PEOPLE', 300)), int(os.environ.get('PAGES', 40))
def base_of(world, form=None):
    form = FORM if form is None else form
    if world == 'conf': return H / f'w/conf-{PEOPLE}-{PAGES}{form}.sqlite'
    return H / f'w/{world}-ref.sqlite' if form else S / f'columnar/scoped-1000u-{world}/base.sqlite'
openp = lambda p: [t(k, '*', r, 'page', p) for k in ('user', 'anonymous') for r in ('view_open', 'edit_open')]
def rules_of(world):
    from zanzibar.schema import parse_openfga_schema
    return parse_openfga_schema(CONF.read_text()) if world == 'conf' else probe.jira_rules()
def build_conf(path):
    from sqlmodel import Session, SQLModel, create_engine
    from benchmarks.atlassian_scale_bench import seed
    from zanzibar.store import build_index
    raw = [t('organization', 'o', 'organization', 'space', 's'), t('group', 'all', 'member', 'organization', 'o', 'member'), t('organization', 'o', 'perm_view', 'space', 's', 'member'), t('organization', 'o', 'perm_add_page', 'space', 's', 'member'), t('user', 'root', 'admin', 'organization', 'o')]
    raw += [t('user', f'u{i}', 'member', 'group', 'all') for i in range(PEOPLE)] + [t('user', f'u{i}', 'member', 'group', 'team') for i in range(20)] + [t('space', 's', 'space', 'page', 'P0')]
    for i in range(PAGES): raw += [t('space', 's', 'home_space', 'page', f'P{i}'), *openp(f'P{i}')] + ([t('page', f'P{(i-1)//3}', 'parent', 'page', f'P{i}')] if i else [])
    eng = create_engine(f'sqlite:///{path}'); SQLModel.metadata.create_all(eng); seed(eng, 'src', CONF.read_text(), sorted(set(raw)))
    with Session(eng) as s: build_index(s, 'src', index_store_id='gidx', bulk=True); s.commit()
    eng.dispose()
def site(world):
    import sqlite3
    c = sqlite3.connect(f'file:{base_of(world, "")}?mode=ro', uri=True); q = lambda w, k: c.execute(f"select {k} from zanzibar_relation_tuple where object_type='organization' and relation='member' and {w}").fetchone()
    g = q("subject_type='group'", 'subject_name'); return [('add', t('user', 'brandnew', 'member', 'group', g[0]) if g else t('user', 'brandnew', 'member', *q('1=1', 'object_type, object_name')))]
def spin():
    a = time.process_time(); d = {}
    for i in range(30000): d[i % 997, 'x'] = str(i)
    return time.process_time() - a
REF = 2.65e-3                                             # the same loop and constant as the profile report's: ms are scaled to one machine speed, because other work shares it
def writes(world):
    if world == 'conf':
        vo = [t(k, '*', 'view_open', 'page', 'P1') for k in ('user', 'anonymous')]; last = f'P{PAGES-1}'
        return dict(site_join=[('add', t('user', 'new', 'member', 'group', 'all'))], restrict=[('add', t('group', 'team', 'restricted_viewer', 'page', 'P1', 'member'))] + [('remove', x) for x in vo],
                    new_page=[('add', t('space', 's', 'home_space', 'page', 'NEW')), ('add', t('page', last, 'parent', 'page', 'NEW'))] + [('add', x) for x in openp('NEW')],
                    move_page=[('remove', t('page', 'P0', 'parent', 'page', 'P1')), ('add', t('page', 'P2', 'parent', 'page', 'P1'))])
    first = {}
    for k, o in probe.write_plan(base_of(world, '')): first.setdefault(k, o)
    return dict(new_issue=first['add_ordinary_issue'], level=first['set_level'], widest=[('add', t('user', 'u114', 'member', 'group', 'g20'))], narrow=first['add_team_member'], site_join=site(world))
class World:
    def __init__(self, version, world, db):
        self.rules = rules_of(world); self.pg = db != 'sqlite'
        if self.pg: path = PGU + db
        else:
            path = H / f'w/run-{version}-{world}-{os.getpid()}.sqlite'
            if world == 'conf' and not base_of(world).exists(): build_conf(base_of(world))
            shutil.copyfile(base_of(world), path)
        self.path = path; self.count = 0; self.writer, self.sess, self.eng = probe.shipped_writer(path, self.rules); self.fast = version.startswith('fast')
        if self.fast:
            import seam, glue; glue.install(); self.glue, self.seam = glue, seam
            if version == 'fast-packed': import packed; seam.BACKEND = packed.Packed
        elif version != 'now': import step3; step3.install(version)
        from sqlalchemy import event
        @event.listens_for(self.eng, 'before_cursor_execute')
        def _s(conn, cur, sql, params, ctx, many): self.count += 1; LOG is None or LOG.append(sql)
        raw = self.sess.connection().connection.driver_connection; self.pid = raw.get_backend_pid() if self.pg else None; self.sess.commit()
    def write(self, ops):
        if self.fast and ROUTE == 'write': w = self.writer; self.glue.write(w.be, w.proc, w.ruleset, ops); self.sess.commit()
        elif self.fast: import routes; from types import SimpleNamespace as NS; w = self.writer; routes.send(NS(widx=w.be, proc=w.proc, rs=w.ruleset, session=self.sess, store_id=w.be.idx.store_id), ops, ROUTE); self.sess.commit()
        else: self.writer.apply(ops)
        self.count += 1                                    # the commit
    def cpu(self): return time.process_time(), int(Path(f'/proc/{self.pid}/schedstat').read_text().split()[0]) / 1e9 if self.pg else 0.0
    def digest(self):
        """An order-free sum of one hash a row, by name, streamed: without and with the outbox."""
        import zlib
        raw = self.eng.raw_connection(); acc = [0, 0]
        def q(sql):
            cur = raw.driver_connection.cursor('d') if self.pg else raw.driver_connection.cursor(); cur.execute(sql); yield from cur; cur.close()
        def add(kind, r, i=0): x = repr((kind, r)).encode(); acc[i] += zlib.crc32(x) << 32 | zlib.adler32(x)
        nm = {}
        for i, t, n, p, w, imp, ref, _ in q("select id,type,name,predicate,wildcard,implicit,reference_count,0 from zanzibar_node where store_id='gidx'"): nm[i] = '|'.join((t, n, p, w)); add('n', (nm[i], bool(imp), ref))
        for a, o, x, y, c in q("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge where store_id='gidx'"): add('e', (nm[a], nm[o], x, y, bool(c)))
        for o, st, n, u in q("select object_node_id,stars,neg,upos from zanzibar_residue where store_id='gidx'"): add('r', (nm[o], st, sorted(str(nm.get(i)) for i in json.loads(n)), sorted(str(nm.get(i)) for i in json.loads(u))))
        for a, b in q("select subject_node_id,object_node_id from zanzibar_residue_ref where store_id='gidx'"): add('f', (str(nm.get(a)), str(nm.get(b))))
        for r in q("select type,name,ordinal from zanzibar_index_entity where store_id='gidx'"): add('i', tuple(r))
        for r in q("select action,subject_type,subject_name,subject_predicate,object_type,object_name,object_predicate from zanzibar_delta_outbox where store_id='gidx' and action <> 'SNAPSHOT'"): add('o', tuple(r), 1)
        raw.rollback(); raw.close(); return tuple(f'{x % (1 << 64):016x}'[:12] for x in (acc[0], acc[0] + acc[1]))
    def close(self):
        self.sess.close(); self.eng.dispose()
        if not self.pg:
            for f in self.path.parent.glob(self.path.name + '*'): f.unlink()
LOG = None; ROUTE = os.environ.get('ROUTE', 'write')
def main():
    global LOG
    version, world, db, reps = sys.argv[1:5]; reps = int(reps); only = sys.argv[5].split(',') if len(sys.argv) > 5 else None; same = os.environ.get('MODE') == 'same'; w = World(version, world, db); show = os.environ.get('SHOW')
    for kind, ops in writes(world).items():
        if only and kind not in only: continue
        got, n, dg = defaultdict(list), {}, {}
        for r in range(reps + (not same)):
            for step, todo in (('do', ops), ('undo', back(ops))):
                LOG = [] if show and r == reps else None; w.count = 0; s0 = spin(); a = w.cpu(); w.write(todo); b = w.cpu(); f = 2 * REF / (s0 + spin()); n[step] = w.count
                if LOG: print(kind, step, *Counter(' '.join(x.split())[:150] for x in LOG).most_common(60), sep='\n   ', file=sys.stderr)
                if r or same: got[step].append(((b[0] - a[0] + b[1] - a[1]) * 1e3 * f, (b[0] - a[0]) * 1e3 * f, (b[1] - a[1]) * 1e3 * f, (b[0] - a[0] + b[1] - a[1]) * 1e3))         # the first round warms up
                if same: dg[step] = w.digest()
        for step in ('do', 'undo'):
            med = [round(statistics.median(c), 1) for c in zip(*got[step])]
            print(json.dumps(dict(world=world, db='sqlite' if db == 'sqlite' else 'pg', tables=os.environ.get('TABLES', ''), version=version + FORM + ('' if ROUTE == 'write' else ' ' + ROUTE), kind=kind, step=step, ms=med[0], client=med[1], server=med[2], low=round(min(x[0] for x in got[step]), 1), raw=med[3], statements=n[step], **({'rows': dg[step]} if same else {}))), flush=True)
    w.close()
if __name__ == '__main__': main()
