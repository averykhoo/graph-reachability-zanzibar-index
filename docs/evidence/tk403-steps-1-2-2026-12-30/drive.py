"""drive.py <out> <first> <count> <dsn|-> : independent random differential, one tree."""
import sys, random, pickle, hashlib, json, os, traceback
from collections import Counter
from unittest import mock
from sqlalchemy import event, create_engine
from sqlmodel import SQLModel
from tests.cascade_world import World
from tests import dbengine
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import blocks, overlay, core, IndexStore, ReachabilityIndex, WildcardIndex
from zanzibar.graphindex.invariants import check_invariants, check_residue_hygiene, InvariantViolation
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.models import Node, Residue
from zanzibar.schema import Entity, RelationalTriple, parse_openfga_schema, AdmissionRejected
from sqlmodel import Session, select
import zanzibar; print(zanzibar.__file__, flush=True)

class Boom(Exception): pass
class Undo(Exception): pass

class W(World):
    def __init__(self, engine, schema, sid, owc):
        self.schema, self.engine, self.store_id = schema, engine, sid
        self.rs = parse_openfga_schema(schema, object_wildcard_shapes=owc)
        self.session = Session(engine); self.session.add(IndexStore(id=sid)); self.session.commit()
        self.widx = WildcardIndex(ReachabilityIndex(self.session, store_id=sid), self.rs.schema_info)
        self.proc = DeltaProcessor(self.widx, self.rs.compiled)
        self.stored = set()

def gen_schema(r):
    """user/team/space/page; page containers are pages or spaces; boolean everywhere."""
    text = 'model\n  schema 1.1\ntype user\n'
    kinds = {}
    def direct(t, rel, stars=.35):
        k = []
        if r.random() < .8: k.append('user')
        if r.random() < stars: k.append('user:*')
        if r.random() < .5: k.append('team#member')
        if t in ('page',) and r.random() < .25: k.append('space#r0')
        if star_us and r.random() < .3: k.append('team:*#member')
        k = k or ['user']
        kinds.setdefault((t, rel), []).extend(k)
        return '[' + ', '.join(k) + ']'
    star_us = r.random() < .12
    x = r.random()
    rec = 'user, team#member' + (', user:*' if r.random() < .15 else '')
    text += 'type team\n  relations\n'
    if x < .4:
        text += f'    define raw: [{rec}]\n    define ban: [user]\n    define member: raw but not ban\n'
        kinds['team','raw'] = rec.split(', '); kinds['team','ban'] = ['user']; g = 'raw'
    elif x < .55:
        text += f'    define raw: [user, team#member]\n    define ok: [user, user:*]\n    define member: raw and ok\n'
        kinds['team','raw'] = ['user','team#member']; kinds['team','ok'] = ['user','user:*']; g='raw'
    else:
        text += f'    define member: [{rec}]\n'; kinds['team','member'] = rec.split(', '); g='member'
    rels = {'team': ['member'] + ([g] if g=='raw' else [])}
    nsp = r.randint(2, 4)
    for t in ('space', 'page'):
        n = nsp if t == 'space' else r.randint(3, 5)
        par = ['space'] if t == 'space' else r.choice([['page','space'], ['page','space'], ['page'], ['space']])
        text += f'type {t}\n  relations\n    define up: [{", ".join(par)}]\n'
        kinds[t,'up'] = par
        rels[t] = []
        for i in range(n):
            rel = f'r{i}'
            def leaf():
                z = r.random()
                if i and z < .35: return f'r{r.randrange(i)}'
                if z < .65 and not (i == 0):
                    hi = min(nsp, i) if (t=='page') else i
                    return f'r{r.randrange(max(1,hi))} from up'
                return direct(t, rel)
            if i == 0: e = direct(t, rel)
            else:
                op = r.choice(['or','and','but not','but not','but not'])
                e = f'{leaf()} {op} {leaf()}'
                if r.random() < .4: e = f'({e}) {r.choice(["or","and","but not"])} {leaf()}'
                if r.random() < .3 and (t=='page' and par != ['space'] and i < nsp or t=='space'):
                    e = f'({e}) or r{i} from up' if not e.count('from') else e
            text += f'    define {rel}: {e}\n'
            rels[t].append(rel)
    owc = frozenset()
    if r.random() < .15: owc = frozenset({(r.choice(['space','page']), 'r0')})
    return text, kinds, rels, owc

