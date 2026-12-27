"""Claim: for a userset T:o#p outside CROSS shapes, the answer with the self rule differs from
the answer without it only at (o, p) and at (o, r) with r in UP(T, p). Checked on the oracle."""
import collections
import random
import sys
import time

from tests import oracle as O
from zanzibar.schema.parser import parse_schema_ast
from shapes import Analysis
import worlds as W


def run(text, seed, names, n_tuples, tally, bad):
    ast = parse_schema_ast(text)
    a = Analysis(ast)
    r = random.Random(seed)
    sl = W.slots(ast)
    tuples = list(dict.fromkeys(W.random_tuple(r, sl, names) for _ in range(n_tuples)))
    on = O.Oracle(text, [O.OracleTuple(*t) for t in tuples])
    off = W.NOSELF.Oracle(text, [W.NOSELF.OracleTuple(*t) for t in tuples])
    info = {k: a.shape(*k) for k in ast}
    cross = a.cross_shapes()
    for q in W.userset_queries(ast, names):
        p, st, sn, rel, ot, onm = q
        tally['queries'] += 1
        if on.check(*q) == off.check(*q):
            continue
        tally['differ'] += 1
        own = (ot, onm) == (st, sn)
        if own and rel == p:
            tally['differ: the userset itself'] += 1
        elif own and rel in info[st, p][0]:
            tally['differ: same object, UP'] += 1
        elif (ot, rel) not in a.tainted:
            # claim for plain relations: the union of the stored answers of the seed userset
            if on.check(*q) != any(off.check(r, st, sn, rel, ot, onm) for r in info[st, p][0] | {p}):
                bad.append((seed, text, tuples, q, 'union'))
            tally['differ: another object, plain relation (union of seeds)'] += 1
        elif (st, p) in cross and (ot, rel) in a.changed(st, p):
            tally['differ: another object, CROSS shape'] += 1
        else:
            bad.append((seed, text, tuples, q))


if __name__ == '__main__':
    budget = float(sys.argv[1]) if len(sys.argv) > 1 else 60
    tally, bad = collections.Counter(), []
    fixtures = []
    for path in sorted((W.ROOT / 'tests' / 'fga_schemas').glob('*.fga')):
        if path.stem not in ('jira', 'confluence') and W.schema_ok(path.read_text()):
            fixtures.append(path.read_text())
    start, seed, schemas = time.time(), 0, 0
    while time.time() - start < budget and not bad:
        seed += 1
        r = random.Random(seed)
        text = W.random_schema(r) if seed % 4 else fixtures[seed % len(fixtures)]
        if not W.schema_ok(text):
            continue
        schemas += 1
        run(text, seed, ['1', '2'], r.randint(3, 16), tally, bad)
        tally['worlds with a CROSS shape'] += bool(Analysis(parse_schema_ast(text)).cross_shapes())
    print(f'worlds {schemas}  seconds {time.time() - start:.0f}  ' + '  '.join(f'{k}={v}' for k, v in tally.items()))
    print('counterexamples', len(bad))
    if bad:
        print(bad[0][1:])
