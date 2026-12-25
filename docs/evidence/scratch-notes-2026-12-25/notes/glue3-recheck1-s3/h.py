"""h.py LO HI: batched world vs one-at-a-time world vs rebuild vs oracle, with savepoints, small pieces, caps and path limits"""
import sys, os, random, collections, time, warnings, re; warnings.filterwarnings('ignore')
import g as G
from sqlmodel import SQLModel, create_engine, select
from sqlalchemy import event
from tests.cascade_world import World
from zanzibar.graphindex import core
from zanzibar.graphindex.models import DeltaOutbox
from zanzibar.graphindex.outbox import outbox_watermark, outbox_rows
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_openfga_schema
from tests.oracle import Oracle, OracleTuple
if os.environ.get('DROP'): core._ROW_CLASSES = tuple(c for c in core._ROW_CLASSES if c.__name__ not in os.environ['DROP'].split(','))
st = collections.Counter(); t0 = time.process_time(); IN = [False]
class One(DeltaProcessor):
    def _write_derived_people(self, people, key, add):
        for n in people: self._write_derived((n.predicate, n.type, n.name), *key, add=add)
real = core.ReachabilityIndex._change_edges_from_unreached
def spy(self, ids, o, c):
    st[f'batches{c:+d}'] += 1; st['edges in batches'] += len(ids); st['batches of several'] += len(ids) > 1; IN[0] = True
    r = real(self, ids, o, c); IN[0] = False; return r
core.ReachabilityIndex._change_edges_from_unreached = spy
dsn = os.environ.get('DSN'); BIG = core.MAX_PATH_COUNT; IDS, EPB = core.IDS_PER_STATEMENT, core.EDGE_ROWS_PER_BATCH
class Undo(Exception): pass
def txt(e, w): return re.sub(r'_id=\d+', '_id=N', f'{type(e).__name__}: {e}').replace(repr(w.store_id), 'S')
def raw(w, ops):
    """one write and its cascade, inside whatever transaction is open"""
    c, b = w.session.commit, w.session.rollback; w.session.commit = w.session.rollback = lambda: None
    try: w.run(*ops)
    finally: w.session.commit, w.session.rollback = c, b
def sv(w, ops, keep, mode):
    """ops in a savepoint; mode undo: always rolled back; keep: released when admitted; inner: a released inner savepoint inside an undone outer"""
    was = w.stored; v = 'ok'
    try:
        with w.session.begin_nested():
            try:
                if mode == 'inner':
                    with w.session.begin_nested(): raw(w, ops)
                else: raw(w, ops)
            except ValueError as e: v = txt(e, w); keep.append(e); raise Undo
            if mode != 'keep': raise Undo
    except Undo: w.stored = was
    return v
def reports(w, last):
    return sorted((r.action, r.subject_type, r.subject_name, r.subject_predicate, r.object_type, r.object_name, r.object_predicate) for r in outbox_rows(w.session, w.store_id, last))
