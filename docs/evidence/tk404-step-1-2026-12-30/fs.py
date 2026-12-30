"""usage: fz.py SEED0 SEEDS [--pg DSN] ; own random differential for the derived cascade.  PYTHONPATH picks the tree."""
import sys, random, os, collections, tempfile, traceback, warnings
warnings.simplefilter('ignore')
from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine
import zanzibar.store
from zanzibar import CascadeNotRun, AdmissionRejected
from zanzibar._interrupt import InterruptedWrite
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex, overlay, core
from zanzibar.graphindex.invariants import install_paranoia
from zanzibar.graphindex.outbox import outbox_rows, outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import Entity, RelationalTriple, parse_openfga_schema
from tests.oracle import Oracle, OracleTuple
NEW = hasattr(overlay.Overlay, '_feed')
CUTS = os.environ.get('CUTS', 'both')
stat = collections.Counter()

def rand_schema(r):
    star = r.random() < .5
    def direct(kind=None):
        opts = ['user']
        if r.random() < .55: opts.append('group#member')
        if star and r.random() < .5: opts.append('user:*')
        return '[' + ', '.join(opts) + ']'
    L = ['model', '  schema 1.1', 'type user', 'type group', '  relations']
    g = r.random()
    if g < .5: L += ['    define banned: [user]', f"    define member: [user, group#member{', user:*' if star and r.random()<.4 else ''}] but not banned"]
    elif g < .65: L += ['    define banned: [user]', '    define base: [user, group#member]', '    define member: base but not banned']
    else: L += ['    define member: [user, group#member]']
    def rels(typ, n, m, parent):
        out, names = [], []
        for i in range(n):
            out.append(f'    define d{i}: {direct()}'); names.append(f'd{i}')
        for i in range(m):
            def atom(plain=False):
                x = r.random()
                if parent and x < .3: return f"{r.choice(['d0','v0','v1'][:2+(m>1)])} from parent"
                if x < .4 : return direct()
                return r.choice(names)
            k = r.random()
            if k < .5: e = f'{atom()} but not {atom()}'
            elif k < .7: e = f'{atom()} and {atom()}'
            elif k < .8: e = f'({atom()} or {atom()}) but not {atom()}'
            elif k < .9: e = f'({atom()} and {atom()}) or {atom()}'
            else: e = f'{atom()} or {atom()}'
            out.append(f'    define v{i}: {e}'); names.append(f'v{i}')
        return out, names
    fo, fn = rels('folder', 2, 2, True)
    L += ['type folder', '  relations', '    define parent: [folder]'] + fo
    do, dn = rels('doc', 2, r.randint(2, 4), True)
    L += ['type doc', '  relations', '    define parent: [folder]'] + do
    return '\n'.join(L) + '\n', fn, dn

class Cut(RuntimeError): pass
class IntCut(KeyboardInterrupt): pass

def cut_at(n, exc, fn):
    left = [n]
    def tr(fr, ev, arg):
        f = fr.f_code.co_filename
        if 'graphindex' not in f: return None
        # lines this commit did not write and whose cut is a known bound (a finally / a contextmanager's edge)
        if ev == 'line' and os.path.basename(f) in ('unheard.py','overlay.py','processor.py','blocks.py','pairwrites.py') and fr.f_code.co_name not in ('write_call','_stored_cache_scope','ours','wrapper'):
            left[0] -= 1
            if left[0] == 0:
                sys.settrace(None); raise exc('cut')
        return tr
    sys.settrace(tr)
    try: fn()
    finally: sys.settrace(None)
    return left[0]

