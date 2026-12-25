"""measure.py load WORLD | run WORLD ROUNDS.  Before/after of the row 353 keys on PostgreSQL, one code (this branch), two table forms.

load: the world goes in with the tables of `wt/glue3` (PYTHONPATH decides), database o<WORLD>; n<WORLD> is its template copy after upgrade.sql.
run: a new issue and a level change, done and undone, the two databases in turn; ms of client CPU + server CPU (schedstat), wall, and a digest of the rows."""
import hashlib, importlib.util, json, re, statistics, sys, time, warnings
from collections import defaultdict
from pathlib import Path
warnings.simplefilter('ignore')
import psycopg2
S = Path('/tmp/claude-0/s/625499367457/scratchpad'); H = Path(__file__).parent; U = 'postgresql+psycopg2://postgres@127.0.0.1:56411/'
spec = importlib.util.spec_from_file_location('probe', S / 'wtduck/benchmarks/columnar_db_probe.py'); probe = importlib.util.module_from_spec(spec); spec.loader.exec_module(probe)
mode, world = sys.argv[1:3]; base = S / f'columnar/scoped-1000u-{world}/base.sqlite'
def con(db): c = psycopg2.connect(f'host=127.0.0.1 port=56411 user=postgres dbname={db}'); c.autocommit = True; return c, c.cursor()
def size(k): k.execute("select pg_indexes_size('zanzibar_edge') + pg_indexes_size('zanzibar_node'), (select count(*) from zanzibar_edge), (select count(*) from zanzibar_node)"); a, e, n = k.fetchone(); return dict(index_mb=round(a / 1e6, 1), edges=e, nodes=n)
if mode == 'load':
    c, k = con('postgres'); k.execute(f'create database o{world}'); probe.pg_copy(base, U + f'o{world}'); k.execute(f'create database n{world} template o{world}')
    c, k = con(f'n{world}'); print('before', size(k), flush=True)
    for i in (1, 2):
        t = time.perf_counter(); k.execute((H / 'upgrade.sql').read_text()); print(f'upgrade {i}: {time.perf_counter() - t:.2f} s', size(k), flush=True)
    k.execute('vacuum analyze'); sys.exit()
def backend(pid): return int(Path(f'/proc/{pid}/schedstat').read_text().split()[0]) / 1e9
def digest(eng):
    c = eng.raw_connection(); k = c.cursor(); q = lambda s: (k.execute(s), k.fetchall())[1]; h = hashlib.sha256()
    nm = {i: x for i, *x in q("select id,type,name,predicate,wildcard from zanzibar_node where store_id='gidx'")}
    for r in sorted((nm[a], nm[b], x, y, z) for a, b, x, y, z in q("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge where store_id='gidx'")): h.update(repr(r).encode())
    for r in sorted(q("select type,name,predicate,wildcard,implicit,reference_count from zanzibar_node where store_id='gidx'")): h.update(repr(r).encode())
    c.rollback(); c.close(); return h.hexdigest()[:10]
rules = probe.jira_rules(); first = {}
for kind, ops in probe.write_plan(base): first.setdefault(kind, ops)
got = defaultdict(list); W = {}; same = {}
for db in 'on':
    w, sess, eng = probe.shipped_writer(U + db + world, rules); W[db] = (w, sess, eng, sess.connection().connection.driver_connection.get_backend_pid()); sess.commit()
for r in range(int(sys.argv[3]) + 1):
    for kind in ('add_ordinary_issue', 'set_level'):
        for db in ('on', 'no')[r % 2]:
            w, sess, eng, pid = W[db]
            for step, ops in (('do', first[kind]), ('undo', probe.back(first[kind]))):
                a, b, t = time.process_time(), backend(pid), time.perf_counter(); w.apply(ops); t = time.perf_counter() - t; a, b = time.process_time() - a, backend(pid) - b
                if r: got[kind, step, db].append((a + b, b, t))
                else: same.setdefault((kind, step), {})[db] = digest(eng)
for (kind, step), d in same.items():
    print(world, kind, step, *(f"{n} cpu {statistics.median(x[0] for x in g)*1e3:.0f} server {statistics.median(x[1] for x in g)*1e3:.0f} wall {statistics.median(x[2] for x in g)*1e3:.0f} ms;" for n, g in (('old keys', got[kind, step, 'o']), ('new keys', got[kind, step, 'n']))), 'rows equal' if d['o'] == d['n'] else 'ROWS DIFFER', d['o'], flush=True)
