"""Sampled objects of a FULL-size world: the counter's stored state, read as the index reads it, against tests/oracle.py.
usage: oracle_sample.py X.pkl WORLD PROFILE F [n]"""
import sys, pickle, random, time
import count as C, benchmarks.atlassian_scale_gen as gen
from tests.oracle import Oracle, OracleTuple
pk, world, prof, f = sys.argv[1:5]; n = int(sys.argv[5]) if len(sys.argv) > 5 else 24
r = random.Random(3); w = gen.make_world(world, float(f), seed=C.SEED, profile=prof); D = pickle.load(open(pk, 'rb')); nu = D['nu']
ot = 'ticket' if world == 'jira' else 'page'; rels = ['can_view', 'can_edit'] + ([] if world == 'jira' else ['can_manage_restrictions']); N = D['objno'][ot]
pick = set(r.sample(range(N), n))
if world == 'jira' and prof != 'team':       # half of them leveled
    import numpy as np
    p = D['preds'].index(('ticket', 'has_level')); lv = np.frombuffer(D['n_obj'], np.int32)[np.frombuffer(D['n_pred'], np.uint8) == p]
    pick |= {int(x) for x in r.sample(lv.tolist(), n // 2)}
pre = 'T' if ot == 'ticket' else 'PG'
if ot == 'page':      # ancestors: parents first, from the far pairs
    par = dict(zip(D['far_obj'], D['far_sub'])); need = set(pick)
    for x in list(pick):
        while x in par: x = par[x]; need.add(x)
    # prefer pages somebody sees
else: need = pick
names = {pre + str(i) for i in need}; big = {'ticket', 'page', 'blogpost'}; users = ['u%d' % i for i in range(nu)]
P0 = set(); tup = [t for t in gen.generate(w) if t[4] not in big or t[5] in names]
use = {t[2] for t in tup if t[5] in names}; grow = True         # projects, spaces, levels, schemes reached
core = [t for t in tup if t[4] not in big]
while grow:
    more = {t[2] for t in core if t[5] in use and t[1] not in ('user', 'group')} - use; use |= more; grow = bool(more)
tup = [t for t in tup if t[5] in names or t[4] in ('group', 'organization') or t[5] in use]
O = Oracle(gen.schema_text(world), [OracleTuple(*t) for t in dict.fromkeys(tup)])
pi = {D['preds'].index((ot, x)): x for x in rels}; S = {}
for p, o, s in zip(D['n_pred'], D['n_obj'], D['n_set']):
    if p in pi and o in pick and s >= 0: S[pi[p], o] = D['sets'][s][1]
RR = {}
for p, o, s in zip(D['r_pred'], D['r_obj'], D['r_id']):
    if p in pi and o in pick: RR[pi[p], o] = D['ress'][s]
bad = allow = q = 0; t0 = time.time()
for o in sorted(pick):
    named = {t[2] for t in tup if t[5] == pre + str(o) and t[1] == 'user' and t[2] != '*'}
    for u in sorted(set(r.sample(users, 10)) | named):
        for rel in rels:
            i = int(u[1:]) + 4; st, neg, _ = RR.get((rel, o), (0, 0, 0))
            mine = bool(S.get((rel, o), 0) >> i & 1) or bool(st & 1 and not neg >> i & 1)
            ref = O.check('...', 'user', u, rel, ot, pre + str(o)); q += 1; allow += ref; bad += mine != ref
print(pk, 'objects', len(pick), 'checks', q, 'allow', allow, 'differences', bad, 'seconds', round(time.time() - t0))
