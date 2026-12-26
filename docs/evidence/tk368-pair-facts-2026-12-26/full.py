import sys, time, random, warnings
from collections import defaultdict
from sqlalchemy import create_engine, event, text
from sqlmodel import Session
from zanzibar.graphindex.pairfacts import SetPairs, pair_key
from zanzibar.graphindex.pairsets import PairSets
eng = create_engine('sqlite:///file:/var/tmp/tk367full/jira.sets?immutable=1&uri=true')
n = [0]
event.listen(eng, 'before_cursor_execute', lambda *a: n.__setitem__(0, n[0] + 1))
s = Session(eng); new = SetPairs(s, 's'); old = PairSets(s, 's')
q = lambda sql, *a: s.connection().exec_driver_sql(sql, a).fetchall()
def node(t, p, name): return q("select id from zanzibar_node where store_id='s' and predicate=? and type=? and name=? and wildcard=''", p, t, name)[0][0]
def bytes_of(table, key, ids):
    return tuple(q(f"select count(*), coalesce(sum(length(body)),0) from zanzibar_reach_{table} where {key} in ({','.join('?'*len(ids))})", *ids)[0])
def timed(label, f, reps=3):
    ts = []
    for _ in range(reps):
        n[0] = 0; t = time.perf_counter(); r = f(); ts.append(time.perf_counter() - t)
    size = r if isinstance(r, int) else len(r)
    print(f'{label:55s} {sorted(ts)[len(ts)//2]*1000:10.2f} ms  statements={n[0]:6d} answer={size}', flush=True)
    return r
u = node('user', '...', 'u652')
tick = node('ticket', 'can_view', 'T986929')
grp = q("select id,name from zanzibar_node where store_id='s' and predicate='member' and type='group' and wildcard='' limit 3")
org = q("select id from zanzibar_node where store_id='s' and predicate='member' and type='organization' and wildcard=''")[0][0]
rng = random.Random(1)
some = [node('ticket', 'can_view', f'T{rng.randrange(1,1000000)}') for _ in range(100)]
people = [node('user', '...', f'u{i}') for i in rng.sample(range(1, 1000), 20)]
for label, i, side, key in (('user', u, 'out', 'subject_id'), ('org#member', org, 'out', 'subject_id'), ('group#member', grp[0][0], 'out', 'subject_id'), ('ticket can_view', tick, 'in', 'object_id')):
    print('bytes', label, side, '(rows, bytes)', bytes_of(side, key, [i]))
what = sys.argv[1]
if what == 'in':
    for label, o in (('typical ticket', some[0]), ('ticket hub', tick)):
        timed(f'into {label}', lambda: new.into([o]))
        timed(f'into {label} limit=10', lambda: new.into([o], limit=10))
        timed(f'direct_into {label}', lambda: new.direct_into([o]))
        timed(f'paths_into {label}', lambda: new.paths_into(o))
        timed(f'sizes {label}', lambda: list(new.sizes([o], [])))
        timed(f'direct_touching {label}', lambda: new.direct_touching(o))
    timed('into 100 tickets', lambda: new.into(some))
    timed('into 100 tickets limit=50001', lambda: new.into(some, limit=50001))
    timed('direct_into 100 tickets', lambda: new.direct_into(some))
    timed('sizes 100 objects 20 people', lambda: list(new.sizes(sorted(some), sorted(people))))
    timed('block 20 people x 100 tickets', lambda: list(new.block(people, some)))
    timed('largest_paths 20 people x 100 tickets', lambda: new.largest_paths(people, some))
    timed('block 1 x 1', lambda: list(new.block([u], [tick])))
    kinds = [('ticket','can_view'), ('project','viewer')]
    for t, p in kinds[1:]:
        timed(f'reached user {t}#{p}', lambda: new.reached([u], t, p))
        timed(f'reached 20 people {t}#{p}', lambda: new.reached(people, t, p))
