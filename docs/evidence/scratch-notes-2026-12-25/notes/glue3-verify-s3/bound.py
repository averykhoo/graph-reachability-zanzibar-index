"""bound.py LO HI : the same batch under every cap 1.. and every path limit 1..: same refusals, same text; then Store atomicity"""
import sys, random, collections, time, traceback, warnings, os
warnings.filterwarnings('ignore')
import gen3
from sqlmodel import Session, select, func
from tests.cascade_world import World, _memory_engine
from zanzibar.graphindex import core
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.invariants import snapshot_rows
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import Store
from zanzibar.store.models import TupleLog
class One(DeltaProcessor):
    def _write_derived_people(self, people, key, add):
        for n in people: self._write_derived((n.predicate, n.type, n.name), *key, add=add)
st = collections.Counter(); t0 = time.process_time(); BIG = 2**31 - 1
class Undo(Exception): pass
def attempt(w, ops):
    """verdict of one transaction, always undone"""
    real = w.session.commit; before = w.stored
    def stop(): raise Undo
    w.session.commit = stop
    try: w.run(*ops)
    except Undo: return 'ok', False
    except Exception as e: return __import__('re').sub(r'_id=\d+', '_id=N', f'{type(e).__name__}: {e}').replace(repr(w.store_id), 'S'), '_paths_below' in (tb := traceback.format_exc()) or '_change_edges_piece' in tb
    finally: w.session.commit = real; w.stored = before
for seed in range(int(sys.argv[1]), int(sys.argv[2])):
    eng = _memory_engine(None); r = random.Random(f'b3-{seed}'); text, D, T = gen3.schema(r)
    try: rs = parse_openfga_schema(text)
    except ValueError: continue
    if not rs.compiled or not rs.compiled.plans: continue
    st['schemas'] += 1; pl = gen3.pool(D); a, b = World(eng, text, 'a', 'off'), World(eng, text, 'b', 'off', One)
    ops = gen3.first(r, pl)
    try: a.run(*ops); b.run(*ops)
    except ValueError: st['cyclic start skipped'] += 1; a.close(); b.close(); continue
    rows = a.rows()
    for _ in range(7):
        ops = gen3.batch(r, a.stored, pl)
        for kind, vals in (('cap', range(1, 15)), ('paths', range(1, 40))):
            last = None
            for x in vals:
                if kind == 'cap':
                    for w in (a, b): w.widx.idx.max_closure_fanout = x
                elif x < max((e[3] for e in rows[1]), default=0): continue
                else: core.MAX_PATH_COUNT = x
                (va, inb), (vb, _) = attempt(a, ops), attempt(b, ops); st['attempts'] += 1; st[f'{kind} ' + va.split(':')[0]] += 1; st[f'{kind} refused inside the batch'] += inb
                if va != vb: st['DIFFER'] += 1; print('DIFFER', seed, kind, x, va, '|', vb, flush=True)
                if last is not None and last[0] != 'ok' and va == 'ok': st[f'{kind} exact edges found'] += 1; st[f'{kind} edges in the batch'] += last[1]
                last = va, inb
                if va == 'ok' and kind == 'paths': break
            for w in (a, b): w.widx.idx.max_closure_fanout = 0
            core.MAX_PATH_COUNT = BIG
        assert a.rows() == rows, 'undo'
        try: a.run(*ops)
        except ValueError: continue
        b.run(*ops); rows = a.rows(); assert rows == b.rows()
    a.close(); b.close()
    # Store: a refusal leaves log, set engine and index as they were, and the next write works
    with Session(eng) as s:
        sto = Store(s, 'st', schema=text); have = set()
        for t in r.sample(pl, 40):
            sto.widx.idx.max_closure_fanout = r.choice((0, 1, 2, 3, 4)); core.MAX_PATH_COUNT = r.choice((BIG, 1, 2))
            op = 'remove' if t in have else 'add'
            n0 = s.exec(select(func.count()).select_from(TupleLog)).one(); r0 = snapshot_rows(s, 'st')
            try: getattr(sto, op + '_tuple')(*t); (have.discard if op == 'remove' else have.add)(t); st['store ok'] += 1
            except ValueError as e:
                st['store refused ' + type(e).__name__] += 1; tb = traceback.format_exc(); st['store refused inside the batch'] += '_paths_below' in tb or '_change_edges_piece' in tb
                assert s.exec(select(func.count()).select_from(TupleLog)).one() == n0 and snapshot_rows(s, 'st') == r0, ('not atomic', seed, t)
            core.MAX_PATH_COUNT = BIG
        from tests.oracle import Oracle, OracleTuple
        o = Oracle(text, [OracleTuple(*t) for t in sorted(have)])
        for q in gen3.grid(r, T, 200):
            st['facts'] += 1; assert sto.widx.check(*q) == o.check(*q) == sto.evaluator.check(*q) if hasattr(sto, 'evaluator') else sto.widx.check(*q) == o.check(*q), q
print('BOUND', *sys.argv[1:3], dict(st), 'cpu', round(time.process_time() - t0), flush=True)
