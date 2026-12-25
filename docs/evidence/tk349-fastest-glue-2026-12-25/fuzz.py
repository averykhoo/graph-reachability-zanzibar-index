"""fuzz.py FIRST N: random boolean schemas (../tk332-check-2026-12-23/fuzz.py::gen_schema: usersets, stars, nested groups, `from`, recursion through
stored tuples, and / or / but not) with random histories (adds, removals, re-adds; 1 to 4 tuples a write, sent the way ROUTE says: routes.py, default ``mix``).
Compared after every write: every answer of a full grid with the oracle; every node, edge and residue row with the shipped code's.
PARANOIA off | residue | full;  SEAM_BOUND, SEAM_BACK as in glueplugin.py;  CAP, PATHS: small limits on fan-out and path count, so that refusals are compared;  DSN: a PostgreSQL database (wiped);  STEPS writes a case;  SHIPPED=0: oracle only."""
import os, random, re, sys, time, warnings
from collections import Counter
from pathlib import Path
warnings.simplefilter('ignore'); HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), os.getcwd()]
import seam, glue, routes
ref = 'ref' in os.environ.get('ZFS', ''); glue.install()
if os.environ.get('SEAM_BACK'): import packed; seam.BACKEND = getattr(packed, os.environ['SEAM_BACK'])
from sqlalchemy import text as sql
from sqlmodel import SQLModel, create_engine
from tests import cascade_world as W, oracle as O
from tests.test_matrix import AdmissionRejected
src = (HERE.parent / 'tk332-check-2026-12-23/fuzz.py').read_text(); ns = {'O': O}
exec(src[src.index('def gen_schema'):src.index('def mkdb')], ns); gen_schema, leaves = ns['gen_schema'], ns['leaves']
C = Counter(); PAR = os.environ.get('PARANOIA', 'residue'); STEPS = int(os.environ.get('STEPS', 14)); SHIPPED = os.environ.get('SHIPPED', '1') == '1' and not ref; STOP = os.environ.get('STOP', '1') == '1'; CAP = int(os.environ.get('CAP', 0))
if os.environ.get('PATHS'): seam.core.MAX_PATH_COUNT = int(os.environ['PATHS'])
def pool(r, ast):
    out = []
    for t, rel, *x in leaves(ast):
        st, wild, pred = None, False, None
        for v in x:
            if isinstance(v, bool): wild = v
        st = x[0]; pred = next((v for v in x[1:] if isinstance(v, str)), None)
        for o in (f'{t}{i}' for i in range(3)):
            for s in (['*'] if wild else [f'{st}{i}' for i in range(4 if st == 'user' else 3)]): out.append((pred or '...', st, s, rel, t, o))
    return sorted(set(out))