class St:
    """one store: schema, truth, and its handles by session"""
    def __init__(s, r, sid, engine):
        s.sid = sid; s.r = r
        while True:
            s.text, s.fn, s.dn = rand_schema(r)
            try: s.rs = parse_openfga_schema(s.text); Oracle(s.text, [])
            except Exception: continue
            if s.rs.compiled and s.rs.compiled.plans: break
        with Session(engine) as x: x.add(IndexStore(id=sid)); x.commit()
        s.stored = set(); s.h = {}
        # candidate tuples: ask the schema which are directs
        us = ['a', 'b', 'c']; gs = ['g', 'h']; fs = ['f', 'k', 'm']; ds = ['p', 'q']
        s.cand = []
        for typ, names in (('group', gs), ('folder', fs), ('doc', ds)):
            cur = None
            for line in s.text.split('\n'):
                if line.startswith('type '): cur = line[5:]
                if cur != typ or 'define' not in line or '[' not in line: continue
                rel, body = line.strip()[7:].split(': ', 1)
                inside = body[body.index('[')+1:body.index(']')] if body.count('[') == 1 else ', '.join(
                    x.split(']')[0] for x in body.split('[')[1:])
                for t in set(inside.split(', ')):
                    for o in names:
                        if t == 'user': s.cand += [('...', 'user', u, rel, typ, o) for u in us]
                        elif t == 'user:*': s.cand += [('...', 'user', '*', rel, typ, o)]
                        elif t == 'group#member': s.cand += [('member', 'group', g, rel, typ, o) for g in gs]
                        elif t == 'folder': s.cand += [('...', 'folder', f, rel, typ, o) for f in fs]
        s.cand = sorted(set(s.cand))
        subj = [('...', 'user', u) for u in us + ['zz']] + [('member', 'group', g) for g in gs]
        if '*' in s.text: subj.append(('...', 'user', '*'))
        s.grid = [(*x, rel, t, o) for x in subj for t, ns, rels in (('doc', ds, s.dn), ('folder', fs, s.fn), ('group', gs, ['member'])) for o in ns for rel in rels]
    def handle(s, sess, fresh=False):
        k = id(sess)
        if k not in s.h or fresh:
            install = k not in s.h
            if install: install_paranoia(sess, s.sid, s.rs.schema_info, level='off')
            w = WildcardIndex(ReachabilityIndex(sess, store_id=s.sid), s.rs.schema_info)
            s.h[k] = (w, DeltaProcessor(w, s.rs.compiled))
        return s.h[k]

def edges(st, sess, op, raw, bare):
    w, _ = st.handle(sess)
    sp = Ellipsis if raw[0] == '...' else raw[0]
    for d in st.rs.apply(RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)):
        a = ('...' if d.subject_predicate is Ellipsis else d.subject_predicate, d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)
        if bare:
            ix = ReachabilityIndex(sess, store_id=st.sid)
            (ix.add_edge if op == 'add' else ix.remove_edge)(*a)
        else: (w.add_tuple if op == 'add' else w.remove_tuple)(*a)

heard = collections.defaultdict(set)
if NEW:
    real = overlay.Overlay.hear
    def hear(m):
        it = real(m)
        def rd():
            for c in it:
                heard[m.store_id].update(tuple(x) for x in c); yield c
        return rd()
    overlay.Overlay.hear = hear
def rowset(sess, sid, a):
    return {(x.subject_node_id, x.subject_predicate, x.subject_type, x.subject_name, x.object_predicate, x.object_type, x.object_name) for x in outbox_rows(sess, sid, a)}

class Bad(Exception): pass

def judge(st, sess, log):
    w, p = st.handle(sess)
    o = Oracle(st.text, [OracleTuple(*t) for t in sorted(st.stored)])
    bad = [(q, w.check(*q)) for q in st.grid if w.check(*q) != o.check(*q)]
    stat['checks'] += len(st.grid)
    if bad: raise Bad(('ORACLE', 'stale allow' if any(b[1] for b in bad) else 'deny', bad[:3]))
    p.audit_fixpoint(); sess.rollback(); stat['audits'] += 1

