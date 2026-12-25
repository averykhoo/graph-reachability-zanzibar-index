import sys; sys.argv = ['x', '0', '0']; exec(open('/tmp/claude-0/s/625499367457/scratchpad/notes/glue3-verify-s3/bound.py').read().split("for seed in range")[0])
from zanzibar.graphindex.outbox import outbox_watermark, outbox_rows
for seed, lim in ((15, 2), (17, 1)):
    eng = _memory_engine(None); r = random.Random(f'b3-{seed}'); text, D, T = gen3.schema(r); rs = parse_openfga_schema(text); pl = gen3.pool(D); a, b = World(eng, text, 'a', 'off'), World(eng, text, 'b', 'off', One)
    ops = gen3.first(r, pl); a.run(*ops); b.run(*ops)
    for k in range(7):
        ops = gen3.batch(r, a.stored, pl); pass
        wm = [outbox_watermark(w.session, w.store_id) for w in (a, b)]; log = {}
        for w in (a, b):
            log[w.store_id] = L = []; idx = w.widx.idx; e1, e2 = idx._change_edges_from_unreached, idx._add_direct_edge_unsafe; nm = lambda i, w=w: str((n := w.session.get(core.Node, i)) and f'{n.type}:{n.name}#{n.predicate}')
            idx._change_edges_from_unreached = lambda ids, o, c, e1=e1, L=L, nm=nm: (L.extend((nm(i), nm(o), c) for i in ids), e1(ids, o, c))[1]
            idx._add_direct_edge_unsafe = lambda s, o, c, e2=e2, L=L, nm=nm: (L.append((nm(s), nm(o), c)), e2(s, o, c))[1]
        core.MAX_PATH_COUNT = lim; va, vb = attempt(a, ops)[0], attempt(b, ops)[0]; core.MAX_PATH_COUNT = BIG
        for w in (a, b): del w.widx.idx._change_edges_from_unreached, w.widx.idx._add_direct_edge_unsafe
        if va != vb:
            print('seed', seed, 'batch', k, ops, '\n ', va[:150], '\n ', vb[:150]); x, y = log['a'], log['b']; print('  same multiset of edge writes', sorted(x) == sorted(y), 'same order', x == y)
            i = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), None); i = len(y) if i is None else i; print('  lengths', len(x), len(y), 'first difference at', i, '\n   new', x[max(0, i-1):i+5], '\n   one', y[max(0, i-1):i+5])
        before = [[e[2:4] for e in w.rows()[1] if e[0][2] == 'u6' and e[1][:3] == ('x.2', 'doc', 'd2')] for w in (a, b)]; a.run(*ops); b.run(*ops); print(before) if va != vb else None
        if va != vb:
            print('   tail', x[-6:], y[len(x)-1:len(x)+3])
            tgt = {15: ('u6', 'doc', 'd2', 'x.2'), 17: ('u0', 'folder', 'f0', 'b.1')}[seed]
            for w in (a, b): print('  ', w.store_id, 'stored count of', tgt, 'after the batch:', [e[2:4] for e in w.rows()[1] if (e[0][2], *e[1][1:3], e[1][0]) == tgt])
            print(text)
            break