def case(seed, eng):
    r = random.Random(seed); schema = gen_schema(r)
    try: a, b = W.World(eng, schema, store_id=f'n{seed}', paranoia=PAR), W.World(eng, schema, store_id=f's{seed}', paranoia=PAR) if SHIPPED else None
    except (ValueError, NotImplementedError) as e: C['refused schemas'] += 1; return
    for w in (a, b) if CAP and b else (a,) if CAP else (): w.widx.idx.max_closure_fanout = CAP
    if not a.rs.compiled.plans: C['no boolean relation'] += 1
    ast = O.Oracle(schema, []).ast; ps = pool(r, ast)
    if not ps: C['no tuples'] += 1; return
    if len(ps) > 60: ps = r.sample(ps, 60)
    C['schemas'] += 1; C['recursive schemas'] += bool(getattr(a.rs.compiled, 'sccs', None) and any(p.scc is not None for p in a.rs.compiled.plans.values()))
    types = sorted({t for t, _ in ast}); subs = [('...', 'user', f'user{i}') for i in range(5)] + [('...', 'user', '*')] + [(rel, t, f'{t}{i}') for t, rel in ast for i in (0, 1)]
    if len(subs) > 14: subs = subs[:6] + r.sample(subs[6:], 8)
    grid = [(*s, rel, t, f'{t}{i}') for s in subs for t, rel in ast for i in range(3)]
    if len(grid) > 700: grid = r.sample(grid, 700)
    if b: b.widx.idx._plain = True
    past = []
    for step in range(STEPS):
        ops, now = [], set(a.stored)
        for _ in range(r.choice([1, 1, 2, 4] if step else [8])):
            x = r.random()
            if now and x < .42: t = r.choice(sorted(now)); ops.append(('remove', t)); now.discard(t); past.append(t)
            else:
                t = r.choice(past) if past and x < .6 else r.choice(ps)
                if t not in now: ops.append(('add', t)); now.add(t)
        if not ops: continue
        try:
            how = routes.pick(os.environ.get('ROUTE', 'mix'), f'{seed} {step}'); C['route ' + how] += 1; routes.send(a, ops, how); a.session.commit(); ok = True
        except AdmissionRejected: a.session.rollback(); a.proc._bumped.clear(); ok = False
        if b:
            try: routes.send(b, ops, how); b.session.commit(); b.stored = now; ok2 = True
            except AdmissionRejected: b.session.rollback(); b.proc._bumped.clear(); ok2 = False
            assert ok == ok2, f'seed {seed} step {step}: accepted {ok}, shipped {ok2}: {ops}\n{schema}'
        C['writes' if ok else 'refused writes'] += 1; C['removals'] += sum(o == 'remove' for o, _ in ops) if ok else 0
        if ok: a.stored = now
        else:
            if len(ops) > 1: continue
        sent = Counter()                                  # the outbox replays to the closure: every pair's last flip says whether it is there
        for x, n in a.outbox().items(): sent[x[1:]] += n if x[0] == 'ADDED' else -n if x[0] == 'REMOVED' else 0
        x = Counter((s[1], s[2], s[0], o[1], o[2], o[0]) for s, o, d, n, v in a.rows()[1]); lost = {k for k in {*sent, *x} if bool(sent[k]) != bool(x[k])}
        if lost and not any(k[1] == '*' or k[4] == '*' for k in lost): raise AssertionError(f'outbox does not replay to the closure: {sorted(lost)[0]}')
        allow, deny = a.diffs(grid); C['facts'] += len(grid)
        if allow or deny:
            C['stale ALLOW'] += len(allow); C['wrong deny'] += len(deny); C['wrong cases'] += 1; print('WRONG', seed, step, len(allow), 'stale ALLOW', len(deny), 'wrong deny', (allow + deny)[0], flush=True)
            if STOP: raise SystemExit(1)
            break
        if b: assert (x := a.rows()) == (y := b.rows()), f'seed {seed} step {step}: rows differ {[(sorted(map(str, set(map(str, dict(p).items() if hasattr(p, "items") else p)) ^ set(map(str, dict(q).items() if hasattr(q, "items") else q))))[:6]) for p, q in zip(x, y)]}\n{ops}\n{schema}'; C['row states compared'] += 1
    if step % 5 == 0: a.audit()
    a.close(); b and b.close()
def main():
    first, n = int(sys.argv[1]), int(sys.argv[2]); dsn = os.environ.get('DSN'); t = time.process_time(); eng = None
    for i in range(first, first + n):
        if eng is None or not dsn and i % 25 == 0:
            if dsn: eng = create_engine(dsn); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
            else: eng = W._memory_engine(None)
        try: case(i, eng)
        except (SystemExit, KeyboardInterrupt): raise
        except Exception as e:
            if STOP: print('CASE', i, flush=True); raise
            C[f'failed: {type(e).__name__}'] += 1; C['wrong cases'] += 1; print('FAIL', i, type(e).__name__, str(e)[:160].replace('\n', ' '), flush=True)
    print(dict(first=first, n=n, paranoia=PAR, bound=os.environ.get('SEAM_BOUND'), cap=CAP or None, paths=os.environ.get('PATHS'), back=os.environ.get('SEAM_BACK'), form=os.environ.get('ZFS'), sabotage=os.environ.get('SEAM_SAB'), db='pg' if dsn else 'sqlite', cpu=round(time.process_time() - t), **C), {k: v for k, v in seam.STAT.items() if k in ('calls', 'early', 'cycles', 'solves', 'solve_keys', 'wide', 'spills', 'twin_batches', 'twin_reads', 'twin_pairs', 'sabotaged', 'across', 'down', 'everyone', 'keys')}, flush=True)
if __name__ == '__main__': main()