def txn(r, sts, sess, log):
    """one root transaction. returns nothing; updates truth of sts on commit"""
    truth = {s.sid: set(s.stored) for s in sts}
    start = {s.sid: outbox_watermark(sess, s.sid) for s in sts}
    mark = dict(start); owe = {s.sid: False for s in sts}; rolled = False
    clean = {s.sid: True for s in sts}      # nothing was rolled back: heard == rows
    stack = []; dead = False
    def write(st, outer=False):
        nonlocal rolled
        free = '*' not in st.text
        for _ in range(r.randint(1, 4)):
            t = truth[st.sid]
            if t and r.random() < .45: op, raw = 'remove', r.choice(sorted(t))
            else:
                op, raw = 'add', r.choice(st.cand)
                if raw in t: continue
            bare = free and r.random() < .15
            sp = sess.begin_nested() if not outer else None
            try:
                edges(st, sess, op, raw, bare)
            except (ValueError, AdmissionRejected) as e:
                if isinstance(e, InterruptedWrite) or sp is None: raise
                sp.rollback(); clean[st.sid] = False; stat['refused'] += 1; continue
            if sp is not None: sp.commit()
            (t.add if op == 'add' else t.discard)(raw); owe[st.sid] = True; stat['writes'] += 1
            log.append((st.sid, op, raw, 'bare' if bare else ''))
    def cascade(st):
        _, p = st.handle(sess, fresh=r.random() < .15)
        heard[st.sid].clear()
        p.run_cascade(start[st.sid]); stat['cascades'] += 1
        if NEW:
            got, rows = set(heard[st.sid]), rowset(sess, st.sid, mark[st.sid])
            stat['pairs'] += len(rows)
            if not rows <= got: raise Bad(('NOT HEARD', sorted(rows - got)[:3]))
            if clean[st.sid]:
                stat['exact'] += 1
                if rows != got: raise Bad(('EXTRA', sorted(got - rows)[:3]))
        mark[st.sid] = outbox_watermark(sess, st.sid); owe[st.sid] = False; log.append((st.sid, 'cascade'))
    def pop(): # roll back innermost
        nonlocal truth, mark, owe
        sp, tr, mk, ow = stack.pop(); sp.rollback(); truth, mark, owe = tr, mk, ow
        for k in clean: clean[k] = False
        log.append(('sp-rollback', len(stack))); stat['sp_rollback'] += 1
    for _ in range(r.randint(1, 9)):
        st = r.choice(sts); x = r.random()
        if x < .42: write(st)
        elif x < .47:
            # one open call around writes and a cascade
            w, p = st.handle(sess)
            sp = sess.begin_nested(); keep = {k: set(v) for k, v in truth.items()}, dict(owe), dict(mark)
            try:
                with w.idx._write_call():
                    write(st, outer=True); p = st.handle(sess)[1]; heard[st.sid].clear(); p.run_cascade(start[st.sid])
                mark[st.sid] = outbox_watermark(sess, st.sid); owe[st.sid] = False; sp.commit(); stat['outer'] += 1
            except (ValueError, AdmissionRejected) as e:
                sp.rollback(); truth, owe, mark = keep
            for k in clean: clean[k] = False
        elif x < .62: cascade(st)
        elif x < .74:
            stack.append((sess.begin_nested(), {k: set(v) for k, v in truth.items()}, dict(mark), dict(owe))); log.append(('savepoint', len(stack))); stat['sp'] += 1
        elif x < .84 and stack: pop()
        elif x < .90 and stack:
            sp = stack.pop()[0]; sp.commit(); log.append(('release', len(stack)))
        elif x < .92: sess.expunge_all(); log.append('expunge')
        elif CUTS != 'none':
            # a cascade (or a write) cut off at a random line; a savepoint may be round it
            exc = Cut if CUTS == 'exc' or r.random() < .6 else IntCut
            inside = r.random() < .75
            if inside: stack.append((sess.begin_nested(), {k: set(v) for k, v in truth.items()}, dict(mark), dict(owe)))
            n = int(10 ** r.uniform(.3, 3.7)); _, p = st.handle(sess)
            what = r.choice(['cascade', 'write'])
            if what == 'write' and not inside: what = 'cascade'
            log.append(('cut', what, n, exc.__name__, 'inside' if inside else 'root'))
            try:
                if what == 'cascade': cut_at(n, exc, lambda: p.run_cascade(start[st.sid]))
                else:
                    c = r.choice([q for q in st.cand if q not in truth[st.sid]] or st.cand)
                    if c in truth[st.sid]: raise Cut('x')
                    cut_at(n, exc, lambda: edges(st, sess, 'add', c, False))
                    truth[st.sid].add(c); owe[st.sid] = True
                if what == 'cascade': mark[st.sid] = outbox_watermark(sess, st.sid); owe[st.sid] = False; stat['cut_missed'] += 1
                for k in clean: clean[k] = False
            except (Cut, IntCut, ValueError, AdmissionRejected) as e:
                stat['cut_' + what + ('_sp' if inside else '_root')] += 1
                if inside: pop()
                else:   # go on as a caller who swallowed it: a cascade again must refuse or be right
                    for k in clean: clean[k] = False
                    try: p.run_cascade(start[st.sid]); mark[st.sid] = outbox_watermark(sess, st.sid); owe[st.sid] = False; stat['rerun_ok'] += 1
                    except InterruptedWrite: dead = True; stat['rerun_refused'] += 1
                    if dead:
                        try: 
                            while stack: stack.pop()[0].commit()
                            sess.commit()
                        except (InterruptedWrite, CascadeNotRun): sess.rollback(); log.append('dead'); return
                        raise Bad('a cut cascade was committed')
    while stack:
        if r.random() < .3: pop()
        else: stack.pop()[0].commit()
    end = r.random()
    if end < .08: sess.rollback(); return
    if end < .12: sess.close(); return
    for st in r.sample(sts, len(sts)):
        if owe[st.sid]:
            if r.random() < .1:
                try: sess.commit()
                except CascadeNotRun: stat['notrun'] += 1
                else:
                    # only a bare write owes nothing the mark can see: documented bound
                    if not any(l[-1] == 'bare' for l in log if isinstance(l, tuple)): raise Bad('no CascadeNotRun')
                    st.handle(sess)[1].backfill(); sess.commit(); stat['bare_backfill'] += 1
                    for s in sts: 
                        s.handle(sess)[1].backfill()
                    sess.commit()
                    for s in sts: s.stored = truth[s.sid]
                    return
            cascade(st)
    if end < .2:
        sess.connection().get_transaction().commit() if False else sess.commit()
    else: sess.commit()
    for s in sts: s.stored = truth[s.sid]
    stat['commits'] += 1

