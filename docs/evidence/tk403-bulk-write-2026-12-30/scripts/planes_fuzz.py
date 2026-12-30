import random
from pyroaring import BitMap
from zanzibar.graphindex.bulkproto import change_row
from zanzibar.graphindex.pairsets import InRow, encode_in, decode_in
from zanzibar.graphindex.invariants import InvariantViolation
n = bad = refused = 0
for seed in range(int(__import__("sys").argv[1]) if len(__import__("sys").argv)>1 else 500):
    r = random.Random(seed); row = InRow(); ref = {}
    univ = r.choice((5, 20, 300))
    for step in range(30):
        who = BitMap(r.sample(range(univ), r.randint(1, univ)))
        sign = r.choice((1, 1, -1))
        k = r.choice((1, 1, 2, 3, 5, 17))
        d = r.choice((0, 0, 1, min(k, 3)))
        if sign < 0 and ref:
            # mostly legal removals
            if r.random() < .8:
                who = BitMap(x for x in ref if ref[x][1] >= k and ref[x][0] >= d and ref[x][0] - d <= ref[x][1] - k)
                if not who: continue
        legal = sign > 0 or all(x in ref and ref[x][1] >= k and ref[x][0] >= d and ref[x][0]-d <= ref[x][1]-k for x in who)
        before = encode_in(row) if row.members else None
        try:
            app, went = change_row(row, who, k*sign, d*sign)
        except InvariantViolation:
            refused += 1
            assert not legal, (seed, step)
            row = decode_in(before) if before else InRow(); continue
        assert legal, (seed, step, sign, k, d, list(who)[:5], {x: ref.get(x) for x in list(who)[:5]})
        eapp, ewent = [], []
        for x in who:
            od, on = ref.get(x, (0, 0)); nd, nn = od + d*sign, on + k*sign
            if not on: eapp.append(x)
            if nn: ref[x] = (nd, nn)
            else: ref.pop(x); ewent.append(x)
        assert list(app) == sorted(eapp) if sign > 0 else not app
        assert list(went) == sorted(ewent) if sign < 0 else not went
        assert {x: row.get(x) for x in row.members} == ref, (seed, step)
        if row.members:
            assert {x: decode_in(encode_in(row)).get(x) for x in row.members} == ref
        n += 1
print('ok steps', n, 'refused', refused)
