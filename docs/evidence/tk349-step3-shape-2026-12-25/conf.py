"""conf.py CODE PEOPLE PAGES: Confluence data centre schema, one space, a page tree with 3 children a page. Statements and CPU s, SQLite."""
import sys, os, time, warnings, tempfile, json, hashlib; warnings.simplefilter('ignore'); from pathlib import Path
sys.path[:0] = [str(Path(__file__).parent), '.']; code, N, PG = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
from sqlalchemy import event; from sqlmodel import Session, SQLModel, create_engine
from benchmarks.atlassian_scale_bench import Writer, seed; from zanzibar.store import build_index; from zanzibar.store.schema_io import open_graph_index
from zanzibar.graphindex.processor import DeltaProcessor; from zanzibar.graphindex.models import Edge
if code != 'now': import step3; step3.install(code)
S = open('tests/fga_schemas/confluence.fga').read()
def t(st, sn, rel, ot, on, sp='...'): return (sp, st, sn, rel, ot, on)
openp = lambda p: [t(k, '*', r, 'page', p) for k in ('user', 'anonymous') for r in ('view_open', 'edit_open')]
R = [t('organization', 'o', 'organization', 'space', 's'), t('group', 'all', 'member', 'organization', 'o', 'member'), t('organization', 'o', 'perm_view', 'space', 's', 'member'),
     t('organization', 'o', 'perm_add_page', 'space', 's', 'member'), t('user', 'root', 'admin', 'organization', 'o')]
R += [t('user', f'u{i}', 'member', 'group', 'all') for i in range(N)] + [t('user', f'u{i}', 'member', 'group', 'team') for i in range(20)] + [t('space', 's', 'space', 'page', 'P0')]
for i in range(PG): R += [t('space', 's', 'home_space', 'page', f'P{i}'), *openp(f'P{i}')] + ([t('page', f'P{(i-1)//3}', 'parent', 'page', f'P{i}')] if i else [])
db = Path(tempfile.mkdtemp(dir=Path(__file__).parent / 'w')) / 'c.sqlite'; eng = create_engine(f'sqlite:///{db}'); SQLModel.metadata.create_all(eng); seed(eng, 'src', S, sorted(set(R)))
with Session(eng) as s: rules = build_index(s, 'src', index_store_id='gidx', bulk=True).ruleset; s.commit()
sess = Session(eng); widx, _ = open_graph_index(sess, 'gidx', ruleset=rules); w = Writer('graph', widx, sess, rules, DeltaProcessor(widx, rules.compiled)); n = [0]
@event.listens_for(eng, 'before_cursor_execute')
def _(*a): n[0] += 1
vo = [t(k, '*', 'view_open', 'page', 'P1') for k in ('user', 'anonymous')]; g = t('group', 'team', 'restricted_viewer', 'page', 'P1', 'member'); back = lambda ops: [('remove' if o == 'add' else 'add', x) for o, x in reversed(ops)]
new = [('add', t('space', 's', 'home_space', 'page', 'NEW')), ('add', t('page', f'P{PG-1}', 'parent', 'page', 'NEW'))] + [('add', x) for x in openp('NEW')]
join = [('add', t('user', 'new', 'member', 'group', 'all'))]; tj = [('add', t('user', 'u50', 'member', 'group', 'team'))]; restrict = [('add', g)] + [('remove', x) for x in vo]
print(code, 'people', N, 'pages', PG, 'edges', sess.connection().exec_driver_sql('select count(*) from zanzibar_edge').scalar(), flush=True)
def digest():
    q = lambda s: sess.connection().exec_driver_sql(s).fetchall(); nm = {i: tuple(x) for i, *x in q("select id,type,name,predicate,wildcard from zanzibar_node")}; h = hashlib.sha256()
    for r in sorted((nm[a], nm[b], c, d, e) for a, b, c, d, e in q("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge")): h.update(repr(r).encode())
    for r in sorted((nm[o], st, sorted(nm[i] for i in json.loads(a)), sorted(nm[i] for i in json.loads(b))) for o, st, a, b in q("select object_node_id,stars,neg,upos from zanzibar_residue")): h.update(repr(r).encode())
    for r in sorted(q("select type,name,predicate,wildcard,implicit,reference_count from zanzibar_node")): h.update(repr(tuple(r)).encode())
    sess.commit(); return h.hexdigest()[:8]
for name, ops in (('new page', new), ('page away', back(new)), ('site join', join), ('site leave', back(join)), ('restrict P1', restrict), ('team join', tj), ('team leave', back(tj)), ('lift', back(restrict))):
    n[0] = 0; c = time.process_time(); w.apply(ops); c = time.process_time() - c; k = n[0]; print(f'  {name:12s} {k:7d} st {c:7.2f} s  {digest()}', flush=True)
import shutil; shutil.rmtree(db.parent)