def main():
    a, n = int(sys.argv[1]), int(sys.argv[2]); dsn = sys.argv[4] if len(sys.argv) > 4 else None
    bad = 0
    if dsn:
        e = create_engine(dsn); SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e)
    for seed in range(a, a + n):
        r = random.Random(seed); d = tempfile.mkdtemp(prefix='fz-', dir='/dev/shm')
        if not dsn:
            e = create_engine(f'sqlite:///{d}/x.db')
            
            def conn(c, _): c.execute('pragma synchronous=off'); c.isolation_level = None
            event.listen(e, 'connect', conn); event.listen(e, 'begin', lambda c: c.exec_driver_sql('BEGIN')); SQLModel.metadata.create_all(e)
        overlay.OUTBOX_ROWS_AT_A_TIME = r.choice([1, 3, 5000]); overlay.PAIRS_IN_MEMORY = r.choice([1, 7, 50000, 50000])
        log = []
        try:
            sts = [St(r, f's{seed}-{i}', e) for i in range(r.choice([1, 1, 2]))]
            ss = [Session(e, autoflush=r.random() < .7) for _ in range(r.choice([1, 2]))]
            for step in range(12):
                sess = r.choice(ss); log.append(('== txn', step, ss.index(sess)))
                txn(r, sts, sess, log); stat['steps'] += 1
                if NEW and [k for k in sess.info if k in ('zanzibar_unheard', 'zanzibar_unheard_kept')]: raise Bad('kept past the end')
                other = r.choice(ss)
                for st in sts: judge(st, other, log)
                for s in ss: s.rollback()
        except Exception as x:
            bad += 1; print('BAD seed', seed, type(x).__name__, str(x)[:300]); stat['bad_' + type(x).__name__] += 1
            if n == 1:
                print(sts[0].text); [print(l) for l in log]; traceback.print_exc()
        for s in ss: s.close()
        if not dsn: e.dispose()
        import shutil; shutil.rmtree(d)
    print('NEW' if NEW else 'BASE', 'seeds', n, 'bad', bad, dict(stat))