NAMES = lambda big: {'user': [f'u{i}' for i in range(10 if big else 5)] + ['U1', '007'],
    'team': ['t0','t1','T1','t2'], 'space': ['s0','s1','S1'],
    'page': [f'p{i}' for i in range(18 if big else 6)] + ['P1']}

def rand_tuple(r, kinds, names, owc):
    k = r.choice(sorted(kinds))
    if r.random() < .3: k = r.choice([x for x in sorted(kinds) if x[1] == 'up'])
    t, rel = k; what = r.choice(kinds[k]); o = r.choice(names[t])
    if (t, rel) in owc and r.random() < .3: o = '*'
    if what.endswith(':*'): return ('...', what[:-2], '*', rel, t, o)
    if '#' in what:
        st, sp = what.split('#')
        if st.endswith(':*'): return (sp, st[:-2], '*', rel, t, o)
        return (sp, st, r.choice(names[st]), rel, t, o)
    return ('...', what, r.choice(names[what]), rel, t, o)

def batch(r, stored, kinds, names, owc, first):
    now, ops = set(stored), []
    def put(x):
        if x not in now: now.add(x); ops.append(('add', x))
    def drop(x):
        if x in now: now.discard(x); ops.append(('remove', x))
    mode = 'seed' if first else r.choice(['mix','mix','person','key','undo','churn','wide'])
    if mode == 'seed':
        for _ in range(r.choice([15, 40, 70])): put(rand_tuple(r, kinds, names, owc))
    elif mode == 'mix':
        for _ in range(r.choice([1, 3, 8])):
            if now and r.random() < .5: drop(r.choice(sorted(now)))
            else: put(rand_tuple(r, kinds, names, owc))
    elif mode == 'person':
        p = r.choice(names['user'] + ['*'])
        for x in sorted(now):
            if x[2] == p: drop(x)
        if r.random() < .5: put(rand_tuple(r, kinds, names, owc))
    elif mode == 'key':
        o = r.choice(names['page'] + names['space'] + names.get('hub', []))
        mine = [x for x in sorted(now) if x[5] == o or x[2] == o]
        for x in mine: drop(x)
        for x in mine:
            if r.random() < .3: put(x)
    elif mode == 'undo':   # drop every star / exclusion and maybe put back in the same batch
        mine = [x for x in sorted(now) if x[2] == '*' or x[3] in ('ban','ok')]
        for x in mine: drop(x)
        for x in mine:
            if r.random() < .4: put(x)
    elif mode == 'churn':
        xs = [rand_tuple(r, kinds, names, owc) for _ in range(5)]
        for x in xs + r.sample(xs, 3) + xs[:2]:
            (drop if x in now else put)(x)
    else:
        for _ in range(3): 
            t = r.choice(['t0', 't1']); rel = 'raw' if ('team','raw') in kinds else 'member'
            x = ('...', 'user', r.choice(names['user']), rel, 'team', t)
            (drop if x in now else put)(x)
        xs = [x for x in sorted(now) if x[3] == 'up']
        if xs: drop(r.choice(xs))
    return ops

STAT = Counter(); STMT = [0]; TRIP = [None]
def on_exec(conn, cur, text, *a):
    STMT[0] += 1
    if TRIP[0] is not None:
        TRIP[0] -= 1
        if TRIP[0] <= 0:
            TRIP[0] = None; raise Boom()

