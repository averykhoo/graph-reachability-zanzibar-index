"""again.py FIRST N OUT, in the tree in cwd: ``eq.py`` for batches in which tuples go and come back, some of them to go
again. MODE=batch: one open call of ``WildcardIndex``; async: ``Store.catch_up``; sync: a sync ``Store`` that catches up on
its way to one more write. BOUND: pairs in memory. Run it in the old and the new tree, then ``cmp.py OLD NEW``."""
import json, os, random, sys, warnings
from contextlib import nullcontext
from pathlib import Path
warnings.simplefilter('ignore')
code = (Path(__file__).parent / 'eq.py').read_text().replace(
    '$S/wtfastglue/docs/evidence', str(Path(__file__).resolve().parents[1]))
exec(code[:code.index('def case(')].replace('range(4 if', 'range(12 if'))          # twelve users: a side is larger than the bound
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.schema import Entity, RelationalTriple
from zanzibar.store import Store

#: Every even seed: ``g`` has many people and few documents, ``h`` few people and many documents. One side
#: of each is larger than a small bound, and a change on the other is small enough to wait in memory, so the
#: next edge of the batch asks for the size of a side in which a pair has just come back.
FIXED = '''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define banned: [user]
    define e: [user, group#member]
    define viewer: e but not banned
'''
#: ``HOLD`` keeps every person and document alive: a node that dies comes back with another id.
HOLD = [*(('...', 'user', f'u{i}', 'member', 'group', 'other') for i in range(24)),
        *(('...', 'user', 'last', 'e', 'doc', f'd{i}') for i in range(24))]
WIDE = [*(('...', 'user', f'u{i}', 'member', 'group', 'g') for i in range(20)),
        *(('member', 'group', 'g', 'e', 'doc', f'd{i}') for i in range(4)),
        *(('...', 'user', f'u{i}', 'member', 'group', 'h') for i in range(4)),
        *(('member', 'group', 'h', 'e', 'doc', f'd{i}') for i in range(20)),
        *(('...', 'user', f'u{i}', 'banned', 'doc', 'd0') for i in range(3))]
MEMBERS = {g: {t for t in WIDE if t[3:] == ('member', 'group', g)} for g in 'gh'}
GRANTS = {g: {t for t in WIDE if t[:3] == ('member', 'group', g)} for g in 'gh'}
MODE = os.environ.get('MODE', 'batch')
stats = {'came back': 0, 'counted': 0}
try:
    from zanzibar.graphindex.overlay import Overlay
    for name in ('size_into', 'size_out'):
        def size(self, i, real=getattr(Overlay, name), side='by_o' if name == 'size_into' else 'by_s',
                 full='full_o' if name == 'size_into' else 'full_s'):
            if i not in getattr(self, full) and any(p.again for p in getattr(self, side).get(i, {}).values()):
                stats['counted'] += 1
            return real(self, i)
        setattr(Overlay, name, size)
except ImportError:
    pass


def batch(a, ops):
    try:
        with getattr(a.widx.idx, '_write_call', nullcontext)():
            first = outbox_watermark(a.session, a.store_id)
            for op, t in ops:
                for d in a.rs.apply(RelationalTriple(Entity(t[1], t[2]), t[3], Entity(t[4], t[5]),
                                                     ... if t[0] == '...' else t[0])):
                    (a.widx.add_tuple if op == 'add' else a.widx.remove_tuple)(
                        '...' if d.subject_predicate is ... else d.subject_predicate, d.subject.type,
                        d.subject.name, d.relation, d.object.type, d.object.name)
            a.proc.run_cascade(first)
        a.session.commit()
    except BaseException:
        a.session.rollback()
        a.proc._bumped.clear()
        raise


def case(seed, out, eng):
    r = random.Random(seed)
    schema = gen_schema(r) if seed % 2 else FIXED
    try:
        a = W.World(eng, schema, store_id=f'n{seed}', paranoia=PAR)
        ast = O.Oracle(schema, []).ast
        ps = pool(ast) if seed % 2 else WIDE
        if MODE != 'batch':
            lagging = Store(a.session, f's{seed}', schema=schema, sync=False)
            a.store_id, a.widx = f's{seed}', lagging.widx
    except (ValueError, NotImplementedError):
        return
    ps = r.sample(ps, min(len(ps), 90))
    at = 0
    for step in range(STEPS):
        ops, now = [], set(a.stored)

        def do(op, t):
            ops.append((op, t))
            (now.add if op == 'add' else now.discard)(t)
        if step == 0:
            small = set() if seed % 2 else {*sorted(GRANTS['g'])[1:], *sorted(MEMBERS['h'])[1:]}
            for t in [*(HOLD if seed % 2 == 0 else ()), *ps[:55]]:
                if t not in small:
                    do('add', t)
        elif seed % 2 == 0 and step % 2:               # aimed: the size is asked right after
            for x, side in (('g', MEMBERS), ('h', GRANTS)):
                other = GRANTS if side is MEMBERS else MEMBERS
                for t in r.sample(sorted(now & side[x]), 1):
                    do('remove', t)
                    do('add', t)
                    stats['came back'] += 1
                    if r.random() < .3:
                        do('remove', t)
                do('add', r.choice(sorted(other[x] - now)))
        else:
            for t in r.sample(sorted(now - set(HOLD)), min(len(now - set(HOLD)), r.choice([1, 2, 4]))):
                do('remove', t)
                if r.random() < .8:
                    if r.random() < .5:
                        x = r.choice(ps)
                        do('remove' if x in now else 'add', x)
                    if t not in now:
                        do('add', t)
                        stats['came back'] += 1
                    if r.random() < .2:
                        do('remove', t)
            for t in r.sample(ps, min(len(ps), 8)):
                if t not in now:
                    do('add', t)
            if seed % 2 == 0:                          # the small sides stay small
                for t in (*sorted(now & GRANTS['g'])[1:], *sorted(now & MEMBERS['h'])[1:]):
                    do('remove', t)
        how = 'ok'
        try:
            if MODE == 'batch':
                batch(a, ops)
                a.stored = now
            else:
                done = set(a.stored)
                for i, (op, t) in enumerate(ops):
                    on = lagging
                    if MODE == 'sync' and i == len(ops) - 1:
                        on = Store(a.session, f's{seed}', sync=True)
                    try:
                        (on.add_tuple if op == 'add' else on.remove_tuple)(*t)
                        (done.add if op == 'add' else done.discard)(t)
                    except AdmissionRejected as e:
                        how += ' ' + type(e).__name__
                lagging.catch_up()
                a.session.commit()
                a.stored = done
        except AdmissionRejected as e:
            how = type(e).__name__
        except Exception as e:
            out.write(json.dumps([seed, step, 'CRASH', type(e).__name__, str(e)[:300]]) + '\n')
            a.close()
            return
        ob = outbox_rows(a.session, a.store_id, at)
        at = max([x.id for x in ob], default=at)
        ob = [(x.action, x.subject_predicate, x.subject_type, x.subject_name, x.object_predicate,
               x.object_type, x.object_name) for x in ob]
        c = canon(a.rows())
        out.write(json.dumps([seed, step, how, h(c[0]), h(c[1]), h(c[2]), h(sorted(ob)), h(ob), 0, 0]) + '\n')
        a.session.commit()
    a.close()


first, n = int(sys.argv[1]), int(sys.argv[2])
with open(sys.argv[3], 'w') as out:
    for i in range(first, first + n):
        if (i - first) % 25 == 0:
            eng = W._memory_engine(None)
        case(i, out, eng)
        out.flush()
print(MODE, stats)
