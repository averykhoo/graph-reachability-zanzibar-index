"""floor.py WORLD DB REPS: the same row changes by the raw driver. Levels: w = row writes only; wr = + the old rows any method must read (see report), raw = + every distinct old row the prototype read."""
import fp, sys, json, sqlite3, shutil, statistics, time, os
from collections import Counter
world, db, reps = sys.argv[1], sys.argv[2], int(sys.argv[3]); only = sys.argv[4].split(',') if len(sys.argv) > 4 else None
cap = json.load(open(fp.H / f'w/cap-{world}.json')); pg = db != 'sqlite'
if pg:
    import psycopg2; from psycopg2.extras import execute_values
    con = psycopg2.connect(f'host=127.0.0.1 port=56011 user=postgres dbname={db}'); pid = con.get_backend_pid(); cur = con.cursor()
else:
    path = fp.H / f'w/floor-{world}-{os.getpid()}.sqlite'; shutil.copyfile(fp.base_of(world), path); con = sqlite3.connect(path, isolation_level=None); cur = con.cursor()
    for p in ('journal_mode=wal', 'synchronous=FULL', 'cache_size=-262144'): cur.execute('pragma ' + p)
def cpu(): return time.process_time(), fp.backend(pid) if pg else 0.0
ch = lambda xs, n=900: [xs[i:i + n] for i in range(0, len(xs), n)]
n_st = [0]
def ids_sql(sql, ids, *more):
    for c in ch(ids, 100000 if pg else 900):
        n_st[0] += 1
        if pg: cur.execute(sql.replace('@', '= any(%s)').replace('?', '%s'), (*more, c))
        else: cur.execute(sql.replace('@', f"in ({','.join('?' * len(c))})"), (*more, *c))
        if sql.startswith('select'): cur.fetchall()
def insert(t, cols, rows):
    if not rows: return
    n_st[0] += 1; q = f"insert into zanzibar_{t} ({','.join(cols)}) "
    if pg:
        ty = {'id': 'int', 'store_id': 'text', 'derived': 'bool', 'implicit': 'bool', 'reference_count': 'int', 'version': 'int', 'ordinal': 'int'}; tt = lambda c: ty.get(c) or ('int' if c.endswith('_id') or c.endswith('count') else 'text')
        cur.execute(q + 'select * from unnest(' + ','.join(f'%s::{tt(c)}[]' for c in cols) + ')', [list(x) for x in zip(*rows)])
    else: cur.executemany(q + f"values ({','.join('?' * len(cols))})", rows)
def boolify(cols, rows): return [tuple(bool(x) if c in ('derived', 'implicit') else x for c, x in zip(cols, r)) for r in rows] if pg else [tuple(r) for r in rows]
def apply(cp, level, refs=True):
    d = cp['diff']; n_st[0] = 1
    if not pg: cur.execute('begin immediate')
    cur.execute("update zanzibar_store set id=id where id='gidx'") if not pg else cur.execute("select id from zanzibar_store where id='gidx' for update")
    part = {}; e = d['edge']; ei = {r[0] for r in e['old']}; en = {r[0] for r in e['new']}
    if level != 'w':
        r = cp['reads'] if level == 'raw' else cp['need']
        for t, col in (('node', 'id,predicate,type,name,wildcard,implicit,reference_count'), ('edge', 'id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived'), ('residue', 'object_node_id,stars,neg,upos'), ('residue_ref', 'subject_node_id,object_node_id')):
            if r.get(t): ids_sql(f'select {col} from zanzibar_{t} where id @', r[t])
    # nodes: reference counts by delta, new nodes, dying nodes last
    nd = d['node']; ci, cr = nd['cols'].index('id'), nd['cols'].index('reference_count'); o = {r[ci]: r for r in nd['old']}; n = {r[ci]: r for r in nd['new']}; by = {}
    for i in o.keys() & n.keys(): by.setdefault(n[i][cr] - o[i][cr], []).append(i)
    dead = sorted(ei - en); ids_sql('delete from zanzibar_edge where id @', dead) if dead else None
    rs = d['residue']; ids_sql('delete from zanzibar_residue where id @', [r[0] for r in rs['old']]) if rs['old'] else None
    rr = d['residue_ref']; ids_sql('delete from zanzibar_residue_ref where id @', [r[0] for r in rr['old']]) if rr['old'] else None
    a = cpu(); g = [i for i in o if i not in n]
    if g: ids_sql('delete from zanzibar_node where id @', g)
    b = cpu()
    insert('node', nd['cols'], boolify(nd['cols'], [r for i, r in n.items() if i not in o]))
    ie = d['index_entity']; insert('index_entity', ie['cols'], [r for r in ie['new']] if not apply.ent.get(json.dumps(ie['new'])) else []); apply.ent[json.dumps(ie['new'])] = 1
    chg = [r for r in e['new'] if r[0] in ei]
    if chg:
        if pg: n_st[0] += 1; cur.execute('update zanzibar_edge e set direct_edge_count=x.d, indirect_edge_count=x.n, derived=x.v from unnest(%s::int[],%s::int[],%s::int[],%s::bool[]) x(i,d,n,v) where e.id=x.i', [[r[0] for r in chg], [r[4] for r in chg], [r[5] for r in chg], [bool(r[6]) for r in chg]])
        else: n_st[0] += 1; cur.executemany('update zanzibar_edge set direct_edge_count=?, indirect_edge_count=?, derived=? where id=?', [(r[4], r[5], r[6], r[0]) for r in chg])
    insert('edge', e['cols'], boolify(e['cols'], [r for r in e['new'] if r[0] not in ei]))
    x = d['delta_outbox']; insert('delta_outbox', x['cols'][1:], [r[1:] for r in x['new']])
    if refs:
        for k, i in by.items():
            if k: ids_sql('update zanzibar_node set reference_count=reference_count+? where id @', i, k)
    insert('residue', rs['cols'], rs['new'])
    insert('residue_ref', rr['cols'], rr['new'])
    con.commit() if pg else cur.execute('commit'); n_st[0] += 1
    return b[0] - a[0] + b[1] - a[1]