def apply(w, ops, how):
    halves = [ops] if how != 'two' else [ops[:len(ops)//2], ops[len(ops)//2:]]
    def edges(part):
        for op, raw in part:
            sp = Ellipsis if raw[0] == '...' else raw[0]
            for d in w.rs.apply(RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)):
                (w.widx.add_tuple if op == 'add' else w.widx.remove_tuple)(
                    '...' if d.subject_predicate is Ellipsis else d.subject_predicate,
                    d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)
    from contextlib import nullcontext
    first = outbox_watermark(w.session, w.store_id)
    with (w.widx.idx._write_call() if how == 'outer' else nullcontext()):
        for part in halves:
            edges(part); w.proc.run_cascade(first)

def canon(x):
    if isinstance(x, (Counter, dict)): return sorted((repr(canon(k)), repr(canon(v))) for k, v in x.items())
    if isinstance(x, (set, frozenset)): return sorted(repr(canon(i)) for i in x)
    if isinstance(x, (list, tuple)): return [canon(i) for i in x]
    return x
def h(x): return hashlib.sha1(repr(canon(x)).encode()).hexdigest()[:12]

def unheld(w):
    held = {q.object_node_id for q in w.session.exec(select(Residue).where(Residue.store_id == w.store_id))}
    recd = set()
    for q in w.session.exec(select(Residue).where(Residue.store_id == w.store_id)):
        recd |= set(json.loads(q.neg)) | set(json.loads(q.upos))
    plans = {(t, rel) for t, rel in w.rs.compiled.plans}
    return sorted((n.type, n.predicate, n.name) for n in w.session.exec(select(Node).where(Node.store_id == w.store_id))
            if (n.type, n.predicate) in plans and not n.reference_count and n.id not in held and n.id not in recd)

def case(engine, seed, tag):
    r = random.Random(seed * 7919 + 5)
    text, kinds, rels, owc = gen_schema(r)
    try: w = W(engine, text, f'{tag}{seed}', owc)
    except (ValueError, NotImplementedError) as e:
        STAT['schema refused'] += 1; return ['norun', type(e).__name__]
    if not w.rs.compiled or not w.rs.compiled.plans: STAT['no boolean']+=1; w.close(); return ['nobool']
    STAT['ran'] += 1
    if owc: STAT['owc'] += 1
    if w.rs.compiled.sccs: STAT['scc'] += 1
    if w.rs.schema_info.crossable_shapes: STAT['crossable'] += 1
    big = r.random() < .4; names = NAMES(big); out = []
    cfg = dict(p=r.choice([overlay.PAIRS_IN_MEMORY]*2 + [300, 60, 12, 3, 1]), k=r.choice([2000, 2000, 7, 3, 1]),
               i=r.choice([900, 900, 40, 12]), side=r.choice([None, 'across', 'down']))
    pr = random.Random(seed)
    try:
      with mock.patch.object(overlay, 'PAIRS_IN_MEMORY', cfg['p']), mock.patch.object(blocks, 'KEYS_IN_A_PIECE', cfg['k']), \
         mock.patch.object(core, 'IDS_PER_STATEMENT', cfg['i']), mock.patch.object(blocks, 'SIDE', cfg['side']):
        for step in range(9):
            ops = batch(r, w.stored, kinds, names, owc, step == 0)
            if not ops: continue
            how = r.choice(['public','public','two','outer'])
            inj = r.choice([None, None, 'sp-undo', 'sp-boom', 'boom', 'paths']) if step else None
            kth = r.choice([r.randint(3, 30), r.randint(20, 120), r.randint(60,250)])
            note = ''
            last = outbox_watermark(w.session, w.store_id)
            s = w.session
            if inj in ('sp-undo', 'sp-boom'):
                w.keep = []
                try:
                    with s.begin_nested():
                        if inj == 'sp-boom': TRIP[0] = kth
                        try: apply(w, ops, how)
                        finally:
                            STAT[inj + (' hit' if inj=='sp-boom' and TRIP[0] is None else ' whole')] += 1
                            TRIP[0] = None
                        raise Undo
                except (Undo, Boom, AdmissionRejected): pass
                w.proc._bumped.clear()
            elif inj == 'boom':
                TRIP[0] = kth
                try: apply(w, ops, how); s.rollback()
                except (Boom, AdmissionRejected):
                    TRIP[0] = None; STAT['boom hit'] += 1
                    if kth % 2:
                        try: s.commit(); note = 'COMMITTED AFTER CUT'
                        except Exception: STAT['cut commit refused'] += 1
                    s.rollback()
                TRIP[0] = None; s.rollback(); w.proc._bumped.clear()
                if note.startswith('COMM'):
                    STAT['cut before change, committed'] += 1; note = ''
            n0 = STMT[0]
            try:
                if inj == 'paths':
                    with mock.patch.object(core, 'MAX_PATH_COUNT', r.choice([1, 2, 3])): apply(w, ops, how); s.commit()
                else: apply(w, ops, how); s.commit()
                res = 'ok'
            except Exception as e:
                s.rollback(); w.proc._bumped.clear(); res = type(e).__name__
                if isinstance(e, InvariantViolation): res += ' ' + str(e)[:200]
                STAT['refused ' + type(e).__name__] += 1
            if res == 'ok':
                now = set(w.stored)
                for op, raw in ops: (now.add if op == 'add' else now.discard)(raw)
                w.stored = now
            n1 = STMT[0]
            grid = []
            for _ in range(60):
                t = r.choice(['page','page','space','team']); rel = r.choice(rels[t]); o = r.choice(names[t])
                z = r.random()
                q = (('...','user', r.choice(names['user'] + ['ghost'])) if z < .7 else ('...','user','*') if z < .8
                     else ('member','team', r.choice(names['team'])))
                grid.append((*q, rel, t, o))
            bad = w.diffs(grid)
            left = unheld(w)
            inv = ''
            try:
                check_invariants(s, w.store_id, w.rs.schema_info); check_residue_hygiene(s, w.store_id, w.rs.schema_info)
                if step % 4 == 3 or step == 8: w.audit()
            except Exception as e: inv = f'{type(e).__name__}: {e}'[:300]
            s.rollback()
            rows = w.rows(); s.rollback()
            out.append(dict(step=step, inj=inj, how=how, res=res, rows=h(rows), box=h(w.outbox(last)), bad=bad, left=left, inv=inv, stmts=n1-n0, note=note, nops=len(ops)))
            s.rollback()
            if bad != ([], []): STAT['ORACLE BAD'] += 1
            if left: STAT['LEFT'] += 1
            if inv: STAT['INV'] += 1
            STAT['steps'] += 1
            if not res == 'ok' and inj != 'paths' and step == 0: 
                # drop the culprits: seed one at a time
                for op in ops:
                    try: apply(w, [op], 'public'); s.commit(); w.stored.add(op[1])
                    except Exception: s.rollback(); w.proc._bumped.clear()
    except Exception as e:
        out.append(dict(step=-1, crash=''.join(traceback.format_exception(e))[-1500:])); STAT['CRASH'] += 1; TRIP[0]=None
    finally:
        try: w.session.rollback()
        except Exception: pass
        w.close()
    return [cfg, *out]

if __name__ == '__main__':
    outp, first, count, dsn = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    def mk():
        if dsn == '-': 
            from sqlalchemy.pool import StaticPool
            e = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
            @event.listens_for(e, 'connect')
            def c(d, _): d.isolation_level = None
            @event.listens_for(e, 'begin')
            def b(conn): conn.exec_driver_sql('BEGIN')
        else: e = create_engine(dsn)
        SQLModel.metadata.create_all(e)
        event.listen(e, 'before_cursor_execute', on_exec); return e
    e = mk()
    if os.environ.get('SPY'):   # coverage of the create-ahead
        real = overlay.Overlay.create
        def spy(self, keys, implicit):
            keys = list(keys); fr = sys._getframe(1).f_code.co_name
            STAT[f'create {fr} ' + ('many' if len(keys) > 1 else 'one')] += 1
            return real(self, keys, implicit)
        overlay.Overlay.create = spy
    res = {}
    for i, seed in enumerate(range(first, first + count)):
        if i % 25 == 24 and dsn == '-': e.dispose(); e = mk()
        res[seed] = case(e, seed, 'z')
        if i % 25 == 0: pickle.dump((res, STAT), open(outp, 'wb')); print(seed, dict(STAT), flush=True)
    pickle.dump((res, STAT), open(outp, 'wb')); print('DONE', dict(STAT))
