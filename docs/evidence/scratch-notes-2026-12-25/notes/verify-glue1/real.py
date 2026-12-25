"""random histories on a real schema file: real.py FILE SEED0 SEED1"""
import re, sys, random, collections, time, harness as h
f, lo, hi = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]); text = open(f).read(); t = None; direct = {}; rels = {}
for l in text.splitlines():
    l = l.split('#', 1)[0] if l.strip().startswith('#') else l
    m = re.match(r'type (\S+)', l)
    if m: t = m[1]; rels[t] = []; continue
    m = re.match(r'\s+define (\S+):(.*)', l)
    if m:
        rels[t].append(m[1]); d = [x.strip() for g in re.findall(r'\[([^\]]*)\]', m[2]) for x in g.split(',')]
        if d: direct[t, m[1]] = d
types = list(rels); st = collections.Counter(); bad = 0; t0 = time.process_time()
obj = {t: [t[0] + '1', t[0] + '2'] for t in types}
if 'page' in obj: obj['page'] = ['P1', 'P2', 'P3']
pl = h.pool(direct, obj); derived = [k[:2] for k in h.parse_openfga_schema(text).compiled.plans]; print(len(pl), 'pool', len(derived), 'derived')
links = [x for x in pl if x[0] == '...' and x[1] not in ('user',) and x[3] in ('parent', 'space', 'home_space', 'organization', 'project', 'scheme')]
for s in range(lo, hi):
    r = random.Random(f'real{s}'); subs = [('...', 'user', u) for u in h.USERS + ['ghost', '*']]
    if 'group' in obj: subs.append(('member', 'group', obj['group'][0]))
    grid = [(*x, q, t, o) for x in subs for t, q in derived for o in obj[t]]; grid = r.sample(grid, min(700, len(grid)))
    # weight the structure: half of all draws are links between objects or stars
    p2 = pl + (links + [x for x in pl if x[2] == '*']) * max(1, len(pl) // (2 * max(1, len(links))))
    r.shuffle(p2); st['schemas'] += 1
    try:
        orig = r.sample; h_pool = sorted(set(p2[:220]))      # a random slice per seed
        h.txn(s, r, text, h_pool, grid, st, {'n': 15})
    except Exception as e: bad += 1; print('FAIL', s, type(e).__name__, str(e)[:500], flush=True)
print(f, 'BAD', bad, dict(st), 'cpu', round(time.process_time() - t0))
