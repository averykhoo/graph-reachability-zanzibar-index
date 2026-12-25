"""twin.py SEEDS BATCHES: two stores on the Confluence schema, one written by the code on PYTHONPATH, one with topo.py's
solve. Random batches of 1 to 3 ops (parent tuples added and removed, data cycles and self-parents included; restrictions;
group joins and leaves). After each batch every edge, residue and node row is compared by name. Prints the differences."""
import sys, random, warnings, tempfile, json, shutil; warnings.simplefilter('ignore'); from pathlib import Path
sys.path[:0] = [str(Path(__file__).parent), '.']
from sqlmodel import Session, SQLModel, create_engine
from benchmarks.atlassian_scale_bench import Writer, seed; from zanzibar.store import build_index; from zanzibar.store.schema_io import open_graph_index
from zanzibar.graphindex import processor as P
import topo
SHIPPED = P.DeltaProcessor._solve_scc
S = open('tests/fga_schemas/confluence.fga').read()
def t(st, sn, rel, ot, on, sp='...'): return (sp, st, sn, rel, ot, on)
PAGES = [f'P{i}' for i in range(6)]; USERS = [f'u{i}' for i in range(5)]
def base():
    R = [t('organization', 'o', 'organization', 'space', 's'), t('group', 'all', 'member', 'organization', 'o', 'member'), t('organization', 'o', 'perm_view', 'space', 's', 'member'),
         t('organization', 'o', 'perm_add_page', 'space', 's', 'member'), t('user', 'root', 'admin', 'organization', 'o'), t('space', 's', 'space', 'page', 'P0')]
    R += [t('user', u, 'member', 'group', 'all') for u in USERS[:3]] + [t('user', 'u0', 'member', 'group', 'team')]
    for p in PAGES: R += [t('space', 's', 'home_space', 'page', p)] + [t(k, '*', r, 'page', p) for k in ('user', 'anonymous') for r in ('view_open', 'edit_open')]
    return sorted(set(R))
def pool():
    out = [t('page', a, 'parent', 'page', b) for a in PAGES for b in PAGES]                      # cycles and self-parents too
    out += [t('space', 's', 'space', 'page', p) for p in PAGES]
    out += [t(k, '*', 'view_open', 'page', p) for p in PAGES for k in ('user', 'anonymous')]
    out += [t('group', 'team', 'restricted_viewer', 'page', p, 'member') for p in PAGES] + [t('user', u, 'restricted_viewer', 'page', p) for u in USERS[:2] for p in PAGES[:3]]
    out += [t('user', u, 'member', 'group', g) for u in USERS for g in ('all', 'team')] + [t('user', 'u4', 'admin', 'organization', 'o')]
    return out
def make(d, name):
    eng = create_engine(f'sqlite:///{d}/{name}.sqlite'); SQLModel.metadata.create_all(eng); seed(eng, 'src', S, base())
    with Session(eng) as s: rules = build_index(s, 'src', index_store_id='gidx', bulk=True).ruleset; s.commit()
    sess = Session(eng); widx, _ = open_graph_index(sess, 'gidx', ruleset=rules); return Writer('graph', widx, sess, rules, P.DeltaProcessor(widx, rules.compiled)), sess
def state(sess):
    q = lambda s: sess.connection().exec_driver_sql(s).fetchall(); nm = {i: tuple(x) for i, *x in q("select id,type,name,predicate,wildcard from zanzibar_node")}
    out = (sorted((nm[a], nm[b], c, d, e) for a, b, c, d, e in q("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge")),
           sorted((nm[o], st, sorted(map(str, (nm.get(i) for i in json.loads(a)))), sorted(map(str, (nm.get(i) for i in json.loads(b))))) for o, st, a, b in q("select object_node_id,stars,neg,upos from zanzibar_residue")),
           sorted(tuple(r) for r in q("select type,name,predicate,wildcard,implicit,reference_count from zanzibar_node")))
    sess.commit(); return out
seeds, batches = int(sys.argv[1]), int(sys.argv[2]); done = diff = refused = 0; total = topo.STAT
for sd in range(seeds):
    rng = random.Random(sd); d = tempfile.mkdtemp(dir=Path(__file__).parent / 'w'); a, sa = make(d, 'a'); b, sb = make(d, 'b'); have = set(base()); cand = pool()
    for _ in range(batches):
        ops = []; h = set(have)
        for x in rng.sample(cand, rng.randint(1, 3)):
            ops.append(('remove' if x in h else 'add', x)); h ^= {x}
        res = []
        for w, s, f in ((a, sa, SHIPPED), (b, sb, topo._solve_scc)):
            P.DeltaProcessor._solve_scc = f
            try: w.apply(ops); res.append('ok')
            except Exception as e: s.rollback(); res.append(type(e).__name__)
        if res[0] != res[1]: diff += 1; print('DIFFERENT OUTCOME', sd, ops, res)
        if res[0] != 'ok': refused += 1; continue
        have = h; done += 1
        if state(sa) != state(sb): diff += 1; print('DIFFERENT ROWS', sd, ops); break
    sa.close(); sb.close(); shutil.rmtree(d); print("seed", sd, "accepted so far", done, "differences", diff, flush=True)
print('seeds', seeds, 'batches accepted', done, 'refused by both', refused, 'differences', diff, dict(total))