apply.ent = {}
def need(kind, step):
    """Old rows any correct method reads: rows it changes or deletes (counts), and for the evaluation the changed people's rows on the operands (rows returned to _SetContext/feeder reads)."""
    cp = cap[f'{kind}/{step}']; d = cp['diff']; e = {r[0] for r in d['edge']['old']}; nd = {r[0] for r in d['node']['old']}
    names = {i for r in d['delta_outbox']['new'] for i in r[2:4]}
    keep = {tuple(x) for x in NEED[f'{kind}/{step}']} if NEED else set()
    return dict(edge=sorted(e | {i for t, i in keep if t == 'edge'}), node=sorted((nd | names | {i for t, i in keep if t == 'node'}) & set(cp['reads'].get('node', []))), residue=sorted({r[0] for r in d['residue']['old']} | set(cp['reads'].get('residue', []))), residue_ref=sorted({r[0] for r in d['residue_ref']['old']}))
nf = fp.H / f'w/need-{world}.json'; NEED = json.load(open(nf)) if nf.exists() else None
for k in {x.split('/')[0]: 1 for x in cap}:
    if only and k not in only: continue
    for s in ('do', 'undo'): cap[f'{k}/{s}']['need'] = need(k, s)
    # undo's diff must be the reverse of do's in ids: rebuild it that way
    a, b = cap[f'{k}/do'], cap[f'{k}/undo']
    for t in ('node', 'edge', 'residue', 'residue_ref'): b['diff'][t] = dict(cols=a['diff'][t]['cols'], new=a['diff'][t]['old'], old=a['diff'][t]['new'])
    b['diff']['index_entity']['new'] = []
    for level, refs in (('w', True), ('w', False), ('wr', True), ('raw', True)):
        got = {'do': [], 'undo': []}; st = {}
        for r in range(reps + 1):
            for s in ('do', 'undo'):
                sp = fp.spin(); x = cpu(); nodedel = apply(cap[f'{k}/{s}'], level, refs); y = cpu(); st[s] = n_st[0]; f = fp.factor(sp, fp.spin())
                if r and f: got[s].append(((y[0] - x[0] + y[1] - x[1]) * f, (y[0] - x[0]) * f, (y[1] - x[1]) * f, nodedel * f))
        for s in ('do', 'undo'):
            m = [round(statistics.median(c) * 1e3, 1) for c in zip(*got[s])]
            print(json.dumps(dict(world=world, db='pg' if pg else 'sqlite', code='floor-' + level + ('' if refs else '-norefs'), kind=k, step=s, ms=m[0], client=m[1], server=m[2], nodedel=m[3], low=round(min(c[0] for c in got[s]) * 1e3, 1), statements=st[s], need={t: len(v) for t, v in cap[f'{k}/{s}']['need'].items()} if level == 'wr' else None)), flush=True)
con.close()
if not pg:
    for f in path.parent.glob(path.name + '*'): f.unlink()
