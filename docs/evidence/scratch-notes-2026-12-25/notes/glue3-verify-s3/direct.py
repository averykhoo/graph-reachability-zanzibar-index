"""the batch itself on plain relations with diamonds below (path counts > 1), against add_tuple / remove_tuple one by one; limits at the exact edge"""
import random, collections, warnings; warnings.filterwarnings('ignore')
from tests.cascade_world import World, _memory_engine
from zanzibar.graphindex import core
from zanzibar.graphindex.outbox import outbox_rows, outbox_watermark
SCHEMA = """model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define viewer: [user, group#member, group:*#member]
type doc
  relations
    define hidden: [user]
    define viewer: [user] but not hidden
"""
st = collections.Counter(); BIG = 2**31 - 1
for seed in range(120):
    r = random.Random(seed); eng = _memory_engine(None); a, b = World(eng, SCHEMA, 'a', 'full'), World(eng, SCHEMA, 'b', 'full'); core.EDGE_ROWS_PER_BATCH = r.choice((20000, 7)); core.IDS_PER_STATEMENT = r.choice((900, 8))
    gs = [f'g{i}' for i in range(7)]; us = [f'u{i}' for i in range(6)]
    ops = [('add', ('member', 'group', gs[i], 'member', 'group', gs[j])) for i in range(7) for j in range(i + 1, 7) if r.random() < .5] + [('add', ('member', 'group', r.choice(gs + ['*']), 'viewer', 'folder', f)) for f in 'xy'] + [('add', ('...', 'user', u, 'viewer', 'folder', 'z')) for u in us]
    for w in (a, b): w.run(*ops)
    have = {g: set() for g in gs}
    for _ in range(10):
        g = r.choice(gs); add = not have[g] or r.random() < .55; some = r.sample(us, r.randint(1, 6)); some = [u for u in some if (u in have[g]) != add] if r.random() < .9 else some
        if not some: continue
        kind, lim = r.choice((('none', 0), ('cap', r.randint(1, 9)), ('paths', r.randint(1, 40))))
        cur = max(e[3] for e in a.rows()[1])
        if kind == 'paths': core.MAX_PATH_COUNT = max(lim, cur)
        for w in (a, b): w.widx.idx.max_closure_fanout = lim if kind == 'cap' else 0
        got = []
        for w in (a, b):
            wm = outbox_watermark(w.session, w.store_id)
            try:
                if w is a:
                    ps = [w.widx.idx.node('...', 'user', u, create_if_missing=False) for u in some]; assert w.widx._write_people(ps, 'member', 'group', g, add)
                else:
                    for u in some: (w.widx.add_tuple if add else w.widx.remove_tuple)('...', 'user', u, 'member', 'group', g)
                w.proc.run_cascade(wm); w.session.commit(); v = 'ok'
            except Exception as e:
                w.session.rollback(); v = __import__('re').sub(r'_id=\d+', '_id=N', f'{type(e).__name__}: {e}').replace(repr(w.store_id), 'S')
            got.append((v, w.rows(), [(x.action, x.subject_name, x.object_type, x.object_name) for x in outbox_rows(w.session, w.store_id, wm)]))
        core.MAX_PATH_COUNT = BIG
        assert got[0] == got[1], (seed, kind, lim, got[0][0], got[1][0], got[0][1] == got[1][1], got[0][2] == got[1][2])
        v = got[0][0].split(':')[0]; st[f'{kind} {v}'] += 1; st['rows'] += len(got[0][1][1]); st['paths>1'] += sum(e[3] > 1 for e in got[0][1][1]); st['max paths'] = max(st['max paths'], max(e[3] for e in got[0][1][1]))
        if v == 'ok': (have[g].update if add else have[g].difference_update)(some)
    a.close(); b.close()
print('DIRECT', dict(st))
