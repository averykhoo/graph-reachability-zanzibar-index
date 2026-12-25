"""measure.py LABEL DB PEOPLE PAGES REPS: one Confluence space, 3 children a page, the graph index alone, its own checks off.
LABEL is only printed: run it with PYTHONPATH on the tree to measure (before: 80021ac; after: the branch), from that tree's root.
DB: sqlite, or a PostgreSQL URL whose tables are dropped first. One JSON line a write: median CPU ms (client, server), statements,
outbox rows written, and a digest of every node, edge, residue, reference and ordinal row by name, to compare between two runs."""
import json, os, statistics, sys, tempfile, time, warnings, zlib
from pathlib import Path
warnings.simplefilter('ignore'); sys.path.insert(0, os.getcwd())
from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine
from benchmarks.atlassian_scale_bench import Writer, seed
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.store import build_index
from zanzibar.store.schema_io import open_graph_index
label, db, N, P, reps = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
def t(st, sn, rel, ot, on, sp='...'): return (sp, st, sn, rel, ot, on)
back = lambda ops: [('remove' if o == 'add' else 'add', x) for o, x in reversed(ops)]
openp = lambda p: [t(k, '*', r, 'page', p) for k in ('user', 'anonymous') for r in ('view_open', 'edit_open')]
R = [t('organization', 'o', 'organization', 'space', 's'), t('group', 'all', 'member', 'organization', 'o', 'member'), t('organization', 'o', 'perm_view', 'space', 's', 'member'),
     t('organization', 'o', 'perm_add_page', 'space', 's', 'member'), t('user', 'root', 'admin', 'organization', 'o'), t('space', 's', 'space', 'page', 'P0')]
R += [t('user', f'u{i}', 'member', 'group', 'all') for i in range(N)] + [t('user', f'u{i}', 'member', 'group', 'team') for i in range(20)]
for i in range(P): R += [t('space', 's', 'home_space', 'page', f'P{i}'), *openp(f'P{i}')] + ([t('page', f'P{(i-1)//3}', 'parent', 'page', f'P{i}')] if i else [])
WRITES = {
    'move': [('remove', t('page', 'P0', 'parent', 'page', 'P1')), ('add', t('page', 'P2', 'parent', 'page', 'P1'))],
    'site join': [('add', t('user', 'new', 'member', 'group', 'all'))],
    'restrict': [('add', t('group', 'team', 'restricted_viewer', 'page', 'P1', 'member'))] + [('remove', t(k, '*', 'view_open', 'page', 'P1')) for k in ('user', 'anonymous')],
    'new page': [('add', t('space', 's', 'home_space', 'page', 'NEW')), ('add', t('page', f'P{P-1}', 'parent', 'page', 'NEW'))] + [('add', x) for x in openp('NEW')]}
UNDO = {'move': 'move back', 'site join': 'site leave', 'restrict': 'lift', 'new page': 'page removed'}
pg = db != 'sqlite'; tmp = tempfile.TemporaryDirectory(); eng = create_engine(db if pg else f'sqlite:///{tmp.name}/c.sqlite')
if pg: SQLModel.metadata.drop_all(eng)
SQLModel.metadata.create_all(eng); seed(eng, 'src', Path('tests/fga_schemas/confluence.fga').read_text(), sorted(set(R)))
with Session(eng) as s: rules = build_index(s, 'src', index_store_id='gidx', bulk=True).ruleset; s.commit()
if pg:
    with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c: c.exec_driver_sql('vacuum analyze')
sess = Session(eng); widx, _ = open_graph_index(sess, 'gidx', ruleset=rules); w = Writer('graph', widx, sess, rules, DeltaProcessor(widx, rules.compiled)); n = [0]
@event.listens_for(eng, 'before_cursor_execute')
def _(*a): n[0] += 1
q = lambda x: sess.connection().exec_driver_sql(x).fetchall()
pid = sess.connection().connection.driver_connection.info.backend_pid if pg else None; sess.commit()
cpu = lambda: (time.process_time(), int(Path(f'/proc/{pid}/schedstat').read_text().split()[0]) / 1e9 if pg else 0.0)
def digest():
    acc = 0; nm = {}
    def add(*r): nonlocal acc; x = repr(r).encode(); acc += zlib.crc32(x) << 32 | zlib.adler32(x)
    for i, a, b, c, d, imp, ref in q("select id,type,name,predicate,wildcard,implicit,reference_count from zanzibar_node"): nm[i] = '|'.join((a, b, c, d)); add('n', nm[i], bool(imp), ref)
    for a, o, x, y, c in q("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge"): add('e', nm[a], nm[o], x, y, bool(c))
    for o, st, a, b in q("select object_node_id,stars,neg,upos from zanzibar_residue"): add('r', nm[o], st, sorted(nm[i] for i in json.loads(a)), sorted(nm[i] for i in json.loads(b)))
    for a, b in q("select subject_node_id,object_node_id from zanzibar_residue_ref"): add('f', nm[a], nm[b])
    top = q("select coalesce(max(id),0) from zanzibar_delta_outbox")[0][0]; sess.commit(); return f'{acc % (1 << 64):016x}'[:12], top
d, top = digest(); print(json.dumps(dict(label=label, db='pg' if pg else 'sqlite', people=N, pages=P, write='built', rows=d)), flush=True)
for name, ops in WRITES.items():
    got = {}
    for r in range(reps):
        for step, todo in ((name, ops), (UNDO[name], back(ops))):
            n[0] = 0; a = cpu(); w.apply(todo); b = cpu(); k = n[0]; d, now = digest()
            got.setdefault(step, []).append(((b[0] - a[0]) * 1e3, (b[1] - a[1]) * 1e3, k, now - top, d)); top = now
    for step, x in got.items():
        assert len({y[2:] for y in x}) == 1, (step, x)
        print(json.dumps(dict(label=label, db='pg' if pg else 'sqlite', people=N, pages=P, write=step, client_ms=round(statistics.median(y[0] for y in x)), server_ms=round(statistics.median(y[1] for y in x)), statements=x[0][2], outbox=x[0][3], rows=x[0][4])), flush=True)