for seed in range(int(sys.argv[1]), int(sys.argv[2])):
    r = random.Random(f'mine-{seed}'); text, leaf, rels = G.make(r)
    try: rs = parse_openfga_schema(text)
    except ValueError as e: st['refused ' + str(e)[:30]] += 1; continue
    if not rs.compiled or not rs.compiled.plans: continue
    if dsn: eng = create_engine(dsn, isolation_level='READ COMMITTED')
    else:
        p = os.environ['TMPDB'] + f'{os.getpid()}.db'; [os.path.exists(p + x) and os.remove(p + x) for x in ('', '-wal', '-shm')]; eng = create_engine('sqlite:///' + p)
        event.listen(eng, 'connect', lambda d, _: (setattr(d, 'isolation_level', None), d.execute('pragma journal_mode=wal'), d.execute('pragma synchronous=off'))); event.listen(eng, 'begin', lambda c: c.exec_driver_sql('BEGIN'))
    SQLModel.metadata.create_all(eng); st['schemas'] += 1; U = G.universe(leaf); par = r.choice(['off', 'residue', 'full'])
    core.IDS_PER_STATEMENT, core.EDGE_ROWS_PER_BATCH = (IDS, EPB) if r.random() < .4 else (r.choice((4, 5, 7)), r.choice((2, 4, 9)))
    A, B = World(eng, text, f'A{seed}', par), World(eng, text, f'B{seed}', par, One); W = (A, B); A.session.commit(); B.session.commit(); held = []; keep = ([], [])
    for w in W: event.listen(w.session, 'loaded_as_persistent', lambda _s, o: held.append(o))
    q = G.grid(r, rels, 260)
    for step in range(12):
        op = [('add', t) for t in U if r.random() < r.choice((.1, .2, .3))] if step == 0 else None
        plan = []                                     # one transaction: several writes, some in savepoints
        for _ in range(1 if step == 0 else r.choice((1, 1, 2, 3))): plan.append((r.choice(['plain', 'plain', 'undo', 'keep', 'inner']) if step else 'plain', r.random()))
        cap = r.choice((0, 0, 1, 2, 3, 5)) if step else 0; lim = r.choice((BIG, BIG, None)) if step else BIG
        if lim is None: lim = max([1] + [e[3] for e in A.rows()[1]]) + r.choice((0, 0, 1))
        for w in W: w.widx.idx.max_closure_fanout = cap; w.session.commit()
        core.MAX_PATH_COUNT = lim; got = []; moves = []; cur = set(A.stored); rows0 = A.rows(); A.session.commit(); s0 = r.getrandbits(32)
        for k, w in enumerate(W):
            rr = random.Random(s0); v = []; was = w.stored; last = outbox_watermark(w.session, w.store_id); IN[0] = False
            try:
                for mode, _ in plan:
                    o = op or G.ops(rr, w.stored, U)
                    if mode == 'plain': raw(w, o); v.append('ok')
                    else: v.append(mode + ' ' + sv(w, o, keep[k], mode)); st['savepoints ' + mode] += 1
                w.session.commit()
            except ValueError as e:
                v.append(txt(e, w)); keep[k].append(e); w.session.rollback(); w.proc._bumped.clear(); w.stored = was
                if k == 0: st['refused ' + type(e).__name__] += 1; st['refused inside a batch'] += IN[0]; assert w.rows() == rows0, ('not atomic', seed)
            got.append((v, w.rows(), reports(w, last), w.stored)); w.session.commit()
        core.MAX_PATH_COUNT = BIG
        for k in range(4):
            if got[0][k] != got[1][k]: st['DIFFER'] += 1; print('DIFFER', seed, step, ('verdict', 'rows', 'outbox', 'stored')[k], got[0][k] if k == 0 else '', got[1][k] if k == 0 else '', flush=True)
        st['transactions'] += 1; e = A.rows()[1]; st['edges compared'] += len(e); st['outbox rows'] += len(got[0][2]); st['paths>1'] += sum(x[3] > 1 for x in e); st['max paths'] = max([st['max paths']] + [x[3] for x in e])
        bad = A.diffs(q); st['facts'] += len(q); st['stale ALLOW'] += len(bad[0]); st['wrong deny'] += len(bad[1])
        if any(bad): print('WRONG', seed, step, bad[0][:2], bad[1][:2], flush=True)
        A.session.commit()
        if step in (5, 11):
            core.IDS_PER_STATEMENT, small = IDS, core.IDS_PER_STATEMENT
            F = World(eng, text, f'F{seed}-{step}', 'off'); F.run(*[('add', t) for t in sorted(A.stored)]); st['rebuilds'] += 1
            if F.rows() != A.rows(): st['REBUILD DIFFERS'] += 1; print('REBUILD', seed, step, flush=True)
            F.close(); A.session.commit(); core.IDS_PER_STATEMENT = small
    A.audit(); A.close(); B.close(); eng.dispose()
print('H', 'pg' if dsn else 'sqlite', *sys.argv[1:3], dict(st), 'cpu', round(time.process_time() - t0), flush=True)
