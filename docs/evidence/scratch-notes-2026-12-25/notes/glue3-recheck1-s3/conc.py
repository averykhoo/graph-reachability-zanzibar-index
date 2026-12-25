"""conc.py LO HI (DSN set): two writer processes on ONE store: (a) Store, (b) index level several ops a transaction; then oracle, replay one at a time, invariants"""
import sys, random, collections, time, os, warnings, multiprocessing as mp
warnings.filterwarnings('ignore')
import gen3
from sqlmodel import Session, SQLModel, create_engine, select
from tests.cascade_world import World
from zanzibar.graphindex import core, IndexStore, ReachabilityIndex, WildcardIndex
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.invariants import install_paranoia
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import Store
from zanzibar.store.models import TupleLog
from tests.oracle import Oracle, OracleTuple
def engine(): return create_engine(os.environ['DSN'], isolation_level='READ COMMITTED')
class One(DeltaProcessor):
    def _write_derived_people(self, people, key, add):
        for n in people: self._write_derived((n.predicate, n.type, n.name), *key, add=add)
def writer(mode, me, sid, text, pl, seed, q, gate):
    eng = engine(); r = random.Random(f'{seed}-{me}'); c = collections.Counter(); have = set()
    real = core.ReachabilityIndex._change_edges_from_unreached
    def spy(self, ids, o, n): c['edges'] += len(ids); c['multi'] += len(ids) > 1; return real(self, ids, o, n)
    core.ReachabilityIndex._change_edges_from_unreached = spy
    lock = core.ReachabilityIndex._lock_store
    try:
        if mode == 'store':
            s = Session(eng); w = Store(s, sid, schema=text); gate.wait()
            for _ in range(14):
                for op, t in gen3.batch(r, have, pl)[:6]:
                    for k in range(5):
                        try: getattr(w, op + '_tuple')(*t); c['ok'] += 1; break
                        except ValueError as e: c['refused ' + type(e).__name__] += 1; break
                    (have.add if op == 'add' else have.discard)(t)
        else:
            w = object.__new__(World); w.schema, w.engine, w.store_id = text, eng, sid; w.rs = parse_openfga_schema(text); w.session = Session(eng)
            install_paranoia(w.session, sid, w.rs.schema_info, level='off'); w.widx = WildcardIndex(ReachabilityIndex(w.session, store_id=sid), w.rs.schema_info); w.proc = DeltaProcessor(w.widx, w.rs.compiled); w.stored = set(); gate.wait()
            held = []
            for _ in range(30):
                ops = gen3.batch(r, w.stored, pl)
                if r.random() < .4:                       # first a trial write, undone; its objects stay alive
                    was, kept = w.stored, []; cc, rb = w.session.commit, w.session.rollback; w.session.commit = w.session.rollback = lambda: None
                    from sqlalchemy import event
                    if not held: held.append(1); event.listen(w.session, 'loaded_as_persistent', lambda _s, o: held.append(o))
                    try:
                        with w.session.begin_nested(): w.run(*gen3.batch(r, w.stored, pl)); raise KeyError
                    except (KeyError, ValueError): c['undone'] += 1
                    finally: w.session.commit, w.session.rollback = cc, rb; w.stored = was
                try: w.run(*ops); c['ok'] += 1
                except ValueError as e: c['refused ' + type(e).__name__ + str(e)[:40]] += 1
            have = w.stored
        q.put((me, dict(c), have, None))
    except BaseException as e:
        import traceback; q.put((me, dict(c), have, traceback.format_exc()[-1500:]))
if __name__ == '__main__':
    st = collections.Counter(); eng = engine(); SQLModel.metadata.create_all(eng)
    for seed in range(int(sys.argv[1]), int(sys.argv[2])):
        r = random.Random(f'c3-{seed}'); text, D, T = gen3.schema(r)
        try: rs = parse_openfga_schema(text)
        except ValueError: continue
        if not rs.compiled or not rs.compiled.plans: continue
        st['schemas'] += 1; pl = gen3.pool(D); r.shuffle(pl)
        for mode in ('store', 'index'):
            sid = f'{mode}{seed}'
            with Session(eng) as s:
                if mode == 'store': Store(s, sid, schema=text)
                else: s.add(IndexStore(id=sid)); s.commit()
            q, gate = mp.Queue(), mp.Barrier(2); ps = [mp.Process(target=writer, args=(mode, k, sid, text, pl[k::2], seed, q, gate)) for k in (0, 1)]
            [p.start() for p in ps]; got = [q.get(timeout=300) for _ in ps]; [p.join() for p in ps]
            stored = set()
            for me, c, have, err in got:
                if err: st['ERROR'] += 1; print('ERROR', seed, mode, me, err, flush=True)
                for k, v in c.items(): st[f'{mode} {k}'] += v
                stored |= have
            with Session(eng) as s:
                if mode == 'store':
                    stored = set()
                    for x in s.exec(select(TupleLog).where(TupleLog.store_id == sid).order_by(TupleLog.id)).all():
                        t = (x.subject_predicate, x.subject_type, x.subject_name, x.relation, x.object_type, x.object_name); (stored.add if x.op.lower() == 'add' else stored.discard)(t)
            w = object.__new__(World); w.schema, w.engine, w.store_id = text, eng, sid; w.rs = rs; w.session = Session(eng); w.stored = stored
            w.widx = WildcardIndex(ReachabilityIndex(w.session, store_id=sid), rs.schema_info); w.proc = DeltaProcessor(w.widx, rs.compiled)
            g = gen3.grid(r, T, 700); bad = w.diffs(g); st['facts'] += len(g)
            if bad != ([], []): st['WRONG'] += 1; print('WRONG', seed, mode, len(bad[0]), len(bad[1]), flush=True)
            f = World(eng, text, f'{sid}f', 'full', One); f.run(*[('add', t) for t in sorted(stored)]); st['edges'] += len(f.rows()[1])
            if f.rows() != w.rows(): st['REPLAY DIFFERS'] += 1; print('REPLAY', seed, mode, [a == b for a, b in zip(f.rows(), w.rows())], flush=True)
            f.close(); w.audit(); w.close()
    print('CONC', *sys.argv[1:3], dict(st), flush=True)