elif what == 'out':
    timed('sizes user', lambda: list(new.sizes([], [u])))
    print('  pairs from user', list(new.sizes([], [u])))
    timed('sizes 20 people', lambda: list(new.sizes([], sorted(people))))
    timed('out_of user limit=10', lambda: new.out_of([u], limit=10))
    timed('out_of user limit=50001', lambda: new.out_of([u], limit=50001), 1)
    timed('reached user ticket#can_view', lambda: new.reached([u], 'ticket', 'can_view'), 1)
    for label, i in (('group#member', grp[0][0]), ('org#member', org)):
        many = list(new.sizes([], [i])); print('  ', label, many)
        for name, f in (('paths_out_of', lambda: new.paths_out_of(i)), ('direct_sums_out', lambda: new.direct_sums_out([i])), ('direct_touching', lambda: new.direct_touching(i))):
            if many and many[0][2] < 1_500_000:
                timed(f'{name} {label}', f, 1)
elif what == 'hub':
    timed('direct_sums_out user', lambda: new.direct_sums_out([u]), 1)
elif what == 'check':
    # an independent computation: paths(s,o) = direct(s,o) + sum_m direct(m,o) * paths(s,m)
    t = time.perf_counter(); checked = wrong = 0
    objs = [tick] + some[:40]
    for o in objs:
        pairs = new.into([o])
        assert {(a, o): (d, p) for _, a, o, d, p, _ in pairs} == {(a, o): v for a, v in old.subjects_of(o).items()}
        direct = {a: d for _, a, _, d, _, _ in new.direct_into([o])}
        subs = sorted({a for _, a, *_ in pairs})
        via = defaultdict(int)
        for _, a, m, _, p, _ in new.block(subs, sorted(direct)):
            via[a] += direct[m] * p
        for _, a, _, d, p, _ in pairs:
            checked += 1; wrong += p != d + via[a] or d != direct.get(a, 0)
        assert new.paths_into(o) == sorted((a, p) for _, a, _, _, p, _ in pairs)
        got_size = list(new.sizes([o], []))
        assert got_size == ([(0, o, len(pairs))] if pairs else []), (o, got_size, len(pairs))
        assert new.largest_paths(subs, [o]) == max((p for *_, p, _ in pairs), default=0)
    print('objects', len(objs), 'pairs checked by the recurrence', checked, 'wrong', wrong)
    # the out side against the in side
    got = new.out_of(people[:3], limit=3000)
    for _, a, o, d, p, _ in rng.sample(got, 300):
        assert old.counts([(a, o)]) == {(a, o): (d, p)}
        assert (pair_key(a,o), a, o, d, p, False) in new.into([o])
    sm = [g for g, _ in grp]
    mine = new.direct_sums_out(sm)
    want = []
    for g in sm:
        objs_g = old.objects_of(g)
        total = sum(v[0] for v in old.counts([(g, o) for o in objs_g]).values()) if len(objs_g) < 200000 else None
        if total is None: continue
        assert dict(mine).get(g, 0) == total
        assert new.sizes([], [g]) and len(new.paths_out_of(g)) == len(objs_g)
        assert sum(d for a, o, d in new.direct_touching(g) if a == g) == total
        want.append((g, total, len(objs_g)))
    print('out side: 300 pairs agree; groups (id, direct sum, objects)', want, f'{time.perf_counter()-t:.1f}s')
if what == 'big':
    r = timed('reached user ticket#can_view', lambda: new.reached([u], 'ticket', 'can_view'), 1)
    del r
    timed('reached user ticket#can_view (rows form: none here)', lambda: 0, 1)
if what == 'sums':
    import itertools, resource
    n[0] = 0; t = time.perf_counter()
    outs = [(c, m) for _, c, m in new._outs([u])]
    print(f'user reach_out rows decoded: {len(outs)} rows {time.perf_counter()-t:.2f}s', flush=True)
    from zanzibar.graphindex.pairsets import bits_of
    step = len(outs) // 100
    sample = [(u, (c << 12) + y) for c, m in outs[::step] for y in bits_of(m)]
    total = sum(m.bit_count() for _, m in outs)
    t = time.perf_counter(); n[0] = 0
    got = sum(1 for _ in new._counted(new._wanted(sample)))
    dt = time.perf_counter() - t
    print(f'counts of {len(sample)} of {total} pairs: {dt:.2f}s, {n[0]} statements; all of them: {dt*total/len(sample):.0f}s by this rate, peak RSS {resource.getrusage(0).ru_maxrss/1024:.0f} MB')