from zanzibar import Store
from zanzibar.store import build_index, rebuild_index
def smain():
    a, n = int(sys.argv[1]), int(sys.argv[2]); dsn = sys.argv[4] if len(sys.argv) > 4 else None
    if dsn: e = create_engine(dsn); SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e)
    bad = 0; import shutil
    for seed in range(a, a+n):
        r = random.Random(seed); d = tempfile.mkdtemp(prefix='fs-', dir='/dev/shm')
        if not dsn: e = create_engine(f'sqlite:///{d}/x.db'); SQLModel.metadata.create_all(e)
        overlay.OUTBOX_ROWS_AT_A_TIME = r.choice([1, 3, 5000]); overlay.PAIRS_IN_MEMORY = r.choice([1, 7, 50000])
        log = []; ss = []
        try:
            st = St(r, f'dummy{seed}', e); sid = f'S{seed}'; sync = r.random() < .5
            ss = [Session(e) for _ in range(2)]
            S = [Store(ss[0], sid, schema=st.text, sync=sync)]; S.append(Store(ss[1], sid, sync=sync if r.random() < .8 else not sync))
            mark = 0
            real_c = DeltaProcessor._evaluate_stratum
            def judge_s(w):
                nonlocal mark
                w.catch_up(); o = Oracle(st.text, [OracleTuple(*t) for t in sorted(st.stored)])
                bad = [(q, w.widx.check(*q)) for q in st.grid if w.widx.check(*q) != o.check(*q)]
                stat['checks'] += len(st.grid)
                if bad: raise Bad(('ORACLE', bad[:3]))
                w.proc.audit_fixpoint(); w.session.rollback(); stat['audits'] += 1
            for step in range(25):
                w = r.choice(S); x = r.random()
                if x < .75:
                    t = st.stored
                    if t and r.random() < .45: op, raw = 'remove', r.choice(sorted(t))
                    else:
                        op, raw = 'add', r.choice(st.cand)
                        if raw in t: continue
                    fail = r.random() < .15
                    if fail:
                        left = [r.randint(1, 2)]
                        def boom(self, keys):
                            left[0] -= 1
                            if left[0] == 0: raise RuntimeError('boom')
                            return real_c(self, keys)
                        DeltaProcessor._evaluate_stratum = boom
                    log.append((S.index(w), op, raw, 'fail' if fail else ''))
                    try:
                        (w.add_tuple if op == 'add' else w.remove_tuple)(*raw)
                        (t.add if op == 'add' else t.discard)(raw); stat['writes'] += 1
                    except (RuntimeError, ValueError, AdmissionRejected) as x:
                        stat[type(x).__name__] += 1; log.append(repr(x)[:80])
                    finally: DeltaProcessor._evaluate_stratum = real_c
                    if r.random() < .5: judge_s(r.choice(S))
                elif x < .95: w.catch_up(r.choice([1, 2, None])); stat['catch_up'] += 1; log.append('catch_up')
                else:
                    for s in ss: s.rollback()
                    b = r.random() < .5; rebuild_index(ss[0], sid, bulk=b); stat['rebuild'] += 1; log.append(('rebuild', b))
                    for s in S: s.refresh()
            for w in S: judge_s(w)
        except Exception as x:
            bad += 1; print('BAD seed', seed, type(x).__name__, str(x)[:400])
            if n == 1: print(st.text); [print(l) for l in log]; traceback.print_exc()
        for s in ss: s.close()
        if not dsn: e.dispose()
        shutil.rmtree(d)
    print('STORE', 'seeds', n, 'bad', bad, dict(stat))
smain()
