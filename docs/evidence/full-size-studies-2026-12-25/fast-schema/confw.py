"""conf.py CODE PEOPLE PAGES: Confluence data centre schema, one space, a page tree with 3 children a page. Statements and CPU s, SQLite."""
import sys, os, time, warnings, tempfile, json, hashlib; warnings.simplefilter('ignore'); from pathlib import Path
sys.path[:0] = [str(Path(__file__).parent), '.']; code, N, PG = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
from sqlalchemy import event; from sqlmodel import Session, SQLModel, create_engine
from benchmarks.atlassian_scale_bench import Writer, seed; from zanzibar.store import build_index; from zanzibar.store.schema_io import open_graph_index
from zanzibar.graphindex.processor import DeltaProcessor; from zanzibar.graphindex.models import Edge
if code != 'now': import step3; step3.install(code)
if os.environ.get('MAPB'): import mapbatch; mapbatch.install()
if os.environ.get('FUSE'): import fuse; fuse.install()
SCH=os.environ.get('SCHEMA','tests/fga_schemas/confluence.fga')
S = open(SCH).read()
def t(st, sn, rel, ot, on, sp='...'): return (sp, st, sn, rel, ot, on)
openp = lambda p: [t(k, '*', r, 'page', p) for k in ('user', 'anonymous') for r in ('view_open', 'edit_open')]
R = [t('organization', 'o', 'organization', 'space', 's'), t('group', 'all', 'member', 'organization', 'o', 'member'), t('organization', 'o', 'perm_view', 'space', 's', 'member'),
     t('organization', 'o', 'perm_add_page', 'space', 's', 'member'), t('user', 'root', 'admin', 'organization', 'o')]
R += [t('user', f'u{i}', 'member', 'group', 'all') for i in range(N)] + [t('user', f'u{i}', 'member', 'group', 'team') for i in range(20)] + [t('space', 's', 'space', 'page', 'P0')]
for i in range(PG): R += [t('space', 's', 'home_space', 'page', f'P{i}'), *openp(f'P{i}')] + ([t('page', f'P{(i-1)//3}', 'parent', 'page', f'P{i}')] if i else [])
db = Path(tempfile.mkdtemp(dir=Path(__file__).parent / 'w')) / 'c.sqlite'; eng = create_engine(f'sqlite:///{db}'); SQLModel.metadata.create_all(eng); seed(eng, 'src', S, sorted(set(R)))
with Session(eng) as s: rules = build_index(s, 'src', index_store_id='gidx', bulk=True).ruleset; s.commit()
sess = Session(eng); widx, _ = open_graph_index(sess, 'gidx', ruleset=rules); w = Writer('graph', widx, sess, rules, DeltaProcessor(widx, rules.compiled)); n = [0]
from collections import Counter; TR=Counter()
@event.listens_for(eng, 'before_cursor_execute')
def _(c,cur,sql,*a):
    n[0] += 1
    if os.environ.get('TRACE'):
        import traceback; fr=[f.name for f in traceback.extract_stack() if 'graphindex' in f.filename or 'step3' in f.filename or 'fuse' in f.filename or 'mapbatch' in f.filename or '<string>' in f.filename]
        TR['/'.join(fr[-5:])+' '+sql.split()[0]+' '+(sql.lower().split('zanzibar_')[1].split()[0].strip('".,') if 'zanzibar_' in sql else '')]+=1
vo = [t(k, '*', 'view_open', 'page', 'P1') for k in ('user', 'anonymous')]; g = t('group', 'team', 'restricted_viewer', 'page', 'P1', 'member'); back = lambda ops: [('remove' if o == 'add' else 'add', x) for o, x in reversed(ops)]
new = [('add', t('space', 's', 'home_space', 'page', 'NEW')), ('add', t('page', f'P{PG-1}', 'parent', 'page', 'NEW'))] + [('add', x) for x in openp('NEW')]
join = [('add', t('user', 'new', 'member', 'group', 'all'))]; tj = [('add', t('user', 'u50', 'member', 'group', 'team'))]; restrict = [('add', g)] + [('remove', x) for x in vo]
print(code, 'people', N, 'pages', PG, 'edges', sess.connection().exec_driver_sql('select count(*) from zanzibar_edge').scalar(), flush=True)
import bench; q0=lambda s: [tuple(x) for x in sess.connection().exec_driver_sql(s).fetchall()]
def digest():
    x=bench.answers(q0); sess.commit(); return x
q=lambda x: sess.connection().exec_driver_sql(x).scalar(); print('  size', dict(edges=q('select count(*) from zanzibar_edge'), nodes=q('select count(*) from zanzibar_node'), derived=q('select count(*) from zanzibar_edge where derived'), residues=q('select count(*) from zanzibar_residue'), refs=q('select count(*) from zanzibar_residue_ref')), digest(), flush=True)
for name, ops in (('new page', new), ('page away', back(new)), ('site join', join), ('site leave', back(join)), ('restrict P1', restrict), ('team join', tj), ('team leave', back(tj)), ('lift', back(restrict))):
    if os.environ.get('ONLYC') and name not in os.environ['ONLYC'].split(','): continue
    TR.clear(); n[0] = 0; c = time.process_time(); w.apply(ops); c = time.process_time() - c; k = n[0]; TRC = Counter(TR); print(f'  {name:12s} {k:7d} st {c:7.2f} s  {digest()}', flush=True)
    for k_, v_ in TRC.most_common(24) if os.environ.get('TRACE') else []: print('     ', v_, k_)
pass; import shutil; shutil.rmtree(db.parent)
